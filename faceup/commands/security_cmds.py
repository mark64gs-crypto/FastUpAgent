"""Команды безопасности: /sudo, /safe-key."""

from __future__ import annotations

from typing import TYPE_CHECKING

from faceup.security import SafeKeyVault, SudoGate

if TYPE_CHECKING:
    from faceup.tui.app import AppContext


def cmd_sudo(ctx: "AppContext") -> str:
    """/sudo — запросить права администратора.

    Пользователя спрашивают подтверждение; только после него
    модель получает возможность sudo-команд.
    """
    if not SudoGate.available():
        return "sudo недоступен в этой системе."
    if ctx.sudo.admin_enabled:
        ctx.sudo.admin_enabled = False
        return "Права администратора отключены."
    # подтверждение через модалку (ask_user)
    ok = ctx.ask_user("Предоставить модели права sudo? [y/N] ")
    if ok:
        ctx.sudo.admin_enabled = True
        ctx.config.sudo_enabled = True
        ctx.config.save()
        return "Права администратора включены (до /sudo или выхода)."
    return "Отклонено — права не выданы."


def cmd_safe_key(ctx: "AppContext") -> str | None:
    """/safe-key — модель получает тул без ключа: ключи цензурятся.

    Алгоритм: читаем JSON-файл с ключами, строим карту маркеров,
    всё, что уходит модели, цензурируется; обратно ключи
    восстанавливаются только при отправке наружу.
    """
    ctx.open_safe_key_modal()
    return None


def load_vault(ctx: "AppContext", keys_file: str) -> str:
    """Загрузить хранилище ключей (используется модалкой и CLI)."""
    ctx.vault = SafeKeyVault(keys_file)
    ctx.config.ssh_keys_file = keys_file
    ctx.config.save()
    ids = ctx.vault.known_ids()
    if not ids:
        return f"Файл '{keys_file}' прочитан, ключей в нём нет."
    return (f"Загружено ключей: {len(ids)}. Модель их не видит — "
            f"только маркеры: {', '.join(ids)}")