# moeGram — проверенные факты по базе tdesktop

Дата проверки: текущая сессия. Источник: локальный клон `E:\moeGram\tdesktop`,
HEAD `d8594c011756265de4385408540bd9f7c787a003` (2026-10-02), 6349 файлов, 84.6 МБ.

## 1. Репозиторий

- Upstream: `https://github.com/telegramdesktop/tdesktop`, ветка `dev`.
- Лицензия: GPL-3.0 (см. `LEGAL`), все файлы несут заголовок
  `This file is part of Telegram Desktop ... follow this link: .../LEGAL`.
- 20+ git-субмодулей в `.gitmodules`: `Telegram/lib_base`, `lib_ui`, `lib_tl`,
  `lib_rpl`, `lib_crl`, `lib_codegen` (как `Telegram/codegen`), `lib_spellcheck`,
  `lib_storage`, `lib_lottie`, `lib_qr`, а также `cmake` →
  `https://github.com/desktop-app/cmake_helpers.git` и `Telegram/ThirdParty/*`
  (GSL, xxHash, lz4, expected, QR, hunspell, range-v3, nimf, hime, MicroTeX,
  cld3, cmark-gfm, fcitx5-qt, kcoreaddons, kimageformats, libcbor, libfido2,
  libprisma, tgcalls, TooManyCooks, xdg-desktop-portal).

## 2. Точки интеграции (проверено локально)

### `CMakeLists.txt` (корень, 66 строк) — ключевой файл

```cmake
cmake_minimum_required(VERSION 3.25...3.31)
...
if (NOT DESKTOP_APP_USE_PACKAGED AND WIN32)
    set(Python3_EXECUTABLE ${CMAKE_CURRENT_SOURCE_DIR}/../ThirdParty/python/Scripts/python)
endif()
...
include(cmake/options.cmake)
include(cmake/external/qt/package.cmake)
...
add_subdirectory(cmake)
add_subdirectory(Telegram)
```

Критичные выводы:

- **Python уже является зависимостью сборки.** `Python3_EXECUTABLE` указывает на
  `../ThirdParty/python/Scripts/python` относительно корня tdesktop, то есть на
  `E:\moeGram\ThirdParty\python`. Это дерево скриптов нужно положить рядом с
  клоном (оно не входит в репозиторий tdesktop).
- **Qt ставится автоматически** через `cmake/external/qt/package.cmake`
  (FetchContent/распаковка в `ThirdParty/qt`). Отдельно ставить Qt не нужно.
- `cmake_minimum_required(VERSION 3.25...3.31)` — установленный на машине
  CMake 4.4.3 формально совместим (политики до 3.31), но риск отказа при
  configure нужно проверить на практике; при проблемах — понизить до 3.31.x.
- Последние две строки — `add_subdirectory(cmake)` и `add_subdirectory(Telegram)`.
  Это единственное место, куда нужно встать своей папкой.

### `Telegram/SourceFiles/main.cpp` — 20 строк, чистая точка входа

```cpp
int main(int argc, char *argv[]) {
    OPENSSL_init_crypto(OPENSSL_INIT_NO_ATEXIT, nullptr);
    const auto launcher = Core::Launcher::Create(argc, argv);
    return launcher ? launcher->exec() : 1;
}
```

### `Telegram/SourceFiles/core/launcher.h` — уже есть точки расширения

```cpp
class Launcher {
public:
    Launcher(int argc, char *argv[]);
    static std::unique_ptr<Launcher> Create(int argc, char *argv[]);
    virtual int exec();
    virtual std::optional<QStringList> readArgumentsHook(int argc, char *argv[]) const;
    virtual void initHook() {}
private:
    void init();
    int executeApplication();
    BaseIntegration _baseIntegration;
};
```

`initHook()` и `readArgumentsHook()` — виртуальные пустые хуки, но вызываются
внутри приватного `init()`, поэтому переопределить их извне нельзя без правки
`launcher.cpp`. Значит нужен другой путь инициализации.

### `Telegram/CMakeLists.txt` — как собирается цель

```cmake
add_executable(Telegram WIN32 MACOSX_BUNDLE)
init_non_host_target(Telegram)
add_subdirectory(lib_rpl) ... add_subdirectory(lib_webview) ... add_subdirectory(codegen)
include(cmake/telegram_options.cmake)
...
nice_target_sources(Telegram ${src_loc} PRIVATE ${style_files} api/... core/... data/... ui/... main.cpp stdafx.h ...)
target_link_libraries(Telegram PRIVATE tdesktop::lib_fido2 ... desktop-app::external_qt ...)
target_precompile_headers(Telegram PRIVATE $<$<COMPILE_LANGUAGE:CXX,OBJCXX>:${src_loc}/stdafx.h>)
target_include_directories(Telegram PRIVATE ${src_loc})
target_compile_definitions(Telegram PRIVATE TDESKTOP_API_ID=... TDESKTOP_API_HASH=... G_LOG_DOMAIN="Telegram")
set_target_properties(Telegram PROPERTIES AUTOMOC ON RUNTIME_OUTPUT_DIRECTORY ...)
```

Выводы:

- Исходники перечисляются ЯВНО через `nice_target_sources(...)` — новую папку
  не подхватит ни glob, ни `add_subdirectory` без правки этого списка.
  Значит «просто добавить папку» не работает: нужен либо `/FI` (forced include),
  либо отдельный target.
- PCH — `Telegram/SourceFiles/stdafx.h`, он задаётся через
  `target_precompile_headers`, значит добавление `/FI` в target-опции корректно и
  принудительный include будет в каждом TU.
- `target_link_libraries` использует alias-таргеты с namespace
  `tdesktop::` и `desktop-app::`.

## 3. Архитектурный вывод (главное)

Требование «одно место интеграции, переживающее обновления» выполняется так:

**Свой корневой CMake-проект поверх tdesktop, без единой правки в апстриме.**

```
E:\moeGram\
├── CMakeLists.txt          <- наш единственный проект: add_subdirectory(tdesktop)
├── tdesktop\               <- чистый клон апстрима, никогда не модифицируется
└── moegram\                <- весь наш код
    ├── CMakeLists.txt      <- добавляет target'ы и патчит Telegram через /FI
    ├── inject\moegram_prelude.h   <- принудительно включаемый заголовок
    └── src\...             <- рантайм Python, реестр хуков, API-модули
```

Обновление апстрима: `git -C tdesktop pull` — конфликтов быть не может,
потому что мы ничего в нём не меняли.

Инициализация без единой правки апстрима: заголовок `moegram_prelude.h`
подключается через `target_compile_options(Telegram PRIVATE /FI...)` и
регистрирует старт через `Q_COREAPP_STARTUP_FUNCTION` (макрос Qt, срабатывает
при создании `QCoreApplication`) — точка запуска без зависимости от того, где
в tdesktop сейчас находится `main()`.

Альтернатива (хуже): одна добавленная строка `add_subdirectory(moegram)` в корневой
`CMakeLists.txt` апстрима. Дифф минимален, но при каждом `git pull` возможен конфликт.

## 4. Окружение машины

| Компонент | Значение |
|---|---|
| Visual Studio | Community 2022 |
| CMake | 4.4.3 (у пользователя, глобально) |
| Python | 3.13.3 |
| Git | 2.51.0.windows.1 |
| RAM | 15.8 ГБ |
| Диск C: | **8 ГБ свободно — сборка туда невозможна** |
| Диск E: | 770 ГБ свободно — рабочая папка проекта |
| ninja | не установлен |

## 5. Открытые вопросы (требуют проверки/решения)

1. Совместимость CMake 4.4.3 с `cmake_minimum_required(VERSION 3.25...3.31)`.
2. Где брать `ThirdParty/python` (deps-дерево) и что туда входит.
3. Поддержка VS 2022 Community: tdesktop официально требует VS 2022 —
   предварительно ок, но нужен прогон configure.
4. Стратегия Python: в процесс vs подпроцесс (влияет на безопасность и отладку).
5. Что делать с Android-UI частью API (`android.view`, `android.widget`,
   `android.graphics`) — эмулировать на Qt или ограничить API.