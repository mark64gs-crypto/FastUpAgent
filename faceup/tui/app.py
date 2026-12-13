"""FaceUpHarness TUI — главный класс приложения.

Три источника оформленности (как в ТЗ):
  - расположение — pi: шапка сверху, сообщения, редактор в рамке, футер;
  - модалки — opencode: затемнённый фон + центрированная рамка (modals.py);
  - стили — codex: › промпт, • буллеты, «• Ran» + «└» вывод тулов,
    приглушённые цвета, статус одной строкой с ·-разделителями.

Структура экрана:
  ┌──────────────────────────────────────┐
  │ FaceUpHarness  beta 0.1.1            │  шапка + версия
  │ чтобы раскрыть блоки работы нажмите ^│  подсказка
  │                                      │
  │ › сообщение пользователя             │  чат (стиль codex)
  │ • ответ агента                      │
  │ • Ran <команда>                     │  тулы: • Ran + └ вывод
  │  └ … +N lines (^ — раскрыть)        │
  ├──────────────────────────────────────┤
  │ ╭──────────────────────────────────╮ │  редактор в рамке (pi)
  │ │ › Введите сообщение...           │ │
  │ ╰──────────────────────────────────╯ │
  │ Context: 128647 / 1000000            │  футер (две строки)
  │ Model: p / m  Session: s  Mode: SAFE │
  └──────────────────────────────────────┘
"""

from __future__ import annotations

import curses
import json
import queue
import select
import subprocess
import sys
import threading
import time as _time

import faceup
from faceup import model_catalog, providers
from faceup.commands import build_registry
from faceup.config import Config
from faceup.context import ContextTracker
from faceup.security import SafeKeyVault, SudoGate
from faceup.sessions.cold import ColdStorage
from faceup.sessions.hot import HotSessionManager
from faceup.sessions.models import Message
from faceup.tui import (autocomplete, i18n, managers, modals,
                        theme as theme_mod)
from faceup.tui.history import InputHistory
from faceup.tui.loop import LoopMixin
from faceup.tui.modal_hooks import ModalHooksMixin
from faceup.tui.render import RenderMixin
from faceup.tools.terminal import TerminalTool

_SIZE_ATTR = "_last_size"


class AppContext:
    """Всё, что нужно командам: конфиг, сессии, тулы, модалки.

    Модалки-хуки (open_*) переопределяются в TUIApp — так команды
    не знают про curses и легко тестируются.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self.hot = HotSessionManager()
        self.cold = ColdStorage.open(
            config.db_url, config.path().parent / "faceup.db"
        )
        self.registry = build_registry()
        self.tracker = ContextTracker(config)
        self.terminal = TerminalTool(config.work_folder)
        self.sudo = SudoGate(config.safe_mode)
        self.prev_mode = "risk" if config.safe_mode != "fast" else "risk"
        self.vault = SafeKeyVault(config.ssh_keys_file)
        self.lang = config.language
        # /exit выставляет флаг, главный цикл выходит из curses
        self.quit = False
        # хуки модалок (заполняются TUIApp)
        self.open_session_picker = self._noop
        self.open_fork_picker = self._noop
        self.open_connect_modal = self._noop
        self.open_model_picker = self._noop
        self.open_update_provider_modal = self._noop
        self.open_rag_modal = self._noop
        self.open_mcp_modal = self._noop
        self.open_skills_modal = self._noop
        self.open_folder_modal = self._noop
        self.open_safe_key_modal = self._noop
        self.open_theme_picker = self._noop
        self.open_language_picker = self._noop
        self.open_think_picker = self._noop

    @staticmethod
    def _noop(*args, **kwargs):
        return None

    def ask_user(self, question: str) -> bool:
        """Спросить пользователя (hook из TUI; в headless — False)."""
        return False

    def t(self, key: str) -> str:
        return i18n.t(key, self.lang)


class TUIApp:
    """Цикл curses-приложения."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.ctx = AppContext(config)
        self._install_modals()
        # состояние сворачивания блоков тулов/рассуждений: ^ переключает
        # полный вывод (и аргументы тулов, и thinking-блоки)
        self._tools_expanded = False
        # ждём первый токен модели: в статусе показываем «думает…»,
        # чтобы пауза до первого куска не выглядела зависанием
        self._waiting = False
        # агент работает в отдельном потоке: ввод не блокируется, пока
        # модель думает/пишет. Главный цикл только рисует и читает клавиши.
        self._agent_busy = False
        self._stop_event = threading.Event()
        self._agent_q: queue.Queue = queue.Queue()
        # медиа из буфера обмена, прикреплённые к следующему сообщению
        self._pending_media: list[str] = []
        self._modals_q: queue.Queue = queue.Queue()  # модалки из потока агента
        self._suggestions: list = []
        self._pending: list[str] = []  # сообщения, отправленные во время работы
        self._state_lock = threading.RLock()
        self._need_redraw = True
        self._need_input = False
        self._need_chat = False
        self._cursor = None
        # что делает агент сейчас: thinking / writing / tool / subagents / compact
        self._activity = ""
        self._activity_at = 0.0
        # видимые рассуждения модели (reasoning_content) — отдельный блок,
        # его можно раскрыть/скрыть клавишей ^
        self._reasoning_text = ""
        # прокрутка чата: 0 — низ, >0 — сколько строк прокручено вверх
        self._scroll = 0
        # ESC два раза подряд — выход (не Ctrl+D, который часто съедает терминал)
        self._last_esc = 0.0
        # история ввода (стрелки вверх/вниз перелистывают прошлое)
        self.hist = InputHistory(config.path().parent / "history.txt")
        # индекс выделенной подсказки автодополнения (сбрасывается при вводе)
        self._sug_sel = 0
        # undo/redo и выделение текста в редакторе
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._sel_start: int | None = None
        self._sel_end: int | None = None
        self._cursor_pos = 0  # позиция вставки в поле ввода
        self._last_left_at = 0.0
        self._last_right_at = 0.0
        self._mouse_dragging = False
        # выделение текста в чате: (якорь y,x; текущий y,x)
        self._chat_sel: tuple[tuple[int, int], tuple[int, int]] | None = None
        self._chat_dragging = False
        self._chat_rows: dict[int, str] = {}
        self._chat_snapshot: dict[int, str] = {}
        self._chat_sel_whole = False
        self._chat_total = 0
        # как в opencode/OpenTUI: 2 клика — слово, 3 — вся строка сообщения
        self._click_count = 0
        self._last_click = 0.0
        self._last_click_pos = (-1, -1)
        # временный тост в статусе (не в чате: сообщение в чате сдвигает
        # строки и ломает повторные клики по одному месту)
        self._toast = ""
        self._toast_at = 0.0
        # Каталог моделей (models.dev, как у opencode): обновляем в фоне
        # при старте, если кэш просрочен — интерфейс не блокируется.
        if model_catalog.is_stale(config.path()):
            model_catalog.refresh_async(config.path())

    # --- подключение модалок к контексту -------------------------------


class TUIApp(ModalHooksMixin, RenderMixin, LoopMixin):
    """Цельное приложение: состояние + три миксина (модалки/рендер/цикл)."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.ctx = AppContext(config)
        self._install_modals()  # хуки модалок для команд и sudo-гейта
        # состояние сворачивания блоков тулов/рассуждений
        self._tools_expanded = False
        self._waiting = False
        # агент в отдельном потоке: ввод не блокируется
        self._agent_busy = False
        self._stop_event = threading.Event()
        self._agent_q: queue.Queue = queue.Queue()
        self._modals_q: queue.Queue = queue.Queue()
        self._suggestions: list = []
        self._pending: list[str] = []
        self._pending_media: list[str] = []  # вложения к следующему сообщению
        self._input_buf = ""  # последний буфер ввода для перерисовки из потока
        self._prev_sug = -1   # счётчик подсказок для определения смены высоты
        self._state_lock = threading.RLock()
        self._need_redraw = True
        self._need_input = False
        self._need_chat = False
        self._cursor = None
        self._activity = ""
        self._activity_at = 0.0
        self._reasoning_text = ""
        self._scroll = 0
        self._last_esc = 0.0
        self.hist = InputHistory(config.path().parent / "history.txt")
        self._sug_sel = 0
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._sel_start: int | None = None
        self._sel_end: int | None = None
        self._cursor_pos = 0
        self._last_left_at = 0.0
        self._last_right_at = 0.0
        self._mouse_dragging = False
        self._chat_sel: tuple[tuple[int, int], tuple[int, int]] | None = None
        self._chat_dragging = False
        self._chat_rows: dict[int, str] = {}
        self._chat_snapshot: dict[int, str] = {}
        self._chat_sel_whole = False
        self._chat_total = 0
        self._click_count = 0
        self._last_click = 0.0
        self._last_click_pos = (-1, -1)
        self._toast = ""
        self._toast_at = 0.0
        if model_catalog.is_stale(config.path()):
            model_catalog.refresh_async(config.path())
