"""Команды провайдеров: /connect, /model, /update-provider."""

from __future__ import annotations

from typing import TYPE_CHECKING

from faceup import providers
from faceup.config import PROVIDERS, ProviderConfig

if TYPE_CHECKING:
    from faceup.tui.app import AppContext


def cmd_connect(ctx: "AppContext") -> str | None:
    """/connect — TUI-выбор провайдера из списка и ввод ключа."""
    ctx.open_connect_modal()
    return None


def cmd_model(ctx: "AppContext") -> str | None:
    """/model — красивый TUI: выбор провайдера и его модели."""
    ctx.open_model_picker()
    return None


def cmd_update_provider(ctx: "AppContext") -> str | None:
    """/update-provider — обновить endpoint/ключ существующего провайдера."""
    if not ctx.config.providers:
        return "Нет подключённых провайдеров. Сначала /connect."
    ctx.open_update_provider_modal()
    return None


def add_provider(ctx: "AppContext", name: str, endpoint: str, api_key: str) -> str:
    """Общая логика добавления (используется модалкой и CLI --connect).

    В сообщении показываем ЭФФЕКТИВНЫЙ endpoint: если пользователь не
    ввёл свой, используется дефолт из реестра (resolve_endpoint) — иначе
    сообщение «endpoint не задан» вводил бы в заблуждение.
    """
    pc = providers.connect(name, endpoint, api_key, ctx.config)
    ctx.config.provider = name
    ctx.config.save()
    effective = providers.resolve_endpoint(pc) or "endpoint не задан"
    return f"Провайдер '{pc.name}' подключён ({effective})."


def delete_provider(ctx: "AppContext", name: str) -> str:
    """Удалить провайдера из конфига (стиль opencode: можно удалить лишний).

    Если удалён активный провайдер — сбрасываем и provider, и model,
    чтобы в конфиге не оставалось висящих ссылок на несуществующее.
    """
    if name not in ctx.config.providers:
        return f"Провайдер '{name}' не найден."
    del ctx.config.providers[name]
    if ctx.config.provider == name:
        ctx.config.provider = ""
        ctx.config.model = ""
    ctx.config.save()
    return f"Провайдер '{name}' удалён."


def rename_provider(ctx: "AppContext", old: str, new: str) -> str:
    """Переименовать провайдера (сменить ключ в конфиге и его name).

    Активный провайдер при переименовании продолжает быть активным —
    обновляем config.provider, чтобы выбор не слетал.
    """
    if old not in ctx.config.providers:
        return f"Провайдер '{old}' не найден."
    new = new.strip()
    if not new:
        return "Имя не задано — переименование отменено."
    if new in ctx.config.providers:
        return f"Провайдер с именем '{new}' уже существует."
    pc = ctx.config.providers.pop(old)
    pc.name = new
    ctx.config.providers[new] = pc
    if ctx.config.provider == old:
        ctx.config.provider = new
    ctx.config.save()
    return f"Провайдер '{old}' переименован в '{new}'."