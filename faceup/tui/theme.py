"""Темы оформления TUI (beta).

Расположение — pi, модалки — opencode, цвет — codex-приглушённость.

Палитры:
  dark    — жёлто/белый на чёрном;
  dracula — фиолетовый/жёлтый на чёрном;
  light   — белый фон, чёрный текст, жёлтый акцент;
  monokai — тёмный фон #272822, мягкий золотой и белый текст;
  nord    — холодный тёмно-синий, ледяной голубой.

Слоты COLOR_SLOTS фиксированы: TUI и модалки используют одни и те же
номера пар curses.
"""

from __future__ import annotations

import curses

COLOR_SLOTS: dict[str, int] = {
    "user": 1,
    "agent": 2,
    "system": 3,
    "error": 4,
    "selected": 5,
    "dim": 6,
    "border": 7,
    "muted": 8,
}

# 8 цветов — запасной путь для любого терминала.
THEMES: dict[str, dict[str, tuple[int, int]]] = {
    "dark": {
        "border": (curses.COLOR_WHITE, 0),
        "user": (curses.COLOR_WHITE, 0),
        "agent": (curses.COLOR_YELLOW, 0),
        "system": (curses.COLOR_WHITE, 0),
        "error": (curses.COLOR_YELLOW, 0),
        "selected": (curses.COLOR_BLACK, curses.COLOR_YELLOW),
        "dim": (curses.COLOR_WHITE, 0),
        "muted": (curses.COLOR_WHITE, 0),
    },
    "dracula": {
        "border": (curses.COLOR_MAGENTA, 0),
        "user": (curses.COLOR_WHITE, 0),
        "agent": (curses.COLOR_MAGENTA, 0),
        "system": (curses.COLOR_WHITE, 0),
        "error": (curses.COLOR_YELLOW, curses.COLOR_MAGENTA),
        "selected": (curses.COLOR_BLACK, curses.COLOR_YELLOW),
        "dim": (curses.COLOR_MAGENTA, 0),
        "muted": (curses.COLOR_YELLOW, 0),
    },
    "light": {
        "border": (curses.COLOR_BLACK, curses.COLOR_WHITE),
        "user": (curses.COLOR_BLACK, curses.COLOR_WHITE),
        "agent": (curses.COLOR_BLACK, curses.COLOR_WHITE),
        "system": (curses.COLOR_BLACK, curses.COLOR_WHITE),
        "error": (curses.COLOR_BLACK, curses.COLOR_YELLOW),
        "selected": (curses.COLOR_WHITE, curses.COLOR_BLACK),
        "dim": (curses.COLOR_BLACK, curses.COLOR_WHITE),
        "muted": (curses.COLOR_BLACK, curses.COLOR_WHITE),
    },
    "monokai": {
        "border": (curses.COLOR_WHITE, 0),
        "user": (curses.COLOR_WHITE, 0),
        "agent": (curses.COLOR_YELLOW, 0),
        "system": (curses.COLOR_WHITE, 0),
        "error": (curses.COLOR_MAGENTA, 0),
        "selected": (curses.COLOR_BLACK, curses.COLOR_YELLOW),
        "dim": (curses.COLOR_WHITE, 0),
        "muted": (curses.COLOR_WHITE, 0),
    },
    "nord": {
        "border": (curses.COLOR_CYAN, 0),
        "user": (curses.COLOR_WHITE, 0),
        "agent": (curses.COLOR_CYAN, 0),
        "system": (curses.COLOR_WHITE, 0),
        "error": (curses.COLOR_RED, 0),
        "selected": (curses.COLOR_BLACK, curses.COLOR_CYAN),
        "dim": (curses.COLOR_WHITE, 0),
        "muted": (curses.COLOR_WHITE, 0),
    },
}

# 256 цветов — индексы xterm. 236 — тёмный фон, 226 — жёлтый,
# 255 — белый, 107 — мягкий золотой, 109 — ледяной голубой.
THEMES256: dict[str, dict[str, tuple[int, int]]] = {
    "dark": {
        "border": (255, 0), "user": (255, 0), "agent": (226, 0),
        "system": (255, 0), "error": (226, 0),
        "selected": (16, 226), "dim": (255, 0), "muted": (255, 0),
    },
    "dracula": {
        "border": (141, 0), "user": (255, 0), "agent": (141, 0),
        "system": (255, 0), "error": (226, 128),
        "selected": (16, 226), "dim": (141, 0), "muted": (226, 0),
    },
    "light": {
        "border": (16, 255), "user": (16, 255), "agent": (16, 255),
        "system": (16, 255), "error": (16, 226),
        "selected": (255, 16), "dim": (16, 255), "muted": (16, 255),
    },
    "monokai": {
        "border": (244, 236), "user": (255, 236), "agent": (107, 236),
        "system": (255, 236), "error": (198, 236),
        "selected": (16, 107), "dim": (244, 236), "muted": (246, 236),
    },
    "nord": {
        "border": (66, 236), "user": (255, 236), "agent": (109, 236),
        "system": (255, 236), "error": (203, 236),
        "selected": (16, 109), "dim": (66, 236), "muted": (74, 236),
    },
}

# Точные RGB-цвета Nord через curses.init_color (если терминал умеет).
EXACT_COLORS: dict[int, tuple[int, int, int]] = {
    100: (46, 52, 64),     # #2E3440 фон
    101: (216, 222, 233),  # #D8DEE9 текст
    102: (136, 192, 208),  # #88C0D0 акцент
    103: (94, 129, 172),   # #5E81AC синий
    104: (191, 97, 106),   # #BF616A красный
    105: (235, 203, 139),  # #EBCB8B жёлтый
    106: (97, 110, 136),   # #616E88 приглушённый
}

THEMES_EXACT: dict[str, dict[str, tuple[int, int]]] = {
    "nord": {
        "border": (103, 100), "user": (101, 100), "agent": (102, 100),
        "system": (101, 100), "error": (104, 100),
        "selected": (100, 102), "dim": (106, 100), "muted": (106, 100),
    },
}

DEFAULT_THEME = "dark"

BOX_STYLES: dict[str, dict[str, str]] = {
    "unicode": {
        "top_left": "╭", "top_right": "╮",
        "bottom_left": "╰", "bottom_right": "╯",
        "horizontal": "─", "vertical": "│",
    },
    "ascii": {
        "top_left": "+", "top_right": "+",
        "bottom_left": "+", "bottom_right": "+",
        "horizontal": "-", "vertical": "|",
    },
}

DEFAULT_BOX = "unicode"


def register_palette(name: str, palette: dict[str, tuple[int, int]]) -> None:
    """Зарегистрировать свою палитру темы."""
    THEMES[name] = palette
    THEMES256[name] = palette


def available() -> list[str]:
    """Список доступных тем: реестр ∩ зарегистрированные палитры."""
    from faceup import registry
    return sorted(set(registry.themes()) | set(THEMES))


def box_style(name: str) -> dict[str, str]:
    """Стиль рамок по имени; неизвестный — unicode."""
    return BOX_STYLES.get(name, BOX_STYLES[DEFAULT_BOX])


def init_exact_colors() -> bool:
    """Зарегистрировать точные RGB-цвета. False — остаётся приближение."""
    if not curses.can_change_color():
        return False
    for n, (r, g, b) in EXACT_COLORS.items():
        try:
            curses.init_color(n, r * 1000 // 255, g * 1000 // 255,
                              b * 1000 // 255)
        except curses.error:
            return False
    return True


def get(name: str, colors: int = 8,
        exact: bool = False) -> dict[str, tuple[int, int]]:
    """Палитра: 8 цветов, 256 или точные RGB (после init_exact_colors())."""
    if exact and name in THEMES_EXACT:
        return THEMES_EXACT[name]
    table = THEMES256 if colors >= 256 else THEMES
    return table.get(name, table.get(DEFAULT_THEME, THEMES[DEFAULT_THEME]))


def pair(name: str) -> int:
    """Номер цветовой пары curses для элемента интерфейса."""
    return curses.color_pair(COLOR_SLOTS.get(name, 0))
