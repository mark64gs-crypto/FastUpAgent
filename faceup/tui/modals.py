"""Модалки TUI в стиле opencode: центрированное окно с рамкой,
список с выделением, ввод строки.

Все модалки рисуются ПРЯМО НА stdscr (без subwin) и возвращают выбор
пользователя или None (отмена). Оформление берётся из темы: рамка — пара
'border', выбранный элемент — пара 'selected', подсказка — пара 'dim'.

Почему без subwin: Python curses не экспортирует delwin, поэтому подокно
нельзя явно удалить — оно остаётся привязано к stdscr, и каскадный refresh
перерисовывает его содержимое поверх чата (артефакты после закрытия
модалки). Рисование прямо на stdscr убирает этот класс проблем целиком.
"""

from __future__ import annotations

import curses

from faceup.tui import theme as theme_mod


WORD_LEFT = 1001   # Ctrl/Alt+← — предыдущее слово
WORD_RIGHT = 1002  # Ctrl/Alt+→ — следующее слово


def read_key(win) -> int | str:
    """Прочитать клавишу через get_wch() — безопасно для UTF-8.

    Обычный getch() в Python curses НЕ декодирует многобайтовые символы:
    для кириллицы он отдаёт сырые байты (0xD0, 0x8F, ...), и ввод
    превращается в кракозябры. get_wch() возвращает настоящий символ.

    Нормализация возврата (чтобы логика приложения была единообразной):
      int  — управляющая/спецклавиша. Символы управления ('\n'=Enter,
             '\t'=Tab, '\x04'=Ctrl+D, '\x1b'=Esc и прочие коды < 32)
             приводятся к их числовым кодам; стрелки/Backspace/функциональные
             клавиши уже приходят int-кодами от curses.
      str  — печатный символ (латиница, кириллица, пробел, пунктуация).

    При ошибке/таймауте возвращается -1 (ни одна ветка не срабатывает —
    цикл просто читает клавишу заново).
    """
    try:
        k = win.get_wch()
    except curses.error:
        return -1
    if isinstance(k, str):
        # одиночный управляющий символ -> его код (как вернул бы getch)
        if len(k) == 1 and ord(k) < 32:
            code = ord(k)
            if code == 27:
                # ESCDELAY=1 нужен для быстрого выхода по Esc×2, но из-за
                # него curses не успевает собрать ESC [ A/B/C/D — стрелки
                # превращались в печатные «[A». Дочитываем хвост вручную.
                # хвост может лежать во внутреннем буфере curses —
                # select по fd его не видит, поэтому читаем сразу.
                win.nodelay(True)
                b1 = win.getch()
                if b1 in (ord("b"), ord("f")):
                    win.nodelay(False)
                    return WORD_LEFT if b1 == ord("b") else WORD_RIGHT
                tail = []
                if b1 == ord("["):
                    # читаем до финальной буквы: ESC[1;5D — Ctrl+←,
                    # ESC[1;3C — Alt+→, ESC[A — обычная стрелка
                    for _ in range(8):
                        ch = win.getch()
                        if ch < 0:
                            break
                        tail.append(ch)
                        if 65 <= ch <= 90 or 97 <= ch <= 122:
                            break
                win.nodelay(False)
                arrows = {
                    ord("A"): curses.KEY_UP, ord("B"): curses.KEY_DOWN,
                    ord("C"): curses.KEY_RIGHT, ord("D"): curses.KEY_LEFT,
                    ord("H"): curses.KEY_HOME, ord("F"): curses.KEY_END,
                }
                if b1 == ord("[") and tail:
                    final = tail[-1]
                    if final == ord("~") and len(tail) >= 2:
                        # ESC[5~ / ESC[6~ — PageUp/PageDown, ESC[1~/4~ — Home/End
                        digit = chr(tail[0])
                        pages = {"5": curses.KEY_PPAGE,
                                 "6": curses.KEY_NPAGE,
                                 "1": curses.KEY_HOME,
                                 "4": curses.KEY_END}
                        if digit in pages:
                            return pages[digit]
                    if final in arrows:
                        # модификатор 3 (Alt) или 5 (Ctrl) — прыжок по словам
                        mods = b"".join(chr(c) for c in tail[:-1])
                        if b"3" in mods or b"5" in mods:
                            if final == ord("D"):
                                return WORD_LEFT
                            if final == ord("C"):
                                return WORD_RIGHT
                        return arrows[final]
                # одиночный ESC остаётся ESC (для Esc×2)
            return code
        return k  # печатный символ (включая кириллицу)
    if isinstance(k, tuple):
        # некоторые терминалы отдают (код, строка) — берём код
        return k[0]
    return k  # int — спецклавиша (KEY_UP/KEY_DOWN/KEY_BACKSPACE/...)


def _frame_at(stdscr, y0: int, x0: int, w: int, h: int, title: str) -> None:
    """Нарисовать рамку окна с заголовком в абсолютных координатах (y0, x0).

    stdscr — окно, на котором рисуем; (y0, x0) — левый верхний угол рамки;
    w, h — размеры; title — заголовок в верхней рамке. Цвет — пара 'border'
    текущей темы. Рисуем прямо на stdscr, без подокна (см. докстринг модуля).
    """
    bs = theme_mod.box_style(theme_mod.DEFAULT_BOX)
    attr = theme_mod.pair("border") | curses.A_DIM
    top = bs["top_left"] + bs["horizontal"] * (w - 2) + bs["top_right"]
    if title:
        label = f" {title} "
        if len(label) < w - 4:
            pad = (w - 2 - len(label)) // 2
            top = (bs["top_left"] + bs["horizontal"] * pad + label +
                   bs["horizontal"] * (w - 2 - pad - len(label)) +
                   bs["top_right"])
    bottom = (bs["bottom_left"] + bs["horizontal"] * (w - 2) +
              bs["bottom_right"])
    try:
        stdscr.addstr(y0, x0, top, attr)
        stdscr.addstr(y0 + h - 1, x0, bottom, attr)
        for i in range(1, h - 1):
            stdscr.addstr(y0 + i, x0, bs["vertical"], attr)
            stdscr.addstr(y0 + i, x0 + w - 1, bs["vertical"], attr)
    except curses.error:
        pass  # не падаем, если окно слишком маленькое


def _dim_background(stdscr, y0: int, x0: int, w: int, h: int) -> None:
    """Затемнить весь экран (стиль opencode) + обычный фон под модалкой.

    Внутренность модалки не должна быть приглушённой — иначе окно выглядит
    выцветшим. Поэтому после затемнения всего экрана перерисовываем
    прямоугольник модалки обычными пробелами. touchwin() помечает все ячейки
    изменёнными, чтобы следующий refresh() отдал чистый полный экран без
    остатков старого чата.
    """
    sh, sw = stdscr.getmaxyx()
    # Фон берём из пары 'dim' текущей темы: пустой addstr без атрибута
    # давал белый фон в тёмных темах (модалка выглядела белым пятном).
    bg = theme_mod.pair("dim")
    for i in range(sh):
        try:
            stdscr.addstr(i, 0, " " * sw, bg | curses.A_DIM)
        except curses.error:
            pass
    for i in range(y0, y0 + h):
        try:
            stdscr.addstr(i, x0, " " * w, bg)
        except curses.error:
            pass
    stdscr.touchwin()


def _clear_inner(stdscr, y0: int, x0: int, w: int, h: int) -> None:
    """Очистить внутренность модалки (строки y0+1 .. y0+h-2).

    Нужно, чтобы не оставались старые символы, когда список прокручивается
    или строка ввода укорачивается при backspace.
    """
    for i in range(y0 + 1, y0 + h - 1):
        try:
            stdscr.addstr(i, x0 + 1, " " * (w - 2),
                          theme_mod.pair("dim"))
        except curses.error:
            pass


def _list_menu(stdscr, title: str, items: list[str], th: dict,
               lang: str = "ru", searchable: bool = False,
               search_items: list[str] | None = None,
               groups: list[str] | None = None,
               meta: list[str] | None = None,
               footer: list[tuple[str, str]] | None = None) -> int | None:
    """Список с навигацией стрелками в стиле opencode.

    Возвращает индекс (в исходном items) или None. Фон затемняется: чат
    под модалкой приглушается, окно читается чисто. Модалка рисуется прямо
    на stdscr (без subwin — см. докстринг модуля).

    searchable=True — печатаемые символы фильтруют список (строка поиска
    сверху, esc справа); стрелки двигают выделение, Enter выбирает, Esc
    отменяет. search_items — строки для сопоставления фильтра.

    groups — категории (opencode: «Recent», «Free»): элементы группируются,
    заголовок категории рисуется при смене группы. meta — правая колонка
    (провайдер модели). footer — пары (текст, клавиша) внизу, как
    «connect integration ctrl+a».

    Индекс возврата — всегда в исходном items (группировка/фильтр его не
    ломают).
    """
    from faceup.tui import i18n
    sh, sw = stdscr.getmaxyx()
    w = min(78, sw - 4)
    # строки: 1 поиск + N элементов + 1 footer (+2 рамки). При grupos
    # добавляются заголовки категорий.
    n_groups = len(set(groups)) if groups else 0
    h = min(len(items) + n_groups + (5 if searchable else 4), sh - 4)
    y0, x0 = (sh - h) // 2, (sw - w) // 2
    _dim_background(stdscr, y0, x0, w, h)
    stdscr.keypad(True)
    sel = 0
    query = ""
    result: int | None = None
    match_keys = search_items if search_items is not None else items

    def filtered() -> list[int]:
        """Индексы items, подходящие под фильтр (пустой query = все)."""
        if not query:
            return list(range(len(items)))
        q = query.lower()
        return [i for i, k in enumerate(match_keys) if q in k.lower()]

    while True:
        view = filtered()
        if sel >= len(view):
            sel = max(0, len(view) - 1)
        _clear_inner(stdscr, y0, x0, w, h)
        _frame_at(stdscr, y0, x0, w, h, title)
        body_top = 1
        if searchable:
            # строка поиска: запрос слева, esc справа (opencode)
            try:
                stdscr.addstr(y0 + 1, x0 + 2, f"Search: {query}",
                              theme_mod.pair("agent"))
                esc = "esc"
                stdscr.addstr(y0 + 1, x0 + w - 2 - len(esc), esc,
                              theme_mod.pair("dim") | curses.A_DIM)
            except curses.error:
                pass
            body_top = 2
        # окно списка: от body_top до footer (последняя внутренняя строка)
        visible = max(1, h - body_top - 2 - (1 if footer else 0))
        start = max(0, sel - visible // 2)
        row = body_top
        last_group = None
        for pos, idx in enumerate(view[start:start + visible], start=start):
            # заголовок категории при смене группы (opencode)
            if groups and groups[idx] != last_group:
                last_group = groups[idx]
                try:
                    stdscr.addstr(y0 + row, x0 + 2, groups[idx][: w - 4],
                                  theme_mod.pair("dim") | curses.A_DIM)
                except curses.error:
                    pass
                row += 1
                if row >= y0 + h - 2 - (1 if footer else 0) - y0:
                    break
            item = items[idx]
            selected = pos == sel
            # выбранный: маркер ▪ + пара 'selected' (фон), opencode-стиль
            marker = "▪ " if selected else "  "
            text = f"{marker}{item}"
            attr = (theme_mod.pair("selected") | curses.A_BOLD
                    if selected else 0)
            try:
                stdscr.addstr(y0 + row, x0 + 2, text[: w - 4], attr)
                # правая колонка: метаданные (провайдер)
                if meta and meta[idx]:
                    m = meta[idx]
                    stdscr.addstr(y0 + row, x0 + w - 2 - len(m), m,
                                  theme_mod.pair("dim") | curses.A_DIM)
            except curses.error:
                pass
            row += 1
            if row >= y0 + h - 2 - (1 if footer else 0) - y0:
                break
        # footer: пары (текст, клавиша), как «connect integration ctrl+a»
        if footer:
            fy = y0 + h - 2
            fx = x0 + 2
            for text, key in footer:
                try:
                    stdscr.addstr(fy, fx, text[: w - 4],
                                  theme_mod.pair("dim") | curses.A_DIM)
                    fx += len(text) + 1
                    stdscr.addstr(fy, fx, key[: w - fx + x0 - 1],
                                  theme_mod.pair("dim") | curses.A_DIM)
                    fx += len(key) + 3
                except curses.error:
                    pass
        elif not searchable:
            # подсказка выхода для не-searchable списков
            try:
                stdscr.addstr(y0 + h - 2, x0 + 2,
                              i18n.t("quit_hint", lang)[: w - 4],
                              theme_mod.pair("dim") | curses.A_DIM)
            except curses.error:
                pass
        stdscr.refresh()
        key = read_key(stdscr)
        if isinstance(key, str):
            if searchable:
                query += key
                sel = 0
                continue
            key = ord(key)  # w/s/q -> коды для единообразного сравнения
        if key in (curses.KEY_UP, ord("w")) and sel > 0:
            sel -= 1
        elif key in (curses.KEY_DOWN, ord("s")) and sel < len(view) - 1:
            sel += 1
        elif key in (curses.KEY_ENTER, 10, 13):
            if view:
                result = view[sel]
            break
        elif key == curses.KEY_BACKSPACE or key in (127, 8):
            if searchable:
                query = query[:-1]
                sel = 0
        elif key in (27, ord("q")):
            result = None
            break
    return result


def _input_line(stdscr, prompt: str, th: dict, secret: bool = False) -> str | None:
    """Окно с однострочным вводом. Enter — готово, Esc — отмена.

    Фон затемняется как в _list_menu (стиль opencode). Модалка рисуется
    прямо на stdscr (без subwin — см. докстринг модуля).
    """
    sh, sw = stdscr.getmaxyx()
    w = min(70, sw - 4)
    h = 3
    y0, x0 = (sh - h) // 2, (sw - w) // 2
    _dim_background(stdscr, y0, x0, w, h)
    stdscr.keypad(True)
    buf = ""
    result: str | None = None
    while True:
        _clear_inner(stdscr, y0, x0, w, h)
        _frame_at(stdscr, y0, x0, w, h, "")
        shown = "*" * len(buf) if secret else buf
        try:
            stdscr.addstr(y0 + 1, x0 + 2,
                          (prompt + ": ")[: w - 4] + shown[: w - 12],
                          theme_mod.pair("agent"))
        except curses.error:
            pass
        stdscr.refresh()
        key = read_key(stdscr)
        if isinstance(key, str):
            # печатный символ (включая кириллицу) — добавляем как есть
            buf += key
        elif key in (curses.KEY_ENTER, 10, 13):
            result = buf
            break
        elif key == 27:
            result = None
            break
        elif key in (curses.KEY_BACKSPACE, 127, 8):
            buf = buf[:-1]
    return result


def pick_list(stdscr, title: str, items: list[str], theme_name: str,
              lang: str = "ru", searchable: bool = False,
              search_items: list[str] | None = None,
              groups: list[str] | None = None,
              meta: list[str] | None = None,
              footer: list[tuple[str, str]] | None = None) -> int | None:
    """Публичная модалка списка.

    searchable — поиск по вводу (opencode); search_items — строки фильтра;
    groups — категории элементов; meta — правая колонка (провайдер);
    footer — пары (текст, клавиша) внизу.
    """
    return _list_menu(stdscr, title, items, theme_mod.get(theme_name), lang,
                      searchable=searchable, search_items=search_items,
                      groups=groups, meta=meta, footer=footer)


def action_menu(stdscr, title: str, items: list[str], hint_parts: list[str],
                action_keys: list[str], theme_name: str) -> tuple[int, str] | None:
    """Список с действиями по клавишам (стиль opencode: менеджер сущностей).

    Отрисовка как у _list_menu (затемнение, рамка, выделение), но кроме
    выбора (Enter) поддерживает действия по одной клавише — так из одного
    списка можно удалить / переименовать / изменить элемент, не выходя.

    Возврат: (индекс, действие), где действие — 'enter' для Enter или
    символ клавиши из action_keys; None — отмена (q/Esc).

    hint_parts — уже локализованные фрагменты подсказки ('d — удалить'),
    склеиваются через ' · '. action_keys — клавиши-действия (без 'q',
    она занята под выход; 'w'/'s' — под навигацию).
    """
    sh, sw = stdscr.getmaxyx()
    w = min(sw - 4, 104)       # шире обычного списка: подсказка действий
    h = min(len(items) + 4, sh - 4)
    y0, x0 = (sh - h) // 2, (sw - w) // 2
    _dim_background(stdscr, y0, x0, w, h)
    stdscr.keypad(True)
    hint = " · ".join(hint_parts)
    sel = 0
    while True:
        _clear_inner(stdscr, y0, x0, w, h)
        _frame_at(stdscr, y0, x0, w, h, title)
        visible = max(1, h - 4)
        start = max(0, sel - visible // 2)
        for i, item in enumerate(items[start:start + visible], start=start):
            attr = (theme_mod.pair("selected") | curses.A_BOLD
                    if i == sel else 0)
            try:
                stdscr.addstr(y0 + i - start + 1, x0 + 2, item[: w - 4], attr)
            except curses.error:
                pass
        try:
            stdscr.addstr(y0 + h - 2, x0 + 2, hint[: w - 4],
                          theme_mod.pair("dim") | curses.A_DIM)
        except curses.error:
            pass
        stdscr.refresh()
        key = read_key(stdscr)
        kc = ord(key) if isinstance(key, str) else key
        if kc in (curses.KEY_UP, ord("w")) and sel > 0:
            sel -= 1
        elif kc in (curses.KEY_DOWN, ord("s")) and sel < len(items) - 1:
            sel += 1
        elif kc in (curses.KEY_ENTER, 10, 13):
            return sel, "enter"
        elif kc in (27, ord("q")):
            return None
        elif isinstance(key, str) and key in action_keys:
            return sel, key


def ask_line(stdscr, prompt: str, theme_name: str, secret: bool = False) -> str | None:
    """Публичная модалка ввода строки."""
    return _input_line(stdscr, prompt, theme_mod.get(theme_name), secret)


def confirm(stdscr, question: str, theme_name: str, lang: str = "ru") -> bool:
    """Подтверждение да/нет (для /sudo и уровней безопасности).

    Кнопки локализуются: да/нет -> yes/no -> sí/no.
    """
    from faceup.tui import i18n
    yes = i18n.t("yes", lang)
    no = i18n.t("no", lang)
    res = _list_menu(stdscr, question, [yes, no], theme_mod.get(theme_name), lang)
    return res == 0