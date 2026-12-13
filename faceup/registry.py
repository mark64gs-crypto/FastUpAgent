"""Реестр компонентов FaceUpHarness: провайдеры, темы, тулы.

Зачем отдельный модуль: чтобы проект можно было КАСТОМИЗИРОВАТЬ и
взаимозаменять компоненты, не трогая код приложения. Все списки
(провайдеры, темы, тулы) регистрируются здесь; добавляешь свой
провайдер/тему/тул — вызываешь register_*, и он появляется в TUI.

Это единственный источник правды для списков компонентов; app.py и
providers.py только читают реестр, ничего не хардкодят.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# --- провайдеры ---------------------------------------------------------


@dataclass
class ProviderSpec:
    """Описание провайдера в реестре.

    name     — имя (/connect, /model);
    endpoint — адрес по умолчанию (пусто = пользователь вводит сам);
    auth     — способ авторизации: 'api_key' | 'oauth' | 'none';
    catalog  — ключ провайдера в каталоге моделей (models.dev);
               пусто = совпадает с name. Нужно когда имя у нас и
               ключ в каталоге различаются (kimi -> moonshotai).
    """

    name: str
    endpoint: str = ""
    auth: str = "api_key"
    catalog: str = ""


# Реестр: имя -> спецификация. Наполняется встроенными провайдерами ниже;
# пользователь может добавить свои через register_provider().
_PROVIDERS: dict[str, ProviderSpec] = {}


def register_provider(name: str, endpoint: str = "", auth: str = "api_key",
                      catalog: str = "") -> None:
    """Зарегистрировать провайдера (кастомизация: свой провайдер).

    Повторная регистрация с тем же именем перезаписывает спецификацию —
    так можно заменить встроенный провайдер на свой.
    catalog — ключ провайдера в каталоге моделей (models.dev).
    """
    _PROVIDERS[name] = ProviderSpec(name=name, endpoint=endpoint, auth=auth,
                                    catalog=catalog)


def providers() -> dict[str, ProviderSpec]:
    """Все зарегистрированные провайдеры (копия, чтобы не мутировали)."""
    return dict(_PROVIDERS)


def get_provider(name: str) -> ProviderSpec | None:
    """Спецификация провайдера или None."""
    return _PROVIDERS.get(name)


# --- встроенные провайдеры из ТЗ ---------------------------------------
# (endpoint по умолчанию + auth + ключ в каталоге models.dev;
#  catalog пуст = совпадает с именем провайдера)
_BUILTIN = [
    ("google", "https://generativelanguage.googleapis.com", "api_key", ""),
    ("anthropic", "https://api.anthropic.com", "api_key", ""),
    ("codex", "https://api.openai.com/v1", "api_key", ""),
    ("openai", "https://api.openai.com/v1", "api_key", ""),
    ("polza.ai", "https://api.polza.ai/v1", "api_key", ""),
    ("openrouter", "https://openrouter.ai/api/v1", "api_key", ""),
    ("vercel", "https://api.vercel.com/ai", "api_key", ""),
    ("alibaba", "https://dashscope.aliyuncs.com/compatible-mode/v1", "api_key", ""),
    ("deepseek", "https://api.deepseek.com/v1", "api_key", ""),
    # z.ai в models.dev живёт под ключом 'zai'
    ("z.ai", "https://api.z.ai/pa/palm/v1", "api_key", "zai"),
    ("minimax", "https://api.minimax.io/v1", "api_key", ""),
    ("local", "http://localhost:11434/v1", "none", ""),
    ("custom", "", "api_key", ""),
    ("tensen", "https://api.tensen.ai/v1", "api_key", ""),
    ("github-copilot", "https://api.githubcopilot.com", "oauth", ""),
    # kimi в models.dev живёт под ключом 'moonshotai'
    ("kimi", "https://api.moonshot.cn/v1", "api_key", "moonshotai"),
]
for _name, _ep, _auth, _catalog in _BUILTIN:
    register_provider(_name, _ep, _auth, _catalog)


# --- темы --------------------------------------------------------------
# Список доступных тем. Тема — это имя; палитра живёт в tui/theme.py.
# register_theme добавляет своё имя (палитру можно зарегистрировать
# отдельно через theme.register_palette — см. tui/theme.py).

_THEMES: list[str] = []


def register_theme(name: str) -> None:
    """Зарегистрировать тему (кастомизация: своя тема оформления)."""
    if name not in _THEMES:
        _THEMES.append(name)


def themes() -> list[str]:
    """Имена зарегистрированных тем (отсортированно)."""
    return sorted(_THEMES)


for _t in ("dark", "light", "monokai", "dracula", "nord"):
    register_theme(_t)


# --- тулы --------------------------------------------------------------
# Реестр тулов: имя -> callable(result_args) -> dict.
# register_tool добавляет свой тул; executor вызывает его по имени.

_TOOLS: dict[str, object] = {}


def register_tool(name: str, handler) -> None:
    """Зарегистрировать тул (кастомизация: свой тул).

    handler(args: dict) -> dict с ключами ok/summary/output — тот же
    контракт, что у встроенных тулов (tools/terminal.py и др.).
    """
    _TOOLS[name] = handler


def tools() -> dict[str, object]:
    """Имя -> handler всех зарегистрированных тулов."""
    return dict(_TOOLS)


def get_tool(name: str):
    """Handler тула по имени или None."""
    return _TOOLS.get(name)