# Go-ядро FaceUpHarness

Один бинарник `faceup-tools`, протокол — JSON-строки по stdin/stdout.
Логика разложена по файлам и пакетам — в `main.go` только цикл чтения.

```
main.go             точка входа: scanner -> bridge.Dispatch -> stdout
protocol/
  protocol.go       Request / Response / Msg
  args.go           ArgString / ArgInt / ArgMessages
security/
  state.go          состояние хранилища ключей
  vault_load.go     загрузка JSON {id: secret}
  vault_censor.go   реальные ключи -> [KEY:id]
  vault_restore.go  [KEY:id] -> реальные ключи
  is_sudo.go        проверка префикса sudo
  sudo_approve.go   risk / fast / safe
core/
  estimate_tokens.go  оценка токенов
  importance.go       важность сообщения
  summarize.go        структурированное резюме
  compact.go          резюме + хвост
  text.go             Cut / Last
tools/
  time.go             текущее время (Go)
  terminal.go         sh -c с лимитом вывода
bridge/
  dispatch.go         маршрутизация
  security.go         вызовы пакета security
  core.go             вызовы пакета core
  tools.go            вызовы пакета tools
```

Python-сторона — `faceup/gobridge.py` (один долгоживущий процесс,
синхронный вызов `gobridge.call(tool, **args)`).
