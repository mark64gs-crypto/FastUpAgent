"""Реестр команд TUI: /new, /session, /model, /connect и все остальные.

Каждая команда — отдельная функция с сигнатурой (ctx) -> str|None.
ctx — AppContext из tui/app.py (доступ к конфигу, сессиям, тулам).
Возврат: текст для показа пользователю или None (если модалка сама всё показала).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass
class Command:
    name: str          # '/new'
    description: str   # для /help
    handler: Callable  # (ctx) -> str | None


class CommandRegistry:
    """Хранилище команд: регистрация + поиск + список для /help."""

    def __init__(self) -> None:
        self._commands: dict[str, Command] = {}

    def register(self, name: str, description: str, handler: Callable) -> None:
        self._commands[name] = Command(name, description, handler)

    def get(self, name: str) -> Command | None:
        return self._commands.get(name)

    def all(self) -> list[Command]:
        return sorted(self._commands.values(), key=lambda c: c.name)


def build_registry() -> CommandRegistry:
    """Собрать все команды приложения (импорты здесь, чтобы не было циклов)."""
    from faceup.commands import (
        misc_cmds, provider_cmds, security_cmds, session_cmds, tools_cmds,
    )

    reg = CommandRegistry()
    # сессии
    reg.register("/new", "Новая сессия", session_cmds.cmd_new)
    reg.register("/session", "Выбор сессии (холодное хранилище)", session_cmds.cmd_session)
    reg.register("/fork", "Новая сессия от выбранного сообщения", session_cmds.cmd_fork)
    reg.register("/compact", "Сжатие контекста (резюме истории)", session_cmds.cmd_compact)
    # провайдеры и модели
    reg.register("/connect", "Добавить провайдера", provider_cmds.cmd_connect)
    reg.register("/model", "Выбор модели и провайдера", provider_cmds.cmd_model)
    reg.register("/update-provider", "Обновить провайдера", provider_cmds.cmd_update_provider)
    # тулы и безопасность
    reg.register("/rag", "Подключить свою базу знаний", tools_cmds.cmd_rag)
    reg.register("/mcp", "Подключить кастомный MCP-сервер", tools_cmds.cmd_mcp)
    reg.register("/mcp-import", "Импорт MCP из Codex/OpenCode/faceup",
                 tools_cmds.cmd_mcp_import)
    reg.register("/skills", "Скилы", tools_cmds.cmd_skills)
    reg.register("/folder", "Папка, с которой работает агент", tools_cmds.cmd_folder)
    reg.register("/sudo", "Права администратора", security_cmds.cmd_sudo)
    reg.register("/safe-key", "Ключи, которые модель не видит", security_cmds.cmd_safe_key)
    # разное
    reg.register("/version", "Версия (0.1.1 beta)", misc_cmds.cmd_version)
    reg.register("/help", "Что делает каждая команда", misc_cmds.cmd_help)
    reg.register("/exit", "Выйти из TUI (Ctrl+Q)", misc_cmds.cmd_exit)
    reg.register("/theme", "Выбор темы", misc_cmds.cmd_theme)
    reg.register("/language", "Язык: русский / español / English", misc_cmds.cmd_language)
    reg.register("/think", "Режимы размышления", misc_cmds.cmd_think)
    reg.register("/plan", "PLAN: вопросы, шаблон, риски (вкл/выкл)", misc_cmds.cmd_plan)
    reg.register("/work", "WORK: подтвердить план и выполнять", tools_cmds.cmd_work)
    reg.register("/search", "Поиск в интернете: /search <запрос>", tools_cmds.cmd_search)
    reg.register("/doctor", "Диагностика + vision-проверка экрана",
                 tools_cmds.cmd_doctor)
    reg.register("/fast", "Переключение режима fast (вкл/выкл)", misc_cmds.cmd_fast)
    reg.register("/style", "Дизайн силами агента", misc_cmds.cmd_style)
    return reg