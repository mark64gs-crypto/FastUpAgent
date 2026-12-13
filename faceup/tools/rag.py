"""Простой рабочий RAG по локальным файлам/папкам из /rag.

Без внешних библиотек: индексируем текстовые файлы при каждом запросе
(лимит_FILES), режем на куски, считаем совпадения по словам запроса,
отдаём топ фрагментов. Для небольшой базы этого достаточно и честно.
"""

from __future__ import annotations

import os
import re

MAX_FILES = 200
MAX_FILE_BYTES = 1_000_000
CHUNK = 1200


def collect_files(bases: list[str]) -> list[str]:
    """Развернуть файлы/папки в список текстовых файлов."""
    out: list[str] = []
    for base in bases:
        if os.path.isfile(base):
            out.append(base)
        elif os.path.isdir(base):
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs
                           if d not in (".git", "node_modules", "__pycache__")]
                for name in files:
                    p = os.path.join(root, name)
                    try:
                        if os.path.getsize(p) <= MAX_FILE_BYTES:
                            out.append(p)
                    except OSError:
                        continue
                if len(out) >= MAX_FILES:
                    return out[:MAX_FILES]
    return out[:MAX_FILES]


def search(bases: list[str], query: str, top_k: int = 5) -> dict:
    """Найти фрагменты по словам запроса."""
    if not bases:
        return {"ok": False, "summary": "RAG: баз нет (/rag, n)",
                "output": "", "results": []}
    words = list(set(w for w in re.findall(r"[\wа-яА-Я]{2,}", query.lower())
                     if w not in ("где", "что", "как", "the", "for", "и", "в")))
    results = []
    for path in collect_files(bases):
        try:
            text = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for i in range(0, len(text), CHUNK):
            chunk = text[i:i + CHUNK]
            low = chunk.lower()
            # покрытие запроса + частота: так длинный релевантный кусок
            # не проигрывает короткому с одним совпадением
            hits = sum(low.count(w) for w in words)
            covered = sum(1 for w in words if w in low)
            score = covered * 10 + min(hits, 50)
            if score:
                results.append({"path": path, "chunk": i // CHUNK,
                                "score": score,
                                "snippet": " ".join(chunk.split())[:400]})
    results.sort(key=lambda r: -r["score"])
    results = results[:top_k]
    lines = [f"{r['path']}#{r['chunk']} (score={r['score']}): {r['snippet']}"
             for r in results]
    return {"ok": bool(results),
            "summary": f"RAG: найдено {len(results)} фрагментов",
            "output": "\n".join(lines), "results": results}
