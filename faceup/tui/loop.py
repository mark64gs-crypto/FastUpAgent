"""Главный цикл TUI и фоновый агент: ввод, тулы, команды."""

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
from faceup import prompts
from faceup.tui import autocomplete, modals
from faceup.sessions.models import Message
from faceup.tools.executor import (MAX_TOOL_ROUNDS, ToolExecutor,
                                    format_tool_result, parse_tool_call)
from faceup.tools.mcp import MCPManager
from faceup.tools.skills import load as load_skills


class LoopMixin:
    """Миксин: Главный цикл TUI и фоновый агент: ввод, тулы, команды."""

    def run_curses(self) -> None:
        """Запуск через curses.wrapper (восстановит терминал при выходе).

        Сначала ставим UTF-8 локаль: без неё getch() возвращает сырые
        байты вместо кодовых точек (кириллица ломается на вводе), а
        addstr() искажает многобайтовые символы. Фолбэк — C.UTF-8.
        """
        import locale
        try:
            locale.setlocale(locale.LC_ALL, "")
        except locale.Error:
            try:
                locale.setlocale(locale.LC_ALL, "C.UTF-8")
            except locale.Error:
                pass  # без локали терминал всё равно работает, просто ASCII
        curses.wrapper(self.run)
    def run(self, stdscr) -> None:
        """Главный цикл: рисует, читает клавиши, не ждёт агента.

        Агент ушёл в отдельный поток. Пока модель думает/пишет, поле
        ввода остаётся живым: можно печатать заранее, кидать команды,
        листать чат и выйти по Esc×2.
        """
        self.stdscr = stdscr
        stdscr.keypad(True)
        # nodelay: spinner должен тикать даже когда пользователь молчит.
        # Модалки временно переключают его в блокирующий режим.
        stdscr.nodelay(True)
        try:
            curses.set_escdelay(1)  # ESC без долгой задержки (выход по Esc×2)
        except (AttributeError, curses.error):
            pass
        curses.curs_set(1)
        # cbreak (curses.wrapper) оставляет ISIG: Ctrl+Z подвешивал TUI,
        # Ctrl+C убивал его. raw() отдаёт все управляющие коды нам.
        curses.raw()
        # Явно включаем SGR-режим мыши: без этого терминал присылает
        # колесо только после первого клика по окну.
        try:
            sys.stdout.write("\x1b[?1002h\x1b[?1003h\x1b[?1015h\x1b[?1006h")
            sys.stdout.flush()
        except OSError:
            pass
        try:
            curses.mouseinterval(0)  # выделение без задержки
        except curses.error:
            pass
        try:
            curses.mousemask(curses.ALL_MOUSE_EVENTS |
                             curses.REPORT_MOUSE_POSITION)
        except curses.error:
            pass
        self._apply_theme()

        if self.ctx.hot.current is None:
            self.ctx.hot.new_session(provider=self.config.provider,
                                     model=self.config.model)
        # Обязательное предупреждение: beta-функции тестовые, ответственность
        # за команды и данные несёт пользователь. Показываем один раз в
        # новой сессии и дублируем в /help.
        if not self.ctx.hot.current.messages:
            self._notify(faceup.DISCLAIMER)

        input_buf = ""
        self._input_buf = ""
        last_tick = -1
        while True:
            sh, sw = stdscr.getmaxyx()
            # события агента и модалки, запрошенные из его потока
            while True:
                try:
                    ev = self._agent_q.get_nowait()
                except queue.Empty:
                    break
                if ev == "done":
                    self._agent_busy = False
                    self._activity = ""
                    self._need_redraw = True
                    if self._pending:
                        nxt = self._pending.pop(0)
                        self._agent_busy = True
                        threading.Thread(target=self._agent_worker,
                                         args=(nxt,), daemon=True).start()
            while True:
                try:
                    fn = self._modals_q.get_nowait()
                except queue.Empty:
                    break
                self._paint(input_buf)
                stdscr.nodelay(False)
                try:
                    fn()
                finally:
                    stdscr.nodelay(True)
                self._need_redraw = True

            matches = autocomplete.shown_suggestions(
                self.ctx.registry, input_buf)
            matches = matches[: max(1, sh - 8)]
            self._suggestions = matches
            if self._sug_sel >= len(matches):
                self._sug_sel = 0
            sug_multi = len(matches) > 1
            # появление/исчезновение подсказок меняет высоту чата — тут
            # нужен полный кадр; обычный ввод — только строка редактора
            sug_key = len(matches)
            if sug_key != getattr(self, "_prev_sug", -1):
                self._prev_sug = sug_key
                self._need_redraw = True
            tick = int(_time.time() * 5)
            if self._need_redraw:
                self._paint(input_buf)
                last_tick = tick
            elif self._need_chat:
                self._paint_chat_only()
            elif self._need_input:
                self._paint_input(input_buf)
            elif tick != last_tick and not (self._chat_dragging
                                            or self._chat_sel):
                # spinner тикает только в нижней строке. Во время выделения
                # чата не трогаем экран: старый код возвращал курсор в ввод
                # 5 раз в секунду — выглядело как «дергается по секундам».
                self._draw_status(stdscr, sh - 2, sw)
                if self._cursor is not None:
                    try:
                        stdscr.move(*self._cursor)
                    except curses.error:
                        pass
                stdscr.refresh()
                last_tick = tick

            # Читаем клавишу только когда она есть, но в блокирующем
            # режиме: иначе nodelay(True) съедает одиночный ESC как
            # префикс escape-последовательности (Esc×2 не работал).
            ready, _, _ = select.select([sys.stdin.fileno()], [], [], 0.03)
            if not ready:
                continue
            stdscr.nodelay(False)
            try:
                key = modals.read_key(stdscr)
            finally:
                stdscr.nodelay(True)
            if key == -1:
                continue
            try:
                open('/tmp/k.log','a').write(f'{key!r} pos={self._cursor_pos} len={len(input_buf)}\n')
            except OSError:
                pass

            # --- служебные клавиши -----------------------------------------
            if key == 27:  # Esc: снять выделение; Esc×2 = стоп задачи
                now = _time.time()
                if self._chat_sel is not None or self._sel_start is not None:
                    self._chat_sel = None
                    self._sel_start = self._sel_end = None
                    self._need_chat = True
                    self._last_esc = now
                    continue
                if now - self._last_esc < 1.5:
                    self._last_esc = 0.0
                    if self._agent_busy:
                        self._stop_event.set()
                        self._notify("[stop] Агент остановлен (Esc×2). "
                                     "Выход: Ctrl+Q или /exit.")
                    else:
                        self._notify("Esc×2 останавливает задачу агента. "
                                     "Выход: Ctrl+Q или /exit.")
                    self._need_redraw = True
                else:
                    self._last_esc = now
                continue
            if key in (17, 4):  # Ctrl+Q — выход; Ctrl+D — совместимость
                break
            if key in (curses.KEY_PPAGE,):
                self._scroll += max(1, sh - 9)
                self._need_redraw = True
                self._paint(input_buf)
                continue
            if key in (curses.KEY_NPAGE,):
                self._scroll = max(0, self._scroll - max(1, sh - 9))
                self._need_redraw = True
                self._paint(input_buf)
                continue
            if key == curses.KEY_MOUSE:
                try:
                    _id, _mx, _my, _mz, state = curses.getmouse()
                    if state & curses.BUTTON4_PRESSED:
                        self._scroll += 3
                        self._paint(input_buf)
                    elif state & curses.BUTTON5_PRESSED:
                        self._scroll = max(0, self._scroll - 3)
                        self._paint(input_buf)
                    else:
                        editor_row = max(3, sh - 5) + 1
                        chat_bottom = editor_row - 2
                        if 2 <= _my <= chat_bottom:
                            # выделение текста в чате
                            if state & curses.BUTTON1_PRESSED:
                                self._chat_snapshot = dict(self._chat_rows)
                                row = self._chat_snapshot.get(_my, "")
                                now = _time.time()
                                same = (abs(now - self._last_click) < 0.5
                                        and (_my, _mx) == self._last_click_pos)
                                self._click_count = self._click_count + 1 if same else 1
                                self._last_click = now
                                self._last_click_pos = (_my, _mx)
                                self._chat_sel_whole = False
                                if self._click_count == 2:
                                    ws, we = self._word_bounds(row, _mx)
                                    self._chat_sel = ((_my, ws), (_my, we - 1))
                                elif self._click_count >= 3:
                                    self._chat_sel_whole = True
                                    self._chat_sel = ((_my, 0), (_my, 99))
                                else:
                                    self._chat_sel = ((_my, _mx), (_my, _mx))
                                self._chat_dragging = True
                            elif self._chat_dragging and self._chat_sel is not None:
                                anchor = self._chat_sel[0]
                                self._chat_sel = (anchor, (_my, _mx))
                                # рисуем сразу на каждом motion-событии —
                                # иначе выделение «всплывает» только при отпускании
                                self._paint(input_buf)
                            elif state & curses.BUTTON3_PRESSED:
                                text = self._chat_selected_text()
                                if text:
                                    self._clip_copy(text)
                                    self._notify("[copy] Скопировано из чата.")
                            # CLICKED не чистим: curses шлёт его вместе с
                            # release, и выделение успевало стать пустым.
                            if state & (curses.BUTTON1_RELEASED
                                        | curses.BUTTON1_CLICKED):
                                # клик без протяжки = снять выделение
                                if (self._chat_sel is not None
                                        and self._chat_sel[0] == self._chat_sel[1]):
                                    self._chat_sel = None
                                    self._chat_sel_whole = False
                                text = self._chat_selected_text()
                                if text:
                                    # opencode: copy on select (не-Windows)
                                    self._clip_copy(text)
                                self._chat_dragging = False
                            self._need_chat = True
                        else:
                            pos = max(0, min(len(input_buf), _mx - 4))
                            if state & curses.BUTTON1_PRESSED and _my == editor_row:
                                self._sel_start = self._sel_end = pos
                                self._mouse_dragging = True
                            elif self._mouse_dragging and self._sel_start is not None:
                                self._sel_end = pos
                            elif state & curses.BUTTON3_PRESSED:
                                a, b = self._selection(input_buf)
                                text = input_buf[a:b] or input_buf
                                self._clip_copy(text)
                                self._toast_msg(f"Скопировано ({len(text)} симв)")
                            if state & (curses.BUTTON1_RELEASED
                                        | curses.BUTTON1_CLICKED):
                                if self._sel_start == self._sel_end:
                                    self._sel_start = self._sel_end = None
                                self._mouse_dragging = False
                            self._need_input = True
                except curses.error:
                    pass
                continue
            if key == 9:  # Tab — уровни fast/risk/safe
                self._cycle_mode()
                self._need_redraw = True
                continue

            # --- перемещение курсора в поле ввода ---------------------------
            if key == modals.WORD_LEFT:
                self._cursor_pos = self._word_move(input_buf,
                                                   self._cursor_pos, -1)
                self._sel_start = self._sel_end = None
                self._need_input = True
                continue
            if key == modals.WORD_RIGHT:
                self._cursor_pos = self._word_move(input_buf,
                                                   self._cursor_pos, 1)
                self._sel_start = self._sel_end = None
                self._need_input = True
                continue
            if key == curses.KEY_LEFT:
                now = _time.time()
                if now - self._last_left_at < 0.4:
                    self._cursor_pos = self._word_move(input_buf,
                                                       self._cursor_pos, -1)
                    self._last_left_at = 0.0
                else:
                    self._cursor_pos = max(0, self._cursor_pos - 1)
                    self._last_left_at = now
                self._sel_start = self._sel_end = None
                self._need_input = True
                continue
            if key == curses.KEY_RIGHT:
                now = _time.time()
                if now - self._last_right_at < 0.4:
                    self._cursor_pos = self._word_move(input_buf,
                                                       self._cursor_pos, 1)
                    self._last_right_at = 0.0
                else:
                    self._cursor_pos = min(len(input_buf), self._cursor_pos + 1)
                    self._last_right_at = now
                self._sel_start = self._sel_end = None
                self._need_input = True
                continue
            if key == curses.KEY_HOME:
                self._cursor_pos = 0
                self._need_input = True
                continue
            if key == curses.KEY_END:
                self._cursor_pos = len(input_buf)
                self._need_input = True
                continue
            if key == curses.KEY_DC:  # Delete — удалить под курсором
                self._snapshot(input_buf)
                p = self._cursor_pos
                if p < len(input_buf):
                    input_buf = input_buf[:p] + input_buf[p + 1:]
                self._need_input = True
                continue

            # --- выделение / буфер обмена / undo-redo -----------------------
            if key == 1:  # Ctrl+A — выделить весь ввод
                self._sel_start, self._sel_end = 0, len(input_buf)
                self._cursor_pos = len(input_buf)
                self._need_redraw = True
                continue
            if key == 3:  # Ctrl+C — копировать выделение чата/ввода
                a, b = self._selection(input_buf)
                if a < b:  # выделение ввода имеет приоритет (как в opencode)
                    text = input_buf[a:b]
                    ok = self._clip_copy(text)
                    self._sel_start = self._sel_end = None
                    continue
                chat_text = self._chat_selected_text()
                if chat_text:
                    ok = self._clip_copy(chat_text)
                    self._toast_msg(f"[copy] Из чата ({len(chat_text)} симв)"
                                   + ("" if ok else ": нет xclip/xsel"))
                    continue
                text = input_buf
                ok = self._clip_copy(text)
                self._toast_msg(f"Скопировано ({len(text)} симв)"
                             + ("" if ok else ": нет xclip/xsel"))
                continue
            if key == 22:  # Ctrl+V — вставить текст и медиа из буфера
                self._snapshot(input_buf)
                input_buf += self._clip_paste()
                from faceup.clipboard_media import read_media
                media = read_media()
                self._pending_media.extend(item.path for item in media)
                if media:
                    self._toast_msg(f"Вложено медиа: {len(media)}")
                self._sel_start = self._sel_end = None
                self._sug_sel = 0
                self._need_input = True
                continue
            if key == 24:  # Ctrl+X — вырезать выделение
                a, b = self._selection(input_buf)
                text = input_buf[a:b] or input_buf
                self._clip_copy(text)
                self._snapshot(input_buf)
                input_buf = input_buf[:a] + input_buf[b:]
                self._cursor_pos = a
                if not input_buf:
                    self._sel_start = self._sel_end = None
                self._need_input = True
                continue
            if key == 26:  # Ctrl+Z — undo ввода
                if self._undo:
                    self._redo.append(input_buf)
                    input_buf = self._undo.pop()
                    self._cursor_pos = len(input_buf)
                    self._sel_start = self._sel_end = None
                    self._need_input = True
                continue
            if key == 25:  # Ctrl+Y — redo ввода
                if self._redo:
                    self._undo.append(input_buf)
                    input_buf = self._redo.pop()
                    self._cursor_pos = len(input_buf)
                    self._sel_start = self._sel_end = None
                    self._need_input = True
                continue
            if key == 5:  # Ctrl+E — контекстное меню над выделением
                if self._chat_selected_text():
                    self._chat_menu()
                    continue
                input_buf = self._selection_menu(input_buf)
                self._need_redraw = True
                continue

            if isinstance(key, str):
                if key == "^":
                    # ^ работает всегда (не только при пустом вводе):
                    # раскрывает вывод тулов и рассуждения
                    self._tools_expanded = not self._tools_expanded
                    self._need_redraw = True
                    continue
                # Shift+стрелки расширяют выделение (курсор в конце ввода)
                if key in (getattr(curses, "KEY_SLEFT", -1),
                           getattr(curses, "KEY_SRIGHT", -1)):
                    if key == getattr(curses, "KEY_SLEFT", -1):
                        if self._sel_start is None:
                            self._sel_start = max(0, len(input_buf) - 1)
                            self._sel_end = len(input_buf)
                        else:
                            self._sel_start = max(0, self._sel_start - 1)
                    elif self._sel_start is not None:
                        self._sel_end = min(len(input_buf), self._sel_end + 1)
                        if self._sel_start == self._sel_end:
                            self._sel_start = self._sel_end = None
                    self._cursor_pos = (self._sel_start if key ==
                                        getattr(curses, "KEY_SLEFT", -1)
                                        else self._sel_end) or 0
                    self._need_input = True
                    continue
                self._snapshot(input_buf)
                a, b = self._selection(input_buf)
                if a < b:
                    input_buf = input_buf[:a] + key + input_buf[b:]
                    self._cursor_pos = a + len(key)
                    self._sel_start = self._sel_end = None
                else:
                    pos = max(0, min(self._cursor_pos, len(input_buf)))
                    input_buf = input_buf[:pos] + key + input_buf[pos:]
                    self._cursor_pos = pos + len(key)
                self._sug_sel = 0
                self._scroll = 0
                self._need_input = True
                continue
            if key in (curses.KEY_ENTER, 10, 13):
                if matches and matches[self._sug_sel].name != input_buf:
                    input_buf = matches[self._sug_sel].name
                    self._sug_sel = 0
                    continue
                text = input_buf.strip()
                input_buf = ""
                self._cursor_pos = 0
                self._sel_start = self._sel_end = None
                self._sug_sel = 0
                if not text:
                    continue
                self.hist.add(text)
                if text.startswith("/"):
                    self._paint(input_buf)
                    stdscr.nodelay(False)
                    try:
                        self._handle_command(text)
                    finally:
                        stdscr.nodelay(True)
                    self._need_redraw = True
                    if self.ctx.quit:
                        break
                elif self._agent_busy:
                    #_agent работает: сообщение уходит в очередь и будет
                    # отправлено сразу после текущего ответа
                    self._pending.append(text)
                    self._notify(f"В очереди: › {text[:120]}")
                    self._need_redraw = True
                else:
                    self._start_agent(text)
                    self._need_redraw = True
                continue
            elif key == curses.KEY_UP:
                if sug_multi:
                    self._sug_sel = (self._sug_sel - 1) % len(matches)
                else:
                    if self.hist.pos >= len(self.hist.entries):
                        self.hist.set_draft(input_buf)
                    entry = self.hist.up()
                    if entry is not None:
                        input_buf = entry
                        self._cursor_pos = len(entry)
                        self._sug_sel = 0
            elif key == curses.KEY_DOWN:
                if sug_multi:
                    self._sug_sel = (self._sug_sel + 1) % len(matches)
                else:
                    entry = self.hist.down()
                    if entry is not None:
                        input_buf = entry
                        self._cursor_pos = len(entry)
                        self._sug_sel = 0
            elif key in (curses.KEY_BACKSPACE, 127, 8):
                a, b = self._selection(input_buf)
                self._snapshot(input_buf)
                if a < b:
                    input_buf = input_buf[:a] + input_buf[b:]
                    self._cursor_pos = a
                    self._sel_start = self._sel_end = None
                elif self._cursor_pos > 0:
                    p = self._cursor_pos - 1
                    input_buf = input_buf[:p] + input_buf[p + 1:]
                    self._cursor_pos = p
                self._sug_sel = 0
                self._need_input = True
            if not self._need_redraw:
                self._need_input = True

        # выключаем перехват мыши
        try:
            sys.stdout.write("\x1b[?1002l\x1b[?1003l\x1b[?1015l\x1b[?1006l")
            sys.stdout.flush()
        except OSError:
            pass
        # сохранение при выходе
        with self._state_lock:
            old = self.ctx.hot.close()
            if old and old.messages:
                self.ctx.cold.save(old)
            self.ctx.cold.close()

    # --- обработка ввода --------------------------------------------------
    def _handle_command(self, text: str) -> None:
        """/команда: найти в реестре и выполнить."""
        name = text.split()[0].lower()
        if name == "/search":
            from faceup.commands.tools_cmds import cmd_search
            result = cmd_search(self.ctx, text[len("/search"):].strip())
            if result:
                self._notify(result)
            return
        cmd = self.ctx.registry.get(name)
        if cmd is None:
            self._notify(f"Неизвестная команда: {name}. /help — список.")
            return
        result = cmd.handler(self.ctx)
        if result:
            self._notify(result)
    def _start_agent(self, text: str) -> None:
        """Запустить агента в фоне; ввод пользователя не блокируется."""
        if self._agent_busy:
            self._pending.append(text)
            return
        self._agent_busy = True
        self._stop_event.clear()
        self._need_redraw = True
        threading.Thread(target=self._agent_worker, args=(text,),
                         daemon=True).start()
    def _agent_worker(self, text: str) -> None:
        """Обёртка: гарантированно снимает флаг busy и будит главный цикл."""
        try:
            self._run_agent(text)
        except Exception as e:  # агент не должен уронить TUI
            with self._state_lock:
                sess = self.ctx.hot.current
                if sess is not None:
                    sess.add(Message(role="system",
                                     content=f"Ошибка агента: {e}"))
        finally:
            self._agent_busy = False
            self._activity = ""
            self._need_redraw = True
            self._agent_q.put("done")
    def _run_agent(self, text: str) -> None:
        """Один полный ход агента: запрос -> тулы -> финальный ответ."""
        with self._state_lock:
            session = self.ctx.hot.current
            if session is None:
                session = self.ctx.hot.new_session(
                    provider=self.config.provider, model=self.config.model)
            safe_text = self.ctx.vault.censor(text)
            user_msg = Message(role="user", content=safe_text)
            user_msg.attachments = list(self._pending_media)
            self._pending_media.clear()
            session.add(user_msg)
            self.ctx.tracker.account_message(session, "user", safe_text)
        self._need_redraw = True

        # автокомпакт при 75% (compact — отдельный помеченный блок в чате)
        with self._state_lock:
            need_compact = self.ctx.tracker.should_autocompact(session)
        if need_compact:
            self._set_activity("compact")
            from faceup.compact import compact
            with self._state_lock:
                self.ctx.cold.archive(session)
                compact(session)
            self._notify("[compact] Автокомпакт: контекст заполнен >= 75%.")

        if not self.config.provider or not self.config.model:
            self._notify("Провайдер/модель не заданы. /connect и /model.")
            return
        pc = self.config.providers.get(self.config.provider)
        if pc is None:
            self._notify(f"Провайдер '{self.config.provider}' не подключён. /connect")
            return

        from faceup import prompts
        from faceup.tools.mcp import MCPManager
        from faceup.tools.skills import load as load_skills
        mcp = MCPManager(self.config.mcp_servers)
        skills = load_skills(self.config.skills)
        with self._state_lock:
            history = list(session.messages[-30:])
        messages = [{"role": "system",
                     "content": prompts.system_prompt(
                         self.config, mcp_tools=mcp.tools(), skills=skills)}]
        # reasoning — только для глаз человека, в историю модели не уходит
        # ВСЁ, что уходит модели, проходит цензуру: не только ввод
        # пользователя, но и результаты тулов/история/системные заметки.
        # Иначе пароль из вывода команды (например, cat ...) утечёт в модель.
        from faceup.clipboard_media import to_openai_content
        messages += [{"role": m.role,
                      "content": to_openai_content(
                          self.ctx.vault.censor(m.content), m.attachments)}
                     for m in history
                     if m.role in ("user", "assistant", "system", "tool")]
        try:
            answer = self._stream_chat(pc, messages)
        except providers.ProviderError as e:
            if "остановлен" in str(e):
                self._notify("[stop] Агент остановлен (Esc×2).")
            else:
                self._notify(f"Ошибка: {self.ctx.vault.censor(str(e))}")
            return
        with self._state_lock:
            self.ctx.tracker.account_message(session, "assistant", answer)

        from faceup.tools.executor import (MAX_TOOL_ROUNDS, ToolExecutor,
                                            format_tool_result, parse_tool_call)
        executor = ToolExecutor(
            terminal=self.ctx.terminal,
            approve=lambda cmd: self.ctx.sudo.approve(cmd, self.ctx.ask_user),
            run_llm=lambda prompt: providers.chat(
                pc, self.config.model, [{"role": "user", "content": prompt}],
                cancel=self._stop_event.is_set),
            rag_bases=list(self.config.rag_bases),
            mcp=mcp,
            skills=self.config.skills,
        )
        used_tools = False
        for _ in range(MAX_TOOL_ROUNDS):
            if self._stop_event.is_set():
                return
            call = parse_tool_call(answer)
            if call is None:
                break
            used_tools = True
            with self._state_lock:
                call["args"] = {
                    k: self.ctx.vault.restore(v) if isinstance(v, str) else v
                    for k, v in (call.get("args") or {}).items()
                }
            if self._stop_event.is_set():
                return
            self._set_activity("subagents" if call.get("tool") == "subagents"
                               else "tool")
            result = executor.execute(call)
            with self._state_lock:
                tool_msg = {
                    "tool": call.get("tool", ""),
                    "args": self.ctx.vault.censor(
                        json.dumps(call.get("args") or {}, ensure_ascii=False)),
                }
                tool_msg.update(result)
                session.add(Message(
                    role="tool",
                    content=self.ctx.vault.censor(
                        json.dumps(tool_msg, ensure_ascii=False))))
            self._need_redraw = True
            messages.append({"role": "assistant",
                             "content": self.ctx.vault.censor(answer)})
            messages.append({"role": "user",
                             "content": self.ctx.vault.censor(
                                 format_tool_result(result))})
            try:
                answer = self._stream_chat(pc, messages)
            except providers.ProviderError as e:
                self._notify(f"Ошибка: {self.ctx.vault.censor(str(e))}")
                return
            with self._state_lock:
                self.ctx.tracker.account_message(session, "assistant", answer)

        # Цикл завершения: после тулов агент ещё раз думает и даёт ответ.
        # Включается режимом размышления (/think), лишних пингов без тулов нет.
        if (used_tools and self.config.think_mode
                and self.config.think_mode != "off"
                and not self._stop_event.is_set()):
            review = messages + [{
                "role": "user",
                "content": "Задача завершена? Кратко проверь результат и дай "
                           "финальный ответ.",
            }]
            try:
                answer = self._stream_chat(pc, review)
                with self._state_lock:
                    self.ctx.tracker.account_message(session, "assistant", answer)
            except providers.ProviderError as e:
                self._notify(f"Финальная проверка недоступна: "
                             f"{self.ctx.vault.censor(str(e))}")

        if parse_tool_call(answer) is not None:
            self._notify(f"Лимит тул-раундов ({MAX_TOOL_ROUNDS}) — агент ждёт "
                         "«продолжай».")
        mcp.close()
        # Честный финал: пользователь видит, что задача завершена и что делать
        # дальше. Работа не обрывается молча.
        self._notify("Задача завершена - проверьте файлы и результат. "
                     "Чтобы доработать: напишите сообщение. "
                     "Esc 2 раза для выхода.")
