"""Тула subagents: параллельные исполнители с проверкой необходимости.

Алгоритм из ТЗ:
  1. Модель спрашивает: "можно ли оптимизировать работу через субагентов?
     Только ответь да/нет".
  2. Если "да" — пинок под зад: анализ задачи, независимые части,
     оценка стоимости параллельного выполнения, проверка конфликтов
     файлов и зависимостей, выбор одиночного/параллельного исполнения.
  3. Если "нет" — исполняем одиночно.
  4. После выполнения — проверка результатов субагентов.
"""

from __future__ import annotations

import concurrent.futures
import json
from dataclasses import dataclass, field


@dataclass
class SubTask:
    """Одна задача субагента."""

    name: str                      # имя агента, например "tester"
    prompt: str                    # что делать
    files: list[str] = field(default_factory=list)  # файлы, с которыми работает
    cost_estimate: int = 0         # оценка стоимости (условные единицы)


@dataclass
class SubPlan:
    """План исполнения: одиночно или параллельно."""

    parallel: bool = False
    tasks: list[SubTask] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)  # найденные конфликты


def should_optimize(answer: str) -> bool:
    """Разбор ответа модели 'да/нет' на оптимизацию через субагентов."""
    a = answer.strip().lower()
    return a.startswith("да") or a.startswith("yes") or a == "y"


def find_conflicts(tasks: list[SubTask]) -> list[str]:
    """Проверка конфликтов: два субагента лезут в один файл."""
    conflicts: list[str] = []
    seen: dict[str, str] = {}
    for t in tasks:
        for f in t.files:
            if f in seen:
                conflicts.append(f"{seen[f]} и {t.name} работают с {f}")
            else:
                seen[f] = t.name
    return conflicts


def build_plan(tasks: list[SubTask]) -> SubPlan:
    """Выбор режима: параллельно, если нет конфликтов файлов
    и суммарная стоимость оправдана."""
    conflicts = find_conflicts(tasks)
    total_cost = sum(t.cost_estimate for t in tasks)
    # параллелим, если конфликтов нет и задач больше одной
    parallel = len(tasks) > 1 and not conflicts and total_cost > 0
    return SubPlan(parallel=parallel, tasks=tasks, conflicts=conflicts)


class SubAgentRunner:
    """Выполнение задач субагентов.

    execute передаёт каждую задачу в callable run_task(prompt) -> str
    (обычно это вызов LLM с отдельным контекстом).
    """

    def __init__(self, run_task, max_workers: int = 4) -> None:
        self.run_task = run_task
        self.max_workers = max_workers

    def execute(self, plan: SubPlan) -> dict[str, str]:
        """Выполнить план, вернуть {name: результат}."""
        if plan.conflicts:
            # при конфликтах — строго последовательно, чтобы не переписать
            # файлы друг друга
            return {t.name: self.run_task(t.prompt) for t in plan.tasks}
        if plan.parallel:
            results: dict[str, str] = {}
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=self.max_workers
            ) as pool:
                futures = {
                    pool.submit(self.run_task, t.prompt): t.name for t in plan.tasks
                }
                for fut in concurrent.futures.as_completed(futures):
                    results[futures[fut]] = fut.result()
            return results
        return {t.name: self.run_task(t.prompt) for t in plan.tasks}

    @staticmethod
    def verify(results: dict[str, str]) -> dict:
        """Проверка результатов субагентов (требование ТЗ):
        пустые/ошибочные ответы помечаем, успехи — нет."""
        report = {}
        for name, res in results.items():
            ok = bool(res.strip()) and not res.lstrip().lower().startswith("error")
            report[name] = {"ok": ok, "length": len(res)}
        return report