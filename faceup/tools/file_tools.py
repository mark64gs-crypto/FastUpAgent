"""Тулы работы с файлами: запись целиком (логика вынесена из executor)."""

from __future__ import annotations

import os


def write_file(workdir: str, path: str, content: str) -> dict:
    """Записать файл в workdir; родительские каталоги создать.

    Зачем отдельный тул: большие файлы (вёрстка/конфиги) модель гонит
    heredoc-ом через shell — это ломается на кавычках и жрёт токены.
    """
    path = str(path).strip()
    if not path:
        return {"ok": False, "summary": "write_file: не указан path",
                "output": ""}
    if not isinstance(content, str):
        return {"ok": False,
                "summary": "write_file: content должен быть строкой",
                "output": ""}
    full = path if os.path.isabs(path) else os.path.join(workdir, path)
    try:
        parent = os.path.dirname(full)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content)
    except OSError as e:
        return {"ok": False, "summary": f"write_file: {e}", "output": ""}
    return {"ok": True,
            "summary": f"записан {path}: {len(content.encode('utf-8'))} байт",
            "output": ""}


def edit_file(workdir: str, path: str, old: str, new: str,
              replace_all: bool = False) -> dict:
    """Точечная правка существующего файла: old -> new.

    В отличие от write_file, не затирает файл целиком. Если old не найден —
    честно возвращает ошибку, модель может исправить запрос.
    """
    path = str(path).strip()
    if not path or not isinstance(old, str) or not isinstance(new, str):
        return {"ok": False, "summary": "edit_file: нужны path, old, new",
                "output": ""}
    full = path if os.path.isabs(path) else os.path.join(workdir, path)
    try:
        text = open(full, encoding="utf-8").read()
    except OSError as e:
        return {"ok": False, "summary": f"edit_file: {e}", "output": ""}
    if old not in text:
        return {"ok": False, "summary": "edit_file: old не найден в файле",
                "output": ""}
    count = text.count(old)
    result = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    try:
        with open(full, "w", encoding="utf-8") as f:
            f.write(result)
    except OSError as e:
        return {"ok": False, "summary": f"edit_file: {e}", "output": ""}
    return {"ok": True,
            "summary": f"правка {path}: заменено {count if replace_all else 1}",
            "output": ""}
