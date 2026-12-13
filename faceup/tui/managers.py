"""Менеджеры RAG / MCP / skills в стиле opencode.

Одинаковые клавиши: d — удалить, r — переименовать, n — новый,
a — добавить (только RAG/skills), Enter — выбрать, стрелки — навигация.
Каждый менеджер — отдельная функция; общий цикл вынесен в _manage().
"""

from __future__ import annotations

from typing import Callable

from faceup.tui import modals

HINT = ["d — delete", "r — rename", "n — new", "a — add",
        "enter — выбрать", "↑↓ — выбрать", "q — выход"]
HINT_MCP = ["d — delete", "r — rename", "n — new",
            "e — enable/disable", "enter — выбрать", "↑↓ — выбрать",
            "q — выход"]


def default_name(value: str) -> str:
    """Имя по умолчанию из URL/пути (последний сегмент, без .git)."""
    text = value.strip().rstrip("/")
    if not text:
        return ""
    if text.startswith("@") and "/" in text:
        text = text.replace("/", "-")
    name = text.split("/")[-1]
    if name.endswith(".git"):
        name = name[:-4]
    return name


def _manage(stdscr, title: str, get_items: Callable[[], list[str]],
            theme: str, lang: str, keys: list[str],
            on_delete: Callable[[int], None],
            on_rename: Callable[[int], None],
            on_new: Callable[[], None],
            on_add: Callable[[], None] | None = None,
            on_toggle: Callable[[int], None] | None = None,
            hint: list[str] | None = None,
            on_enter: Callable[[int], None] | None = None) -> None:
    """Цикл менеджера до выхода (q/Esc)."""
    while True:
        items = get_items()  # обновляем после каждой операции
        result = modals.action_menu(stdscr, title, items or ["(пусто — n/new)"],
                                    hint or HINT, keys, theme)
        if result is None:
            return
        idx, action = result
        if action == "enter":
            if on_enter is not None and items and idx < len(items):
                on_enter(idx)
                continue
            if items and idx < len(items):
                return
            continue
        if action == "d" and items and idx < len(items):
            on_delete(idx)
        elif action == "r" and items and idx < len(items):
            on_rename(idx)
        elif action == "n":
            on_new()
        elif action == "a" and on_add is not None:
            on_add()
        elif action == "e" and on_toggle is not None and items and idx < len(items):
            on_toggle(idx)


def rag_manager(stdscr, config, theme: str, lang: str) -> None:
    """RAG: список файлов/папок, add path, delete, rename."""
    def refresh():
        return list(config.rag_bases)

    def on_delete(i):
        config.rag_bases.pop(i)
        config.save()

    def on_rename(i):
        new = modals.ask_line(stdscr, "Новый путь", theme)
        if new:
            config.rag_bases[i] = new
            config.save()

    def on_new():
        path = modals.ask_line(stdscr, "Путь к базе (файл/папка)", theme)
        if path:
            config.rag_bases.append(path)
            config.save()

    _manage(stdscr, "RAG — базы знаний", refresh, theme, lang,
            ["d", "r", "n", "a"], on_delete, on_rename, on_new, on_new)


def mcp_manager(stdscr, config, theme: str, lang: str) -> None:
    """MCP: имя + URL/команда npm/pnpm; delete, rename, new."""
    def refresh():
        out = []
        for name, info in sorted(config.mcp_servers.items()):
            target = info.get("url") or info.get("command") or ""
            state = "on" if info.get("enabled", True) else "off"
            out.append(f"[{state}] {name}: {target}")
        return out

    names = sorted(config.mcp_servers)

    def on_delete(i):
        if i < len(names):
            config.mcp_servers.pop(names[i], None)
            config.save()

    def on_rename(i):
        if i >= len(names):
            return
        new = modals.ask_line(stdscr, "Новое имя", theme)
        if not new:
            return
        old = names[i]
        config.mcp_servers[new] = config.mcp_servers.pop(old)
        config.save()

    def on_toggle(i):
        if i >= len(names):
            return
        info = config.mcp_servers[names[i]]
        info["enabled"] = not info.get("enabled", True)
        config.save()

    def on_new():
        url = modals.ask_line(stdscr, "MCP URL (npm/pnpm)", theme)
        if not url:
            return
        suggested = default_name(url)
        name = modals.ask_line(stdscr,
                               f"Имя (enter: {suggested})", theme) or suggested
        # npm/pnpm-пакет запускаем через npx; уже готовую команду не трогаем
        v = url.strip()
        if v.startswith(("npx ", "pnpm ", "node ", "python", "uvx ")) \
                or " " in v:
            command = v
        else:
            command = "npx -y " + v
        config.mcp_servers[name] = {"url": url, "command": command,
                                    "enabled": True}
        config.save()

    _manage(stdscr, "MCP — серверы", refresh, theme, lang,
            ["d", "r", "n", "e"], on_delete, on_rename, on_new,
            on_toggle=on_toggle, hint=HINT_MCP, on_enter=on_toggle)


def skills_manager(stdscr, config, theme: str, lang: str) -> None:
    """Skills: URL + имя (по умолчанию — из URL); a/d/r/n."""
    def norm():
        out = []
        for s in config.skills:
            if isinstance(s, dict):
                out.append({"name": s.get("name", ""), "url": s.get("url", "")})
            else:
                out.append({"name": str(s), "url": ""})
        return out

    skills = norm()

    def save():
        config.skills = skills
        config.save()

    def labels():
        return [f"{s['name']}: {s['url']}" if s["url"] else s["name"]
                for s in skills]

    def on_delete(i):
        if i < len(skills):
            skills.pop(i)
            save()

    def on_rename(i):
        if i < len(skills):
            new = modals.ask_line(stdscr, "Новое имя", theme)
            if new:
                skills[i]["name"] = new
                save()

    def add_skill():
        url = modals.ask_line(stdscr, "Skill URL", theme)
        if not url:
            return
        suggested = default_name(url)
        name = modals.ask_line(stdscr,
                               f"Имя (enter: {suggested})", theme) or suggested
        skills.append({"name": name, "url": url})
        save()

    _manage(stdscr, "Skills", labels, theme, lang,
            ["d", "r", "n", "a"], on_delete, on_rename, add_skill, add_skill)


HINT_KEYS = ["d — delete", "r — rename", "n — new", "a — add key",
             "enter — выбрать", "↑↓ — выбрать", "q — выход"]


def _load_keys(path: str) -> dict:
    from pathlib import Path
    p = Path(path).expanduser()
    if not p.exists():
        return {}
    try:
        data = __import__("json").loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_keys(path: str, data: dict) -> None:
    from pathlib import Path
    import json
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                 encoding="utf-8")


def safe_key_manager(stdscr, config, theme: str, lang: str) -> None:
    """Менеджер safe-key: список id (без самих секретов), d/r/n/a."""
    path = str(config.ssh_keys_file or "")
    if not path:
        path = modals.ask_line(stdscr, "JSON-файл с ключами", theme) or ""
        if not path:
            return
        config.ssh_keys_file = path
        config.save()
    keys = _load_keys(path)

    def names():
        return sorted(keys)

    def on_delete(i):
        ns = names()
        if i < len(ns):
            keys.pop(ns[i], None)
            _save_keys(path, keys)

    def on_rename(i):
        ns = names()
        if i >= len(ns):
            return
        new = modals.ask_line(stdscr, "Новое имя ключа", theme)
        if not new:
            return
        keys[new] = keys.pop(ns[i])
        _save_keys(path, keys)

    def new_file():
        p = modals.ask_line(stdscr, "JSON-файл с ключами", theme)
        if p:
            config.ssh_keys_file = p
            config.save()
            keys.clear()
            keys.update(_load_keys(p))

    def add_key():
        kid = modals.ask_line(stdscr, "Имя ключа", theme)
        if not kid:
            return
        secret = modals.ask_line(stdscr, f"Секрет для {kid}", theme,
                                 secret=True)
        if secret is None:
            return
        keys[kid] = secret
        _save_keys(path, keys)

    _manage(stdscr, "safe-key — ключи", names, theme, lang,
            ["d", "r", "n", "a"], on_delete, on_rename, new_file,
            on_add=add_key, hint=HINT_KEYS)
