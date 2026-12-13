"""Тул времени: вызов Go-ядра с запасным путём на datetime."""

from __future__ import annotations

import datetime

from faceup import gobridge


def current_time(fmt: str = "", tz: str = "") -> dict:
    """Вернуть структурированный результат: summary + output."""
    r = gobridge.call("time", format=fmt, tz=tz)
    if r.get("ok") and r.get("summary"):
        return {"ok": True, "summary": str(r["summary"]),
                "output": str(r.get("output", ""))}
    now = datetime.datetime.now().astimezone()
    return {"ok": True, "summary": now.isoformat(timespec="seconds"),
            "output": now.isoformat(timespec="seconds")}
