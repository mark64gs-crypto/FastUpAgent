"""История ввода: ранее набранные сообщения и команды.

Стрелки вверх/вниз в поле ввода перелистывают то, что вводилось раньше
(как в шелле). История хранится в текстовом файле рядом с конфигом и
переживает перезапуски. Одна запись на строку.
"""

from __future__ import annotations

from pathlib import Path

MAX_HISTORY = 500  # предел: не раздуваем файл бесконечно


class InputHistory:
    """История с навигацией: up — старше, down — новее.

    pos — индекс текущей записи; pos == len(entries) означает «новый
    (ещё не отправленный) ввод». _draft — текст этого нового ввода,
    чтобы down вернул к нему после перелистывания.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.entries: list[str] = []
        self.pos: int = 0
        self._draft: str = ""
        self._load()

    # --- загрузка / сохранение -----------------------------------------
    def _load(self) -> None:
        """Прочитать историю из файла (если он есть)."""
        self.entries = []
        if self.path.exists():
            try:
                lines = self.path.read_text(encoding="utf-8").splitlines()
                self.entries = [l for l in lines if l.strip()][-MAX_HISTORY:]
            except OSError:
                self.entries = []
        self.pos = len(self.entries)

    def _save(self) -> None:
        """Записать историю в файл атомарно (сначала временный, потом rename)."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text("\n".join(self.entries[-MAX_HISTORY:]),
                           encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass  # история не критична: не роняем приложение ради неё

    # --- добавление ------------------------------------------------------
    def add(self, text: str) -> None:
        """Добавить запись при отправке. Пустые и дубли последней — пропуск."""
        text = text.strip()
        self._draft = ""
        if not text or (self.entries and self.entries[-1] == text):
            self.pos = len(self.entries)  # у самого нового ввода
            return
        self.entries.append(text)
        self.entries = self.entries[-MAX_HISTORY:]
        self.pos = len(self.entries)  # курс истории — после последней записи
        self._save()

    # --- навигация -------------------------------------------------------
    def set_draft(self, draft: str) -> None:
        """Запомнить текущий (новый) ввод перед уходом в историю."""
        self._draft = draft

    def up(self) -> str | None:
        """На запись старше. None — уже у самой старой, дальше не листаем."""
        if self.pos <= 0:
            return None
        self.pos -= 1
        return self.entries[self.pos]

    def down(self) -> str | None:
        """На запись новее. None — уже у самого нового ввода."""
        if self.pos >= len(self.entries):
            return None
        self.pos += 1
        if self.pos >= len(self.entries):
            return self._draft  # вернулись к новому (неотправленному) вводу
        return self.entries[self.pos]