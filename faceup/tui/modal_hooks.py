"""Модалки и команды настройки TUI (/session, /model, /rag, /mcp…)."""

from __future__ import annotations

import faceup
from faceup import model_catalog, providers
from faceup.tui import managers, modals
from faceup.commands.security_cmds import load_vault
from faceup.security import SafeKeyVault


class ModalHooksMixin:
    """Миксин: Модалки и команды настройки TUI (/session, /model, /rag, /mcp…)."""

    def _install_modals(self) -> None:
        ctx = self.ctx

        # из потока агента модалку рисует главный цикл (curses не потокобезопасен)
        ctx.ask_user = self._ask_user_from_worker

        ctx.open_session_picker = lambda: self._session_picker()
        ctx.open_fork_picker = lambda: self._fork_picker()
        ctx.open_connect_modal = lambda: self._connect_modal()
        ctx.open_model_picker = lambda: self._model_picker()
        ctx.open_update_provider_modal = lambda: self._update_provider_modal()
        ctx.open_folder_modal = lambda: self._folder_modal()
        ctx.open_safe_key_modal = self._safe_key_modal
        ctx.open_theme_picker = lambda: self._theme_picker()
        ctx.open_language_picker = lambda: self._language_picker()
        ctx.open_think_picker = lambda: self._think_picker()
        ctx.open_rag_modal = self._rag_modal
        ctx.open_mcp_modal = self._mcp_modal
        ctx.open_skills_modal = self._skills_modal

    # --- реализация модалок --------------------------------------------
    def _confirm(self, question: str) -> bool:
        return modals.confirm(self.stdscr, question, self.config.theme,
                              self.ctx.lang)
    def _session_picker(self) -> None:
        """/session: список сессий из cold-хранилища + кэша."""
        sessions = self.ctx.cold.list(50)
        if not sessions:
            self._notify("Сессий пока нет.")
            return
        items = [f"{s.session_id}  {s.title or '(без названия)'}  {s.model}"
                 for s in sessions]
        idx = modals.pick_list(self.stdscr, self.ctx.t("select_session"),
                               items, self.config.theme, self.ctx.lang)
        if idx is None:
            return
        chosen = sessions[idx]
        # закрываем текущую и загружаем выбранную
        old = self.ctx.hot.close()
        if old and old.messages:
            self.ctx.cold.save(old)
        loaded = self.ctx.cold.load(chosen.session_id)
        if loaded:
            self.ctx.hot.current = loaded
            self.config.provider = loaded.provider or self.config.provider
            self.config.model = loaded.model or self.config.model
    def _fork_picker(self) -> None:
        """/fork: выбор сообщения, от которого начинаем новую сессию."""
        session = self.ctx.hot.current
        if not session or not session.messages:
            self._notify("Нет активной сессии для forks.")
            return
        items = [f"{i}: [{m.role}] {m.content[:80]}"
                 for i, m in enumerate(session.messages)]
        idx = modals.pick_list(self.stdscr, "Fork от сообщения",
                               items, self.config.theme, self.ctx.lang)
        if idx is None:
            return
        self.ctx.hot.fork(idx)
        self._notify(f"Новая сессия от сообщения #{idx}.")
    def _connect_modal(self) -> None:
        """/connect: выбор провайдера + ввод endpoint/ключа.

        Endpoint промпт показывает дефолт провайдера из реестра (иначе
        пользователь не знает, что можно свой — например, у local сервер
        может висеть на другом порту). Ключ не спрашивается у провайдеров
        с auth=none (local): там ключа нет вообще.
        """
        from faceup.commands.provider_cmds import add_provider
        from faceup.config import PROVIDERS
        names = sorted(PROVIDERS)
        idx = modals.pick_list(self.stdscr, self.ctx.t("select_provider"),
                               names, self.config.theme, self.ctx.lang)
        if idx is None:
            return
        name = names[idx]
        reg = PROVIDERS.get(name, {})
        # дефолтный endpoint виден в промпте: Enter без ввода = дефолт
        default_ep = reg.get("endpoint", "")
        ep_prompt = (f"{self.ctx.t('endpoint')} "
                     f"({self.ctx.t('default_word')}: {default_ep})"
                     if default_ep else self.ctx.t("endpoint"))
        endpoint = modals.ask_line(
            self.stdscr, ep_prompt, self.config.theme) or ""
        # auth=none (local): ключ НЕОБЯЗАТЕЛЕН (ollama работает без него),
        # но некоторые «локальные» серверы (unsloth studio) его требуют —
        # спрашиваем с подсказкой «пусто = без ключа»
        if reg.get("auth", "api_key") == "none":
            key = modals.ask_line(
                self.stdscr, self.ctx.t("api_key_optional"),
                self.config.theme, secret=True) or ""
        else:
            key = modals.ask_line(
                self.stdscr, self.ctx.t("api_key"), self.config.theme,
                secret=True) or ""
        msg = add_provider(self.ctx, name, endpoint, key)
        self._notify(msg)
        # сразу проверяем endpoint: какие модели на нём есть. Если
        # отвечает — предлагаем выбрать модель тут же; если нет — честно
        # сообщаем (иначе пользователь узнаёт об этом слишком поздно).
        self._verify_and_pick_model(name)
    def _models_with_catalog(self, pc, name: str) -> tuple[list[str], str]:
        """(модели, ошибка endpoint'а): endpoint, иначе каталог (models.dev).

        Как в opencode: если endpoint не отдал /models (нет ключа, сервер
        лежит, нестандартный API), НЕ просим сразу ручной ввод — берём
        известные модели провайдера из каталога models.dev. Пустой список
        только когда моделей нет ни там, ни там.

        Вторая позиция — строка ошибки, если endpoint ЖИВ, но ответил
        HTTP-ошибкой (401: сервер требует ключ). Сеть/таймаут ошибки не
        дают: там endpoint просто недоступен.

        Синхронных сетевых подкачек каталога здесь НЕТ: download каталога
        идёт в фоне при старте; блокировать главный цикл TUI нельзя
        (раньше синхронный refresh вешал интерфейс на десятки секунд).
        """
        models, err = providers.list_models_ex(pc)
        if models:
            return models, err
        # каталог: сначала мгновенно из кэша; ждём фоновый download только
        # если кэша нет вообще (иначе ждать нечего — провайдера в каталоге
        # нет или он уже скачан)
        models = model_catalog.models_for(name, self.config.path())
        if not models and not model_catalog.cache_path(
                self.config.path()).exists():
            model_catalog.wait_ready(timeout=3)
            models = model_catalog.models_for(name, self.config.path())
        return models, err
    def _set_model(self, name: str, model: str) -> None:
        """Записать выбранную модель в конфиг и горячую сессию."""
        self.config.provider = name
        self.config.model = model
        self.config.save()
        if self.ctx.hot.current:
            self.ctx.hot.current.provider = name
            self.ctx.hot.current.model = model
        self._notify(f"Модель: {name} / {model}")
    def _verify_and_pick_model(self, name: str) -> None:
        """Проверить endpoint провайдера и предложить выбор модели.

        Вызывается сразу после подключения: дёргаем GET /models; если
        endpoint не отвечает — показываем каталог моделей (models.dev),
        и только когда моделей нет нигде — ручной ввод. Если endpoint
        ЖИВ, но ответил HTTP-ошибкой (401) — честно говорим, что сервер
        требует ключ (и где его добавить).
        """
        pc = self.config.providers.get(name)
        if pc is None:
            return
        models, err = self._models_with_catalog(pc, name)
        if err:
            # endpoint жив, но ответил ошибкой: просим ключ, а не модель
            self._notify(
                f"Endpoint '{name}' жив, но ответил {err} — сервер требует "
                f"ключ. Добавить ключ: /model -> c (изменить).")
            if not models:
                self._notify("Сначала добавьте ключ (/model -> c), "
                             "затем выберите модель.")
                return
        elif not models:
            # ни endpoint, ни каталог — честно просим ручной ввод
            self._notify("Моделей нет ни на endpoint, ни в каталоге — "
                         "введите модель вручную.")
            model = modals.ask_line(self.stdscr, "Модель (вручную)",
                                    self.config.theme)
            if not model:
                return
        else:
            model = self._pick_model(models, name)
            if model is None:
                return
        self._set_model(name, model)
    def _model_picker(self) -> None:
        """/model: менеджер провайдеров + выбор модели (стиль opencode).

        Список ПОДКЛЮЧЁННЫХ провайдеров с действиями по клавишам:
          Enter — выбрать модель этого провайдера;
          d     — удалить;
          r     — переименовать;
          c     — изменить endpoint/ключ;
          a     — добавить новый.
        После действия список обновляется и остаётся открытым (как в
        opencode: добавляешь всё, потом удаляешь/правишь не выходя).
        """
        while True:
            names = sorted(self.config.providers)
            if not names:
                # нет ни одного — сразу предлагаем добавить
                self._connect_modal()
                if not self.config.providers:
                    return  # пользователь отменил добавление
                continue
            items = self._provider_rows(names)
            res = modals.action_menu(
                self.stdscr, self.ctx.t("providers_title"), items,
                self._provider_hints(), ["d", "r", "c", "a"],
                self.config.theme)
            if res is None:
                return
            idx, action = res
            name = names[idx]
            if action == "enter":
                self._choose_model(name)
                return
            if action == "d":
                self._delete_provider(name)
            elif action == "r":
                self._rename_provider(name)
            elif action == "c":
                self._change_provider(name)
            elif action == "a":
                self._connect_modal()
            # цикл продолжается: список перерисовывается с изменениями
    def _provider_rows(self, names: list[str]) -> list[str]:
        """Строки списка провайдеров: маркер активного + имя + endpoint."""
        rows = []
        for n in names:
            mark = "→" if n == self.config.provider else " "
            ep = self.config.providers[n].endpoint or "(дефолт)"
            rows.append(f"{mark} {n:<16} {ep}")
        return rows
    def _provider_hints(self) -> list[str]:
        """Локализованные подсказки действий для action_menu."""
        t = self.ctx.t
        return [f"Enter — {t('action_select')}",
                f"d — {t('action_delete')}",
                f"r — {t('action_rename')}",
                f"c — {t('action_change')}",
                f"a — {t('action_add')}",
                t("quit_hint")]

    @staticmethod
    def _model_items(models: list[str], current: str) -> list[str]:
        """Строки списка моделей в стиле codex: «1. имя  (current)»."""
        return [f"{i + 1}. {m}" + ("  (current)" if m == current else "")
                for i, m in enumerate(models)]
    def _pick_model(self, models: list[str], provider: str) -> str | None:
        """Пикер моделей в стиле opencode: поиск, категории, провайдер, footer.

        Возвращает имя модели или None (отмена). Категории: выбранная
        модель — «Recent», остальные — «All» (opencode группирует список).
        Правая колонка (meta) — имя провайдера, как «OpenCode» у opencode.
        """
        items = self._model_items(models, self.config.model)
        # категория: «Recent» для текущей модели, «All» для остальных
        groups = ["Recent" if m == self.config.model else "All"
                  for m in models]
        meta = [provider] * len(models)
        footer = [(self.ctx.t("action_add"), "a")]
        midx = modals.pick_list(
            self.stdscr, self.ctx.t("select_model"), items,
            self.config.theme, self.ctx.lang,
            searchable=True, search_items=models,
            groups=groups, meta=meta, footer=footer)
        if midx is None:
            return None
        return models[midx]
    def _choose_model(self, name: str) -> None:
        """Выбор модели для уже подключённого провайдера (Enter в /model).

        Список: сначала endpoint (/models), иначе каталог models.dev;
        ручной ввод — только когда моделей нет нигде. HTTP-ошибку
        endpoint'а (401: сервер требует ключ) показываем честно.
        """
        pc = self.config.providers.get(name)
        if pc is None:
            return
        models, err = self._models_with_catalog(pc, name)
        if err:
            # endpoint жив, но ответил ошибкой: просим ключ, а не модель
            self._notify(
                f"Endpoint '{name}' жив, но ответил {err} — сервер требует "
                f"ключ. Добавить ключ: /model -> c (изменить).")
            if not models:
                self._notify("Сначала добавьте ключ (/model -> c), "
                             "затем выберите модель.")
                return
        if not models:
            self._notify(
                f"Endpoint '{name}' не отвечает, моделей в каталоге нет — "
                "введите модель вручную.")
            model = modals.ask_line(self.stdscr, "Модель (вручную)",
                                    self.config.theme)
            if not model:
                return
        else:
            model = self._pick_model(models, name)
            if model is None:
                return
        self._set_model(name, model)
    def _delete_provider(self, name: str) -> None:
        """d в /model: удалить провайдера (с подтверждением)."""
        from faceup.commands.provider_cmds import delete_provider
        if not modals.confirm(self.stdscr,
                              f"{self.ctx.t('delete_confirm')} '{name}'?",
                              self.config.theme, self.ctx.lang):
            return
        self._notify(delete_provider(self.ctx, name))
    def _rename_provider(self, name: str) -> None:
        """r в /model: переименовать провайдера."""
        from faceup.commands.provider_cmds import rename_provider
        new = modals.ask_line(self.stdscr, self.ctx.t("new_name"),
                              self.config.theme)
        if not new:
            return
        self._notify(rename_provider(self.ctx, name, new))
    def _change_provider(self, name: str) -> None:
        """c в /model: изменить endpoint/ключ провайдера."""
        from faceup.config import PROVIDERS
        pc = self.config.providers.get(name)
        if pc is None:
            return
        current = pc.endpoint or PROVIDERS.get(name, {}).get("endpoint", "")
        ep_prompt = (f"{self.ctx.t('endpoint')} "
                     f"({self.ctx.t('current_word')}: {current})"
                     if current else self.ctx.t("endpoint"))
        endpoint = modals.ask_line(self.stdscr, ep_prompt, self.config.theme)
        if endpoint:
            pc.endpoint = endpoint
        # ключ: auth=none — необязателен («пусто = без ключа»), иначе
        # обычный промпт; заданный ключ всегда шлётся провайдеру
        key_prompt = ("api_key_optional"
                      if PROVIDERS.get(name, {}).get("auth") == "none"
                      else "api_key")
        key = modals.ask_line(self.stdscr, self.ctx.t(key_prompt),
                              self.config.theme, secret=True)
        if key:
            pc.api_key = key
        self.config.save()
        self._notify(f"Провайдер '{name}' изменён.")
    def _update_provider_modal(self) -> None:
        """/update-provider: выбор провайдера и обновление."""
        names = sorted(self.config.providers)
        if not names:
            self._notify("Нет провайдеров.")
            return
        idx = modals.pick_list(self.stdscr, "Обновить провайдера",
                               names, self.config.theme, self.ctx.lang)
        if idx is None:
            return
        name = names[idx]
        pc = self.config.providers[name]
        # текущий endpoint виден в промпте — понятно, что меняем
        from faceup.config import PROVIDERS
        current = pc.endpoint or PROVIDERS.get(name, {}).get("endpoint", "")
        ep_prompt = (f"{self.ctx.t('endpoint')} "
                     f"({self.ctx.t('current_word')}: {current})"
                     if current else self.ctx.t("endpoint"))
        endpoint = modals.ask_line(self.stdscr, ep_prompt,
                                   self.config.theme)
        if endpoint:
            pc.endpoint = endpoint
        # ключ: auth=none — необязателен («пусто = без ключа»), иначе
        # обычный промпт; заданный ключ всегда шлётся провайдеру
        from faceup.config import PROVIDERS as _P
        key_prompt = ("api_key_optional"
                      if _P.get(name, {}).get("auth") == "none"
                      else "api_key")
        key = modals.ask_line(self.stdscr, self.ctx.t(key_prompt),
                              self.config.theme, secret=True)
        if key:
            pc.api_key = key
        self.config.save()
        self._notify(f"Провайдер '{name}' обновлён.")
    def _folder_modal(self) -> None:
        """/folder: путь к папке работы агента."""
        path = modals.ask_line(self.stdscr, "Папка работы",
                               self.config.theme)
        if not path:
            return
        import os
        if not os.path.isdir(path):
            self._notify(f"Папка не существует: {path}")
            return
        self.config.work_folder = os.path.abspath(path)
        self.config.save()
        self.ctx.terminal.workdir = self.config.work_folder
        self._notify(f"Рабочая папка: {self.config.work_folder}")
    def _safe_key_modal(self) -> None:
        """/safe-key: менеджер ключей (d/r/n/a, как /rag)."""
        managers.safe_key_manager(self.stdscr, self.config,
                                  self.config.theme, self.ctx.lang)
        # хранилище могло измениться — пересоздаём вольт для цензуры
        from faceup.security import SafeKeyVault
        self.ctx.vault = SafeKeyVault(self.config.ssh_keys_file)
        self._need_redraw = True
    def _theme_picker(self) -> None:
        names = theme_mod.available()
        idx = modals.pick_list(self.stdscr, self.ctx.t("select_theme"),
                               names, self.config.theme, self.ctx.lang)
        if idx is None:
            return
        self.config.theme = names[idx]
        self.config.save()
        self._apply_theme()
    def _language_picker(self) -> None:
        names = ["ru", "es", "en"]
        idx = modals.pick_list(self.stdscr, self.ctx.t("select_language"),
                               names, self.config.theme, self.ctx.lang)
        if idx is None:
            return
        self.config.language = names[idx]
        self.ctx.lang = names[idx]
        self.config.save()
    def _think_picker(self) -> None:
        modes = ["off", "low", "medium", "high"]
        idx = modals.pick_list(self.stdscr, self.ctx.t("select_think"),
                               modes, self.config.theme, self.ctx.lang)
        if idx is None:
            return
        self.config.think_mode = modes[idx]
        self.config.save()
        self._notify(f"Режим размышления: {modes[idx]}")
    def _rag_modal(self) -> None:
        """/rag: менеджер баз знаний (opencode-меню d/r/n/a)."""
        managers.rag_manager(self.stdscr, self.config, self.config.theme,
                             self.ctx.lang)
        self._need_redraw = True
    def _mcp_modal(self) -> None:
        """/mcp: менеджер MCP-серверов (d/r/n)."""
        managers.mcp_manager(self.stdscr, self.config, self.config.theme,
                             self.ctx.lang)
        self._need_redraw = True
    def _skills_modal(self) -> None:
        """/skills: менеджер скилов (d/r/n/a)."""
        managers.skills_manager(self.stdscr, self.config, self.config.theme,
                                self.ctx.lang)
        self._need_redraw = True

    # --- отрисовка ------------------------------------------------------
