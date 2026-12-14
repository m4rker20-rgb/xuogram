# xuoGram plugin-system

Плагин-система форка Telegram Desktop **xuoGram**. Плагины — WebAssembly-модули
в контейнерах `.moi`, ядро — Rust (wasmtime) + Zig (guard песочницы).

## Форматы

### .moi — контейнер плагина

```
MOI1 | ver u16 | reserved u16 | count u32
  [ path_len u32 | path utf-8 | crc32 u32 | len u64 | bytes ] × count
```
CRC каждого файла проверяется при чтении; пути строго относительные POSIX
(без `..`, `\`, `:` и абсолютных путей).

### manifest.toml

```toml
id = "message-translator"
author = "автор"
name = "Переводчик сообщений"
version = "1.2.0"
icon = "🌐"
platforms = ["android", "windows", "linux"]

[permissions]
read_messages = true
network = true
send_messages = false
modify_messages = true

[targets.windows]
entrypoint = "main.wash"          # какой файл запускать на этой платформе
hooks = ["on_outgoing_message", "register_command"]
```

Если секции `[targets.<платформа>]` нет — используется корневой `main.wash`.

### router.rout

`plugins/router.rout` — реестр: путь каждого плагина и его состояние вкл/выкл.
Генерируется plugin-host'ом.

```
plugins/
  router.rout
  message-translator/      ← папка по id, единственное место,
    manifest.toml            куда плагин может писать (WASI preopen)
    main.wash
```

## ABI (минимальная версия, WAT/wasm preview1)

Гость экспортирует:
- `memory`, `xuo_alloc(size) -> ptr` — bump-аллокатор гостя;
- `plugin_init()` — инициализация, регистрация команд;
- `hook_<имя>(ptr, len)` — обработчики (JSON-событие в гостевой памяти).

Гость импортирует из `"xuo"` (каждая — с проверкой permissions):
- `xuo_log(ptr, len)`
- `xuo_rewrite(ptr, len)` — требует `modify_messages`, работает только внутри хука сообщения
- `xuo_register_command(ptr, len)`
- `xuo_send_message(chat_id, ptr, len)` — требует `send_messages`

Импорты строго валидируются: чужие модули/имена = отказ запуска.
`wasi_snapshot_preview1`: сокеты — только при `network = true`.

## Песочница (Rust + Zig)

1. **WASI preopen ровно один каталог** — `plugins/<id>/` (виден гостю как `.` и `/`).
   Вне его ФС не существует. env/argv не наследуются.
2. **zig-guard** (`zig-guard/zig-guard.exe`): канонизация путей через realpath
   (симлинки, `..`), сравнение префикса с границей пути. Вызывается хостом
   перед установкой; ядро проверок — `allow <root> <path>`.
3. **Rust-сторона**: канонизация entrypoint'а (`manifest.resolve_entrypoint`),
   валидация путей архива, `router.plugin_dir` с проверкой префикса.
4. **wasmtime**: линейная память изолирована, trap'ы роняют только сам плагин.

## CLI

```
plugin-host pack <dir> <out.moi>          собрать .moi из папки
plugin-host unpack <in.moi> <dest>        распаковать
plugin-host install <file.moi> [--enable] установить в plugins/<id>/
plugin-host uninstall <id>                удалить папку + запись
plugin-host enable|disable <id>           вкл/выкл в router.rout
plugin-host list                          показать реестр
plugin-host run                           boot + демо-события + команды
```

`--plugins-dir <dir>` — переопределить папку plugins.
Переменная `XUOGRAM_ZIG_GUARD` — путь к бинарнику zig-guard.

## Быстрый старт

```bash
cd plugin-host && cargo build --release
cd ../zig-guard && zig build -Doptimize=ReleaseSafe
cd ../examples/message-translator
../../plugin-host/target/release/plugin-host pack . message-translator.moi
cd ../..
XUOGRAM_ZIG_GUARD=zig-guard/zig-out/bin/zig-guard.exe \
  plugin-host/target/release/plugin-host install examples/message-translator.moi --enable
plugin-host/target/release/plugin-host run
```

## Структура репозитория

```
xuogram/
  plugin-host/            Rust workspace
    crates/moi/           контейнер .moi
    crates/manifest/      manifest.toml: парсинг + валидация + entrypoint
    crates/router/        router.rout: реестр (пути, вкл/выкл)
    crates/host/          wasmtime-рантайм, hooks, песочница, CLI
  zig-guard/              Zig: страж песочницы (realpath-канонизация)
  examples/message-translator/   пример плагина (WAT → .moi)
  third_party/tdesktop/   исходники Telegram Desktop (референс хук-точек)
  docs/INTEGRATION.md     план врезки в tdesktop
```

## Возможности уровня Telethon (план хостов-хуков)

События: `on_incoming_message`, `on_outgoing_message`, `on_message_edit`,
`on_message_delete`, `on_chat_action`, `add_chat_action`, `register_command`,
`add_settings_page` — хост вызывает только хуки, объявленные в манифесте
платформы. Действия: send/edit/reply, get_chat_info, get_user_info — по мере
врезки в tdesktop (см. docs/INTEGRATION.md).
