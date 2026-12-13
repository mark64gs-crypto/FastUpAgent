"""Реестр провайдеров и универсальный OpenAI-совместимый клиент.

Большинство провайдеров из списка (openai, polza.ai, openrouter,
deepseek, kimi, minimax, alibaba, local, custom...) говорят на
OpenAI-совместимом API — один клиент на всех.
Google и Anthropic имеют свои форматы — отдельные методы.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from faceup.config import PROVIDERS, Config, ProviderConfig


class ProviderError(RuntimeError):
    """Ошибка провайдера: сеть, ключ, лимит."""


def resolve_endpoint(pc: ProviderConfig) -> str:
    """Endpoint провайдера: явный из конфига, иначе из реестра.

    Для 'custom' дефолта в реестре нет — возвращаем то, что ввёл
    пользователь (пустая строка, если не ввёл; вызывающий сам решает,
    что с этим делать).
    """
    return pc.endpoint or PROVIDERS.get(pc.name, {}).get("endpoint", "")


def _auth_header(pc: ProviderConfig) -> dict[str, str]:
    """Заголовки авторизации: Bearer, если пользователь задал ключ.

    Правило простое и честное: ключ шлём ТОЛЬКО если он задан.
      - ключ задан (любой провайдер, включая local с auth=none) ->
        Authorization: Bearer <ключ> (например, unsloth studio на
        localhost:8888 требует ключ даже у «локального» сервера);
      - ключ не задан и auth=none (ollama) -> заголовка нет, иначе
        сервер отвечает 401 на лишний Bearer-токен.
    """
    if pc.api_key:
        return {"Authorization": f"Bearer {pc.api_key}"}
    return {}


def connect(name: str, endpoint: str, api_key: str, config: Config) -> ProviderConfig:
    """Добавить/обновить провайдера (/connect, --connect).

    Endpoint: введённый пользователем имеет приоритет; если не ввёл —
   existing endpoint, иначе дефолт из реестра. Для 'custom' дефолта нет,
    поэтому без ввода endpoint остаётся пустым (честно сообщим об этом).
    """
    if name not in PROVIDERS and not endpoint:
        raise ProviderError(
            f"неизвестный провайдер '{name}'. Доступно: {', '.join(sorted(PROVIDERS))}"
        )
    pc = config.providers.get(name, ProviderConfig(name=name))
    default_ep = PROVIDERS.get(name, {}).get("endpoint", "")
    pc.endpoint = endpoint or pc.endpoint or default_ep
    if api_key:
        pc.api_key = api_key
    config.providers[name] = pc
    config.save()
    return pc


def list_models_ex(pc: ProviderConfig) -> tuple[list[str], str]:
    """(модели, ошибка). Ошибка — строка, если сервер ОТВЕТИЛ ошибкой.

    Различаем два случая (важно для честных сообщений в TUI):
      - сеть/таймаут/сервер лежит  -> ([], ""): endpoint просто недоступен;
      - сервер ответил HTTP 4xx/5xx -> ([], "HTTP 401"): endpoint жив, но
        требует ключ или путь неверный — пользователю нужно об этом сказать.
    """
    ep = resolve_endpoint(pc)
    if not ep:
        return [], ""
    url = f"{ep}/models"
    req = urllib.request.Request(url, headers=_auth_header(pc))
    try:
        # таймаут короткий: запрос выполняется в главном цикле TUI, и
        # долгий timeout вешал бы интерфейс на десятки секунд
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        # сервер жив, но ответил ошибкой: 401 (нужен ключ), 404 (путь)
        return [], f"HTTP {e.code}"
    except Exception:
        return [], ""
    # стандартный формат OpenAI: {"data": [{"id": ...}, ...]}
    items = data.get("data", data if isinstance(data, list) else [])
    return [i.get("id", "") for i in items if isinstance(i, dict) and i.get("id")], ""


def list_models(pc: ProviderConfig) -> list[str]:
    """Список моделей провайдера (/list-models, /model).

    Для OpenAI-совместимых — GET /models с заголовками по auth-режиму.
    Пустой список, если endpoint не настроен или сервер не отвечает
    (тогда пользователь вводит модель вручную).
    """
    models, _err = list_models_ex(pc)
    return models


def chat_stream(pc: ProviderConfig, model: str, messages: list[dict],
                on_chunk, temperature: float = 0.7,
                on_reasoning=None, max_tokens: int | None = None,
                cancel=None) -> str:
    """Запрос со стримингом (SSE): on_chunk(delta) на каждый кусок ответа.

    OpenAI-совместимые серверы отдают поток строк вида:
        data: {"choices": [{"delta": {"content": "часть"}}]}
        data: [DONE]
    on_chunk вызывается синхронно по мере поступления — TUI перерисовывает
    ответ постепенно (как opencode/codex), а не ждёт весь ответ целиком.
    on_reasoning (необязательный) получает куски reasoning_content: серверы
    с включённым размышлением (unsloth studio) шлют их до финального ответа.
    Возвращает полный текст. Если сервер не поддерживает stream (пустой
    поток) — фолбэк на обычный chat().
    """
    ep = resolve_endpoint(pc)
    if not ep:
        raise ProviderError(f"у провайдера '{pc.name}' не задан endpoint (--connect)")
    payload: dict = {"model": model, "messages": messages,
                     "temperature": temperature, "stream": True}
    if max_tokens is not None:
        # Жёсткий лимит ответа для агентного цикла: не даём модели
        # «размышлять» на полстраницы вместо вызова тула.
        payload["max_tokens"] = max_tokens
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", **_auth_header(pc)}
    req = urllib.request.Request(f"{ep}/chat/completions", data=body,
                                 headers=headers)
    parts: list[str] = []
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            for raw in resp:  # построчно: SSE-события
                if cancel is not None and cancel():
                    raise ProviderError("агент остановлен пользователем")
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[len("data:"):].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except json.JSONDecodeError:
                    continue  # битый кадр SSE — пропускаем, не роняя поток
                choices = chunk.get("choices") or []
                delta = (choices[0] or {}).get("delta") or {}
                reason = delta.get("reasoning_content") or delta.get("reasoning")
                if reason and on_reasoning is not None:
                    on_reasoning(reason)
                piece = delta.get("content") or ""
                if piece:
                    parts.append(piece)
                    on_chunk(piece)
    except urllib.error.HTTPError as e:
        raise ProviderError(f"{pc.name}: HTTP {e.code}") from e
    except Exception as e:
        raise ProviderError(f"{pc.name}: {e}") from e
    text = "".join(parts)
    if not text:
        # сервер проигнорировал stream=True и вернул пустой поток —
        # обычный запрос как страховка
        return chat(pc, model, messages, temperature, max_tokens=max_tokens)
    return text


def chat(pc: ProviderConfig, model: str, messages: list[dict],
         temperature: float = 0.7, max_tokens: int | None = None,
         cancel=None) -> str:
    """Отправить запрос провайдеру, вернуть текст ответа.

    messages: [{"role": ..., "content": ...}, ...]
    Пока поддерживаем только OpenAI-совместимый формат;
    google/anthropic добавятся при необходимости.
    """
    ep = resolve_endpoint(pc)
    if not ep:
        raise ProviderError(f"у провайдера '{pc.name}' не задан endpoint (--connect)")
    if cancel is not None and cancel():
        raise ProviderError("агент остановлен пользователем")
    payload: dict = {"model": model, "messages": messages,
                     "temperature": temperature}
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", **_auth_header(pc)}
    req = urllib.request.Request(f"{ep}/chat/completions", data=body,
                                 headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read())
    except Exception as e:
        raise ProviderError(f"{pc.name}: {e}") from e
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        raise ProviderError(f"{pc.name}: неожиданный ответ: {data}") from e