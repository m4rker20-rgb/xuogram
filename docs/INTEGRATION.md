# План интеграции plugin-system в Telegram Desktop (xuoGram)

Референс: `third_party/tdesktop` (актуальный master).

## 1. Точки перехвата (проверены по исходникам)

| Событие | Точка в tdesktop | Файл |
|---|---|---|
| Исходящее сообщение | `ApiWrap::sendMessage(MessageToSend&&, ...)` | `Telegram/SourceFiles/apiwrap.h:422` |
| — низкоуровневый вызов | `Histories::PrepareMessage<MTPmessages_SendMessage>` | `Telegram/SourceFiles/apiwrap.cpp:4738` |
| Редактирование | `Api::EditMessage*` (api_editing) | `Telegram/SourceFiles/api/api_editing.cpp` |
| Входящие updates | `Api::Updates::applyUpdates(...)` | `Telegram/SourceFiles/api/api_updates.h:37` |
| Входящий update (низкоуровневый) | `applyUpdateNoPtsCheck(const MTPUpdate&)` | `api_updates.h:41` |
| Удаление | updateDeleteMessages внутри `applyUpdates` | там же |
| Чат-экшены (typing и пр.) | `SendActionPainter` / sendAction stream | `Telegram/SourceFiles/history/history.h:297` |
| Команды `/cmd` | парсинг текста перед `sendMessage` | врезка в `HistoryWidget` |

## 2. Архитектура моста

```
tdesktop (C++)                    plugin-host (Rust cdylib)          wasm-плагин
────────────────                  ────────────────────────           ───────────
sendMessage()
  → xuo_bridge_outgoing(json)  →  Registry::dispatch(Event)      →  hook_on_outgoing_message
     ↑ rewrite обратно             (wasmtime, per-plugin Store)      xuo.rewrite(...)
  ← текст/JSON-ответ            ← PluginRuntimeState.rewrite
applyUpdates()
  → xuo_bridge_incoming(json)  →  hook_on_incoming_message
/xabout в HistoryWidget
  → xuo_bridge_command(name)   →  hook_command
```

- plugin-host собирается как **cdylib** (`crate-type = ["cdylib"]`): в C++ даём
  extern "C"-функции `xuo_bridge_*` + `xuo_boot(plugins_dir)`, `xuo_set_enabled(id, bool)`,
  `xuo_install(moi_path)`.
- Обмен — UTF-8 JSON (минимальная версия), позже WIT/component model
  (wasmtime 50 уже несёт component support).
- Обязанность хоста tdesktop: **не блокировать UI-поток** — dispatch в worker,
  rewrite применяется до постановки сообщения в очередь отправки.

## 3. Порядок работ

1. **`crates/host` → cdylib**: добавляем `crate-type = ["cdylib", "rlib"]`,
   extern "C" API (boot/install/enable/disable/dispatch_in/dispatch_out/command).
   Проверяем CLI-прогоном, затем через `LoadLibrary`/`dlopen` из теста на C.
2. **Врезка исходящих**: в `ApiWrap::sendMessage` до `PrepareMessage` — сериализуем
   `{chat_id, sender_id, text}` → dispatch → если пришёл rewrite, заменяем текст
   item'а. Отказ плагина = отправка без изменений (fail-open) или блокировка
   (решить: настройка per-plugin).
3. **Врезка входящих**: в `Api::Updates::applyUpdates` после материализации
   item'ов (там уже есть `Data::Session::requestMessageData`) — dispatch с
   `read_messages = true`.
4. **UI-страница настроек**: секция «Плагины» в Settings — список из router.rout,
   toggle вкл/выкл (вызов `xuo_set_enabled`), кнопка «Установить .moi»
   (FileDialog → `xuo_install`), отображение permissions.
5. **Регистрация команд**: плагины через `xuo_register_command` отдают список;
   HistoryWidget перед отправкой проверяет `/name` — если команда есть в
   реестре, текст уходит в `hook_command`, а не в сеть.
6. **Сеть-пермишен**: `network = true` → WASI TCP остаётся; в tdesktop-сборке
   добавить свой HTTP-экспорт `xuo_http_request` (через MTP::net или curl),
   чтобы трафик плагинов шёл через настройки прокси приложения.
7. **Android/Linux**: тот же cdylib; на Android плагины живут в
   `files/plugins/`, preopen тот же.

## 4. Безопасность при интеграции

- zig-guard остаётся вторым контуром: каждый install/entrypoint-резолв идёт
  через `zig-guard allow`.
- Плагин падает (trap) → Store пересоздаётся, плагин помечается `quarantine`
  в router.rout (enabled=false + причина), пользователь видит это в настройках.
- Импорт-лист проверяется ДО instantiate (уже реализовано).
- Ограничения ресурсов (TODO): fuel/epoch в wasmtime — лимит CPU на хук,
  лимит памяти через `Store::limiter`.

## 5. Статус

- [x] .moi-контейнер, manifest, router.rout, песочница (WASI preopen + импорт-контроль)
- [x] zig-guard
- [x] CLI + пример плагина (WAT)
- [ ] cdylib extern "C" API
- [ ] врезка sendMessage/applyUpdates
- [ ] UI настроек
- [ ] fuel/epoch-лимиты
