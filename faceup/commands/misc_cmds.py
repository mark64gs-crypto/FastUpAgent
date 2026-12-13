"""Разные команды: /version, /help, /theme, /language, /think, /plan, /fast, /style."""

from __future__ import annotations

from typing import TYPE_CHECKING

import faceup
from faceup.tui import i18n

if TYPE_CHECKING:
    from faceup.tui.app import AppContext


def cmd_version(ctx: "AppContext") -> str:
    """/version — текущая версия."""
    return f"FaceUpHarness {faceup.__version__} {faceup.__channel__}"


def cmd_help(ctx: "AppContext") -> str:
    """/help — что делает каждая команда."""
    lines = ["Команды:"]
    for c in ctx.registry.all():
        lines.append(f"  {c.name:<18} {c.description}")
    lines.append("")
    lines.append("Tab — уровень: fast / risk / safe")
    lines.append("Esc×2 — остановить задачу агента · Ctrl+Q — выход")
    lines.append("")
    lines.append(faceup.DISCLAIMER)
    return "\n".join(lines)


def cmd_theme(ctx: "AppContext") -> str | None:
    """/theme — выбор темы (TUI)."""
    ctx.open_theme_picker()
    return None


def cmd_language(ctx: "AppContext") -> str | None:
    """/language — выбор языка: русский / español / English (TUI)."""
    ctx.open_language_picker()
    return None


def cmd_think(ctx: "AppContext") -> str | None:
    """/think — выбор режима размышления (TUI)."""
    ctx.open_think_picker()
    return None


def cmd_plan(ctx: "AppContext") -> str:
    """/plan — переключатель планирования (вопросы, шаблон, риски)."""
    ctx.config.plan_mode = not getattr(ctx.config, "plan_mode", False)
    ctx.config.save()
    if ctx.config.plan_mode:
        return ("PLAN включён: сначала вопросы, шаблон плана и риски; "
                "тулы — только после подтверждения.")
    return "PLAN выключен."


def cmd_fast(ctx: "AppContext") -> str:
    """/fast — режим краткого ответа: да/нет + вероятность + причина."""
    ctx.config.fast_mode = not getattr(ctx.config, "fast_mode", False)
    ctx.config.save()
    if ctx.config.fast_mode:
        return ("FAST включён: ответ — <да|нет> <вероятность 0–100%> "
                "<одно предложение почему>.")
    return "FAST выключен: обычные развёрнутые ответы."


def cmd_exit(ctx: "AppContext") -> str:
    """/exit — выйти из TUI (аналог Ctrl+Q)."""
    ctx.quit = True
    return "Выход из FaceUpHarness…"


def cmd_style(ctx: "AppContext") -> str:
    """/style — если идей нет, агент предлагает дизайн сам."""
    ctx.config.style_mode = not ctx.config.style_mode
    ctx.config.save()
    state = "включён" if ctx.config.style_mode else "выключен"
    return f"Style-режим {state}. Скажи, что дизайнить."