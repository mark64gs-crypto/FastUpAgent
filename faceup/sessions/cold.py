"""Уровень 2 (COLD): долговременное хранилище сессий.

Два драйвера:
  - PostgreSQL (если задан config.db_url = postgresql://...)
  - SQLite (встроенный, файл рядом с конфигом) — по умолчанию

Интерфейс одинаковый: save / load / list / search / delete.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from faceup.sessions.models import Message, Session


class ColdStorage:
    """Общий интерфейс хранилища. Конкретный драйвер выбирается в open()."""

    def __init__(self) -> None:
        self._conn: sqlite3.Connection | None = None
        self._pg = None  # psycopg connection, если используется postgres

    # --- открытие ------------------------------------------------------
    @classmethod
    def open(cls, db_url: str, sqlite_path: Path) -> "ColdStorage":
        st = cls()
        if db_url.startswith("postgresql://"):
            st._open_pg(db_url)
        else:
            st._open_sqlite(sqlite_path)
        return st

    def _open_sqlite(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path))
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                title TEXT,
                provider TEXT,
                model TEXT,
                created_at REAL,
                parent_id TEXT,
                fork_point INTEGER,
                data TEXT
            )"""
        )
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS history_archive (
                session_id TEXT,
                created_at REAL,
                data TEXT
            )"""
        )
        self._conn.commit()

    def _open_pg(self, url: str) -> None:
        try:
            import psycopg  # опциональная зависимость
        except ImportError as e:
            raise RuntimeError(
                "для PostgreSQL нужен драйвер: pip install 'faceup[postgres]'"
            ) from e
        self._pg = psycopg.connect(url)
        self._pg.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                title TEXT,
                provider TEXT,
                model TEXT,
                created_at DOUBLE PRECISION,
                parent_id TEXT,
                fork_point INTEGER,
                data TEXT
            )"""
        )
        self._pg.execute(
            """CREATE TABLE IF NOT EXISTS history_archive (
                session_id TEXT,
                created_at DOUBLE PRECISION,
                data TEXT
            )"""
        )
        self._pg.commit()

    # --- запись --------------------------------------------------------
    def archive(self, session: Session) -> None:
        """Сохранить полную history ДО компакта (без потери деталей)."""
        import json
        import time
        row = (session.session_id, time.time(),
               json.dumps([m.to_dict() for m in session.messages],
                          ensure_ascii=False))
        if self._pg:
            self._pg.execute(
                "INSERT INTO history_archive VALUES (%s,%s,%s)", row)
            self._pg.commit()
        else:
            assert self._conn
            self._conn.execute("INSERT INTO history_archive VALUES (?,?,?)", row)
            self._conn.commit()

    def archived(self, session_id: str) -> list[list[dict]]:
        """Все архивные версии истории сессии (от старой к новой)."""
        q = ("SELECT data FROM history_archive WHERE session_id=? "
             "ORDER BY created_at")
        if self._pg:
            cur = self._pg.execute(q.replace("?", "%s"), (session_id,))
        else:
            assert self._conn
            cur = self._conn.execute(q, (session_id,))
        return [json.loads(r[0]) for r in cur.fetchall()]

    def save(self, session: Session) -> None:
        """Сохранить сессию целиком (json внутри строки)."""
        row = (
            session.session_id, session.title, session.provider, session.model,
            session.created_at, session.parent_id, session.fork_point,
            json.dumps([m.to_dict() for m in session.messages], ensure_ascii=False),
        )
        if self._pg:
            self._pg.execute(
                """INSERT INTO sessions VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (session_id) DO UPDATE SET
                     title=EXCLUDED.title, data=EXCLUDED.data""",
                row,
            )
            self._pg.commit()
        else:
            assert self._conn
            self._conn.execute(
                """INSERT OR REPLACE INTO sessions
                   VALUES (?,?,?,?,?,?,?,?)""",
                row,
            )
            self._conn.commit()

    # --- чтение --------------------------------------------------------
    def _row_to_session(self, row) -> Session:
        msgs = [Message.from_dict(m) for m in json.loads(row[7] or "[]")]
        return Session(
            session_id=row[0], title=row[1] or "", provider=row[2] or "",
            model=row[3] or "", created_at=row[4], parent_id=row[5] or "",
            fork_point=row[6] if row[6] is not None else -1,
            messages=msgs,
        )

    def list(self, limit: int = 50) -> list[Session]:
        """Последние сессии (для /session и List-session)."""
        q = "SELECT * FROM sessions ORDER BY created_at DESC LIMIT ?"
        if self._pg:
            cur = self._pg.execute(q.replace("?", "%s"), (limit,))
        else:
            assert self._conn
            cur = self._conn.execute(q, (limit,))
        return [self._row_to_session(r) for r in cur.fetchall()]

    def load(self, session_id: str) -> Session | None:
        """Возобновить сессию по id."""
        q = "SELECT * FROM sessions WHERE session_id = ?"
        if self._pg:
            cur = self._pg.execute(q.replace("?", "%s"), (session_id,))
        else:
            assert self._conn
            cur = self._conn.execute(q, (session_id,))
        row = cur.fetchone()
        return self._row_to_session(row) if row else None

    def search(self, query: str, limit: int = 20) -> list[Session]:
        """Поиск по заголовку и тексту сообщений (ILIKE / LIKE)."""
        like = f"%{query}%"
        if self._pg:
            cur = self._pg.execute(
                "SELECT * FROM sessions WHERE title ILIKE %s OR data ILIKE %s "
                "ORDER BY created_at DESC LIMIT %s",
                (like, like, limit),
            )
        else:
            assert self._conn
            cur = self._conn.execute(
                "SELECT * FROM sessions WHERE title LIKE ? OR data LIKE ? "
                "ORDER BY created_at DESC LIMIT ?",
                (like, like, limit),
            )
        return [self._row_to_session(r) for r in cur.fetchall()]

    def delete(self, session_id: str) -> None:
        if self._pg:
            self._pg.execute("DELETE FROM sessions WHERE session_id = %s", (session_id,))
            self._pg.commit()
        else:
            assert self._conn
            self._conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
            self._conn.commit()

    def close(self) -> None:
        if self._conn:
            self._conn.close()
        if self._pg:
            self._pg.close()