# FaceUpHarness — beta 0.1.1

TUI-агент для работы с LLM-провайдерами. Python отвечает за TUI, сессии и
провайдеры; Go-часть (`go/faceup-tools`) — рабочий мост для безопасности,
ядро-утилит и нативных тулов, а не просто заготовка.

## ВНИМАНИЕ / DISCLAIMER

FaceUpHarness 0.1.1 — **тестовая beta-версия**, а не готовый стабильный продукт.

- Функции `safe-key`, `sudo`, `subagents`, MCP, RAG, skills и работа с внешними
  хостами являются тестовыми и не дают гарантий.
- **Автор не несёт ответственности** за ущерб, потерю данных, расходы,
  действия агента или ошибки, возникшие при использовании этого ПО.
- Проверяйте команды и данные сами; используйте на свой страх и риск.
- То же предупреждение показывается при старте сессии в TUI и в `/help`.

## Установка и пакеты

См. [INSTALL.md](INSTALL.md) — исходники, deb/rpm/tar.zst/zip, Nix, Gentoo,
архитектуры i386/x86_64/amd64/armv7/armv8/aarch64 и Windows i386/amd64/arm64.

## Запуск

```bash
python3 -m faceup                 # TUI
python3 -m faceup --version
python3 -m faceup --help
python3 -m faceup --connect "https://api.example.com/v1" --api-key "..." --provider custom
python3 -m faceup --question "привет" --provider custom --model model-name
python3 -m faceup --list-models
```

Быстрая установка: `install.sh` (Linux/macOS) или
`packaging/windows/install.ps1` (Windows) — см. [INSTALL.md](INSTALL.md).

В TUI: `/connect`, `/model`, `/theme`, `/mcp`, `/mcp-import`, `/rag`,
`/skills`, `/safe-key`, `/doctor`.

## Структура

```text
faceup/
├── cli.py, config.py, providers.py, prompts.py
├── compact.py, context.py          # сжатие и учёт контекста
├── security.py, gobridge.py        # safe-key/sudo + вызовы Go-ядра
├── diagnostics.py                  # /doctor + vision-проверка экрана
├── sessions/                       # hot (RAM) и cold (SQLite/PostgreSQL)
├── tools/                          # terminal, файлы, MCP, RAG, web, OS, subagents
└── tui/
    ├── app.py                      # состояние и сборка приложения
    ├── modal_hooks.py              # модалки /model, /rag, /mcp, /safe-key...
    ├── render.py                   # темы, чат, редактор, выделение
    ├── loop.py                     # главный цикл и фоновый агент
    └── modals.py, theme.py, i18n.py
go/faceup-tools/                    # безопасность, ядро, тулы (JSON-RPC по stdio)
packaging/                          # сборки и шаблоны пакетов
```

## Команды TUI

| Команда | Что делает |
|---|---|
| `/new`, `/session`, `/fork`, `/compact` | сессии и контекст |
| `/connect`, `/model`, `/update-provider` | провайдеры и модели |
| `/rag`, `/mcp`, `/mcp-import`, `/skills`, `/safe-key` | базы, MCP, скилы, ключи |
| `/folder`, `/sudo`, `/think`, `/theme`, `/language` | настройки |
| `/plan`, `/work`, `/fast`, `/style` | режимы ответа/работы |
| `/search <запрос>`, `/doctor`, `/version`, `/help`, `/exit` | поиск, диагностика, справка, выход |

Клавиши: `Tab` — safe/risk/fast, `Esc×2` — остановить задачу агента,
`Ctrl+Q` — выход, PgUp/PgDn и колесо — прокрутка, `Ctrl+V/C/X/Z/Y/A` —
буфер обмена и undo/redo, `Shift+←/→` и `Alt+B/F` — выделение/слово.

## Сессии

- **HOT**: текущая сессия в памяти; `/new`, `/fork`, `/session` работают без БД.
- **COLD**: SQLite-файл рядом с конфигом или PostgreSQL при `db_url`.
- До `/compact` полная история сохраняется в таблицу `history_archive`.

## Безопасность

- `safe-key`: модель видит только `[KEY:id]`; реальные ключи подставляются
  только в исходящие аргументы тулов.
- `sudo`: `fast` — всё сразу, кроме sudo; `risk` — всё без запроса;
  `safe` — каждый вызов через подтверждение.
- Диагностика: `/doctor` и тул `vision_check` делают компактный скриншот
  с размером, средним цветом и долей непустых пикселей, без base64 в чате.

## Известные ограничения

- Интерактивный OAuth для remote MCP не реализован — нужен внешний токен.
- `websearch` зависит от публичного Bing HTML и Wikipedia API.
- `playsearch` использует локальный headless Chromium, если он есть;
  это не полноценный Playwright и не обход капч.
- RAG — простой поиск по словам, без эмбеддингов.
- Публичный архив не включает тесты и бенчмарки.

MIT License. См. [LICENSE](LICENSE).
