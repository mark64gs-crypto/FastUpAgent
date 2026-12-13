"""Каталог моделей провайдеров — источник данных как у opencode (models.dev).

Зачем: не каждый endpoint отвечает на GET /models (нет ключа, сервер
лежит, нестандартный API). В такой ситуации opencode НЕ просит
пользователя вписывать модель вручную — он показывает каталог моделей
провайдера из models.dev (https://models.dev/api.json, пакет
@opencode/ModelsDev). Делаем то же:

  1. refresh() — скачивает models.dev/api.json и кладёт в кэш-файл
     рядом с конфигом (models_cache.json). В TUI вызывается в фоновом
     потоке при старте — интерфейс не блокирует;
  2. models_for(provider) — читает кэш мгновенно, без сети;
  3. нет кэша — возвращает [] (вызывающий решает: ручной ввод и т.п.).

Кастомизация (без правки этого файла):
  - register_models(provider, [имена]) — добавить свои модели провайдера;
  - set_source(url) — указать свой источник каталога (зеркало/свой API).
"""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from pathlib import Path

# Источник каталога: тот же models.dev, что использует opencode.
CATALOG_URL = "https://models.dev/api.json"

# Кэш-файл кладётся рядом с конфигом (как faceup.db, history.txt).
CACHE_NAME = "models_cache.json"

# Срок жизни кэша: сутки. Просроченный кэш всё равно используется,
# если свежий скачать не удалось (лучше устаревший, чем ничего).
CACHE_TTL = 86_400

# Текущий источник (меняется через set_source) и дополнительные модели,
# зарегистрированные через register_models.
_source_url: str = CATALOG_URL
_extra_models: dict[str, list[str]] = {}

# Фоновый поток refresh (TUI): интерфейс его не ждёт, wait_ready — подождать.
_refresh_thread: threading.Thread | None = None


def set_source(url: str) -> None:
    """Указать свой источник каталога (зеркало или собственный API)."""
    global _source_url
    _source_url = url


def register_models(provider: str, names: list[str]) -> None:
    """Добавить модели провайдера в каталог (кастомизация).

    Работают даже без сети: models_for вернёт их вместе с кэшем.
    """
    _extra_models.setdefault(provider, [])
    for n in names:
        if n not in _extra_models[provider]:
            _extra_models[provider].append(n)


def cache_path(config_path: Path) -> Path:
    """Путь к кэш-файлу каталога: рядом с конфигом."""
    return Path(config_path).parent / CACHE_NAME


def _parse(data: dict) -> dict[str, list[str]]:
    """Разобрать models.dev/api.json в {провайдер: [id моделей]}.

    Формат (проверено по реальному ответу):
      {"<id>": {"id", "name", "api", "models": {"<model_id>": {...}}}}
    Нужны только ключи models — это id моделей для API-запросов.
    """
    out: dict[str, list[str]] = {}
    for pid, pd in data.items():
        models = pd.get("models", {}) if isinstance(pd, dict) else {}
        if isinstance(models, dict):
            out[pid] = list(models.keys())
        elif isinstance(models, list):  # на случай упрощённого формата
            out[pid] = [str(m) for m in models]
    return out


def refresh(config_path: Path, timeout: int = 30, attempts: int = 2) -> bool:
    """Скачать каталог и сохранить в кэш-файл. True при успехе.

    Сеть до models.dev бывает медленной (единицы секунд или десятки),
    поэтому до attempts попыток. Ошибки сети/парсинга глотаем:
    каталог — вспомогательный источник, его отсутствие не должно
    ронять приложение.
    """
    for _ in range(attempts):
        try:
            req = urllib.request.Request(_source_url,
                                         headers={"User-Agent": "FaceUpHarness"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read())
            cache = {"fetched_at": time.time(),
                     "providers": _parse(data)}
            p = cache_path(config_path)
            p.write_text(json.dumps(cache, ensure_ascii=False),
                         encoding="utf-8")
            return True
        except Exception:
            continue
    return False


def _read_cache(config_path: Path) -> dict:
    """Прочитать кэш-файл; пустой словарь, если его нет или он битый."""
    p = cache_path(config_path)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def is_stale(config_path: Path) -> bool:
    """Кэш отсутствует или старше CACHE_TTL."""
    cache = _read_cache(config_path)
    return time.time() - cache.get("fetched_at", 0) > CACHE_TTL


def ensure_fresh(config_path: Path, timeout: int = 10) -> None:
    """Синхронно обновить кэш, если он просрочен (для CLI и тестов).

    В TUI не используется: там обновление идёт в фоновом потоке,
    чтобы не блокировать интерфейс.
    """
    if is_stale(config_path):
        refresh(config_path, timeout=timeout)


def refresh_async(config_path: Path, timeout: int = 20) -> None:
    """Запустить refresh в фоне (TUI: не блокирует интерфейс).

    Повторный вызов перезапускает поток; daemon=True — процесс не
    удерживается завершающимся приложением.
    """
    global _refresh_thread
    _refresh_thread = threading.Thread(
        target=refresh, args=(config_path, timeout), daemon=True)
    _refresh_thread.start()


def wait_ready(timeout: float = 3.0) -> None:
    """Дождаться фонового refresh (если запущен), максимум timeout секунд.

    Нужно когда каталог запрашивают сразу после старта TUI, а поток
    ещё качает: лучше подождать пару секунд, чем показать пустой список.
    """
    if _refresh_thread is not None and _refresh_thread.is_alive():
        _refresh_thread.join(timeout=timeout)


def _catalog_key(provider: str) -> str:
    """Ключ провайдера в каталоге: алиас из реестра (kimi -> moonshotai).

    Реестр — источник правды по компонентам; catalog пуст у большинства
    провайдеров, тогда ключ совпадает с именем.
    """
    from faceup.registry import get_provider
    spec = get_provider(provider)
    if spec is not None and spec.catalog:
        return spec.catalog
    return provider


def models_for(provider: str, config_path: Path) -> list[str]:
    """Модели провайдера из каталога + зарегистрированные через register_models.

    Мгновенно, без сети: только чтение кэш-файла. Имя провайдера
    сопоставляется с ключом каталога через алиас реестра.
    """
    cache = _read_cache(config_path)
    result = list(cache.get("providers", {}).get(_catalog_key(provider), []))
    for extra in _extra_models.get(provider, []):
        if extra not in result:
            result.append(extra)
    return result