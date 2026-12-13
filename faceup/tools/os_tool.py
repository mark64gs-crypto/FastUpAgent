"""Тулы ОС: список окон и снимок экрана.

Результат всегда структурированный: summary + output. Раньше ошибки
возвращались только в ключе `error`, и модель видела пустой tool result.
Linux: wmctrl для окон; для скриншота grim / ImageMagick / ffmpeg x11grab
(на этой машине `import` сломан, поэтому нужен ffmpeg).
Windows: pygetwindow / pyautogui (опциональные зависимости).
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import time


def _fail(message: str) -> dict:
    return {"ok": False, "summary": message, "output": message,
            "error": message}


def _linux(cmd: list[str]) -> dict:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        text = (p.stdout or p.stderr).strip()
        return {"ok": p.returncode == 0,
                "summary": ("ok" if p.returncode == 0 else "error: " + text[:120]),
                "output": text}
    except FileNotFoundError:
        return _fail(f"нет утилиты: {cmd[0]}")
    except Exception as e:
        return _fail(str(e))


def list_windows() -> dict:
    """Список окон рабочего стола (linux: wmctrl)."""
    system = platform.system().lower()
    if system == "linux":
        if shutil.which("wmctrl"):
            return _linux(["wmctrl", "-l"])
        # запасной путь: X11 root property _NET_CLIENT_LIST
        if shutil.which("xprop"):
            r = _linux(["xprop", "-root", "_NET_CLIENT_LIST"])
            if r["ok"] and "window id #" in r["output"]:
                ids = re.findall(r"0x[0-9a-fA-F]+", r["output"])
                rows = []
                for wid in ids:
                    name = _linux(["xprop", "-id", wid, "_NET_WM_NAME"])
                    rows.append(f"{wid} {name['output'].strip()}")
                text = "\n".join(rows)
                return {"ok": True, "summary": f"окон: {len(rows)}",
                        "output": text}
        return _fail("нет wmctrl/xprop для работы с окнами")
    if system == "windows":
        try:
            import pygetwindow as gw  # type: ignore
            titles = "\n".join(gw.getAllTitles())
            return {"ok": True, "summary": f"окон: {len(gw.getAllTitles())}",
                    "output": titles}
        except ImportError:
            return _fail("pip install pygetwindow")
    return _fail(f"не поддерживается: {system}")


def screenshot(path: str = "/tmp/faceup_screen.png") -> dict:
    """Снимок экрана: grim → ImageMagick import → ffmpeg x11grab."""
    system = platform.system().lower()
    if system == "linux":
        if shutil.which("grim"):
            return _linux(["grim", path])
        if shutil.which("import"):
            r = _linux(["import", "-window", "root", path])
            if r["ok"] and os.path.exists(path):
                return r
        if shutil.which("ffmpeg"):
            display = os.environ.get("DISPLAY", ":0")
            r = _linux([
                "ffmpeg", "-hide_banner", "-loglevel", "error",
                "-f", "x11grab", "-video_size", "1920x1080",
                "-i", display, "-frames:v", "1", "-y", path])
            if r["ok"] and os.path.exists(path):
                return {"ok": True,
                        "summary": f"скриншот: {path}", "output": path}
        return _fail("нужен grim / ImageMagick / ffmpeg")
    if system == "windows":
        try:
            import pyautogui  # type: ignore
            pyautogui.screenshot(path)
            return {"ok": True, "summary": f"скриншот: {path}",
                    "output": path}
        except ImportError:
            return _fail("pip install pyautogui")
    return _fail(f"не поддерживается: {system}")


def active_window() -> str:
    """Имя активного окна через X11 _NET_ACTIVE_WINDOW (или '')."""
    if platform.system().lower() != "linux" or not shutil.which("xprop"):
        return ""
    r = _linux(["xprop", "-root", "_NET_ACTIVE_WINDOW"])
    ids = re.findall(r"0x[0-9a-fA-F]+", r.get("output", ""))
    if not ids:
        return ""
    name = _linux(["xprop", "-id", ids[0], "_NET_WM_NAME"])
    text = name.get("output", "").strip()
    if "not found" in text.lower():
        return ""
    m = re.search(r'"([^"]+)"', text)
    return m.group(1) if m else text


def os_tool(args: dict | None = None) -> dict:
    """Тул `os`: список окон или экономичный снимок экрана/окна.

    Экономия токенов: в чат уходит только путь + размеры + вес файла,
    а не base64 картинки. Изображение сохраняется в JPEG (ширина <=1024,
    качество 65) и может быть открыто человеком/передано в модель с
    поддержкой vision отдельно.
    """
    args = args or {}
    action = str(args.get("action", "screen")).lower()
    if action in ("list", "windows"):
        return list_windows()
    path = str(args.get("path") or f"/tmp/faceup_os_{int(time.time())}.jpg")
    shot = screenshot(path + ".png")
    if not shot.get("ok"):
        return shot
    try:
        from PIL import Image
        with Image.open(path + ".png") as im:
            im = im.convert("RGB")
            if im.width > 1024:
                im.thumbnail((1024, 1024))
            im.save(path, quality=65, optimize=True)
        os.unlink(path + ".png")
        size = os.path.getsize(path)
        dims = Image.open(path).size
    except Exception:
        # если PIL нет — отдаём PNG как есть
        path += ".png"
        size = os.path.getsize(path)
        dims = (0, 0)
    title = active_window()
    label = f"{title}: " if title else ""
    return {"ok": True,
            "summary": f"{label}скрин {path} ({dims[0]}x{dims[1]}, "
                       f"{size // 1024} КБ)",
            "output": path, "path": path, "window": title}
