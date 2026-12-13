"""Конфигурация FaceUpHarness.

Всё хранится в JSON: ./faceup.json (рядом с запуском) или
$FACEUP_CONFIG — путь задаётся переменной окружения.
Никакого хардкода путей/ключей: только то, что явно задал пользователь.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

CONFIG_NAME = "faceup.json"

# Провайдеры берутся из реестра компонентов (faceup/registry.py) —
# единственный источник правды. PROVIDERS — живой прокси-словарь реестра:
# register_provider() в registry.py добавляет/заменяет провайдера, и он
# сразу виден здесь и в TUI (без перезапуска и без правки этого файла).
from faceup.registry import providers as _registry_providers


class _ProviderRegistry(dict):
    """Словарь-прокси: читает актуальный состав реестра провайдеров.

    dict-методы переопределены так, чтобы каждый вызов брал свежий
    снимок registry.providers() — кастомные провайдеры появляются сразу.
    """

    def _snapshot(self) -> dict[str, dict]:
        return {name: {"endpoint": spec.endpoint, "auth": spec.auth}
                for name, spec in _registry_providers().items()}

    def __getitem__(self, key):
        return self._snapshot()[key]

    def __contains__(self, key):
        return key in _registry_providers()

    def __iter__(self):
        return iter(self._snapshot())

    def __len__(self):
        return len(_registry_providers())

    def get(self, key, default=None):
        return self._snapshot().get(key, default)

    def keys(self):
        return self._snapshot().keys()

    def values(self):
        return self._snapshot().values()

    def items(self):
        return self._snapshot().items()


PROVIDERS: dict[str, dict] = _ProviderRegistry()


@dataclass
class ProviderConfig:
    """Подключённый провайдер: имя, endpoint и ключ (ключ может лежать
    в safe-key хранилище — тогда здесь только ссылка)."""

    name: str
    endpoint: str = ""
    api_key: str = ""          # пусто, если ключ вынесен в safe-key
    key_ref: str = ""          # ссылка вида safekey:<id>


@dataclass
class Config:
    """Полный конфиг приложения. Все поля сериализуются в JSON."""

    # Активный провайдер/модель (выбираются через /model, /connect)
    provider: str = ""
    model: str = ""
    providers: dict[str, ProviderConfig] = field(default_factory=dict)

    # Сессии: уровень 2 (холодное хранилище).
    # db_url пуст -> используется встроенный SQLite-файл рядом с конфигом.
    db_url: str = ""            # postgresql://user:pass@host/db или пусто

    # Тулы и разрешения
    safe_mode: str = "safe"     # fast | risk | safe (уровень по Tab)
    work_folder: str = ""       # /folder — папка, с которой работает агент
    think_mode: str = ""        # режим размышления (/think)
    style_mode: bool = False    # /style: агент предлагает дизайн сам
    fast_mode: bool = False     # /fast: ответ да/нет + вероятность + причина
    plan_mode: bool = False     # /plan: сначала вопросы/шаблон/риски
    theme: str = "dark"
    language: str = "ru"        # ru | es | en

    # Свой поисковик: URL своего SearXNG. Пусто -> публичный запасной путь.
    searxng_url: str = ""

    # MCP-серверы (/mcp), RAG-базы (/rag), скилы (/skills)
    mcp_servers: dict[str, dict] = field(default_factory=dict)
    rag_bases: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)

    # Уровни безопасности (/sudo, /safe-key)
    sudo_enabled: bool = False
    ssh_keys_file: str = ""     # JSON-файл с ключами для цензуры

    # Контекст: автокомпакт при заполнении
    autocompact_threshold: float = 0.75

    # Прочее
    context_window: int = 1_000_000

    # --- сериализация -------------------------------------------------
    @staticmethod
    def path() -> Path:
        """Путь к конфигу: $FACEUP_CONFIG или ./faceup.json."""
        env = os.environ.get("FACEUP_CONFIG")
        if env:
            return Path(env).expanduser()
        return Path.cwd() / CONFIG_NAME

    @classmethod
    def load(cls) -> "Config":
        """Читаем конфиг; если файла нет — дефолты (создастся при save)."""
        p = cls.path()
        if not p.exists():
            return cls()
        data = json.loads(p.read_text(encoding="utf-8"))
        providers = {
            name: ProviderConfig(**prov) for name, prov in data.pop("providers", {}).items()
        }
        cfg = cls(**data)
        cfg.providers = providers
        return cfg

    def save(self) -> None:
        """Атомарная запись (сначала во временный файл, потом rename)."""
        data = asdict(self)
        p = self.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, p)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)