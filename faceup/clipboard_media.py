"""Вложения из буфера обмена: изображения и видео.

Текст вставляется как обычно; медиа сохраняются в ~/.faceup/clipboard
и прикрепляются к сообщению. Никаких внешних Python-библиотек: только
системные утилиты (xclip/wl-paste на Linux, PowerShell на Windows).
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

MEDIA_TYPES = (
    "image/png", "image/jpeg", "image/gif", "image/webp",
    "video/mp4", "video/webm",
)
EXTENSIONS = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif",
    "image/webp": ".webp", "video/mp4": ".mp4", "video/webm": ".webm",
}


@dataclass
class MediaFile:
    """Сохранённое медиа: путь, MIME-тип и имя файла."""

    path: str
    mime: str

    @property
    def name(self) -> str:
        return Path(self.path).name


def clipboard_dir() -> Path:
    """Каталог для вложений из буфера."""
    path = Path.home() / ".faceup" / "clipboard"
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_media() -> list[MediaFile]:
    """Прочитать медиа из буфера обмена. Ошибки не выбрасываются молча."""
    system = platform.system()
    if system == "Windows":
        return _windows_media()
    if system == "Linux":
        return _linux_media()
    return []


def _linux_media() -> list[MediaFile]:
    """X11 (xclip) и Wayland (wl-paste)."""
    if shutil.which("wl-paste"):
        return _capture("wl-paste").read(MEDIA_TYPES)
    if shutil.which("xclip"):
        targets = _capture("xclip", "-selection", "clipboard", "-t", "TARGETS", "-o").text()
        available = [mime for mime in MEDIA_TYPES if mime in targets]
        return _capture("xclip", "-selection", "clipboard").read(available)
    return []


def _windows_media() -> list[MediaFile]:
    """Изображение из буфера Windows через PowerShell + .NET."""
    script = (
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
        "$i=[System.Windows.Forms.Clipboard]::GetImage(); "
        "if($i -ne $null){$p=[System.IO.Path]::GetTempFileName()+'.png'; "
        "$i.Save($p,[System.Drawing.Imaging.ImageFormat]::Png); Write-Output $p}"
    )
    result = _capture("powershell", "-NoProfile", "-Command", script)
    path = result.text().strip()
    if not path or not Path(path).exists():
        return []
    target = clipboard_dir() / f"paste-{int(time.time() * 1000)}.png"
    shutil.move(path, target)
    return [MediaFile(path=str(target), mime="image/png")]


class _capture:
    """Результат запуска системной утилиты: stdout как bytes или текст."""

    def __init__(self, *argv: str) -> None:
        self.argv = list(argv)

    def read(self, types: list[str]) -> list[MediaFile]:
        """Сохранить каждый найденный тип медиа в отдельный файл."""
        found: list[MediaFile] = []
        for mime in types:
            argv = list(self.argv)
            if argv[0] == "wl-paste":
                argv += ["--no-newline", "--type", mime]
            elif argv[0] == "xclip":
                argv += ["-t", mime]
            data = self._run(argv)
            if data:
                path = clipboard_dir() / f"paste-{int(time.time() * 1000)}{EXTENSIONS.get(mime, '.bin')}"
                path.write_bytes(data)
                found.append(MediaFile(path=str(path), mime=mime))
        return found

    def text(self) -> str:
        """Вернуть stdout как текст."""
        return self._run(self.argv).decode("utf-8", errors="replace")

    @staticmethod
    def _run(argv: list[str]) -> bytes:
        """Запустить утилиту с коротким таймаутом, не роняя TUI."""
        try:
            proc = subprocess.run(argv, capture_output=True, timeout=3, check=False)
            return proc.stdout if proc.returncode == 0 else b""
        except (OSError, subprocess.TimeoutExpired):
            return b""


def to_openai_content(text: str, attachments: list[str]) -> str | list[dict]:
    """Собрать мультимодальный контент сообщения для OpenAI-совместимого API.

    Изображения уходят data URL; видео — текстовой заметкой с путём,
    потому что большинство чат-моделей не принимает видео в messages.
    """
    if not attachments:
        return text
    blocks: list[dict] = [{"type": "text", "text": text}]
    for item in attachments:
        path = Path(item)
        if not path.exists():
            continue
        mime = guess_mime(path)
        if mime.startswith("image/"):
            import base64
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            blocks.append({"type": "image_url", "image_url": {
                "url": f"data:{mime};base64,{encoded}"}})
        else:
            blocks.append({"type": "text", "text": f"[видео: {path} ({mime})]"})
    return blocks


def guess_mime(path: Path) -> str:
    """Определить MIME по расширению файла."""
    for mime, extension in EXTENSIONS.items():
        if path.suffix.lower() == extension:
            return mime
    return "application/octet-stream"
