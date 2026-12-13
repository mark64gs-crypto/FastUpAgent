"""FaceUpBruh — интересные факты об агенте.

Запуск:
  FaceUpBruh              — случайный факт
  FaceUpBruh --version    — версия beta 0.1.1
  python3 -m faceup.bruh  — то же без установки скрипта
"""

from __future__ import annotations

import random
import sys

import faceup

FACTS = (
    "Горячая сессия живёт в оперативной памяти: база не дёргается на каждое сообщение.",
    "Холодное хранилище сессий — PostgreSQL (или SQLite), поиск и восстановление не зависят от процесса.",
    "Tab переключает SAFE / RISK / FAST прямо посреди диалога.",
    "Автокомпакт запускается при заполнении контекста на 75%, а не после переполнения.",
    "terminal возвращает структурированный результат и рубит длинный вывод, чтобы не жечь токены.",
    "Изображение и видео из буфера обмена прикрепляются к сообщению как вложения.",
    "/safe-key физически не показывает модели ключ: тул получает маркер [KEY:id], а не секрет.",
    "Субагенты сначала просят модель ответить только «да» или «нет», и лишь потом запускаются параллельно.",
    "Агент считает фактическое заполнение контекста и стоимость каждого сообщения.",
    "Факты FaceUpBruh не повторяются, пока не кончится список.",
)


def next_fact(previous: str = "") -> str:
    """Вернуть факт, отличный от предыдущего (если есть выбор)."""
    choices = [fact for fact in FACTS if fact != previous] or list(FACTS)
    return random.choice(choices)


def main(argv: list[str] | None = None) -> int:
    """Точка входа консольного скрипта FaceUpBruh."""
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args or "-v" in args:
        print(f"FaceUpBruh {faceup.__version__} {faceup.__channel__}")
    elif "--help" in args:
        print(__doc__.strip())
    else:
        print(next_fact())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
