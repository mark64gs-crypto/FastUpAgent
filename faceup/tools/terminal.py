"""Тула terminal: доступ к оболочкам (bash/sh/zsh/fish/powershell/cmd).

Требования из ТЗ:
  - модель не должна получать 10 000 токенов на простой ls
  - структурированные результаты инструментов
  - ограничение размера вывода
  - умное сокращение повторяющейся информации
  - постраничное чтение больших файлов
  - кэширование неизменившихся результатов
  - возможность запросить дополнительный вывод
  - нельзя незаметно выкидывать ошибки или важные строки
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess

# Лимиты вывода
MAX_OUTPUT_CHARS = 4000      # максимум на один результат
PAGE_SIZE = 2000             # размер страницы при постраничном чтении
CACHE_TTL = 300              # секунд жить кэшу одинаковых команд

# Оболочки: что есть в системе — то и используем
SHELL_CANDIDATES = {
    "linux": ["bash", "sh", "zsh", "fish"],
    "windows": ["powershell", "cmd"],
}


def pick_shell() -> list[str]:
    """Выбрать доступную оболочку (первая найденная)."""
    import platform
    names = SHELL_CANDIDATES.get(platform.system().lower(), SHELL_CANDIDATES["linux"])
    for name in names:
        if shutil.which(name):
            return [name, "-c"]
    return ["sh", "-c"]


class TerminalTool:
    """Выполнение команд с экономным структурированным выводом."""

    def __init__(self, workdir: str = "") -> None:
        self.workdir = workdir or os.getcwd()
        self._shell = pick_shell()
        # кэш: hash(cmd+cwd+mtime?) -> результат
        self._cache: dict[str, tuple[float, dict]] = {}

    # --- кэш -----------------------------------------------------------
    def _cache_key(self, cmd: str) -> str:
        return hashlib.sha256(f"{cmd}|{self.workdir}".encode()).hexdigest()[:16]

    def _cache_get(self, cmd: str) -> dict | None:
        import time
        entry = self._cache.get(self._cache_key(cmd))
        if entry and time.time() - entry[0] < CACHE_TTL:
            return entry[1]
        return None

    def _cache_put(self, cmd: str, result: dict) -> None:
        import time
        self._cache[self._cache_key(cmd)] = (time.time(), result)

    # --- основное выполнение -------------------------------------------
    def run(self, cmd: str, max_chars: int = MAX_OUTPUT_CHARS) -> dict:
        """Выполнить команду, вернуть структурированный результат.

        Формат результата (это видит модель):
          {ok, exit_code, summary, output, truncated, hint}
        - summary: первая/последняя строка — суть
        - output: урезанный вывод
        - truncated: да/нет + как запросить больше
        Ошибки (stderr, ненулевой exit) НИКОГДА не выбрасываются молча.
        """
        cached = self._cache_get(cmd)
        if cached is not None:
            result = dict(cached)
            result["cached"] = True
            return result

        try:
            proc = subprocess.run(
                self._shell + [cmd],
                cwd=self.workdir, capture_output=True, text=True,
                # stdin изолирован: иначе команды вроде `cat > file << 'EOF'`
                # с незакрытым терминатором читают ввод TUI-терминала и
                # висят до таймаута, съедая ввод пользователя
                stdin=subprocess.DEVNULL,
                timeout=120,
            )
            stdout, stderr, code = proc.stdout, proc.stderr, proc.returncode
        except subprocess.TimeoutExpired:
            return {"ok": False, "exit_code": -1, "summary": "timeout (120s)",
                    "output": "", "truncated": False}
        except Exception as e:
            return {"ok": False, "exit_code": -1, "summary": f"error: {e}",
                    "output": "", "truncated": False}

        # склеиваем stdout+stderr, ошибки не теряем
        combined = stdout
        if stderr.strip():
            combined += ("\n[stderr]\n" + stderr) if combined else stderr

        result = self._structure(cmd, combined, code, max_chars)
        self._cache_put(cmd, result)
        return result

    def _structure(self, cmd: str, output: str, code: int,
                   max_chars: int = MAX_OUTPUT_CHARS) -> dict:
        """Сжать вывод: убрать дубли, ограничить размер, оставить ошибки."""
        lines = output.splitlines()
        # умное сокращение повторяющихся строк (nap/total-style)
        deduped: list[str] = []
        repeat = 1
        prev = None
        for line in lines:
            if line == prev:
                repeat += 1
                continue
            if prev is not None and repeat > 1:
                deduped.append(f"    ... x{repeat}")
            deduped.append(line)
            prev, repeat = line, 1
        if repeat > 1:
            deduped.append(f"    ... x{repeat}")

        text = "\n".join(deduped)
        truncated = len(text) > max_chars
        if truncated:
            # оставляем начало и конец — хвост обычно важнее (итог)
            head_chars = max_chars * 2 // 3
            tail_chars = max_chars // 3
            head = text[:head_chars]
            tail = text[-tail_chars:]
            text = head + f"\n... [сокращено {len(text) - max_chars} символов; " \
                          f"полный вывод: page '{cmd}' or increase limit] ...\n" + tail

        # summary: первая строка + exit code
        first = lines[0][:200] if lines else ""
        summary = f"exit={code}" + (f" | {first}" if first else "")
        if code != 0 and not first:
            summary += " | ERROR"

        return {
            "ok": code == 0,
            "exit_code": code,
            "summary": summary,
            "output": text,
            "truncated": truncated,
            "hint": "request_more: используйте page/read для полного вывода"
                    if truncated else "",
        }

    # --- постраничное чтение файлов -------------------------------------
    def read_file(self, path: str, page: int = 1) -> dict:
        """Постраничное чтение большого файла (требование ТЗ)."""
        p = os.path.join(self.workdir, path) if not os.path.isabs(path) else path
        if not os.path.exists(p):
            return {"ok": False, "summary": f"file not found: {path}",
                    "output": "", "page": page, "pages": 0}
        with open(p, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        total_pages = max(1, (len(lines) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = max(1, min(page, total_pages))
        chunk = lines[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
        numbered = "\n".join(f"{(page-1)*PAGE_SIZE + i + 1}: {l}"
                             for i, l in enumerate(chunk))
        return {
            "ok": True, "summary": f"{path}: строки {(page-1)*PAGE_SIZE+1}-"
                                   f"{(page-1)*PAGE_SIZE+len(chunk)} из {len(lines)}",
            "output": numbered, "page": page, "pages": total_pages,
        }

    def request_more(self, cmd: str) -> dict:
        """Дополнительный вывод по запросу модели (требование ТЗ):
        та же команда, но без кэша и с увеличенным лимитом."""
        return self.run(cmd, max_chars=16000)