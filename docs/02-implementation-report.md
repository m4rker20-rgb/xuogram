# moeGram — отчёт о проделанной работе

Дата: 5 октября 2026. Базовый клиент: `telegramdesktop/tdesktop`, ветка `dev`,
`d8594c011756265de4385408540bd9f7c787a003`. Рабочая копия: `E:\moeGram`.

---

## 1. Главное: почему `git pull` больше не может сломать moeGram

`E:\moeGram\tdesktop\` — **чистый клон без единой правки**. Наш код лежит в
`E:\moeGram\moegram\` и подключается сверху:

```
E:\moeGram\CMakeLists.txt      project(moeGram) + add_subdirectory(tdesktop) + add_subdirectory(moegram)
E:\moeGram\moegram\CMakeLists.txt   /FI moegram_force.h + 8 .cpp в цель Telegram
```

Следствия:

* `git -C tdesktop pull` физически не может дать конфликт — рабочее дерево
  апстрима не тронуто;
* ни один файл tdesktop не патчится, поэтому не нужно «переписывать» после
  обновления;
* единственная точка, где живёт код moeGram, — каталог `moegram/`, его можно
  вынести в отдельный git-репозиторий.

Один файл — точка входа: **`E:\moeGram\moegram.bat`**.

```
moegram.bat update     git pull внутри tdesktop (+ submodule update)
moegram.bat prepare    достроить недостающие библиотеки tdesktop (ffmpeg, Qt, ...)
moegram.bat configure  шаг CMake generate
moegram.bat build      собрать Telegram.exe
moegram.bat test       офлайн-прогон плагинов и хуков, без Qt
moegram.bat smoke      запустить собранный клиент на отдельном профиле и дождаться лога
moegram.bat all        update + prepare + configure + build
```

DLL-инъекция в `Telegram.exe` рассматривалась и отклонена: срабатывает
антивирус, ломается цифровая подпись, конфликтует с автообновлением.

---

## 2. Что уже работает и проверено

| Проверка | Результат |
|---|---|
| **Сборка `Telegram.exe`** | **`__BUILD_EXITCODE=0`**, 241 799 680 Б |
| **`moegram.bat test`** | **exit 0**, «all offline tests passed» |
| **`moegram.bat smoke`** (живой запуск) | **exit 0**, `moegram.log` создан |
| `check_deployment.py` | 11 статических импортов, 48 delay-load, `python313.dll` «рядом с exe» |
| `python -m compileall -q moegram/runtime` | exit 0 |
| `test_plugins_offline.py` | **15/16** плагинов грузятся |
| `probe_settings.py` | **15/16** плагинов строят страницу настроек |
| `test_settings_model.py` | **46/46** |
| `hook_registry_test.cpp` | **37/37** |
| `cpython_bootstrap_test.cpp` | 8/9, 9/9 с `--finalize` |
| CMake configure | `CONFIGURE_EXITCODE=0` |
| Qt 6.11.2 Debug + RelWithDebInfo | собраны и установлены |
| Все 32 стадии `prepare.py` | имеют cache-ключ (повторный запуск ничего не пересобирает) |

Шестнадцатый плагин — `spam_collapse` — это DEX-полезная нагрузка
(`ni.dekma.spam_collapse.SpamCollapseBridge`). DEX мы выполнить не можем и
не делаем вид, что можем: плагин честно отказывается грузиться с
`UnsupportedOperation`. Переписать его на Python — работа автора плагина.
Он внесён в список `EXPECTED_UNSUPPORTED`, поэтому его отказ не роняет
`moegram.bat test`: настоящий отказ любого другого плагина по-прежнему
даёт exit 1.

### Живой запуск 6 октября 2026

`moegram.bat smoke` поднимает настоящий клиент на отдельном профиле
(`-workdir out\smoke-tdata`) и ждёт `moegram.log`. Последний прогон:

```
=== 1. раскладка ===   все зависимости на месте
=== 2. запуск ===      плагинов разложено: 16 -> out\smoke\.plugins_moegram
=== 3. результат ===   moegram.log: 37 строк
```

Плагины действительно загрузились и выполняются в процессе Telegram:

```
[auto_reply] load v1.5.0 my_id=0
[FakeMessage] D: subscribed to outgoing messages
[RichNft] I: plugin loaded v1.1.3-local
[ACW] Settings loaded: url=..., fps=9, bitrate=60000
[ChatListCustomizer] Plugin loaded with language: en
[Boykisser Corner] I: загрузка плагина
```

Ключевое: **лог клиента и лог плагинов пишутся в один и тот же
`moegram.log`**, и плагины стартуют раньше, чем Telegram покажет первый
экран. Отказы вида `ProfileActivity class not found` или
`'dict' object has no attribute 'getParentActivity'` — это Android-специфика,
которую мы сознательно не эмулируем (см. раздел 5).

### Объём кода

* C++: 8 `.cpp` + 9 `.h`, ~109 КБ — `moegram/src/`
* Python-рантайм: 74 модуля, из них 10 своих верхнеуровневых
  (`base_plugin`, `plugin_manager`, `client_utils`, `sandbox`, `settings_model`,
  `hook_utils`, `file_utils`, `android_utils`, `requests`, `exceptions`)
  и 7 пакетов-шимов (`android`, `androidx`, `com`, `dalvik`, `java`, `org`, `ui`)

---

## 3. Архитектура

```
Telegram.exe
  └── moegram_force.h            принудительный include (тот же приём, что PCH)
        └── MoeGram::Startup     Q_COREAPP_STARTUP_FUNCTION, до первого Qt-цикла
              ├── SetDefaultDllDirectories(...)   первым делом в main()
              └── PluginHost
                    ├── HookRegistry              Before/After/Replace, до и после
                    ├── CPython 3.13              PyConfig с home = moegram-runtime
                    │     └── plugin_manager.py  загрузка .plugin файлов
                    │           ├── base_plugin.py
                    │           ├── settings_model.py  живой Python → wire-протокол
                    │           └── ui/ android/ java/ org/ com/   шимы API
                    └── tdesktop_bridge.cpp       единственный файл, который
                                                  знает и про Qt, и про tdesktop
```

### Разделение ответственности (чтобы не сломаться при `git pull`)

`tdesktop_bridge.cpp` — **единственный** файл, который включает заголовки
Telegram Desktop. Он использует только публичные точки API, проверенные по
исходникам: `Ui::Toast::Show`, `Core::App().maybePrimarySession()`,
`session->api().sendMessage()`, `Core::App().activeWindow()`, `SourceFiles/core/version.h`,
`SourceFiles/settings.h`, `base::call_delayed`, `InvokeQueued`, `crl::on_main`.

`settings_window.cpp` — **только голый Qt**, сознательно без `Ui::SettingsWidget`:
внутренние классы tdesktop переставляются между релизами, и окно настроек
плагинов не должно от этого зависеть. Это совпадает с вашим ответом
«оставить десктоп интерфейс».

### Меню плагинов

В меню Telegram Desktop **нет точек расширения** — это проверено по исходникам.
Поэтому меню плагинов — собственное нативное Qt-окно, а не хук в чужое меню.

---

## 4. Контракт настроек (самое интересное и самое хрупкое место)

12 из 16 плагинов реализуют Android-овский `create_settings()`, который
возвращает **плоский Python-список объектов-строк с живыми колбэками**.
Такой список нельзя сериализовать в JSON, поэтому граница проходит так:

```
плагин create_settings()  ──►  settings_model.py  ──►  плоский dict по SCHEMA  ──►  C++
   живые объекты, коллэки       читает атрибуты,            17 ключей в каждой     рисует
   и под-страницы               зовёт on_change под GIL     строке, всегда все
```

`SCHEMA` (`settings_model.py:47`) и чтение в C++
(`python_bridge.cpp:749-777`) совпадают буква в букву:
`index type title subtitle text icon key alias hint placeholder value options
option_values selected enabled visible rows`.

Что выяснилось при разборе 16 плагинов и что теперь учтено:

* **`Selector.default` — это ИНДЕКС, а не значение.** Все плагины делают
  `int(v)` в `on_change`. Поэтому `Selector.options` отдаёт пары `(index, label)`.
* **`Text` — это три разных виджета.** Различаются **классом**: `Text.__new__`
  (`ui/settings.py:512`) диспетчеризует в `Subpage` / `Action` / `Text(info)`.
  Это критично, потому что `settings_model._classify` — это буквально
  `type(row).__name__.lower()`; без диспетчеризации все кнопки и под-страницы
  были бы мёртвыми.
* **Позиционный порядок у `Input` — `key` первым, не `title`.**
  `animated_chat_wallpaper.plugin:312` пишет `Input("video_url", "RAW video URL", …)`,
  а обработчик на `:380` сохраняет под `SETTINGS_URL_KEY == "video_url"`.
* **`link_alias`** (52 использования) — стабильный человекочитаемый id строки;
  сохраняется дословно и переживает пересборку страницы. `key=` для этого не годится.
* **Хост сохраняет значение сам**, до вызова `on_change`: `custom_chats_title.plugin`
  вообще не содержит ни одного `set_setting` и читает обратно тот же ключ,
  который рисует. Порядок «persist → on_change» выбран потому, что плагин
  может писать под нормализованным ключом (`animated_chat_wallpaper` рисует
  `video_url`, а хранит `acw_video_url`) — иначе строка была бы навсегда
  устаревшей.
* **Строки без `on_change` тоже сохраняются** — владелец находится обходом
  `sys._getframe` в поисках объекта с `get_setting` и `set_setting`.
  Таких строк 18.
* **Под-страницы требуют стека навигации** («назад» умеет 7 плагинов), поэтому
  `parent_id` на странице и кнопка «←» в окне.
* **0 ползунков** во всех 16 плагинах — поддерживать нечего.

Полное число строк по плагинам: richnft 22, hook_inspector 24,
dialogs_cleanup 21, chatlist_customizer 17, animated_chat_wallpaper 11,
songlinker 10, boykisser_meow 7, kangel_plugins_manager 6,
custom_chats_title 6, number_in_profile_randomizer_rn 6, auto_otvet 1,
eblannft_dex 1. Ноль строк объявляют только `fakemessage`, `LocalEdictor`,
`header_call_button` — для них окно настроек остаётся пустым, но открывается
(иначе плагин был бы вообще не виден).

---

## 5. Ограничения, которые мы НИКОГДА не обходим молча

* **DEX не исполняется.** Один плагин из 16 — отказ.
* **Нет загрузки файлов на сервер.** `send_document` честно отказывает:
  загрузки нет.
* **`HookStrategy.MODIFY` и `RETURN` не реализованы.** Чтобы подменить
  аргументы функции, нужен C++-тип информации о её сигнатуре, которого у нас
  нет. Шим один раз пишет предупреждение и идёт дальше.
* **`Custom`-строки (Android `View`) не рисуются.** Их строит только один
  плагин через `SimpleSettingFactory`; вместо тихого пустого места —
  внятная ошибка.
* **Сеть и файлы разрешены, но любые записи ограничены каталогом
  `.plugins_moegram`** (ваш ответ №5). Обёртка над `open`, `os`, `shutil`,
  `pathlib` стоит на загрузке плагина и снимается при выгрузке.

---

## 6. Что пришлось побороть по дороге (и почему это было не «просто собрать»

1. **`prepare.py` падал на 636/2070 без единой строки ошибки компиляции.**
   Оказалось, умирали процессы: Ninja запускал 12+2 компилятора на 12
   логических ядрах, и первыми падали самые тяжёлые цели (PCH, moc). Лечится
   `-j 4`. Qt после этого дособрался за один проход, 0 ошибок.
2. **`LNK4044 / LNK1136: нераспознанный параметр "/o"`.** Апстримный баг:
   `ffmpeg configure` не узнаёт `link.exe` как линкер, потому что проверяет
   баннер **компилятора**, а `link.exe` печатает `Microsoft (R) Incremental
   Linker`. Из-за этого `mslink` так и не применяет `-o` → `-out:`. Патчили
   `compat/windows/mslink`, а не `configure`.
3. **Русская локаль Windows.** `cl.exe` печатает баннер по-русски, и
   `grep -q ^Microsoft` его не находил. `VSLANG=1033` не помогает.
4. **`import distutils` на этой машине вешает интерпретатор навсегда**
   (через `distutils-precedence.pth` от setuptools 80.9.0). Из-за этого
   зависал CMake. Решено `SETUPTOOLS_USE_DISTUTILS=stdlib` в скриптах.
5. **`Python::Python` не создаётся**, если запросить только
   `Development.Embed`. Обработано с проверкой `if (TARGET …)`.
6. **Загрузчик Windows перестал видеть `python313.dll` рядом с exe.**
   Симптом: `Telegram.exe` падал с `0xC0000135`
   (`STATUS_DLL_NOT_FOUND`) ещё до `main()` — 3 МБ памяти, ни одного окна.
   Что было отсечено перебором: сама DLL (SHA-256 совпадает с эталонной во
   всех трёх копиях), её собственные зависимости (все резолвятся), поиск через
   `PATH`, `.exe.local`-редирекция, имя exe, том и каталог, обнуление каталогов
   данных PE, `/MT` вместо `/MD`, наличие экспортов в exe. Отдельно доказано,
   что **не** виновата сборка: маленькие пробы с теми же условиями
   (`probe_mt.exe`, `probe_exp.exe`, `probe_noexp.exe`) грузят эту DLL из
   каталога приложения и завершаются с кодом `0`. Отсечено и то, что это
   «особенность отладчика»: под отладчиком и без него картина одинаковая.
   Решение — **не импортировать `python313.dll` статически**: она подключена
   отложенно (`/DELAYLOAD`), а каталог exe первым делом прописывается в поиск
   (`SetDefaultDllDirectories` + `AddDllDirectory` + `SetDllDirectoryW`).
   Отложенная загрузка идёт уже после того, как эти вызовы отработали.
7. **Побочный эффект: `/DELAYLOAD` не умеет символы данных.**
   Символы вроде `PyBool_Type` или `Py_None` — это переменные, а не функции,
   и компоновщик на них ругается `LNK1194`. Пришлось разложить все 7 таких
   символов (`PyBool_Type`, `PyFloat_Type`, `PyModule_Type`,
   `PyFunction_Type`, `Py_None`, `Py_True`, `PyExc_TypeError`) и получать их
   через `PyImport_ImportModule` + `PyObject_GetAttrString` с ленивым
   кэшированием — слой `moegram/src/python/python_no_data.h`. Побочная деталь:
   в заголовках CPython `PyBool_Check`, `PyFloat_Check` и `PyModule_Check`
   написаны **через эти переменные**, хотя выглядят как функции, — их тоже
   пришлось переопределить на функции.

Все эти правки лежат в `moegram/patches/` и `moegram/tools/` и применяются
подготовительным шагом, а не в код апстрима.

### Чего стоит ждать при первой живой проверке

`moegram.bat smoke` поднимает клиент на отдельном профиле (свой `-workdir`
и свой каталог состояния), ждёт `moegram.log` и печатает его. Он никогда не
трогает ваш настоящий профиль Telegram. Полезные флаги: `--seconds 120`
(ждать дольше) и `--keep-open` (оставить клиент открытым).

---

## 7. Открытые вопросы к вам

1. **`dev` или `master`?** Сейчас собирается `dev`. `master` — ветка, которую
   документирует сама команда Telegram под VS 2022; `dev` новее, но требует
   более свежего toolset, и мы её специально собираем через Ninja, а не через
   `Telegram.slnx`. Что предпочитаете?
2. **Коммитить ли раскладку `E:\moeGram` в git?** Сейчас это просто папка.
   Могу поднять репозиторий с `moegram/` как единственным содержимым и
   `tdesktop/` как соседний клон.
3. **Меню плагинов — норм отдельным окном?** Если нужен пункт внутри меню
   Telegram (трей, меню «Настройки»), это потребует патча tdesktop, а патч
   означает конфликт при `git pull`. Я против.
4. **`spam_collapse`** — оставляем как отказ, или пишем просьбу автору
   переписать на Python?