"""Безопасность: safe-key и sudo.

Реализация — Go-ядро (`go/faceup-tools`), Python-классы — тонкие обёртки:
  - censor/restore/vault — вызовы Go-моста (faceup/gobridge.py);
  - approve — решение гейта принимает Go, пользовательский вопрос задаёт TUI.
Локальная Python-логика остаётся только как запасной путь, если Go
недоступен (нет тулчейна/бинарника).

safe-key: модель видит только [KEY:id]; реальное значение подставляется
в аргументы исходящих тулов.
sudo: risky — всё без спроса; fast — всё, кроме sudo; safe — каждый вызов.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from faceup import gobridge

KEY_RE = re.compile(r"\[KEY:([a-zA-Z0-9_-]+)\]")


class SafeKeyVault:
    """Хранилище ключей с цензурой на входе/выходе."""

    def __init__(self, keys_file: str = "") -> None:
        self.keys_file = keys_file
        # локальный запасной путь
        self._real: dict[str, str] = {}
        self._reverse: dict[str, str] = {}
        if keys_file:
            self._load_local(Path(keys_file))
        r = gobridge.call("vault_load", path=keys_file)
        if r.get("ok") and "ids" in r:
            self._ids = list(r["ids"])
        else:
            self._ids = sorted(self._real)

    def _load_local(self, path: Path) -> None:
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for kid, value in data.items():
            if isinstance(value, str) and value:
                self._real[kid] = value
                self._reverse[value] = kid

    def censor(self, text: str) -> str:
        """Исходящее к модели: реальные ключи -> маркеры."""
        r = gobridge.call("vault_censor", text=text)
        if r.get("ok") and "text" in r:
            return r["text"]
        for real, kid in sorted(self._reverse.items(),
                                key=lambda kv: -len(kv[0])):
            text = text.replace(real, f"[KEY:{kid}]")
        return text

    def restore(self, text: str) -> str:
        """Входящее наружу: маркеры -> реальные ключи."""
        r = gobridge.call("vault_restore", text=text)
        if r.get("ok") and "text" in r:
            return r["text"]
        return KEY_RE.sub(
            lambda m: self._real.get(m.group(1), m.group(0)), text)

    def known_ids(self) -> list[str]:
        return list(self._ids)


class SudoGate:
    """Шлюз sudo-команд (/sudo). Решение — Go, подтверждение — TUI."""

    def __init__(self, safe_mode: str = "safe") -> None:
        self.safe_mode = safe_mode
        self.admin_enabled = False  # включается только через /sudo

    @staticmethod
    def is_sudo(cmd: str) -> bool:
        stripped = cmd.strip()
        return stripped == "sudo" or stripped.startswith("sudo ")

    def approve(self, cmd: str, ask_user) -> bool:
        """True — выполнять; False — отклонить. ask_user — модалка TUI."""
        r = gobridge.call("sudo_approve", mode=self.safe_mode, cmd=cmd,
                          admin="true" if self.admin_enabled else "false")
        if r.get("ok") and isinstance(r.get("approved"), bool):
            return r["approved"]
        # запасной путь
        if self.safe_mode == "risk":
            return True
        if self.safe_mode == "fast" and not self.is_sudo(cmd):
            return True
        return bool(ask_user(f"Выполнить?\n  {cmd}\n [y/N] "))

    @staticmethod
    def available() -> bool:
        return shutil.which("sudo") is not None

    @staticmethod
    def run(cmd: str, timeout: int = 120) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True,
                              timeout=timeout)
