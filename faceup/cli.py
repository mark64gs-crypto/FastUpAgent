"""CLI FaceUp (вариант без GUI).

Команды из ТЗ:
  FaceUp                            — запуск TUI
  FaceUp --version                  — версия beta 0.1.1
  FaceUp --help                     — команды CLI
  FaceUp --config "..." --utils "..." — открыть конфиг в редакторе
  FaceUp --connect "endpoint" --api-key "..." --provider "..."
  FaceUp --question "..." --provider "..." --model "..."
  FaceUp --list-models
"""

from __future__ import annotations

import argparse
import sys

import faceup
from faceup.config import Config


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="FaceUp",
        description="FaceUpHarness — TUI-агент (beta 0.1.1)",
        add_help=False,
    )
    p.add_argument("--version", action="store_true",
                   help="показать версию")
    p.add_argument("--help", action="store_true",
                   help="показать команды CLI")
    p.add_argument("--config", metavar="ИМЯ",
                   help="открыть конфиг в редакторе (api, mcp, ssh-key, "
                        "list-session, tools)")
    p.add_argument("--utils", metavar="УТИЛИТА",
                   help="утилита для конфига (nvim, vim, vi, nano, emacs, "
                        "built-in)")
    p.add_argument("--connect", metavar="ENDPOINT",
                   help="подключить провайдера: endpoint")
    p.add_argument("--api-key", metavar="КЛЮЧ",
                   help="ключ для --connect")
    p.add_argument("--provider", metavar="ИМЯ",
                   help="имя провайдера")
    p.add_argument("--question", metavar="ВОПРОС",
                   help="быстрый вопрос LLM (без TUI)")
    p.add_argument("--model", metavar="МОДЕЛЬ",
                   help="модель для --question")
    p.add_argument("--list-models", action="store_true",
                   help="список моделей провайдера")
    return p


HELP_TEXT = """FaceUpHarness beta 0.1.1 — CLI

  FaceUp                              запустить TUI
  FaceUp --version                   версия
  FaceUp --help                      эта справка
  FaceUp --config ИМЯ --utils УТИЛИТА
                                    открыть конфиг (api, mcp, ssh-key,
                                    list-session, tools) в редакторе
                                    (nvim, vim, vi, nano, emacs, built-in)
  FaceUp --connect ENDPOINT --api-key КЛЮЧ --provider ИМЯ
                                    подключить провайдера
  FaceUp --question "..." --provider ИМЯ --model МОДЕЛЬ
                                    быстрый вопрос LLM
  FaceUp --list-models              список моделей провайдера
"""


def _open_config(name: str, utils: str) -> int:
    """Открыть секцию конфига в редакторе."""
    from faceup.editor import open_config_section
    cfg = Config.load()
    return open_config_section(cfg, name, utils)


def _quick_question(cfg: Config, question: str, provider: str, model: str) -> int:
    """--question: разовый запрос к провайдеру без TUI."""
    from faceup import providers
    pc = cfg.providers.get(provider)
    if pc is None:
        print(f"Провайдер '{provider}' не подключён. Сначала --connect.",
              file=sys.stderr)
        return 1
    model = model or cfg.model
    if not model:
        print("Укажите --model.", file=sys.stderr)
        return 1
    try:
        answer = providers.chat(pc, model, [{"role": "user", "content": question}])
    except providers.ProviderError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 1
    print(answer)
    return 0


def _list_models(cfg: Config, provider: str) -> int:
    """--list-models: модели провайдера (endpoint, иначе каталог)."""
    from faceup import model_catalog, providers
    name = provider or cfg.provider
    pc = cfg.providers.get(name)
    if pc is None:
        print(f"Провайдер '{name}' не подключён.", file=sys.stderr)
        return 1
    models, err = providers.list_models_ex(pc)
    if err:
        print(f"Endpoint жив, но ответил {err} — сервер требует ключ "
              f"(--api-key при --connect или смена ключа в TUI /model -> c).")
    if not models:
        # endpoint не отвечает — как в TUI: каталог моделей (models.dev)
        model_catalog.ensure_fresh(cfg.path())
        models = model_catalog.models_for(name, cfg.path())
        if models:
            print("Модели в каталоге (models.dev):")
    if not models:
        print("Список недоступен (endpoint не отвечает, каталог пуст). "
              "Модель можно ввести вручную в TUI (/model).")
        return 0
    for m in models:
        print(m)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.version:
        print(f"FaceUpHarness {faceup.__version__} {faceup.__channel__}")
        return 0

    if args.help:
        print(HELP_TEXT)
        return 0

    cfg = Config.load()

    if args.config:
        return _open_config(args.config, args.utils or "built-in")

    if args.connect:
        if not args.provider:
            print("--provider обязателен для --connect.", file=sys.stderr)
            return 1
        from faceup.commands.provider_cmds import add_provider

        class _Ctx:  # минимальный контекст для CLI-варианта
            config = cfg

        print(add_provider(_Ctx(), args.provider, args.connect,
                           args.api_key or ""))
        # сразу проверяем endpoint: какие модели на нём есть (как в TUI);
        # если не отвечает — каталог моделей (models.dev, как в opencode)
        from faceup import model_catalog, providers
        pc = cfg.providers.get(args.provider)
        if pc is not None:
            models = providers.list_models(pc)
            if models:
                print("Модели на endpoint:")
            else:
                model_catalog.ensure_fresh(cfg.path())
                models = model_catalog.models_for(args.provider, cfg.path())
                if models:
                    print("Endpoint не отвечает — модели из каталога "
                          "(models.dev):")
                else:
                    print("Endpoint не отвечает или не отдал список моделей — "
                          "модель можно ввести вручную в TUI (/model).")
            for m in models:
                print(f"  {m}")
        return 0

    if args.question:
        return _quick_question(cfg, args.question,
                               args.provider or cfg.provider,
                               args.model or cfg.model)

    if args.list_models:
        return _list_models(cfg, args.provider or "")

    # без аргументов — запускаем TUI
    if not sys.stdin.isatty():
        print("TUI требует терминал (stdin не isatty). "
              "Используй CLI-флаги: --question, --version, --help.",
              file=sys.stderr)
        return 1
    from faceup.tui.app import TUIApp
    TUIApp(cfg).run_curses()
    return 0