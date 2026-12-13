# FaceUpHarness — beta 0.1.0

TUI-агент для работы с LLM-провайдерами. Языки: Python (ядро) + Go (заготовка под будущие нативные тулы).

## ВНИМАНИЕ

FaceUpHarness 0.1.0 beta — **тестовая версия**. Функции `safe-key`, `sudo`, `subagents` и работа с внешними хостами являются тестовыми и не дают гарантий. Проверяйте команды и данные сами; **вы несёте полную ответственность за действия агента**. То же предупреждение показывается при старте сессии в TUI и в `/help`.

## Установка и пакеты

См. [INSTALL.md](INSTALL.md) — исходники, deb/rpm/tar.zst/zip, Nix, Gentoo, архитектуры i386/x86_64/armv7/armv8.

## Запуск

```bash
# TUI
python3 -m faceup
# или после установки: faceup

# CLI без GUI
python3 -m faceup --version
python3 -m faceup --help
python3 -m faceup --connect "https://api.deepseek.com/v1" --api-key "sk-..." --provider deepseek
python3 -m faceup --question "привет" --provider deepseek --model deepseek-chat
python3 -m faceup --list-models --provider deepseek
python3 -m faceup --config api --utils nvim
```

## Структура

```
faceup/
├── cli.py              # FaceUp CLI (--version, --help, --config, --connect, --question, --list-models)
├── config.py           # конфиг (JSON), реестр провайдеров
├── context.py          # учёт контекста: заполнение, стоимость, автокомпакт при 75%
├── compact.py          # /compact: резюме истории, сохранение tool-результатов
├── editor.py           # встроенный/внешний редактор конфигов
├── security.py         # safe-key (цензура ключей) и sudo-гейт
├── providers.py        # OpenAI-совместимый клиент для всех провайдеров
├── sessions/
│   ├── models.py       # Session, Message
│   ├── hot.py          # уровень 1: текущая сессия в RAM
│   └── cold.py         # уровень 2: PostgreSQL / SQLite
├── commands/           # все /команды TUI
├── tools/
│   ├── terminal.py     # shell с экономным структурированным выводом
│   ├── subagents.py    # да/нет-проверка + параллельное исполнение
│   ├── websearch.py    # свой поисковик (SearXNG) + playsearch
│   └── os_tool.py      # окна/экран рабочего стола
└── tui/
    ├── app.py          # главный цикл (расположение как у pi)
    ├── modals.py       # модалки как у opencode
    ├── theme.py        # стили как у codex
    └── i18n.py         # ru / es / en
```

## Команды TUI

| Команда | Что делает |
|---|---|
| `/new` | новая сессия |
| `/session` | выбор сессии из холодного хранилища |
| `/fork` | новая сессия от выбранного сообщения |
| `/compact` | сжатие контекста (резюме + хвост) |
| `/connect` | добавить провайдера |
| `/model` | выбор модели и провайдера |
| `/update-provider` | обновить провайдера |
| `/rag` | подключить свою базу знаний |
| `/mcp` | подключить кастомный MCP-сервер |
| `/skills` | скилы |
| `/folder` | папка работы агента |
| `/sudo` | права администратора (с подтверждением) |
| `/safe-key` | ключи, которые модель не видит |
| `/think` | режимы размышления |
| `/plan` | планирование: вопросы, шаблон, риски |
| `/fast` | да/нет + вероятность |
| `/style` | дизайн силами агента |
| `/theme`, `/language`, `/version`, `/help` | оформление и справка |

**Tab** — уровни: `fast` (всё сразу, кроме sudo) → `risk` (всё без разрешения) → `safe` (всё через разрешение).

## Сессии

- **Уровень 1 (hot):** текущая сессия в оперативной памяти — без обращения к БД.
- **Уровень 2 (cold):** PostgreSQL (`db_url` в конфиге) или встроенный SQLite. Поиск, возобновление, история для восстановления после компакта.

## Безопасность

- **safe-key:** модель видит только маркеры `[KEY:id]`; реальные ключи подставляются только при отправке наружу.
- **sudo:** по умолчанию выключено; включается через `/sudo` с подтверждением пользователя.

## FaceUpBruh

Интересные факты об агенте:

```bash
FaceUpBruh              # случайный факт
FaceUpBruh --version    # beta 0.1.0
python3 -m faceup.bruh  # без установки скрипта
```

## Вложения и поиск

- **/think** влияет на системный промпт; после тулов при включённом режиме
  агент делает финальную проверку и даёт ответ (цикл завершения).
- **Ctrl+V** в TUI вставляет текст, а изображения и видео из буфера обмена
  сохраняет в `~/.faceup/clipboard` и прикрепляет к сообщению (изображения
  уходят модели как `data:image/...;base64`).
- **websearch** использует свой SearXNG (`searxng_url` в конфиге); без него
  работают запасные публичные источники.
- **playsearch** использует Playwright с постоянным профилем (JS, капча,
  консоль браузера), если он установлен; иначе HTTP-навигатор.
- Набросок интерфейса лежит в `samples/UI-набросок.txt`.

## Тесты

```bash
python3 tests/test_all.py
python3 tests/test_bruh_media.py
```