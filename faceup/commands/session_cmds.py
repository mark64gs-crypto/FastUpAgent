"""Команды сессий: /new, /session, /fork, /compact."""

from __future__ import annotations

from typing import TYPE_CHECKING

from faceup.compact import compact

if TYPE_CHECKING:
    from faceup.tui.app import AppContext


def cmd_new(ctx: "AppContext") -> str:
    """/new — создать новую сессию (старая уходит в cold-хранилище)."""
    old = ctx.hot.close()
    if old is not None and old.messages:
        ctx.cold.save(old)  # сохраняем закрытую сессию
    session = ctx.hot.new_session(provider=ctx.config.provider,
                                  model=ctx.config.model)
    return f"Создана новая сессия: {session.session_id}"


def cmd_session(ctx: "AppContext") -> str | None:
    """/session — TUI-выбор сессий из холодного хранилища.

    Возвращает None: модалка выбора рисуется в tui/modals.py.
    """
    ctx.open_session_picker()
    return None


def cmd_fork(ctx: "AppContext") -> str | None:
    """/fork — новая сессия от выбранного сообщения (TUI-выбор)."""
    ctx.open_fork_picker()
    return None


def cmd_compact(ctx: "AppContext") -> str:
    """/compact — сжатие по типу opencode + резюме."""
    session = ctx.hot.current
    if session is None or len(session.messages) <= 6:
        return "Жать нечего — в сессии мало сообщений."
    before = session.total_tokens()
    # полная история до сжатия уходит в отдельный архив
    ctx.cold.archive(session)
    compact(session)
    after = session.total_tokens()
    # сохраняем сжатую версию в cold (полная — в history_archive)
    ctx.cold.save(session)
    return (f"Контекст сжат: {before} -> {after} токенов. "
            "Полная история — в history_archive.")