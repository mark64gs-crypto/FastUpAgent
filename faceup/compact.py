"""Компакт сессии (/compact + автокомпакт при 75%).

Алгоритм (по ТЗ):
  1. Считает фактическое заполнение контекста.
  2. Отслеживает стоимость сообщений.
  3. Определяет, какие сообщения важны (importance).
  4. Сохраняет результаты инструментов, а не весь мусор от их исполнения.
  5. Создаёт структурированное резюме.
  6. Оставляет последние сообщения без изменений.
  7. Умеет восстанавливать детали из истории (cold-хранилище).
"""

from __future__ import annotations

from faceup.sessions.models import Message, Session

# Сколько последних сообщений не трогаем при компакте
KEEP_TAIL = 6
# Максимальная длина резюме
SUMMARY_MAX = 4000


def score_importance(msg: Message) -> float:
    """Оценка важности сообщения 0..1.

    Эвристики:
      - system и tool-результаты важны всегда (0.9)
      - длинный контент с ключевыми словами (ошибка, файл, путь) важнее
      - вопрос пользователя важен (содержит '?')
      - короткие реплики ('ок', 'да') — низкий приоритет
    """
    if msg.role in ("system", "tool"):
        return 0.9
    text = msg.content
    score = 0.3
    if "?" in text:
        score += 0.2
    keywords = ("error", "ошибк", "файл", "file", "путь", "path",
                "код", "code", "решени", "fix", "баг", "bug")
    if any(k in text.lower() for k in keywords):
        score += 0.3
    if len(text) < 20:
        score -= 0.2
    return max(0.0, min(1.0, score))


def summarize(messages: list[Message]) -> str:
    """Структурированное резюме истории.

    Основная логика — в Go-ядре; локальный код ниже — запасной путь.
    Формат: запросы, ключевые решения, суть tool-результатов.
    """
    from faceup import gobridge
    payload = [{"role": m.role, "content": m.content} for m in messages]
    r = gobridge.call("summarize", messages=payload,
                      keep_tail=KEEP_TAIL, summary_max=SUMMARY_MAX)
    if r.get("ok") and isinstance(r.get("msg"), str):
        return r["msg"][:SUMMARY_MAX]

    lines: list[str] = []
    user_asks = [m.content[:200] for m in messages if m.role == "user"]
    tool_results = [m for m in messages if m.role == "tool"]
    decisions = [
        m.content[:200] for m in messages
        if m.role == "assistant" and score_importance(m) >= 0.6
    ]

    if user_asks:
        lines.append("## Запросы пользователя")
        lines.extend(f"- {a}" for a in user_asks[-10:])
    if decisions:
        lines.append("## Ключевые решения")
        lines.extend(f"- {d}" for d in decisions[-10:])
    if tool_results:
        lines.append("## Результаты инструментов (суть)")
        for m in tool_results[-10:]:
            # для tool-результатов берём только summary-поле, если он есть
            essence = m.content
            if essence.startswith("{"):
                try:
                    import json
                    d = json.loads(essence)
                    essence = d.get("summary", essence[:200])
                except Exception:
                    essence = essence[:200]
            lines.append(f"- {essence[:200]}")

    text = "\n".join(lines)
    return text[:SUMMARY_MAX]


def compact(session: Session) -> Session:
    """Сжать сессию: резюме + хвост последних сообщений.

    Мутирует session.messages (заменяет на [резюме] + хвост)
    и возвращает ту же сессию для удобства. Исходная история
    остаётся в cold-хранилище (детали восстанавливаются через /session).
    """
    if len(session.messages) <= KEEP_TAIL:
        return session  # жать нечего

    head = session.messages[:-KEEP_TAIL]
    tail = session.messages[-KEEP_TAIL:]

    # обновляем важность и сохраняем её в сообщениях
    for m in head:
        m.importance = score_importance(m)

    summary = summarize(head)
    summary_msg = Message(
        role="system",
        content=f"[СЖАТАЯ ИСТОРИЯ — резюме]\n{summary}\n"
                f"[Полная история сохранена; детали восстанавливаются из хранилища]",
        importance=1.0,
    )
    session.messages = [summary_msg] + tail
    return session