# xuogram

**Telegram Desktop с полноценной системой плагинов.** Android-овские `.plugin`-пакеты
запускаются в настоящем клиенте для ПК: встроенный CPython 3.13, изоляция записи в
одну папку, настройки рисуются нативным Qt.

Ключевое требование, из которого выросла вся архитектура: **внутри `tdesktop/` нет ни
одной изменённой строки.** `git pull` поверх обновления Telegram Desktop никогда не
даёт конфликт и никогда не требует переписывать патчи.

---

## Как это устроено

```
E:\moeGram\
├── CMakeLists.txt            ← корень-обёртка: project(xuogram) + add_subdirectory
├── tdesktop/                 ← чистый клон tdesktop, ветка dev, НЕ ПАТЧИТСЯ
├── xuogram/                  ← весь наш код
│   ├── CMakeLists.txt        ← подключается к цели Telegram
│   ├── inject/               ← принудительный #include (-FI), общий для всего tdesktop
│   ├── src/                  ← C++: хост плагинов, мост к tdesktop, бургер-меню
│   ├── runtime/              ← Python-слой: plugin_manager, base_plugin, android/*
│   ├── tools/                ← check_deployment.py, smoke_test.py
│   └── test/                 ← офлайн-тесты, Qt не нужен
├── xuogram.bat               ← единственная точка входа
└── out/                      ← сборка (в git не входит)
```

Три механизма состыковки с ядром, все — снаружи `tdesktop/`:

| Механизм | Что делает |
|---|---|
| `add_subdirectory(tdesktop)` | наш CMake-проект становится родителем штатного |
| `/FI inject/xuogram_force.h` | один заголовок, подставляемый в **каждый** файл tdesktop |
| ссылки на символы `Core::App()`, `Ui::Toast::Show` | компилятор сам подтверждает, что API совпадает |

Обновление — это ровно одна команда:

```
xuogram.bat update
```

которая делает `git pull --ff-only` в `tdesktop/`. Дальше `prepare` → `configure` →
`build`. Если upstream что-то переименовал — сборка упадёт с внятной ошибкой на
`/FI`-заголовке, и чинить нужно один файл, а не патч.

---

## Сборка

Требования: Visual Studio 2022 Community, CMake ≥ 3.16, Ninja, Python 3.13, git.

```
xuogram.bat all          ← update + prepare + configure + build
```

По отдельности:

```
xuogram.bat update       ← git pull в tdesktop (рабочее дерево не патчится)
xuogram.bat prepare      ← докачать/собрать библиотеки tdesktop (Qt, ffmpeg, openal)
xuogram.bat configure    ← CMake generate
xuogram.bat build        ← компиляция Telegram.exe
xuogram.bat test         ← офлайн-тесты: плагины, настройки, хуки, раскладка
xuogram.bat smoke        ← живой запуск клиента на отдельном профиле, ждёт xuogram.log
```

Первый `prepare` занимает часы (собирается Qt 6.11.2); дальше ступенчато
пропускаются по ключу кэша. `build` идёт с `-j 4` — на машине 16 ГБ ОЗУ больше
потоков означает только своп.

---

## Плагины

Плагины кладутся в **`<рабочая папка клиента>/.plugins_xuogram/`** — это
`<tdata>/../.plugins_xuogram/`. Всё, что плагин пишет, он пишет только туда.
Формат — как у Telegram Android: `.plugin` это zip с `manifest.json`,
`dex`-заглушками и `python/` внутри; исполняется Python-часть.

Поддерживается подмножество Android API, достаточное для реальных плагинов:

- `android.content.Context`, `android.view.View` — заглушки с реалистичной формой
- `org.telegram.messenger.*`, `org.telegram.ui.*` — выборочно
- `java.*` — базовые обёртки (`UnsupportedOperation`, списки, строки)
- `client_utils` / `file_utils` / `settings_model` / `ui.settings` — наш слой

Настройки плагина (`create_settings()`) возвращают **живые колбэки**, поэтому они не
сериализуются: C++ получает только скаляры и держит `(pageId, index)`, а сам список
живёт в `settings_model._pages`. Окно настроек — нативный Qt, никакой эмуляции
Android-интерфейса (это было сознательное решение: «оставить десктоп-интерфейс,
адаптация под ПК — задача разработчика плагина»).

Открывается из **пункта `xuogram` в бургер-меню** самого Telegram, рядом с
«Настройки». Пункт добавляется нами же: `Window::MainMenu` ловится событием
`QEvent::ChildAdded`, строка дописывается в его контейнер через публичный
`Settings::AddButtonWithIcon` + `reorderRows`. Ни одной правки в tdesktop.

Чего **нет** и почему:

| Не работает | Причина |
|---|---|
| `find_class()` реальных Android-классов | у C++ нет типовой информации о классах |
| `HookStrategy.MODIFY` / `RETURN` | аргументы не маршалятся; шим один раз предупреждает и идёт дальше |
| пункты в контекстном меню чата | `HistoryView::FillContextMenu()` собирает меню императивно, точки расширения нет |
| `account_instance` | не выставлен в этой сборке — плагины получают честный `UnsupportedOperation` |

---

## Тесты

`xuogram.bat test` не требует Qt и не запускает клиент:

| Проверка | Что делает |
|---|---|
| `check_deployment.py` | разбирает PE: все импорты и delay-load, ищет недостающие DLL |
| `compileall` | весь `runtime/` обязан компилироваться |
| `test_plugins_offline.py` | каждый `.plugin` грузится в настоящий CPython |
| `probe_settings.py` | страницы настроек строятся, ошибки перечисляются |
| `test_settings_model.py` | юнит-тесты models/схем |
| `hook_registry_test.cpp` | 37 тестов реестра хуков (собирается отдельно, Qt не нужен) |

---

## Документация

| Файл | О чём |
|---|---|
| [docs/01-verified-facts.md](docs/01-verified-facts.md) | что проверено экспериментом, а не взято из документации |
| [docs/02-implementation-report.md](docs/02-implementation-report.md) | отчёт о реализации, включая разбор 0xC0000135 |
| [docs/PLUGIN_API_SPEC.md](docs/PLUGIN_API_SPEC.md) | контракт Android-совместимого слоя |
| [docs/HOOK_REGISTRY_TABLE.md](docs/HOOK_REGISTRY_TABLE.md) | полная таблица точек расширения и статуса |

---

## Лицензия и происхождение

`tdesktop/` — GPLv3, права принадлежат Telegram FZ-LLC. Код `xuogram/` распространяется
на тех же условиях, потому что собирается в один бинарник с tdesktop.
