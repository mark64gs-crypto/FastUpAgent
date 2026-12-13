"""Playwright-режим playsearch: JS, постоянный профиль и DevTools-консоль.

Если Playwright не установлен, возвращается None и websearch.py использует
HTTP-режим. Постоянный профиль позволяет пройти капчу/логин вручную один
раз — дальше страница доступна модели.
"""

from __future__ import annotations

from pathlib import Path


def available() -> bool:
    """Проверить, установлен ли Playwright."""
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except ImportError:
        return False


def playsearch_browser(url: str, click: str = "", max_chars: int = 6000) -> dict | None:
    """Открыть страницу в браузере; None — если браузер недоступен."""
    if not available():
        return None
    from playwright.sync_api import sync_playwright

    profile = Path.home() / ".faceup" / "browser-profile"
    profile.mkdir(parents=True, exist_ok=True)
    console: list[str] = []
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile), headless=True,
        )
        page = context.new_page()
        page.on("console", lambda message: console.append(message.text))
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1000)
            if click:
                try:
                    page.get_by_text(click, exact=False).first.click(timeout=5000)
                    page.wait_for_timeout(1000)
                except Exception:
                    console.append(f"click: ссылка '{click}' не найдена")
            title = page.title()
            text = page.locator("body").inner_text()[:max_chars]
            current = page.url
            links = page.locator("a").evaluate_all(
                "(items) => items.map(a => a.href).filter(h => h.startsWith('http'))"
            )[:30]
            return {
                "ok": True, "url": current, "title": title, "text": text,
                "links": links, "engine": "playwright", "console": console[-20:],
            }
        except Exception as exc:
            return {"ok": False, "url": url, "error": str(exc), "text": "",
                    "links": [], "engine": "playwright", "console": console[-20:]}
        finally:
            context.close()
