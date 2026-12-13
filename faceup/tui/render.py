"""Отрисовка TUI: темы, чат, редактор, статус, выделение, стриминг."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time as _time

import curses

import faceup
from faceup.tui import modals, theme as theme_mod
from faceup import providers
from faceup.sessions.models import Message
from faceup.tools.executor import TOOL_PREFIX


class RenderMixin:
    """Миксин: Отрисовка TUI: темы, чат, редактор, статус, выделение, стриминг."""

    def _apply_theme(self) -> None:
        """Инициализировать цветовые пары текущей темы.

        Слоты берут из theme_mod.COLOR_SLOTS — единый маппинг для
        приложения и модалок (см. theme_mod.pair).
        """
        if not curses.has_colors():
            return
        curses.start_color()
        exact = (self.config.theme == "nord"
                 and theme_mod.init_exact_colors())
        th = theme_mod.get(self.config.theme, curses.COLORS, exact=exact)
        for name, slot in theme_mod.COLOR_SLOTS.items():
            fg, bg = th.get(name, (curses.COLOR_WHITE, 0))
            try:
                curses.init_pair(slot, fg, bg)
            except curses.error:
                pass
    def _pair(self, name: str) -> int:
        """Номер цветовой пары для роли/элемента."""
        return theme_mod.pair(name)
    def _attr(self, color: str, bold: bool = False) -> int:
        """Атрибуты цвета элемента.

        Слоты 'dim'/'muted' — второстепенный текст: к ним автоматически
        добавляется A_DIM, поэтому он рисуется спокойным серым, а не
        ярким белым (меньше визуального шума, стиль codex).
        """
        attr = self._pair(color)
        if color in ("dim", "muted"):
            attr |= curses.A_DIM
        if bold:
            attr |= curses.A_BOLD
        return attr
    def _toast_msg(self, text: str) -> None:
        """Короткое уведомление в статусе, без сдвига чата."""
        self._toast = text
        self._toast_at = _time.time()
        self._need_redraw = True
    def _set_activity(self, name: str) -> None:
        """Что делает агент: отображается в статусе и в спиннере."""
        self._activity = name
        self._activity_at = _time.time()
        self._need_redraw = True

    @staticmethod
    def _spinner() -> str:
        """Циклические ❱❱❱ (фиксированная ширина, не дёргает экран)."""
        n = int(_time.time() * 5) % 5 + 1
        return "❱" * n + " " * (5 - n)

    @staticmethod
    def _clip_copy(text: str) -> bool:
        """Положить текст в системный буфер обмена (xclip/xsel).

        xclip уходит в фон и держит pipe открытым — run/communicate ждал бы
        таймаут и подвешивал TUI на 2 секунды. Поэтому Popen + закрытый
        stdin, без ожидания выхода.
        """
        if os.name == "nt":  # Windows: PowerShell Set-Clipboard
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "$input | Set-Clipboard"], input=text, text=True,
                    capture_output=True, timeout=5)
                if r.returncode == 0:
                    return True
            except (OSError, subprocess.SubprocessError):
                pass
        for cmd in (["xclip", "-selection", "clipboard"],
                    ["xsel", "--clipboard", "--input"]):
            try:
                p = subprocess.Popen(
                    cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, text=True)
                p.stdin.write(text)
                p.stdin.close()
                return True
            except (OSError, ValueError):
                continue
        return False

    @staticmethod
    def _clip_paste() -> str:
        """Достать текст из системного буфера обмена."""
        if os.name == "nt":
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
                    capture_output=True, text=True, timeout=5)
                if r.returncode == 0:
                    return r.stdout.rstrip("\r\n")
            except (OSError, subprocess.SubprocessError):
                pass
        for cmd in (["xclip", "-selection", "clipboard", "-o"],
                    ["xsel", "--clipboard", "--output"]):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True,
                                   timeout=2)
                if r.returncode == 0:
                    return r.stdout
            except (OSError, subprocess.SubprocessError):
                continue
        return ""
    def _snapshot(self, buf: str) -> None:
        """Сохранить состояние ввода для Ctrl+Z / Ctrl+Y."""
        self._undo.append(buf)
        if len(self._undo) > 100:
            self._undo.pop(0)
        self._redo.clear()
    def _ask_user_from_worker(self, question: str) -> bool:
        """sudo-подтверждение из потока агента: модалка рисуется в главном."""
        ev = threading.Event()
        box: dict = {"answer": False}

        def ask():
            box["answer"] = self._confirm(question)
            ev.set()

        self._modals_q.put(ask)
        ev.wait()
        return box["answer"]
    def _notify(self, text: str) -> None:
        """Короткое уведомление в чат."""
        if self.ctx.hot.current is None:
            self.ctx.hot.new_session(provider=self.config.provider,
                                     model=self.config.model)
        assert self.ctx.hot.current is not None
        self.ctx.hot.current.add(
            Message(role="system", content=self.ctx.vault.censor(text)))
        self._need_redraw = True
    def _redraw_all(self, input_buf: str = "") -> None:
        """Запросить перерисовку. Из потока агента — только пометить.

        Curses не потокобезопасен: рисовать может только главный цикл.
        Поскольку агент теперь работает в фоне, стриминг просто ставит
        флаг, а экран перерисовывается в главном цикле.
        """
        if threading.current_thread() is not threading.main_thread():
            self._need_redraw = True
            return
        self._paint(input_buf)
    def _paint(self, input_buf: str = "") -> None:
        """Нарисовать кадр: шапка, чат, редактор, статус.

        clearok() включается только при первом кадре/смене размера —
        постоянная принудительная перерисовка давала мерцание во время
        стриминга (жалоба пользователя). Обычные кадры идут дешевле.
        """
        stdscr = self.stdscr
        sh, sw = stdscr.getmaxyx()
        # Полная очистка терминала на каждом КАДРЕ (но не на каждом тике
        # спиннера — тот рисует только статус): убирает хвосты старых
        # строк при сдвиге чата, которые давали «борщ» на экране.
        stdscr.clearok(True)
        # Явная заливка пробелами вместо erase(): curses-дифф иногда
        # оставляет хвосты старых строк при сдвиге чата (визуальный мусор).
        for row in range(sh):
            try:
                stdscr.addstr(row, 0, " " * sw, self._attr("dim"))
            except curses.error:
                pass
        cursor = None
        if sh >= 6 and sw >= 12:
            editor_top = max(5, sh - 5)
            self._draw_header(stdscr, sw)
            # одна строка зарезервирована под плашку выделения, чтобы она
            # не перекрывала последнее сообщение
            chat_bottom = editor_top - 2
            if self._suggestions:
                matches = self._suggestions[: max(1, editor_top - 3)]
                sug_top = max(2, editor_top - len(matches))
                self._draw_suggestions(stdscr, sug_top, matches,
                                       self._sug_sel, sw)
                chat_bottom = sug_top - 1
            self._draw_chat(stdscr, 2, chat_bottom, sw)
            self._selection_bar(stdscr, editor_top - 1, sw, input_buf)
            cursor = self._draw_input(stdscr, editor_top, sw, input_buf)
            self._draw_status(stdscr, sh - 2, sw)
        else:
            try:
                stdscr.addstr(0, 0, "FaceUp: окно слишком мало"[max(0, sw - 24):]
                              or "слишком мало", self._attr("muted"))
            except curses.error:
                pass
        # Курсор двигаем ДО refresh(): иначе новое положение уходит
        # только со следующим кадром — и выглядит «вялым».
        if cursor is not None:
            self._cursor = cursor
            try:
                stdscr.move(*cursor)
            except curses.error:
                pass
        stdscr.refresh()
        # clearok сбрасываем: иначе флаг «полная очистка» сохраняется
        # и каждый последующий refresh() (ввод, статус) снова чистит экран
        stdscr.clearok(False)
        self._need_redraw = False
    def _paint_chat_only(self) -> None:
        """Быстрая перерисовка чата при перетаскивании мыши.

        Полный кадр с clearok() на каждое motion-событие давал рывки —
        здесь трогаем только область чата.
        """
        stdscr = self.stdscr
        sh, sw = stdscr.getmaxyx()
        if sh < 6 or sw < 12:
            self._need_redraw = True
            return
        editor_top = max(5, sh - 5)
        bottom = editor_top - 2
        for y in range(2, bottom + 1):
            try:
                stdscr.addstr(y, 0, " " * sw, self._attr("dim"))
            except curses.error:
                pass
        self._draw_chat(stdscr, 2, bottom, sw)
        self._selection_bar(stdscr, editor_top - 1, sw,
                            getattr(self, "_input_buf", ""))
        # курсор идёт за концом выделения — видно, что он «тянется»
        if self._chat_sel is not None:
            _y, _x = self._chat_sel[1]
            self._cursor = (min(_y, sh - 1), min(_x, sw - 1))
            try:
                stdscr.move(*self._cursor)
            except curses.error:
                pass
        stdscr.refresh()
        self._need_chat = False
    def _paint_input(self, input_buf: str) -> None:
        """Перерисовать ТОЛЬКО редактор (быстрый ввод, без мерцания чата)."""
        stdscr = self.stdscr
        sh, sw = stdscr.getmaxyx()
        if sh < 6 or sw < 12:
            self._paint(input_buf)
            return
        editor_top = max(3, sh - 5)
        try:
            # чистим строку ввода: иначе хвост старого текста остаётся
            stdscr.addstr(editor_top + 1, 4, " " * max(0, sw - 6),
                          self._attr("dim"))
        except curses.error:
            pass
        cursor = self._draw_input(stdscr, editor_top, sw, input_buf)
        if cursor is not None:
            self._cursor = cursor
            try:
                stdscr.move(*cursor)
            except curses.error:
                pass
        stdscr.refresh()
        self._need_input = False
    def _stream_chat(self, pc, messages: list[dict]) -> str:
        """Стриминг ответа агента (в фоновом потоке).

        reasoning_content теперь НЕ выбрасывается: он пишется в отдельный
        блок чата (role=reasoning), который можно раскрыть/скрыть ^.
        Пока идёт reasoning — в статусе cycling ❱ и пометка «думает».
        """
        session = self.ctx.hot.current
        assert session is not None
        reason = Message(role="reasoning", content="")
        with self._state_lock:
            session.add(reason)
        msg = Message(role="assistant", content="")
        with self._state_lock:
            session.add(msg)
        self._waiting = True
        self._set_activity("thinking")

        def on_reasoning(piece: str) -> None:
            """Реальные рассуждения модели идут в чат, а не в /dev/null."""
            with self._state_lock:
                reason.content += piece
            self._reasoning_text = reason.content
            self._set_activity("thinking")

        def on_chunk(piece: str) -> None:
            if self._waiting:
                self._waiting = False
            with self._state_lock:
                msg.content += piece
            self._set_activity("writing")

        try:
            text = providers.chat_stream(
                pc, self.config.model, messages, on_chunk,
                on_reasoning=on_reasoning,
                cancel=self._stop_event.is_set)
        except providers.ProviderError:
            self._waiting = False
            with self._state_lock:
                if not msg.content:
                    if msg in session.messages:
                        session.messages.remove(msg)
                if not reason.content and reason in session.messages:
                    session.messages.remove(reason)
            raise
        self._waiting = False
        with self._state_lock:
            msg.content = text
        self._need_redraw = True
        return text

    # --- отрисовка чата в стиле codex -----------------------------------
    # Промпт пользователя: › (bold). Ответы агента: • буллет.
    # Тулы: «• Ran <команда>» + вывод с отступом «└», хвост «… +N lines».
    # Цвета — приглушённые слоты темы (codex: без кислотных).
    def _draw_chat(self, stdscr, y_top: int, y_bottom: int, w: int) -> None:
        """Отрисовать чат в область [y_top..y_bottom] с прокруткой.

        Каждая строка — сегменты (x, текст, цвет, bold). Свежие строки
        прижаты к низу; PageUp/PageDown и колесо мыши двигают _scroll.
        """
        session = self.ctx.hot.current
        if session is None:
            return
        with self._state_lock:
            lines = self._chat_lines(session, w)
        height = max(0, y_bottom - y_top + 1)
        total = len(lines)
        # если пользователь ушёл вверх, новые сообщения не должны
        # вытаскивать его обратно вниз — сдвигаем якорь на столько же
        if self._scroll and total > self._chat_total:
            self._scroll += total - self._chat_total
        self._chat_total = total
        # прокрутка ограничена реальным числом строк: раньше счётчик
        # рос бесконечно и казалось, что колесо «не работает»
        max_scroll = max(0, total - height)
        self._scroll = min(self._scroll, max_scroll)
        end = total - self._scroll
        lines = lines[max(0, end - height):end] if height else []
        self._chat_rows = {}
        y = y_bottom
        for segments in reversed(lines):
            if y < y_top:
                break
            row = [" "] * w
            for x, text, color, bold in segments:
                try:
                    if x < w and text:
                        piece = text[: w - x]
                        stdscr.addstr(y, x, piece,
                                      self._attr(color, bold))
                        row[x:x + len(piece)] = list(piece)
                except curses.error:
                    pass
            self._chat_rows[y] = "".join(row)
            y -= 1
        # подсветка выделения поверх нарисованного чата
        if self._chat_sel is not None:
            y0, ax, y1, bx = self._norm_chat_sel()
            for sy in range(max(y_top, y0), min(y_bottom, y1) + 1):
                x0 = ax if sy == y0 else 0
                x1 = bx if sy == y1 else w - 1
                if x0 > x1:
                    x0, x1 = x1, x0
                for sx in range(max(0, x0), min(w - 1, x1) + 1):
                    try:
                        stdscr.chgat(sy, sx, 1, curses.A_REVERSE)
                    except curses.error:
                        pass
    def _chat_lines(self, session, w: int) -> list[list[tuple]]:
        """Строки чата как сегменты [(x, текст, цвет, bold), ...].

        Пользователь: › префикс (bold, цвет user) + текст.
        Агент:        • буллет (цвет agent) + текст.
        Система:      • буллет приглушённый + текст.
        Продолжения многострочных сообщений выравниваются по x текста.
        """
        lines: list[list[tuple]] = []
        from faceup.tools.executor import TOOL_PREFIX
        msgs = session.messages[-80:]
        for i, m in enumerate(msgs):
            if m.role == "tool":
                lines.extend(self._tool_lines(m, w))
                continue
            if m.role == "reasoning":
                lines.extend(self._reasoning_lines(m, w))
                continue
            # пустой assistant-ответ (ещё ни одного токена) не рисуем:
            # ожидание показывает статус «модель думает…», а не «•»
            if m.role == "assistant" and not m.content:
                continue
            # Сырой протокол тула (TOOL: {...}) в чате НЕ показываем —
            # его рисует блок «• Ran» (как в codex: модель не сыплет
            # JSON, а показывает действие). Скрываем ВСЕГДА, даже если
            # вызов не был исполнен (лимит раундов): сырой TOOL: не должен
            # проскакивать в экран ни при каком раскладе. Модель могла
            # написать прозу перед вызовом («Сейчас создам файлы.») или
            # забыть префикс и выдать голый JSON — проверяем начало
            # сообщения, а не только префикс. То же для XML-формата
            # < tool_call> — он тоже служебный.
            if m.role == "assistant":
                head = m.content.strip()[:300]
                if (TOOL_PREFIX in head
                        or "< tool_call" in head
                        or "<tool_call" in head
                        or (head.startswith("{") and '"tool"' in head)):
                    continue
            # Префикс роли + явный текстовый тег: по цвету И по слову
            # видно, кто говорит и какой компонент сработал.
            if m.role == "user":
                prefix, tag, pcolor, pbold = "›", "я", "user", True
                tcolor = "user"
            elif m.role == "assistant":
                prefix, tag, pcolor, pbold = "•", "agent", "agent", False
                tcolor = "agent"
            else:  # system
                low = m.content.lower()
                if "внимание" in low or "тестовые функции" in low:
                    tag, pcolor = "[warning]", "error"
                elif "compact" in low or "сжат" in low:
                    tag, pcolor = "[compact]", "system"
                elif "fork" in low:
                    tag, pcolor = "[fork]", "system"
                elif "subagent" in low:
                    tag, pcolor = "[subagents]", "selected"
                elif "ошибк" in low or "error" in low:
                    tag, pcolor = "[error]", "error"
                else:
                    tag, pcolor = "[system]", "system"
                prefix, pbold = "•", False
                tcolor = "dim"
            xtext = len(tag) + 5
            first_line = True
            for raw in m.content.split("\n") or [""]:
                for chunk in self._wrap(raw, w - xtext - 1):
                    segs: list[tuple] = []
                    if first_line:
                        segs.append((1, prefix, pcolor, pbold))
                        segs.append((3, tag, pcolor, False))
                    segs.append((xtext, chunk, tcolor, False))
                    lines.append(segs)
                    first_line = False
        return lines
    def _reasoning_lines(self, m, w: int) -> list[list[tuple]]:
        """Блок реальных рассуждений (reasoning_content) со спиннером.

        Свёрнуто: заголовок + первая строка. Развёрнуто (^): весь текст.
        Пока блок активен, в заголовке cyclically идут ❱ и многоточие.
        """
        text = m.content.strip()
        active = self._activity == "thinking" and self._agent_busy
        marks = self._spinner() if active else ""
        title = f"[thinking] {marks}{'…' if active else ''}"
        lines: list[list[tuple]] = [[
            (1, title[: max(1, w - 2)], "selected", False)]]
        if not text:
            return lines
        src = text.splitlines()
        if self._tools_expanded:
            for raw in src[:200]:
                for chunk in self._wrap(raw, max(1, w - 6)):
                    lines.append([(2, "└", "dim", False),
                                  (4, chunk[: w - 5], "dim", False)])
            if len(src) > 200:
                lines.append([(2, f"… +{len(src)-200} строк", "muted", False)])
        else:
            preview = (src[0][: w - 24] + " …") if len(src) > 1 \
                else src[0][: w - 24]
            lines.append([(2, "└", "dim", False),
                          (4, preview + " (^ — рассуждения)", "dim", False)])
        return lines
    def _tool_lines(self, m, w: int) -> list[list[tuple]]:
        """Блок тула в стиле codex: «• Ran <cmd>» + «└ вывод».

        Свёрнуто (по умолчанию): заголовок + первая строка вывода +
        «… +N lines (^ — раскрыть)». Развёрнуто (^): весь вывод и args.
        Тег ([shell], [subagents], [files]…) и цвет показывают, какой
        именно инструмент сработал. Аргументы — цензурованные (safe-key).
        """
        try:
            data = json.loads(m.content)
        except (json.JSONDecodeError, ValueError):
            data = None
        if isinstance(data, dict):
            name = str(data.get("tool") or "tool")
            summary = str(data.get("summary") or "")
            output = str(data.get("output") or "")
            args = str(data.get("args") or "")
        else:
            # старые записи без структуры — показываем как есть
            name, summary = "tool", m.content.split("\n")[0]
            output, args = "", ""
        # заголовок: terminal — «Ran <команда>», остальные — «Called <тул>»
        args_preview = args
        try:
            a = json.loads(args)
            if isinstance(a, dict) and a:
                if "cmd" in a:
                    args_preview = str(a["cmd"])
                else:
                    args_preview = ", ".join(
                        f"{k}={v}" for k, v in list(a.items())[:3])
        except (json.JSONDecodeError, ValueError, TypeError):
            pass
        if name in ("terminal", "shell"):
            tag, color, verb = "[shell]", "muted", "Ran"
        elif name == "subagents":
            tag, color, verb = "[subagents]", "selected", "Called"
        elif name in ("write_file", "read_file", "edit_file"):
            tag, color, verb = "[files]", "agent", "Called"
        elif name == "time":
            tag, color, verb = "[time]", "system", "Called"
        elif name in ("websearch", "playsearch"):
            tag, color, verb = "[web]", "system", "Called"
        else:
            tag, color, verb = "[tools]", "agent", "Called"
        head = f"{tag} {verb} {args_preview}" if self._tools_expanded \
            else f"{tag} {verb} {args_preview.splitlines()[0]}"
        head = head[: max(1, w - 2)]
        xtext = len(tag) + 5
        lines: list[list[tuple]] = [[(1, head, color, False)]]
        # вывод тула: строки под «└»; пустой вывод — summary результата
        out_lines = [l for l in output.split("\n") if l.strip()]
        if not out_lines and summary:
            out_lines = [summary]
        if self._tools_expanded:
            shown, more = out_lines[:200], max(0, len(out_lines) - 200)
        else:
            shown, more = out_lines[:1], max(0, len(out_lines) - 1)
        for ol in shown:
            lines.append([(2, "└", "dim", False),
                          (4, ol[: max(1, w - 5)], "dim", False)])
        if more > 0:
            lines.append([(2, f"… +{more} lines (^ — раскрыть)", "muted",
                           False)])
        return lines

    @staticmethod
    def _wrap(text: str, width: int) -> list[str]:
        """Разбить строку на куски по ширине экрана (для addstr)."""
        if width <= 0:
            return [text]
        import textwrap
        # Перенос по словам: иначе «работа» разрывается на «р» + «абота».
        # Неразрывные длинные токены (пути/JSON) режем по символам.
        return textwrap.wrap(
            text, width=width, break_long_words=True, break_on_hyphens=False,
            replace_whitespace=False, drop_whitespace=False) or [""]
    def _draw_header(self, stdscr, w: int) -> None:
        """Шапка (строки 0-1): название с версией + подсказка про ^.

        Подсказка объясняет, что блоки тулов сворачиваются/разворачиваются
        клавишей ^ при пустом вводе (см. run()).
        """
        title = f"FaceUpHarness  {faceup.__version__} {faceup.__channel__}"
        hint = ("^ — свернуть блоки · Esc×2 — стоп · Ctrl+Q / /exit — выход"
                if self._tools_expanded else
                "^ — блоки · PgUp/PgDn — чат · Esc×2 — стоп · "
                "Ctrl+Q / /exit — выход")
        try:
            # заголовок без bold — спокойнее; акцент даёт только цвет
            stdscr.addstr(0, 1, title[: max(0, w - 2)], self._pair("agent"))
            stdscr.addstr(1, 1, hint[: max(0, w - 2)], self._attr("dim"))
        except curses.error:
            pass
    def _selection_bar(self, stdscr, y: int, w: int, buf: str) -> None:
        """Явная плашка «сколько выделено» — поверх нижней строки чата."""
        text = self._chat_selected_text()
        if not text:
            a, b = self._selection(buf)
            text = buf[a:b]
        if not text:
            return
        words = len(text.split())
        n = len(text)
        marks = "|" * min(6, max(1, (n + 19) // 20))
        label = (f" {marks} ВЫДЕЛЕНО: {n} симв · {words} слов "
                 f"· Ctrl+C — копировать · Esc — снять ")
        try:
            stdscr.addstr(y, 0, label[: max(0, w - 1)].ljust(w - 1),
                          self._attr("selected", bold=True))
        except curses.error:
            pass
    def _draw_input(self, stdscr, y: int, w: int, buf: str) -> None:
        """Редактор pi: буфер с курсором посередине и выделением.

        Курсор — позиция вставки: стрелки двигают его, Ctrl/Alt+←/→
        прыгают по словам, Backspace удаляет перед ним.
        """
        border = self._pair("border") | curses.A_DIM
        width = max(1, w - 6)
        pos = max(0, min(self._cursor_pos, len(buf)))
        start = max(0, pos - width + 1)
        view = buf[start:start + width]
        try:
            stdscr.addstr(y, 0, "╭" + "─" * (w - 2) + "╮", border)
            stdscr.addstr(y + 1, 0, "│", border)
            stdscr.addstr(y + 1, w - 1, "│", border)
            stdscr.addstr(y + 2, 0, "╰" + "─" * (w - 2) + "╯", border)
            stdscr.addstr(y + 1, 2, "›", self._pair("agent") | curses.A_BOLD)
            if buf:
                a, b = self._selection(buf)
                for i, ch in enumerate(view):
                    attr = self._pair("user")
                    if a <= start + i < b:
                        attr |= curses.A_REVERSE | curses.A_BOLD
                    stdscr.addstr(y + 1, 4 + i, ch, attr)
            else:
                stdscr.addstr(y + 1, 5,
                              self.ctx.t("input_placeholder")[: w - 7],
                              self._pair("dim") | curses.A_DIM)
        except curses.error:
            pass
        return y + 1, min(4 + pos - start, w - 2)
    def _draw_suggestions(self, stdscr, y_top: int, matches: list,
                          sel: int, w: int) -> None:
        """Список подсказок автодополнения команд (стиль opencode).

        Каждая строка: имя команды + описание. Выбранная — акцентным
        цветом темы (жирным) с маркером ›, остальные приглушённые.
        Рисуется прямо над редактором, чат поджимается.
        """
        for i, cmd in enumerate(matches):
            y = y_top + i
            if y < 0:
                continue
            selected = (i == sel)
            marker = "› " if selected else "  "
            text = f"{marker}{cmd.name:<18} {cmd.description}"
            attr = (self._attr("selected", bold=True) if selected
                    else self._attr("muted"))
            try:
                stdscr.addstr(y, 2, text[: w - 4], attr)
            except curses.error:
                pass
    def _draw_status(self, stdscr, y: int, w: int) -> None:
        """Двухстрочный статус-бар (макет из ТЗ).

        Строка y:   Context: 128647 / 1000000
        Строка y+1: Model: p / m  Session: s  Mode: SAFE
        Цвет — приглушённый слот темы (codex-стиль, без инверсии).
        """
        t = self.ctx.t
        session = self.ctx.hot.current
        ctx_line = (self.ctx.tracker.status_line(session, t("context"))
                    if session else f"{t('context')}: 0")
        model = (f"{self.config.provider} / {self.config.model}"
                 if self.config.model else "—")
        # Session: заголовок сессии, если задан, иначе короткий id
        sess = ((session.title or session.session_id[:8]) if session else "—")
        mode = self.config.safe_mode.upper()
        line2 = (f"{t('model')}: {model}  {t('session')}: {sess}  "
                 f"{t('mode')}: {mode}")
        try:
            width = max(0, w - 1)
            stdscr.addstr(y, 0, ctx_line[:width].ljust(width),
                          self._attr("muted"))
            stdscr.addstr(y + 1, 0, line2[:width].ljust(width),
                          self._attr("muted"))
        except curses.error:
            pass
        # Явный индикатор работы: cycling ❱ + что именно делает агент.
        # Цвет/текст снимают вопрос «он пишет, думает или стоит?».
        labels = {
            "thinking": ("думает", "selected"),
            "writing": ("печатает", "agent"),
            "tool": ("тул", "muted"),
            "subagents": ("субагенты", "selected"),
            "compact": ("компакт", "system"),
            "fork": ("fork", "system"),
        }
        label, color = labels.get(self._activity, ("готов", "muted"))
        if self._agent_busy:
            elapsed = max(0, int(_time.time() - self._activity_at))
            mark = f" {self._spinner()} {label} {elapsed}с"
        elif self._pending:
            mark = f" в очереди: {len(self._pending)}"
        else:
            mark = f" ● {label}"
        if getattr(self.config, "plan_mode", False):
            mark = " PLAN" + mark
        if getattr(self.config, "fast_mode", False):
            mark = " FAST" + mark
        if self._chat_sel is not None:
            n = len(self._chat_selected_text())
            mark = f" ВЫДЕЛЕНО:{n} Ctrl+C/Esc " + mark
        if self._scroll:
            mark = f" ↑{self._scroll} " + mark
        x = min(len(line2) + 2, max(0, w - len(mark) - 1))
        try:
            stdscr.addstr(y + 1, x, mark[: max(0, w - x)],
                          self._attr(color, bold=self._agent_busy))
        except curses.error:
            pass
        if self._toast and _time.time() - self._toast_at < 3:
            try:
                # строка 1 — подсказка шапки; раньше тост лез на рамку
                # редактора и строку «Контекст»
                stdscr.addstr(1, 0,
                              self._toast[: max(0, w - 1)].ljust(w - 1),
                              self._attr("selected"))
            except curses.error:
                pass

    @staticmethod
    def _word_bounds(text: str, x: int) -> tuple[int, int]:
        """Границы слова под x — для двойного клика (как в opencode)."""
        x = max(0, min(x, max(0, len(text) - 1)))
        if x >= len(text) or text[x].isspace():
            right = next((i for i in range(x, len(text))
                          if not text[i].isspace()), None)
            if right is None:
                return x, x + 1
            x = right
        start = x
        while start > 0 and not text[start - 1].isspace():
            start -= 1
        end = x
        while end < len(text) and not text[end].isspace():
            end += 1
        return start, end
    def _norm_chat_sel(self) -> tuple[int, int, int, int]:
        """Нормализованные координаты выделения чата (y0,x0,y1,x1)."""
        if self._chat_sel is None:
            return 0, 0, -1, -1
        (ay, ax), (by, bx) = self._chat_sel
        if (by, bx) < (ay, ax):
            ay, ax, by, bx = by, bx, ay, ax
        if self._chat_sel_whole:
            return ay, 0, by, 99  # выделена вся строка сообщения
        return ay, ax, by, bx
    def _chat_selected_text(self) -> str:
        """Текст выделенного фрагмента чата (по строкам экрана)."""
        if self._chat_sel is None:
            return ""
        y0, ax, y1, bx = self._norm_chat_sel()
        out: list[str] = []
        for y in range(y0, y1 + 1):
            row = self._chat_snapshot.get(y, self._chat_rows.get(y, ""))
            if y == y0 and y == y1:
                out.append(row[min(ax, bx):max(ax, bx) + 1])
            elif y == y0:
                out.append(row[ax:])
            elif y == y1:
                out.append(row[:bx + 1])
            else:
                out.append(row)
        return "\n".join(out).strip()
    def _chat_menu(self) -> None:
        """Контекстное меню над выделением в чате."""
        text = self._chat_selected_text()
        self._paint(getattr(self, "_input_buf", ""))
        stdscr = self.stdscr
        stdscr.nodelay(False)
        try:
            pick = modals.pick_list(
                stdscr, "Выделение в чате",
                ["copy — скопировать", "fork — сессия с текстом",
                 "снять выделение"],
                self.config.theme, self.ctx.lang)
        finally:
            stdscr.nodelay(True)
        if pick == 0 and text:
            self._clip_copy(text)
            self._notify("[copy] Скопировано из чата.")
        elif pick == 1 and text:
            self._fork_with_text(text)
        elif pick == 2:
            self._chat_sel = None
        self._need_redraw = True
    def _selection_menu(self, buf: str) -> str:
        """Контекстное меню над выделением: copy / cut / fork / снять."""
        a, b = self._selection(buf)
        if a >= b and not buf:
            return buf
        self._paint(buf)
        stdscr = self.stdscr
        stdscr.nodelay(False)
        try:
            pick = modals.pick_list(
                stdscr, "Выделение / ввод",
                ["copy — скопировать", "cut — вырезать",
                 "fork — новая сессия с этим текстом",
                 "снять выделение"],
                self.config.theme, self.ctx.lang)
        finally:
            stdscr.nodelay(True)
        if pick == 0:
            self._clip_copy(buf[a:b] or buf)
        elif pick == 1:
            text = buf[a:b] or buf
            self._clip_copy(text)
            self._snapshot(buf)
            buf = buf[:a] + buf[b:]
            self._sel_start = self._sel_end = None
        elif pick == 2:
            self._fork_with_text(buf[a:b] or buf)
        elif pick == 3:
            self._sel_start = self._sel_end = None
        return buf

    @staticmethod
    def _word_move(buf: str, pos: int, direction: int) -> int:
        """Прыжок на слово влево/вправо (как readline)."""
        pos = max(0, min(pos, len(buf)))
        if direction < 0:
            i = pos
            while i > 0 and buf[i - 1].isspace():
                i -= 1
            while i > 0 and not buf[i - 1].isspace():
                i -= 1
            return i
        i = pos
        while i < len(buf) and not buf[i].isspace():
            i += 1
        while i < len(buf) and buf[i].isspace():
            i += 1
        return i
    def _selection(self, buf: str) -> tuple[int, int]:
        """Границы выделения в поле ввода (a <= b)."""
        a, b = self._sel_start, self._sel_end
        if a is None or b is None:
            return 0, 0
        return min(a, b), max(a, b)
    def _fork_with_text(self, text: str) -> None:
        """Контекстное меню: fork = новая сессия с выбранным текстом."""
        with self._state_lock:
            sess = self.ctx.hot.new_session(provider=self.config.provider,
                                            model=self.config.model)
            if text:
                sess.add(Message(role="user", content=text))
            self._scroll = 0
        self._notify("[fork] Новая сессия с выбранным текстом.")
        self._need_redraw = True
    def _cycle_mode(self) -> None:
        """Tab: переключение уровней fast -> risk -> safe."""
        order = ["fast", "risk", "safe"]
        cur = self.config.safe_mode
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "safe"
        self.config.safe_mode = nxt
        self.ctx.sudo.safe_mode = nxt
        self.config.save()

    # --- главный цикл ----------------------------------------------------
