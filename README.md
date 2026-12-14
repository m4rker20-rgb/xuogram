# xuoGram 0.2alpha

> **Версия 0.2alpha** — ранняя разработка. API плагинов и хост-точки
> могут меняться между релизами.

**xuoGram** — форк **Telegram Desktop** (Windows) со встроенной системой WASM-плагинов.
Никаких встроенных плагинов и минимальные правки приложения: **сам Telegram работает
штатно, а изменения вносит плагин** через хост-точки (hooks). Всё исполняется в
песочнице wasmtime; доступ к возможностям — только через permissions в манифесте
плагина (`manifest.toml`).

```
┌────────────────────────────────────────────────────────────────────┐
│                        Telegram Desktop (C++)                      │
│                                                                    │
│  Chat / Gifts / Payments / Settings ...  (штатный код, без правок) │
│      │                    │                       │                │
│      ▼                    ▼                       ▼                │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │                gram/ (мост xuoGram, ~3300 строк)             │   │
│  │   plugins_bridge.cpp — dispatch хуков в хост, ask/notify     │   │
│  │   ui_dom.cpp — UI-DOM: снимок дерева, применение правок      │   │
│  │   ui_overlay.cpp — плавающие виджеты (blur, drag)            │   │
│  │   settings_xuogram.cpp — панель управления плагинами         │   │
│  └──────────────────────────┬──────────────────────────────────┘   │
│                             │ extern "C" (статическая линковка)    │
└─────────────────────────────┼──────────────────────────────────────┘
                              ▼
┌────────────────────────────────────────────────────────────────────┐
│            plugin-host (Rust + wasmtime 50, ~2900 строк)           │
│                                                                    │
│  router.rout — реестр установленных плагинов                       │
│  Registry — загрузка .moi, sandbox, dispatch hooks                 │
│  settings_store — декларативные настройки плагинов (settings.toml) │
│  guard — второй контур песочницы: zig-guard (realpath)             │
└──────────────────────────┬─────────────────────────────────────────┘
                           │ WASI (preopen только папки плагина)
                           ▼
┌────────────────────────────────────────────────────────────────────┐
│                     Плагины: <app>/plugins/*.moi                   │
│      main.wash (WebAssembly Text) + manifest.toml                  │
│      функции hook_<имя>(ptr, len) получают JSON-событие            │
└────────────────────────────────────────────────────────────────────┘
```

## Состав репозитория

| Каталог | Что внутри |
|---|---|
| `tdesktop-gram/` | Все правки клиента: `gram/` целиком + `settings_xuogram.*`. Копируются в `Telegram/SourceFiles/` |
| `plugin-host/` | Rust-workspace: `crates/host` (рантайм), `crates/bridge` (extern "C"), `crates/manifest`, `crates/router`, `crates/moi` (контейнер .moi), CLI |
| `zig-guard/` | Второй контур песочницы: канонизация путей (realpath), границы плагин-песочниц (Zig 0.17) |
| `examples/` | 7 плагинов-примеров: calculator, echo-reply, settings-demo, message-translator, gift-test, ui-play, overlay |
| `docs/` | `INTEGRATION.md` (детали интеграции), `README-plugin-host.md` (архитектура хоста) |
| `tools/` | `bundle_src.py` (сборка этого каталога), конфиг сборки статической либы |

## Что реализовано на данный момент

### Ядро плагинов

| Возможность | Статус |
|---|---|
| Контейнер `.moi` (Magic: `MOI1`, CRC32) | ✅ |
| Рантайм wasmtime 50 + WASI (preopen только папки плагина) | ✅ |
| Permissions: `read_messages`, `send_messages`, `modify_messages`, `network`, `ui_read`, `ui_write` | ✅ |
| Модель «опасное без permission = мягкий no-op + лог» | ✅ |
| Декларативные настройки из манифеста (switch/text/number/select/slider), UI строит хост | ✅ |
| Панель управления плагинами в настройках ТГ (вкл/выкл/удалить/установить .moi) | ✅ |
| zig-guard: realpath-канонизация, границы песочниц | ✅ |
| Команды плагинов (`/команда`) | ✅ |

### Хост-точки (hooks)

| Хук | Тип | Назначение |
|---|---|---|
| `on_incoming_message` | rewrite | входящее сообщение (modify_messages) |
| `on_outgoing_message` | rewrite | исходящее сообщение (modify_messages) |
| `on_message_edit` | rewrite | правка сообщения |
| `on_message_delete` | notify | удаление сообщения |
| `on_chat_action` / `add_chat_action` | notify | действия чата |
| `register_command` / `add_settings_page` | init | регистрация команд/страниц настроек |
| `payments.send` | **deny** | отмена оплаты плагином (`{"action":"deny"}`) |
| `payments.paid` | notify | успешная оплата |
| `balance.updated` | notify | изменение баланса звёзд/TON |
| `gift.update` | notify | приход/обновление подарков |
| `gift.send` | **ask** | отправка подарка: `local` (без оплаты) / `deny` |
| `balance.get` | **ask** | подмена показываемого баланса (`{"action":"override"}`) |
| `ui.ready` / `ui.changed` | **ask+edits** | UI-DOM: снимок дерева → правки виджетов |

### UI-DOM — универсальный доступ плагинов к интерфейсу

```
 Клиент                         Плагин
 ──────                         ──────
 1. снимок QWidget-дерева ────▶ hook_ui.ready(payload {"tree":...})
                                 │
 2. плагин ищет узлы ◀────────── xuo.ui_find(name)
    и копит правки ──────────── xuo.ui_set / xuo.ui_invoke / xuo.ui_create
                                 │
 3. клиент применяет правки ◀── rewrite {"ui_edits":[...]}
    + реестр правок с QPointer и таймером reapply 2с
      (правки переживают пересоздание виджетов)
```

| Импорт | Действие |
|---|---|
| `xuo.ui_find(node)` | найти узел в снимке (objectName / класс, без учёта регистра) |
| `xuo.ui_set(node, props)` | свойства: `visible, enabled, opacity, text, tooltip, style_sheet, x, y, width, height` |
| `xuo.ui_invoke(node, action)` | `click, hide, show, enable, disable` |
| `xuo.ui_create(node, props)` | создать виджет: пока `xuo-overlay-*` — плавающая плашка (скругление, blur, drag мышью) |

### Подарки и баланс (gift-test)

| Сценарий | Как работает |
|---|---|
| `.gift <звёзды> [подпись]` | локальная карточка подарка в диалоге, списание с виртуального баланса |
| Покупка NFT с ресейла (звёзды/TON) | полный путь как настоящая: служебная строка, тост, обновление списков, переход в чат, «Подробнее» — без оплаты и сервера |
| Виртуальный баланс звёзд/TON | настройки плагина; `balance.get` подменяет показываемый баланс в «Звёздах Telegram» |

## Сборка

### Предварительные требования

- **tdesktop** build-окружение (см. [официальную инструкцию](https://github.com/telegramdesktop/tdesktop/blob/dev/docs/building-msvc.md)): VS2022, Qt 6.12, Windows SDK
- **Rust** 1.100+ (toolchain `1.100.0`), MSVC target
- **Zig** 0.17 (для zig-guard, опционально — guard работает и без него, Rust-проверки остаются)

### 1. Интеграция правок в дерево tdesktop

```bash
# Скопировать правки клиента в исходники tdesktop:
cp -r tdesktop-gram/.  /path/to/tdesktop/Telegram/SourceFiles/gram/
# (settings_xuogram.* ложатся в settings/sections/)

# В Telegram/CMakeLists.txt зарегистрировать файлы (см. gram/*.cpp)
# и статическую либу хоста:
#   set(PLUGINS_HOST_LIB "E:/TBuild/Libraries/win64/tdesktop_rust/out/lib/tdesktop_rust.lib")
#   target_link_libraries(Telegram PRIVATE ${PLUGINS_HOST_LIB}
#       ws2_32 ntdll userenv synchronization legacy_stdio_definitions)
```

### 2. Хост плагинов (Rust staticlib)

```bash
cd zig-guard && zig build -Doptimize=ReleaseSafe   # опционально

# Синхронизация исходников хоста в клиентский build-каталог:
python tools/bundle_src.py    # собирает xuoGram_src
# (в реальном pipeline — копирование crates в TBuild/Libraries/win64/xuogram-host)

# Сборка статической библиотеки, вшиваемой в Telegram.exe:
cd E:/TBuild/Libraries/win64/tdesktop_rust
RUSTUP_TOOLCHAIN=1.100.0 cargo rustc --lib --release \
  --crate-type staticlib --crate-type cdylib \
  --target x86_64-pc-windows-msvc \
  --config E:/Проекты/xuogram/tools/cargo-release-xuogram.toml
cp target/x86_64-pc-windows-msvc/release/tdesktop_rust.lib out/lib/
```

### 3. Клиент

```bash
cd E:/TBuild/tdesktop/out
cmake --build . --config Release --target Telegram -- -m
cp Release/Telegram.exe <папка-установки>/Telegram.exe
```

### 4. Сборка/установка плагина

```bash
cd plugin-host
cargo build --release
./target/release/plugin-host.exe pack examples/overlay out/overlay.moi
./target/release/plugin-host.exe --plugins-dir <app>/plugins install out/overlay.moi --enable
# CLI также умеет: unpack, uninstall, enable/disable, list, run,
# и тестовые прогоны: calc, cfg, echo, gift, ui [имя-примера] [--set k=v]
```

## Документация по плагинам

> **Полное описание**: [`docs/README-plugin-host.md`](docs/README-plugin-host.md) — архитектура хоста,
> [`docs/INTEGRATION.md`](docs/INTEGRATION.md) — детали интеграции с клиентом.
> Ниже — выжимка для быстрого старта.

### Структура плагина

Плагин — это `.moi`-контейнер (упаковывается CLI-командой `pack`) с двумя файлами:

**`manifest.toml`** — идентификация, permissions, декларативные настройки, хуки:

```toml
id = "overlay"
name = "Overlay"
version = "1.0.0"
platforms = ["windows"]

[permissions]
ui_read = true        # доступ к снимку дерева виджетов
ui_write = true       # правки интерфейса (ui_set/ui_invoke/ui_create)

[[settings.item]]
type = "switch"       # switch | text | number | select | slider | header | divider
id = "show"
title = "Показывать оверлей"
default = true

[[settings.item]]
type = "number"
id = "width"
title = "Ширина (px)"
default = 240
min = 60

[targets.windows]
entrypoint = "main.wash"
hooks = ["ui.ready", "ui.changed"]
```

**`main.wash`** — WebAssembly Text. Экспортирует `plugin_init`, `xuo_alloc`
и хуки `hook_<имя>(ptr, len)` — JSON-событие пишется хостом в память гостя:

```wat
(module
  (import "xuo" "log" (func $log (param i32 i32)))
  (import "xuo" "setting_get" (func $setting_get (param i32 i32 i32) (result i32)))
  (import "xuo" "ui_create" (func $ui_create (param i32 i32 i32 i32) (result i32)))

  (memory (export "memory") 2)

  ;; bump-heap для аллокаций
  (global $heap (mut i32) (i32.const 65536))
  (func $xuo_alloc (export "xuo_alloc") (param $size i32) (result i32)
    ...)

  (func $plugin_init (export "plugin_init") ...)

  ;; ИМЯ ЭКСПОРТА = ИМЯ ХУКА ТОЧКА-В-ТОЧКУ (hook_ui.ready, не hook_ui_ready!)
  (func $hook_ui.ready (export "hook_ui.ready") (param $ptr i32) (param $len i32)
    ;; собирать props и вызвать ui_create...
    ...)
)
```

### API плагина (импорты `xuo.*`)

| Импорт | Сигнатура | Назначение |
|---|---|---|
| `log` | `(ptr, len)` | строка в xuogram.log |
| `rewrite` | `(ptr, len)` | новый текст сообщения (правки, modify_messages) |
| `register_command` | `(ptr, len)` | регистрация `/команды` |
| `send_message` | `(chat_id, ptr, len)` | отправка сообщения |
| `setting_get` | `(key, klen, out_len) -> ptr` | значение настройки (JSON) |
| `setting_set` | `(key, klen, val, vlen) -> i32` | записать настройку (валидация по схеме) |
| `setting_num` / `setting_set_num` | ... | числовые настройки |
| `payload_get` / `payload_num` | `(key, ...) -> ptr/f64` | поле текущего события |
| `num_to_text` | `(f64, out_len) -> ptr` | число строкой |
| `ui_find` | `(needle, nlen, out_len) -> ptr` | поиск узла в снимке дерева |
| `ui_set` | `(node, nlen, props, plen) -> i32` | правка свойств виджета |
| `ui_invoke` | `(node, nlen, action, alen) -> i32` | действие (click/hide/show/enable/disable) |
| `ui_create` | `(node, nlen, props, plen) -> i32` | создать виджет (оверлей) |

Все импорты валидируются при загрузке: только модуль `xuo.*`, неизвестные функции —
отказ загрузки. Опасные действия без permission — мягкий no-op с записью в denied-лог.

### Протокол ask-хуков

Ask-хук возвращает JSON-конверт через `xuo.rewrite`; клиент разбирает `action`:

```
gift.send (перед отправкой подарка):
  {"action":"local"}                     — локальная карточка без оплаты
  {"action":"deny","message":"..."}      — отменить + тост
  (нет ответа)                           — штатное поведение клиента

balance.get (какой баланс показывать):
  {"action":"override","stars":740,"ton":0.75}

payments.send (перед оплатой):
  {"action":"deny","message":"..."}
```

### Пример: оверлей (примеры/overlay)

Плагин на каждый `ui.ready`/`ui.changed` создаёт плавающую плашку
со скруглением, blur-подложкой и перетаскиванием мышью:

```
hook_ui.ready:
  show=true  → ui_create("xuo-overlay-main", {"x":60,"y":60,"w":240,"h":140,
                                            "radius":16,"blur":true,"text":"xuoGram"})
  show=false → ui_invoke("xuo-overlay-main", "hide")
```

### Правила WAT-плагинов (проверено на практике)

1. **Имя экспорта хука = имя хука точка-в-точку**: `hook_ui.ready`, `hook_gift.send`
   (не `hook_ui_ready` — хост ищет экспорт по имени с точкой).
2. Считайте длины data-сегментов **точно** и не допускайте пересечений адресов.
3. Сбрасывайте bump-heap в начале каждого вызова хука
   (`global.set $heap 65536`) — иначе переполнение через N вызовов.
4. Соблюдайте баланс скобок `(if cond (then ...) (else ...))`; проверяйте
   WAT через CLI-утилиту `watcheck` (входит в plugin-host).
5. Числа в JSON — через `num_to_text` (без octal-escape байтов).

### CLI хоста (plugin-host.exe)

```
pack <dir> <out.moi>           собрать .moi из папки плагина
unpack <in.moi> <dest>         распаковать .moi
install <file.moi> [--enable]  установить плагин в plugins/<id>/
uninstall <id>                 удалить плагин
enable <id> | disable <id>     вкл/выкл в router.rout
list                           показать router.rout
run                            поднять включённые плагины и прогнать демо
calc|cfg|echo|gift|ui          тестовые прогоны соответствующих примеров
  ui [имя] [--set k=v]         тест UI-плагина (ui-play / overlay / …)
```

## Безопасность

| Контур | Механизм |
|---|---|
| Изоляция памяти | WASM-линейная память; гость не видит процесс |
| Файловая система | WASI preopen только `plugins/<id>/` |
| Сеть | только с permission `network` (allow_tcp) |
| Импорты | whitelist `xuo.*`, чужие модули — отказ загрузки |
| Опасные действия | мягкий no-op + denied-лог (rewrite, send_message, ui_*) |
| Настройки | валидация по схеме манифеста, запись через zig-guard protect |
| zig-guard | realpath-канонизация, границы песочниц, запрет служебных файлов |

## Лицензия

Форк Telegram Desktop — GPL-3.0, унаследовано.
