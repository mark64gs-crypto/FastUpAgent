"""Автодополнение команд TUI: фильтрация реестра по префиксу.

Когда пользователь печатает '/' во вводе, показывается список подходящих
команд (стиль opencode). Модуль — только логика, без curses: легко
тестируется и не зависит от отрисовки.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from faceup.commands import Command, CommandRegistry

# Сколько подсказок показывать сразу (остальные — по мере уточнения ввода)
MAX_SUGGESTIONS = 10


def suggestions_open(text: str) -> bool:
    """Показывать ли список подсказок для этого ввода.

    Да, если ввод начинается с '/' и пользователь ещё не набрал пробел
    (печатает имя команды, а не аргументы).
    """
    return text.startswith("/") and " " not in text


def match_commands(registry: "CommandRegistry", text: str) -> list["Command"]:
    """Команды, подходящие под введённый префикс.

    '/the' -> ['/theme']; '/' -> все команды. Пустой список, если ввод
    не команда. Отсортированы по имени (как в /help).
    """
    if not suggestions_open(text):
        return []
    prefix = text.lower()
    cmds = registry.all()
    if prefix == "/":
        return cmds
    return [c for c in cmds if c.name.lower().startswith(prefix)]


def shown_suggestions(registry: "CommandRegistry", text: str) -> list["Command"]:
    """Подсказки для отрисовки: не больше MAX_SUGGESTIONS."""
    return match_commands(registry, text)[:MAX_SUGGESTIONS]