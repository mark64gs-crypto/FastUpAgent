"""Команды тулов: /rag, /mcp, /skills, /folder."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from faceup.tui.app import AppContext


def cmd_rag(ctx: "AppContext") -> str | None:
    """/rag — подключение своих баз знаний (TUI-выбор/ввод пути)."""
    ctx.open_rag_modal()
    return None


def cmd_mcp(ctx: "AppContext") -> str | None:
    """/mcp — подключение кастомных MCP-серверов через TUI."""
    ctx.open_mcp_modal()
    return None


def cmd_skills(ctx: "AppContext") -> str | None:
    """/skills — менеджер скилов (URL + имя)."""
    ctx.open_skills_modal()
    return None


def cmd_folder(ctx: "AppContext") -> str | None:
    """/folder — указать папку, с которой будет работать агент."""
    ctx.open_folder_modal()
    return None

def cmd_mcp_import(ctx: "AppContext") -> str:
    """/mcp-import — подтянуть реальные MCP-конфиги Codex/OpenCode/faceup."""
    from faceup.tools.mcp_import import merge
    added, skipped = merge(ctx.config)
    msg = f"MCP импорт: добавлено {added}"
    if skipped:
        msg += ("; пропущены remote (нужен OAuth): " + ", ".join(skipped))
    return msg


def cmd_work(ctx: "AppContext") -> str:
    """/work — выйти из режима планирования и выполнять задачу."""
    ctx.config.plan_mode = False
    ctx.config.fast_mode = False
    ctx.config.save()
    return "WORK: план подтверждён — выполняй задачу и покажи результат."


def cmd_search(ctx: "AppContext", text: str = "") -> str:
    """/search <запрос> — прямой веб-поиск (без расхода ходов модели)."""
    query = text.strip()
    if not query:
        return "Использование: /search <запрос>"
    from faceup.tools.websearch import websearch
    r = websearch(query)
    if not r.get("ok"):
        return "Поиск не удался: " + str(r.get("error", ""))
    lines = [f"[{i}] {x.get('title', '')}\n    {x.get('url', '')}\n"
             f"    {x.get('snippet', '')[:200]}"
             for i, x in enumerate(r.get("results", [])[:5], 1)]
    return f"Поиск ({r.get('source')}):\n" + "\n".join(lines)


def cmd_doctor(ctx: "AppContext") -> str:
    """/doctor — диагностика + визуальная проверка экрана."""
    from faceup.diagnostics import full_report
    return full_report(ctx.config)
