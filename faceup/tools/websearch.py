"""Тулы websearch и playsearch.

websearch: свой SearXNG (searxng_url в конфиге), при отсутствии —
публичный HTML Bing и Wikipedia API как запасные источники.

playsearch: Playwright с постоянным профилем (JS, капча, консоль),
если он установлен; иначе HTTP-навигатор со ссылками (click=подстрока).
"""

from __future__ import annotations

import base64
import html
import json
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64) FaceUpHarness/0.1.1"


def _get(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _bing_url(raw: str) -> str:
    """Bing оборачивает ссылки в /ck/a?...u=a1<base64>."""
    raw = html.unescape(raw)
    m = re.search(r"[?&]u=a1([A-Za-z0-9_-]+)", raw)
    if m:
        try:
            s = m.group(1) + "=" * (-len(m.group(1)) % 4)
            return base64.urlsafe_b64decode(s).decode("utf-8", "replace")
        except Exception:
            pass
    return raw


def _strip_tags(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def _bing_search(query: str) -> list[dict]:
    url = "https://www.bing.com/search?q=" + urllib.parse.quote(query)
    page = _get(url)
    results: list[dict] = []
    for block in re.findall(r'<li class="b_algo".*?</li>', page, re.S):
        m = re.search(r"<h2[^>]*>\s*<a[^>]+href=\"([^\"]+)\"[^>]*>(.*?)</a>",
                      block, re.S)
        if not m:
            continue
        link = _bing_url(m.group(1))
        title = _strip_tags(m.group(2))[:200]
        sn = re.search(r'b_caption[^>]*>\s*<p[^>]*>(.*?)</p>', block, re.S)
        snippet = _strip_tags(sn.group(1))[:300] if sn else ""
        results.append({"title": title, "url": link, "snippet": snippet})
        if len(results) >= 10:
            break
    return results


def _wiki_search(query: str) -> list[dict]:
    url = ("https://en.wikipedia.org/w/api.php?action=query&list=search"
           "&format=json&srlimit=10&srsearch=" + urllib.parse.quote(query))
    data = json.loads(_get(url))
    return [
        {"title": r.get("title", ""),
         "url": "https://en.wikipedia.org/wiki/"
                + urllib.parse.quote(r.get("title", "").replace(" ", "_")),
         "snippet": _strip_tags(r.get("snippet", ""))[:300]}
        for r in data.get("query", {}).get("search", [])
    ]


def _searx_search(query: str, base: str) -> list[dict]:
    """Свой поисковик: SearXNG JSON API без лимитов публичных сервисов."""
    url = base.rstrip("/") + "/search?" + urllib.parse.urlencode(
        {"q": query, "format": "json"}
    )
    data = json.loads(_get(url))
    return [
        {"title": item.get("title", ""), "url": item.get("url", ""),
         "snippet": _strip_tags(item.get("content", ""))[:300]}
        for item in data.get("results", [])
    ]


def websearch(query: str, instances: list[str] | None = None) -> dict:
    """Свой SearXNG (если настроен), иначе Bing HTML и Wikipedia API."""
    errors: list[str] = []
    from faceup.config import Config
    base = Config.load().searxng_url
    if base:
        try:
            results = _searx_search(query, base)
            if results:
                return {"ok": True, "query": query, "results": results,
                        "source": "searxng"}
        except Exception as e:
            errors.append(f"searxng: {e}")
    for name, fn in (("bing", _bing_search), ("wikipedia", _wiki_search)):
        try:
            results = fn(query)
            if results:
                return {"ok": True, "query": query, "results": results,
                        "source": name}
        except Exception as e:
            errors.append(f"{name}: {e}")
    return {"ok": False, "query": query, "results": [],
            "error": "источники недоступны", "errors": errors}


def browser_path() -> str:
    """Локальный headless Chromium из кэша Playwright (если есть)."""
    import glob
    found = shutil.which("chromium") or shutil.which("google-chrome")
    if found:
        return found
    for pattern in (str(Path.home() / ".cache" / "ms-playwright" /
                        "chromium-*" / "chrome-linux64" / "chrome"),
                    str(Path.home() / ".cache" / "ms-playwright" /
                        "chromium_headless_shell-*" / "chrome-linux64" /
                        "headless_shell")):
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[-1]
    return ""


def browser_dom(url: str, timeout: int = 30) -> str:
    """Открыть страницу в headless Chrome и получить DOM (как Playwright)."""
    exe = browser_path()
    if not exe:
        raise RuntimeError("нет локального headless-браузера")
    r = subprocess.run(
        [exe, "--headless=new", "--no-sandbox", "--disable-gpu",
         "--disable-dev-shm-usage", "--virtual-time-budget=3000",
         "--dump-dom", url],
        capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "браузер не открыл страницу")[:200])
    return r.stdout


def playsearch(url: str, click: str = "", max_chars: int = 6000) -> dict:
    """Открыть страницу и, если задан click, перейти по подходящей ссылке.

    Возвращает {ok, url, title, text, links, navigated}: модель может
    проходить цепочками ссылок, как в браузере (но без исполнения JS).
    """
    from faceup.tools.playwright_browser import playsearch_browser
    browser = playsearch_browser(url, click, max_chars)
    if browser is not None:
        return browser

    visited: list[str] = []
    actions: list[str] = []
    current = url
    links: list[str] = []
    try:
        for _ in range(5):  # защита от циклов
            page = _get(current)
            visited.append(current)
            title_m = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
            title = _strip_tags(title_m.group(1))[:200] if title_m else ""
            links: list[tuple[str, str]] = []
            for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
                                 page, re.I | re.S):
                href = html.unescape(m.group(1))
                label = _strip_tags(m.group(2))
                if href.startswith(("http://", "https://")):
                    full = href
                elif href.startswith("/"):
                    p = urllib.parse.urlsplit(current)
                    full = f"{p.scheme}://{p.netloc}{href}"
                else:
                    continue
                links.append((full, label))
            seen, uniq = set(), []
            for link, label in links:
                if link not in seen:
                    seen.add(link)
                    uniq.append((link, label))
                if len(uniq) >= 30:
                    break
            links_text = [l for l, _ in uniq]
            if not click:
                break
            nxt = next((l for l, label in uniq
                        if click.lower() in l.lower()
                        or click.lower() in label.lower()), None)
            if not nxt:
                actions.append("ссылка не найдена: " + click)
                break
            actions.append("click -> " + nxt)
            current, click = nxt, ""
        text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page,
                      flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", html.unescape(text)).strip()[:max_chars]
        return {"ok": True, "url": current, "title": title, "text": text,
                "links": links_text, "visited": visited,
                "actions": actions}
    except Exception as e:
        return {"ok": False, "url": current, "error": str(e),
                "text": "", "links": [], "visited": visited,
                "actions": actions}
