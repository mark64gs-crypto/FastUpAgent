# Установка FaceUpHarness 0.1.1 beta

> ВНИМАНИЕ: это тестовая beta-версия. Автор не несёт ответственности за
> ущерб, потерю данных, расходы или действия агента. Используйте на свой
> страх и риск; проверяйте команды и результаты сами.

Требования: **Python ≥ 3.11**, Go ≥ 1.22 (только для сборки), терминал с UTF-8
и 256 цветами (`TERM=xterm-256color`). PostgreSQL нужен только если задаёшь
`db_url = postgresql://…`; по умолчанию используется SQLite-файл рядом с конфигом.

## Автоустановка (рекомендуется)

Linux/macOS:

```bash
curl -fsSL https://raw.githubusercontent.com/mark64gs-crypto/FastUpAgent/v0.1.1-beta/install.sh | sh
# или с указанием префикса:
FACEUP_PREFIX="$HOME/.local" sh install.sh
```

Скрипт сам определяет ОС/архитектуру, качает готовый архив релиза
`v0.1.1-beta`, а если его нет — клонирует репозиторий и собирает из
исходников. Ставит в `$HOME/.local` и создаёт `~/.local/bin/faceup`.

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/mark64gs-crypto/FastUpAgent/v0.1.1-beta/packaging/windows/install.ps1 | iex
# или локально:
.\packaging\windows\install.ps1
```

Скрипт качает windows-архив под вашу архитектуру (или собирает из
исходников), ставит `windows-curses` и создаёт команду `faceup`.

## Из исходников

```bash
git clone <repo> faceup
cd faceup
python3 -m pip install -e .          # или: python3 -m venv .venv && . .venv/bin/activate
(cd go/faceup-tools && go build -o faceup-tools .)
python3 -m faceup                    # TUI
FaceUp --config api --utils nvim     # настроить провайдера
```

В TUI: `/connect`, `/model`, `/theme`, `/mcp`, `/mcp-import`, `/rag`, `/skills`, `/safe-key`, `/doctor`.

## Готовые пакеты

Сборка (`dist/`):

```bash
python3 packaging/build.py linux x86_64 tar.zst
python3 packaging/build.py linux amd64 deb       # нужен dpkg-deb
python3 packaging/build.py linux amd64 rpm       # нужен rpmbuild
python3 packaging/build.py windows amd64 zip
python3 packaging/build.py linux armv7 tar.gz    # GOARM=7
python3 packaging/build.py linux armv8 tar.zst   # GOARCH=arm64
```

Поддерживаемые цели: `linux i386|x86_64|amd64|armv7|armv8|aarch64`,
`windows i386|amd64|arm64`. Форматы: `tar.gz`, `tar.zst`, `zip`, `deb`, `rpm`.

Установка:

- `tar.zst`: `tar --use=zstd -xf faceup-0.1.1-linux-x86_64.tar.zst && cd … && ./bin/faceup`
- `tar.gz`: `tar xzf … && cd … && ./bin/faceup`
- Windows: распаковать zip, запустить `install.ps1` из PowerShell (нужен Python 3.11+; `windows-curses` поставится автоматически), затем `faceup`.
- `deb`: `sudo dpkg -i faceup_0.1.1_amd64.deb`
- `rpm`: `sudo rpm -i faceup-0.1.1-1.x86_64.rpm`
- Nix (flake): `nix profile install .#faceup` из каталога `packaging/`, либо `nix profile install ./packaging/faceup.nix`
- Gentoo: скопировать `packaging/faceup-0.1.1.ebuild` в local overlay, `emerge =app-misc/faceup-0.1.1`.

## Конфиг

По умолчанию `~/.config/faceup/faceup.json` (или путь в `FACEUP_CONFIG`).
Секции: `provider`, `model`, `providers`, `mcp_servers`, `rag_bases`,
`skills`, `ssh_keys_file`, `context_window`, `autocompact_threshold`.

MCP: локальные stdio-серверы и remote HTTP (поле `type: "remote"`, `url`,
`token`/`token_env`). Интерактивный OAuth-логин не реализован — токен нужно
получить внешне. `playsearch` использует локальный headless Chromium из
`~/.cache/ms-playwright`, если он есть; иначе HTTP-fallback.

Безопасность: `safe-key` заменяет секреты на `[KEY:id]` во всей истории и
подставляет реальные значения только в исходящие аргументы тулов.
