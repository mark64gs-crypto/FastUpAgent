"""Системные промпты агента.

Зачем нужен отдельный модуль: без системного промпта модель НЕ ЗНАЕТ про
существование тулов и честно отвечает «у меня нет доступа к интернету и
никаких инструментов» (ровно это видно на скриншоте пользователя).
Промпт сообщает модели: кто она, какие тулы есть и как их вызывать
(протокол TOOL: {"tool": ..., "args": ...} из tools/executor.py).

Требования ТЗ (п.1, п.2): промпт компактный (экономия токенов),
без хардкода языка — берётся из конфига.
"""

from __future__ import annotations

from faceup.config import Config

# Языковые варианты короткой инструкции (ru/es/en — как /language).
_LANG_NOTE = {
    "ru": "Отвечай на языке пользователя.",
    "es": "Responde en el idioma del usuario.",
    "en": "Answer in the user's language.",
}

# Описание тулов: имя -> для чего. Формат вызова единый для всех:
# одна строка TOOL: {"tool": "<имя>", "args": {...}} — JSON, без markdown.
_TOOLS = [
    ("terminal", "выполнить команду оболочки (bash/sh/zsh/fish/powershell/cmd): "
                 '{"cmd": "ls -la"}'),
    ("read_file", "читать файл постранично (экономит токены): "
                  '{"path": "файл", "page": 1}'),
    ("edit_file", 'точечная правка существующего файла: '
                  '{"path": "файл", "old": "было", "new": "стало"}'),
    ("write_file", "создать/перезаписать файл ЦЕЛИКОМ (для вёрстки и больших "
                   'файлов — только этот тул, НЕ heredoc): '
                   '{"path": "файл", "content": "..."}'),
    ("rag_search", 'поиск по своим базам знаний (/rag): {"query": "вопрос"}'),
    ("skill_read", 'полный текст скила: {"name": "имя из /skills"}'),
    ("time", 'текущее время/дата: {"format": "RFC3339", "tz": "Europe/Moscow"}'),
    ("websearch", 'поиск в интернете: {"query": "запрос"}'),
    ("playsearch", "открыть страницу и перейти по ссылке (как браузер): "
                   '{"url": "https://...", "click": "текст ссылки"}'),
    ("vision_check", 'диагностика по скриншоту: {"path": "/tmp/screen.jpg"}'),
    ("os", "окна/скрин экрана: "
           '{"action": "list|screen", "path": "/tmp/os.jpg"}'),
    ("list_windows", "список открытых окон рабочего стола: {}"),
    ("screenshot", 'снимок экрана: {"path": "/tmp/faceup_screen.png"}'),
    ("subagents", "делегировать независимые задачи субагентам: "
                  '{"tasks": [{"name": "t1", "prompt": "...", "files": []}]}'),
]


# Режимы размышления /think: короткая инструкция в системный промпт.
THINK_NOTES = {
    "off": "",
    "minimal": "Кратко обдумай задачу, отвечай сразу.",
    "low": "Немного поразмысли перед ответом.",
    "medium": "Обдумай задачу шаг за шагом перед ответом.",
    "high": "Тщательно проверь гипотезы перед ответом.",
    "xhigh": "Проведи глубокий разбор с проверкой альтернатив и рисков.",
}


def think_note(mode: str) -> str:
    """Инструкция для выбранного режима размышления."""
    return THINK_NOTES.get(mode, "")


def system_prompt(config: Config,
                  tools: list[str] | None = None,
                  mcp_tools: dict[str, str] | None = None,
                  skills: list[dict] | None = None) -> str:
    """Системный промпт: роль + тулы + правила вызова.

    tools — необязательный фильтр: в бенчмарках/headless доступен только
    terminal, и модель не должна звать websearch/screenshot, которых там
    нет. Без фильтра перечисляются все тулы (обычный TUI).
    Компактный (каждый тул — одна строка): промпт уезжает в каждый
    запрос, лишние токены здесь лишние (ТЗ п.11).
    """
    selected = [(name, desc) for name, desc in _TOOLS
                if tools is None or name in tools]
    lines = [
        "Ты — агент FaceUpHarness: помогаешь с задачами, умеешь выполнять "
        "действия через тулы и отвечать текстом.",
        _LANG_NOTE.get(config.language, _LANG_NOTE["ru"]),
        "",
        "Доступные тулы (вызов — ОДНОЙ строкой, JSON без markdown):",
    ]
    note = think_note(config.think_mode)
    if note:
        lines.append(note)
    # FAST: короткий ответ «да/нет» с вероятностью (ТЗ /fast).
    if getattr(config, "plan_mode", False):
        lines += ["", "PLAN-режим: сначала задай уточняющие вопросы, предложи "
                  "шаблон/план и перечисли риски. НЕ вызывай тулы и не меняй "
                  "файлы, пока пользователь не подтвердит план."]
    if getattr(config, "fast_mode", False):
        lines += ["", "FAST-режим ответа: выдай ровно:",
                  "  <да|нет> <вероятность 0–100%> <одно предложение почему>",
                  "Никаких списков и пояснений сверх этого формата."]
    if config.style_mode:
        lines.append("Если идей нет — предложи свой дизайн сам, без уточнений.")
    for name, desc in selected:
        lines.append(f'- {name}: {desc}')
    if skills:
        lines.append("  Скилы (полный текст — skill_read):")
        for s in skills:
            lines.append(f"- {s['name']}: {s['preview']}")
    if mcp_tools:
        lines.append("  MCP-инструменты (вызов тот же, TOOL: {...}):")
        for name, desc in mcp_tools.items():
            lines.append(f"- {name}: {desc or 'MCP tool'}")
    lines += [
        "",
        "Правила:",
        '- вызов тула: TOOL: {"tool": "<имя>", "args": {...}} — ровно одна '
        "строка, без пояснений вокруг;",
        "- новые файлы — write_file; существующие прави через edit_file "
        "(old/new), не затирай целиком; не heredoc/echo в terminal;",
        "- после результата тула продолжай: либо следующий тул, либо "
        "финальный ответ;",
        "- не проси доступа к интернету/файлам — у тебя ЕСТЬ эти тулы;",
        "- если тул не нужен — отвечай текстом без TOOL:.",
        "Ищи современную информацию powershell/sh/bash/cmd с помощью команд можешь через date/get-date",
    ]
    return "\n".join(lines)