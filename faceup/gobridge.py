"""Мост к Go-ядру: один долгоживущий процесс, JSON-строки по stdin/stdout.

Go отвечает за безопасность (safe-key, sudo), ядро-утилиты (компакт,
оценка токенов) и нативные тулы (time, terminal). Python — только TUI,
сессии и провайдеры (OpenAI-совместимый клиент).
"""

from __future__ import annotations

import json
import os
import select
import subprocess
import threading
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_GO_DIR = _ROOT / "go" / "faceup-tools"
_BINARY = _GO_DIR / "faceup-tools"

_lock = threading.RLock()
_proc: subprocess.Popen | None = None
_seq = 0
_failed = False


def binary() -> Path:
    """Собрать бинарник при первом использовании, если его ещё нет."""
    if not _BINARY.exists():
        subprocess.run(["go", "build", "-o", str(_BINARY), "."],
                       cwd=str(_GO_DIR), check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return _BINARY


def available() -> bool:
    global _failed
    if _failed:
        return False
    try:
        binary()
        return True
    except (OSError, subprocess.SubprocessError):
        _failed = True
        return False


def _start() -> subprocess.Popen:
    return subprocess.Popen(
        [str(binary())], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, bufsize=1)


def call(tool: str, **args) -> dict:
    """Синхронный вызов Go. Возвращает dict; при сбое — {"ok": False}."""
    global _proc, _seq, _failed
    if not available():
        return {"ok": False, "error": "go bridge недоступен"}
    with _lock:
        if _proc is None or _proc.poll() is not None:
            _proc = _start()
        _seq += 1
        rid = str(_seq)
        try:
            _proc.stdin.write(json.dumps({"id": rid, "tool": tool,
                                          "args": args}) + "\n")
            _proc.stdin.flush()
            ready, _, _ = select.select([_proc.stdout], [], [], 15)
            if not ready:
                raise TimeoutError("go bridge timeout")
            line = _proc.stdout.readline()
            if not line:
                raise EOFError("go bridge закрыл поток")
            data = json.loads(line)
            return data if isinstance(data, dict) else {"ok": False}
        except (OSError, ValueError, TimeoutError, EOFError) as e:
            _failed = True
            if _proc is not None:
                _proc.kill()
                _proc = None
            return {"ok": False, "error": str(e)}


def close() -> None:
    global _proc
    with _lock:
        if _proc is not None:
            _proc.terminate()
            _proc = None
