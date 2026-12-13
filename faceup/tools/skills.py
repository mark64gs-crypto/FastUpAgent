"""Загрузка скилов из /skills: локальный путь или URL SKILL.md.

Скил — это markdown-инструкция. Короткое описание уходит в системный
промпт, полный текст модель читает тулом skill_read — экономит токены.
Кэш: ~/.cache/faceup/skills/<name>.md.
"""

from __future__ import annotations

import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

CACHE = Path.home() / ".cache" / "faceup" / "skills"
MAX_PROMPT = 500
MAX_FULL = 12000


def _normalize(items) -> list[dict]:
    out = []
    for item in items or []:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            source = str(item.get("url") or item.get("path") or "").strip()
        else:
            source = str(item).strip()
            name = ""
        if not source:
            continue
        out.append({"name": name or source, "source": source})
    return out


def _raw_url(url: str) -> str:
    """GitHub blob -> raw, остальное как есть."""
    parts = urllib.parse.urlsplit(url)
    if parts.netloc.endswith("github.com"):
        path = parts.path.replace("/blob/", "/raw/")
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc,
                                        path, parts.query, parts.fragment))
    return url


def _fetch(source: str) -> str:
    p = Path(source).expanduser()
    if p.exists():
        if p.is_dir():
            p = p / "SKILL.md"
        return p.read_text(encoding="utf-8", errors="replace")
    url = _raw_url(source)
    req = urllib.request.Request(url,
                                 headers={"User-Agent": "FaceUpHarness/0.1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", "replace")


def skill_text(item: dict) -> str:
    """Текст скила с кэшем на диске."""
    name = item["name"]
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", name)[:80]
    cache = CACHE / f"{safe}.md"
    if cache.exists():
        return cache.read_text(encoding="utf-8", errors="replace")
    try:
        text = _fetch(item["source"])[:MAX_FULL]
    except Exception as e:
        text = f"[не удалось загрузить скил {name}: {e}]"
    CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_text(text, encoding="utf-8")
    return text


def load(items) -> list[dict]:
    """Список скилов {name, source, preview} для системного промпта."""
    out = []
    for item in _normalize(items):
        text = skill_text(item)
        clean = re.sub(r"^---.*?---", "", text, flags=re.S).strip()
        out.append({"name": item["name"], "source": item["source"],
                    "preview": " ".join(clean.split())[:MAX_PROMPT]})
    return out


def read(items, name: str) -> dict:
    """Полный текст скила по имени."""
    for item in _normalize(items):
        if item["name"] == name or item["source"] == name:
            return {"ok": True, "summary": f"скил {item['name']}",
                    "output": skill_text(item)[:MAX_FULL]}
    return {"ok": False, "summary": f"скил не найден: {name}", "output": ""}


def clear_cache() -> None:
    if CACHE.exists():
        for f in CACHE.glob("*.md"):
            f.unlink()
