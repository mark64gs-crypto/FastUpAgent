"""Модели данных сессий и сообщений.

Уровни хранения (вдохновлено codex):
  1 (hot)  — текущая сессия в оперативной памяти (см. sessions/hot.py)
  2 (cold) — PostgreSQL/SQLite для долговременного хранения и поиска
             (см. sessions/cold.py)
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field


def new_id() -> str:
    """Короткий уникальный идентификатор."""
    return uuid.uuid4().hex[:12]


@dataclass
class Message:
    """Одно сообщение чата.

    role:    user | assistant | tool | system
    content: текст (для tool-результатов — структурированный дамп)
    meta:    стоимость, токены, вложения (изображения/видео), важность
    """

    role: str
    content: str
    ts: float = field(default_factory=time.time)
    msg_id: str = field(default_factory=new_id)
    # Стоимость сообщения в долларах (считает context/tracker.py)
    cost: float = 0.0
    # Фактические токены сообщения
    tokens: int = 0
    # Вложения из буфера обмена: пути к файлам (image/video)
    attachments: list[str] = field(default_factory=list)
    # Важность для компакта: 0..1 (определяет compact.py)
    importance: float = 0.0

    def to_dict(self) -> dict:
        return {
            "role": self.role,
            "content": self.content,
            "ts": self.ts,
            "msg_id": self.msg_id,
            "cost": self.cost,
            "tokens": self.tokens,
            "attachments": self.attachments,
            "importance": self.importance,
        }

    @staticmethod
    def from_dict(d: dict) -> "Message":
        return Message(
            role=d["role"],
            content=d["content"],
            ts=d.get("ts", time.time()),
            msg_id=d.get("msg_id", new_id()),
            cost=d.get("cost", 0.0),
            tokens=d.get("tokens", 0),
            attachments=d.get("attachments", []),
            importance=d.get("importance", 0.0),
        )


@dataclass
class Session:
    """Сессия чата. Хранится в hot-менеджере и persists в cold-хранилище."""

    session_id: str = field(default_factory=new_id)
    title: str = ""
    provider: str = ""
    model: str = ""
    created_at: float = field(default_factory=time.time)
    messages: list[Message] = field(default_factory=list)
    # Заголовок сессии для TUI (справа внизу: "Session: <title>")
    parent_id: str = ""         # для /fork — от какой сессии произошло
    fork_point: int = -1        # индекс сообщения, с которого Started /fork

    def add(self, msg: Message) -> None:
        self.messages.append(msg)

    def total_tokens(self) -> int:
        return sum(m.tokens for m in self.messages)

    def total_cost(self) -> float:
        return sum(m.cost for m in self.messages)