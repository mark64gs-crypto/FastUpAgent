"""Уровень 1 (HOT): менеджер текущей сессии в оперативной памяти.

Цель — не ходить в базу на каждое сообщение. В памяти живёт только
активная сессия; всё остальное — в cold-хранилище (sessions/cold.py).
"""

from __future__ import annotations

from faceup.sessions.models import Message, Session, new_id


class HotSessionManager:
    """Держит текущую сессию в RAM.

    - current: активная сессия (или None, пока не создана через /new)
    - history: кэш недавно закрытых сессий (id -> Session), чтобы
      переключение было мгновенным, пока они не вытеснены
    """

    MAX_CACHED = 8  # сколько закрытых сессий держим в кэше

    def __init__(self) -> None:
        self.current: Session | None = None
        self._cache: dict[str, Session] = {}

    # --- управление текущей сессией -----------------------------------
    def new_session(self, provider: str = "", model: str = "") -> Session:
        """Создать новую сессию (/new). Старая уходит в кэш."""
        if self.current is not None:
            self._cache[self.current.session_id] = self.current
            if len(self._cache) > self.MAX_CACHED:
                # вытесняем самую старую
                oldest = min(self._cache, key=lambda k: self._cache[k].created_at)
                del self._cache[oldest]
        self.current = Session(provider=provider, model=model)
        return self.current

    def fork(self, message_index: int) -> Session:
        """Создать новую сессию от выбранного сообщения (/fork).

        Копируем все сообщения до message_index включительно,
        дальше история обрывается — агент продолжает с этого места.
        """
        if self.current is None:
            raise RuntimeError("нет активной сессии")
        src = self.current
        if not (0 <= message_index < len(src.messages)):
            raise IndexError("сообщение вне диапазона")
        forked = Session(
            title=src.title,
            provider=src.provider,
            model=src.model,
            parent_id=src.session_id,
            fork_point=message_index,
        )
        forked.messages = list(src.messages[: message_index + 1])
        self._cache[src.session_id] = src
        self.current = forked
        return forked

    def get(self, session_id: str) -> Session | None:
        """Найти сессию: сначала в текущей, потом в кэше."""
        if self.current and self.current.session_id == session_id:
            return self.current
        return self._cache.get(session_id)

    def list_cached(self) -> list[Session]:
        """Все сессии, доступные мгновенно (для /session в TUI)."""
        out = list(self._cache.values())
        if self.current:
            out.append(self.current)
        return sorted(out, key=lambda s: s.created_at, reverse=True)

    def add_message(self, msg: Message) -> None:
        """Добавить сообщение в текущую сессию (без обращения к БД)."""
        if self.current is None:
            self.new_session()
        assert self.current is not None
        self.current.add(msg)

    def close(self) -> Session | None:
        """Закрыть текущую сессию (её сохранит cold-хранилище)."""
        s = self.current
        self.current = None
        return s