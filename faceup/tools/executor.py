"""Исполнение тулов агентом: terminal, subagents, websearch, os.

Протокол: если ответ модели начинается с `TOOL:` — дальше идёт JSON
вида {"tool": "terminal", "args": {"cmd": "ls"}}. Исполнитель выполняет
тул, результат добавляется в историю как tool-сообщение (структурированный,
экономный), и агент получает ещё один ход. Лимит итераций — чтобы
агент не зацикливался.

sudo-гейт: перед выполнением terminal-команды спрашивает разрешение
согласно уровню (fast/risk/safe) — см. security.SudoGate.
"""

from __future__ import annotations

import json
import os
import re
from typing import Callable

from faceup.tools.mcp import MCPManager
from faceup.tools.os_tool import list_windows, os_tool, screenshot
from faceup.tools import skills as skills_mod
from faceup.tools.rag import search as rag_search_impl
from faceup.tools.subagents import SubAgentRunner, SubTask, build_plan
from faceup.tools.file_tools import (edit_file as edit_file_impl,
                                     write_file as write_file_impl)
from faceup.tools.terminal import TerminalTool
from faceup.tools.time_tool import current_time
from faceup.tools.websearch import playsearch, websearch

TOOL_PREFIX = "TOOL:"
MAX_TOOL_ROUNDS = 5  # максимум ходов с тулами за один запрос

# XML-формат вызова тула (Qwen/DeepSeek-шаблоны, пробелы внутри тегов):
#   < tool_call>< function=terminal>< parameter=cmd>ls< /parameter>< /function>< /tool_call>
_XML_CALL_RE = re.compile(
    r"<\s*tool_call\s*>\s*<\s*function\s*=\s*([\w-]+)\s*>(.*?)<\s*/\s*function\s*>\s*<\s*/\s*tool_call\s*>",
    re.S | re.IGNORECASE)
_XML_PARAM_RE = re.compile(
    r"<\s*parameter\s*=\s*([\w-]+)\s*>(.*?)<\s*/\s*parameter\s*>", re.S)


def _parse_xml_tool_call(text: str) -> dict | None:
    """Вытащить вызов тула из XML-формата (< tool_call>< function=...>).

    Локальные модели в промптах Qwen/DeepSeek иногда игнорируют наш
    TOOL:-протокол и возвращаются к нативному XML. Чтобы не терять ход,
    парсим оба формата: {"tool": name, "args": {param: value}}.
    """
    m = _XML_CALL_RE.search(text)
    if not m:
        return None
    name = m.group(1).strip()
    body = m.group(2)
    args: dict = {}
    for pm in _XML_PARAM_RE.finditer(body):
        key = pm.group(1).strip()
        val = pm.group(2).strip()
        # параметр-объект: пробуем JSON, иначе строка
        if val.startswith("{") or val.startswith("["):
            try:
                val = json.loads(val)
            except json.JSONDecodeError:
                pass
        args[key] = val
    if not args and body.strip():
        # < function=terminal> просто команда без параметров
        args = {"cmd": body.strip()}
    return {"tool": name, "args": args}


def parse_tool_call(text: str) -> dict | None:
    """Вытащить вызов тула из ответа модели.

    Ожидаемый формат: TOOL: {"tool": "...", "args": {...}}
    Возвращает None, если это не вызов тула.
    """
    text = text.strip()
    # Qwen/DeepSeek-шаблоны добавляют перед ответом <think>...</think>
    # (иногда пустой). Это обёртка рассуждений, а не часть команды.
    text = re.sub(r"^\s*<think\b[^>]*>.*?</think\s*>\s*", "", text,
                  flags=re.S | re.IGNORECASE).strip()
    # XML-формат нативных тул-вызовов: модель может игнорировать TOOL:-протокол
    call = _parse_xml_tool_call(text)
    if call is not None:
        return call
    if not text.startswith(TOOL_PREFIX):
        # На случай незакрытого <think>: команда всё равно должна найтись.
        idx = text.find(TOOL_PREFIX)
        if idx < 0:
            # «Голый» JSON-вызов без префикса: модель иногда забывает TOOL:
            if text.startswith("{") and '"tool"' in text[:200]:
                try:
                    data, _end = json.JSONDecoder().raw_decode(text)
                except json.JSONDecodeError:
                    return None
                if isinstance(data, dict) and "tool" in data:
                    return data
            return None
        # Модель могла написать прозу («Сейчас создам файлы.») перед вызовом
        # или оставить незакрытый < think>: берём всё от первого TOOL:.
        text = text[idx:]
    if not text.startswith(TOOL_PREFIX):
        return None
    payload = text[len(TOOL_PREFIX):].strip()
    # вырезаем возможный markdown-код-блок
    payload = re.sub(r"^```(?:json)?\s*|\s*```$", "", payload, flags=re.M).strip()
    # raw_decode: берём первый JSON-объект и игнорируем хвост после него.
    # Малые модели часто добавляют пояснение после вызова — это не повод
    # терять команду (JSON всё равно должен быть корректным).
    start = payload.find("{")
    if start < 0:
        return None
    try:
        data, _end = json.JSONDecoder().raw_decode(payload[start:])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or "tool" not in data:
        return None
    return data


def format_tool_result(result: dict, max_chars: int = 8000) -> str:
    """Результат тула для следующего хода модели: summary + полный output.

    Раньше модели уходил только summary (первая строка и exit code) —
    агент не видел вывода команд и не мог исправить ошибку. Здесь отдаём
    и output (он уже урезан исполнителем), с жёстким лимитом на всякий
    случай: один tool-результат не должен съесть весь контекст.
    """
    summary = str(result.get("summary") or "").strip()
    output = str(result.get("output") or "").strip()
    text = f"[tool result] {summary}"
    if output:
        text += f"\n{output}"
    return text[:max_chars]


class ToolExecutor:
    """Выполнение тулов по вызову модели.

    approve — callback (cmd) -> bool: разрешение на выполнение
    (подключается к SudoGate и уровню fast/risk/safe).
    """

    def __init__(self, terminal: TerminalTool, approve: Callable[[str], bool],
                 run_llm: Callable[[str], str] | None = None,
                 rag_bases: list[str] | None = None,
                 mcp: MCPManager | None = None,
                 skills: list | None = None) -> None:
        self.terminal = terminal
        self.approve = approve
        self.run_llm = run_llm  # для субагентов: вызов LLM с промптом
        self.rag_bases = rag_bases or []
        self.mcp = mcp
        self.skills = skills or []

    def execute(self, call: dict) -> dict:
        """Выполнить один вызов тула, вернуть структурированный результат.

        Порядок: сначала встроенные тулы (terminal, read_file, websearch,
        playsearch, list_windows, screenshot, subagents), затем тулы из
        реестра компонентов (registry.get_tool) — так кастомный тул
        зарегистрированный через register_tool() работает наравне.
        """
        tool = call.get("tool", "")
        args = call.get("args", {}) or {}
        if tool in ("terminal", "shell"):
            cmd = args.get("cmd", "")
            if not self.approve(cmd):
                return {"ok": False, "summary": "отклонено пользователем",
                        "output": ""}
            return self.terminal.run(cmd)
        if tool == "read_file":
            return self.terminal.read_file(args.get("path", ""),
                                           int(args.get("page", 1)))
        if tool == "edit_file":
            return edit_file_impl(self.terminal.workdir,
                                  args.get("path", ""),
                                  args.get("old", ""), args.get("new", ""),
                                  bool(args.get("replace_all", False)))
        if tool == "write_file":
            return write_file_impl(self.terminal.workdir,
                                   args.get("path", ""),
                                   args.get("content", ""))
        if tool == "skill_read":
            return skills_mod.read(self.skills,
                                   str(args.get("name", "")))
        if tool == "rag_search":
            return rag_search_impl(self.rag_bases,
                                   str(args.get("query", "")))
        if tool == "vision_check":
            from faceup.diagnostics import vision_check
            return vision_check(str(args.get("path", "")))
        if tool == "time":
            return current_time(str(args.get("format", "")),
                                str(args.get("tz", "")))
        if tool == "websearch":
            return websearch(args.get("query", ""))
        if tool == "playsearch":
            return playsearch(args.get("url", ""),
                              click=str(args.get("click", "")))
        if tool == "os":
            return os_tool(args)
        if tool == "list_windows":
            return list_windows()
        if tool == "screenshot":
            return screenshot(args.get("path", "/tmp/faceup_screen.png"))
        if tool == "subagents":
            return self._run_subagents(args)
        # MCP-инструменты: mcp__<server>__<tool>
        if self.mcp is not None:
            result = self.mcp.call(tool, args)
            if result is not None:
                return result
        # кастомные тулы из реестра компонентов (register_tool)
        from faceup import registry
        handler = registry.get_tool(tool)
        if handler is not None:
            try:
                return handler(args)
            except Exception as e:
                return {"ok": False, "summary": f"ошибка тула {tool}: {e}",
                        "output": ""}
        return {"ok": False, "summary": f"неизвестный тул: {tool}", "output": ""}

    def _run_subagents(self, args: dict) -> dict:
        """Субагенты: список задач {name, prompt, files}."""
        if self.run_llm is None:
            return {"ok": False, "summary": "субагенты недоступны (нет LLM)",
                    "output": ""}
        tasks = [
            SubTask(name=t.get("name", f"t{i}"), prompt=t.get("prompt", ""),
                    files=t.get("files", []),
                    # без ненулевой оценки build_plan всегда выбирал бы
                    # последовательный режим — параллелизм не включался
                    cost_estimate=int(t.get("cost_estimate", 1)))
            for i, t in enumerate(args.get("tasks", []))
        ]
        if not tasks:
            return {"ok": False, "summary": "нет задач", "output": ""}
        plan = build_plan(tasks)
        runner = SubAgentRunner(run_task=self.run_llm)
        results = runner.execute(plan)
        report = runner.verify(results)
        return {
            "ok": all(r["ok"] for r in report.values()),
            "summary": f"субагентов: {len(results)}, режим: "
                       f"{'параллельно' if plan.parallel else 'последовательно'}",
            "output": json.dumps(
                {"results": results, "report": report,
                 "conflicts": plan.conflicts}, ensure_ascii=False)[:4000],
        }