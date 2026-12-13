"""Встроенный редактор + открытие конфигов через внешние редакторы.

FaceUp --config "api" --utils "nvim" — открывает секцию конфига
во внешнем редакторе. Если utils=built-in или внешка не найдена —
используем простой встроенный редактор (построчный ввод).

Секции: api, mcp, ssh-key, list-session, tools.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

from faceup.config import Config

# Внешние редакторы из ТЗ
EXTERNAL_EDITORS = ["nvim", "vim", "vi", "nano", "emacs"]


def _section_data(cfg: Config, name: str) -> dict | list:
    """Данные секции конфига как dict/list для JSON."""
    if name == "api":
        return {n: {"endpoint": p.endpoint, "api_key": p.api_key or "(скрыт)"}
                for n, p in cfg.providers.items()}
    if name == "mcp":
        return cfg.mcp_servers
    if name == "ssh-key":
        return {"file": cfg.ssh_keys_file}
    if name == "list-session":
        # сессии read-only: показываем список
        from faceup.sessions.cold import ColdStorage
        st = ColdStorage.open(cfg.db_url, cfg.path().parent / "faceup.db")
        sessions = st.list(50)
        st.close()
        return [
            {"id": s.session_id, "title": s.title, "model": s.model,
             "messages": len(s.messages)}
            for s in sessions
        ]
    if name == "tools":
        return {
            "safe_mode": cfg.safe_mode,
            "work_folder": cfg.work_folder,
            "rag_bases": cfg.rag_bases,
            "skills": cfg.skills,
            "sudo_enabled": cfg.sudo_enabled,
        }
    raise ValueError(f"неизвестная секция: {name} (api, mcp, ssh-key, "
                     f"list-session, tools)")


def _apply_section(cfg: Config, name: str, data) -> None:
    """Применить отредактированные данные секции обратно в конфиг."""
    if name == "api":
        from faceup.config import ProviderConfig
        cfg.providers = {
            n: ProviderConfig(name=n, endpoint=d.get("endpoint", ""),
                              api_key=d.get("api_key", ""))
            for n, d in data.items() if isinstance(d, dict)
        }
    elif name == "mcp":
        cfg.mcp_servers = data if isinstance(data, dict) else {}
    elif name == "ssh-key":
        cfg.ssh_keys_file = data.get("file", "") if isinstance(data, dict) else ""
    elif name == "tools":
        if isinstance(data, dict):
            cfg.safe_mode = data.get("safe_mode", cfg.safe_mode)
            cfg.work_folder = data.get("work_folder", cfg.work_folder)
            cfg.rag_bases = data.get("rag_bases", cfg.rag_bases)
            cfg.skills = data.get("skills", cfg.skills)
            cfg.sudo_enabled = data.get("sudo_enabled", cfg.sudo_enabled)
    # list-session — только чтение


def _external_edit(data: dict | list, utils: str) -> dict | list | None:
    """Открыть JSON во внешнем редакторе. None — если не вышло."""
    editor = shutil.which(utils)
    if not editor:
        return None
    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        subprocess.run([editor, path], check=False)
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None  # пользователь испортил JSON — не применяем
    finally:
        if os.path.exists(path):
            os.unlink(path)


def _builtin_edit(data: dict | list) -> dict | list:
    """Простейший встроенный редактор: показать JSON, принять новый."""
    print("Текущее содержимое (JSON):")
    print(json.dumps(data, ensure_ascii=False, indent=2))
    print("\nВведите новый JSON (пустая строка — оставить как есть):")
    lines = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line == "":
            break
        lines.append(line)
    if not lines:
        return data
    try:
        return json.loads("\n".join(lines))
    except json.JSONDecodeError as e:
        print(f"Ошибка JSON ({e}) — изменения не применены.")
        return data


def open_config_section(cfg: Config, name: str, utils: str) -> int:
    """Точка входа: открыть секцию конфига в редакторе."""
    try:
        data = _section_data(cfg, name)
    except ValueError as e:
        print(e)
        return 1

    if utils != "built-in":
        result = _external_edit(data, utils)
        if result is None and shutil.which(utils) is None:
            print(f"Редактор '{utils}' не найден — встроенный.")
            result = _builtin_edit(data)
        if result is None:
            return 0
    else:
        result = _builtin_edit(data)

    if result == data:
        print("Без изменений.")
        return 0
    _apply_section(cfg, name, result)
    cfg.save()
    print(f"Секция '{name}' сохранена.")
    return 0