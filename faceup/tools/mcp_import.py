"""Импорт реальных MCP-конфигов в faceup.json.

Источники:
  ~/.codex/config.toml      → [mcp_servers.<name>] command/args/env
  ~/.config/opencode/opencode.json → mcp.<name> (только stdio; remote/VPN — пропуск)
  faceup.json               → mcp_servers (чиним голые npm-пакеты → npx -y)
"""

from __future__ import annotations

import json
import shlex
import tomllib
from pathlib import Path


def npm_command(cmd: str) -> str:
    """Голый npm-пакет (@scope/pkg) → исполняемая команда npx -y."""
    v = cmd.strip()
    if not v:
        return v
    if v.startswith(("npx ", "pnpm ", "node ", "python", "uvx ", "/")) \
            or " " in v:
        return v
    cmd = "npx -y " + v
    # filesystem-сервер требует разрешённый каталог, иначе сразу выходит
    if "server-filesystem" in v and " " not in v[len("@modelcontextprotocol/server-filesystem"):]:
        cmd += " /home/user"
    return cmd


def from_codex(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for name, info in (data.get("mcp_servers") or {}).items():
        cmd = str(info.get("command", "")).strip()
        if not cmd:
            continue
        parts = [cmd] + [str(a) for a in (info.get("args") or [])]
        env = info.get("env") or {}
        prefix = " ".join(f"{k}={shlex.quote(str(v))}"
                          for k, v in env.items())
        out[name] = {"command": (prefix + " " if prefix else "")
                     + shlex.join(parts), "enabled": True}
    return out


def from_opencode(path: Path) -> dict[str, dict]:
    """Только локальные stdio-серверы; remote требует OAuth — не берём."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for name, info in (data.get("mcp") or {}).items():
        if not isinstance(info, dict) or info.get("type") == "remote":
            continue
        cmd = str(info.get("command") or "").strip()
        if not cmd:
            continue
        args = [str(a) for a in (info.get("args") or [])]
        out[name] = {"command": shlex.join([cmd] + args),
                     "enabled": bool(info.get("enabled", True))}
    return out


def from_faceup(config) -> dict[str, dict]:
    out = {}
    for name, info in (config.mcp_servers or {}).items():
        cmd = str((info or {}).get("command")
                  or (info or {}).get("url") or "").strip()
        if cmd:
            out[name] = {"url": (info or {}).get("url", ""),
                         "command": npm_command(cmd),
                         "enabled": bool((info or {}).get("enabled", True))}
    return out


def merge(config, home: Path | None = None) -> tuple[int, list[str]]:
    """Добавить недостающие серверы; вернуть (count, пропущенные remote)."""
    home = home or Path.home()
    found: dict[str, dict] = {}
    found.update(from_codex(home / ".codex" / "config.toml"))
    found.update(from_opencode(home / ".config" / "opencode" / "opencode.json"))
    found.update(from_faceup(config))
    skipped = []
    op = home / ".config" / "opencode" / "opencode.json"
    if op.exists():
        try:
            data = json.loads(op.read_text(encoding="utf-8"))
            skipped = [n for n, i in (data.get("mcp") or {}).items()
                       if isinstance(i, dict) and i.get("type") == "remote"]
        except (OSError, ValueError):
            pass
    added = 0
    for name, info in found.items():
        if name not in config.mcp_servers:
            config.mcp_servers[name] = dict(info)
            added += 1
    # починить уже существующие записи: голый npm-пакет -> npx -y
    for name, info in found.items():
        if name in config.mcp_servers:
            config.mcp_servers[name]["command"] = npm_command(
                str(info.get("command", "")))
    config.save()
    return added, skipped
