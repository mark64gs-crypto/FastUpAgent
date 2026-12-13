"""Диагностика FaceUpHarness, включая «зрение» по скриншоту.

 визуальная проверка: снимаем экран, уменьшаем до JPEG, считаем размеры,
 доминирующий цвет и долю непустых пикселей. В чат уходит короткий
 текстовый отчёт + путь к картинке — без base64 и лишних токенов.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from faceup.tools import os_tool


def vision_check(path: str = "") -> dict:
    """Снять экран и вернуть компактный визуальный отчёт."""
    path = path or f"/tmp/faceup_vision_{int(time.time())}.jpg"
    shot = os_tool.screenshot(path + ".png")
    if not shot.get("ok"):
        return {"ok": False, "summary": f"vision: {shot.get('summary')}",
                "output": ""}
    try:
        from PIL import Image
        with Image.open(path + ".png") as im:
            im = im.convert("RGB")
            w0, h0 = im.size
            thumb = im.copy()
            if thumb.width > 1024:
                thumb.thumbnail((1024, 1024))
            thumb.save(path, quality=65, optimize=True)
            small = thumb.resize((32, 18))
            pixels = list(small.getdata())
            avg = tuple(sum(p[i] for p in pixels) // len(pixels)
                        for i in range(3))
            nonblack = sum(1 for p in pixels if max(p) > 24)
            ratio = round(nonblack / len(pixels) * 100)
        os.unlink(path + ".png")
        summary = (f"vision: {w0}x{h0} → {path} "
                   f"({os.path.getsize(path)//1024} КБ, "
                   f"непусто {ratio}%, avg=#{avg[0]:02x}{avg[1]:02x}{avg[2]:02x})")
        return {"ok": True, "summary": summary, "output": path,
                "path": path, "ratio": ratio, "avg": avg}
    except Exception as e:
        return {"ok": False, "summary": f"vision: {e}", "output": ""}


def full_report(config) -> str:
    """Сводка: конфиг, провайдер, БД, MCP, RAG, skills, vision."""
    lines = ["=== FaceUp диагностика ==="]
    lines.append(f"модель: {getattr(config, 'provider', '')} / "
                 f"{getattr(config, 'model', '')}")
    lines.append(f"контекст: {getattr(config, 'context_window', 0)}, "
                 f"компакт: {getattr(config, 'autocompact_threshold', 0)}")
    lines.append(f"MCP: {len(getattr(config, 'mcp_servers', {}) or {})}")
    lines.append(f"RAG: {len(getattr(config, 'rag_bases', []) or [])}")
    lines.append(f"skills: {len(getattr(config, 'skills', []) or [])}")
    v = vision_check()
    lines.append(v["summary"])
    return "\n".join(lines)
