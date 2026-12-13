"""Учёт контекста: заполнение, стоимость сообщений, автокомпакт.

Считает фактическое заполнение контекстного окна и стоимость.
При достижении порога (по умолчанию 75%) запускает компакцию
(faceup/compact.py), а не ждёт, пока контекст кончится.
"""

from __future__ import annotations

from faceup.config import Config
from faceup.sessions.models import Session

# Приблизительные цены $ за 1K токенов (input/output).
# Только для ориентировочного учёта; реальные цены — у провайдера.
PRICE_PER_1K = {
    "default": (0.001, 0.002),
    "gpt": (0.0025, 0.01),
    "claude": (0.003, 0.015),
    "glm": (0.0006, 0.0009),
    "deepseek": (0.00028, 0.00042),
    "kimi": (0.0006, 0.0017),
}


def estimate_tokens(text: str) -> int:
    """Оценка токенов: основная логика в Go-ядре, локально — запасной путь.

    ~4 символа на токен (латиница), ~2 символа на токен (кириллица/CJK).
    """
    from faceup import gobridge
    r = gobridge.call("estimate_tokens", text=text)
    if r.get("ok") and isinstance(r.get("tokens"), int):
        return r["tokens"]
    cyrillic = sum(1 for c in text if "\u0400" <= c <= "\u04FF")
    other = len(text) - cyrillic
    return cyrillic // 2 + other // 4 + (1 if (cyrillic % 2 or other % 4) else 0)


def price_for(model: str) -> tuple[float, float]:
    """Цены (input, output) за 1K токенов для модели."""
    m = model.lower()
    for key, prices in PRICE_PER_1K.items():
        if key != "default" and key in m:
            return prices
    return PRICE_PER_1K["default"]


class ContextTracker:
    """Считает заполнение контекста и стоимость по сессии."""

    def __init__(self, config: Config) -> None:
        self.config = config

    def fill_ratio(self, session: Session) -> float:
        """Доля заполненного контекста: 0.0 .. 1.0."""
        used = session.total_tokens()
        return min(used / self.config.context_window, 1.0)

    def status_line(self, session: Session, label: str = "Context") -> str:
        """Строка для статус-бара TUI: 'Context: 128647 / 1000000'.

        label — локализованное слово («Контекст» / «Contexto» / «Context»);
        числа и разделитель от языка не зависят.
        """
        return f"{label}: {session.total_tokens()} / {self.config.context_window}"

    def account_message(self, session: Session, role: str, text: str) -> float:
        """Посчитать токены и стоимость сообщения, записать в Message.

        Возвращает стоимость сообщения. Вызывается после каждого
        user/assistant сообщения.
        """
        tokens = estimate_tokens(text)
        in_price, out_price = price_for(session.model)
        cost = tokens / 1000 * (in_price if role == "user" else out_price)
        # находим последнее сообщение этой роли и обновляем
        for m in reversed(session.messages):
            if m.role == role and m.tokens == 0:
                m.tokens = tokens
                m.cost = round(cost, 6)
                break
        return cost

    def should_autocompact(self, session: Session) -> bool:
        """Пора ли компактить: контекст заполнен >= порога."""
        return self.fill_ratio(session) >= self.config.autocompact_threshold