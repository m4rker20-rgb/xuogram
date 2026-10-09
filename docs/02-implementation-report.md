# xuogram — отчёт о проделанной работе

Дата: 5 октября 2026. Базовый клиент: `telegramdesktop/tdesktop`, ветка `dev`,
`d8594c011756265de4385408540bd9f7c787a003`. Рабочая копия: `E:\moeGram`.

---

## 1. Главное: почему `git pull` больше не может сломать xuogram

`E:\moeGram\tdesktop\` — **чистый клон без единой правки**. Наш код лежит в
`E:\moeGram\xuogram\` и подключается сверху:

```
E:\moeGram\CMakeLists.txt      project(xuogram) + add_subdirectory(tdesktop) + add_subdirectory(xuogram)
E:\moeGram\xuogram\CMakeLists.txt   /FI xuogram_force.h + 8 .cpp в цель Telegram
```

Следствия:

* `git -C tdesktop pull` физически не может дать конфликт — рабочее дерево
  апстрима не тронуто;
* ни один файл tdesktop не патчится, поэтому не нужно «переписывать» после
  обновления;
* единственная точка, где живёт код xuogram, — каталог `xuogram/`, его можно
  вынести в отдельный git-репозиторий.

Один файл — точка входа: **`E:\moeGram\xuogram.bat`**.

```
xuogram.bat update     git pull внутри tdesktop (+ submodule update)
xuogram.bat prepare    достроить недостающие библиотеки tdesktop (ffmpeg, Qt, ...)
xuogram.bat configure  шаг CMake generate
xuogram.bat build      собрать Telegram.exe
xuogram.bat test       офлайн-прогон плагинов и хуков, без Qt
xuogram.bat smoke      запустить собранный клиент на отдельном профиле и дождаться лога
xuogram.bat all        update + prepare + configure + build
```

DLL-инъекция в `Telegram.exe` рассматривалась и отклонена: срабатывает
антивирус, ломается цифровая подпись, конфликтует с автообновлением.

---

## 2. Что уже работает и проверено

| Проверка | Результат |
|---|---|
| **Сборка `Telegram.exe`** | **`__BUILD_EXITCODE=0`**, 241 799 680 Б |
| **`xuogram.bat test`** | **exit 0**, «all offline tests passed» |
| **`xuogram.bat smoke`** (живой запуск) | **exit 0**, `xuogram.log` создан |
| `check_deployment.py` | 11 статических импортов, 48 delay-load, `python313.dll` «рядом с exe» |
| `python -m compileall -q xuogram/runtime` | exit 0 |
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
`xuogram.bat test`: настоящий отказ любого другого плагина по-прежнему
даёт exit 1.

### Живой запуск 8 октября 2026 — полная загрузка

`xuogram.bat smoke` поднимает настоящий клиент на отдельном профиле
(`-workdir out\smoke-tdata`) и ждёт `xuogram.log`. Ключевой результат —
загрузка проходит **до конца** (этап 6 «Что пришлось побороть»):

```
2026-10-08T10:32:05.396 [xuogram/menu] фильтр бургер-меню установлен
2026-10-08T10:32:06.175 [xuogram] загрузка: создаём поток
2026-10-08T10:32:06.176 [xuogram] загрузка: вошли в поток
2026-10-08T10:32:52.470 [xuogram] плагинов: 16, включено: 13
2026-10-08T10:32:52.470 [xuogram] загрузка: поток закончил
```

`плагинов: 16, включено: 13` — все шестнадцать файлов найдены и разложены,
тринадцать включены, поток загрузки завершился штатно (раньше он не
завершался никогда). 13, а не 14, потому что `number_in_profile_randomizer_rn`
падает с `PluginError: … KeyError: 'get'` — это дефект самого плагина, а не
xuogram; честный отказ и есть правильное поведение.

Контрольные проверки того же прогона:

| Проверка | Результат |
|---|---|
| экземпляров `Telegram.exe` за 60 с | **1**, ровно на всём прогоне |
| экземпляров за 100 с | **1** |
| строк в `xuogram.log` | 155, рост монотонный |
| клиент жив после 100 с | да, не завершился и не завис |

Плагины действительно выполняются в процессе Telegram:

```
[auto_reply] load v1.5.0 my_id=0
[FakeMessage] D: subscribed to outgoing messages
[RichNft] I: plugin loaded v1.1.3-local
[ACW] Settings loaded: url=..., fps=9, bitrate=60000
[ChatListCustomizer] Plugin loaded with language: en
[Boykisser Corner] I: загрузка плагина
```

Ключевое: **лог клиента и лог плагинов пишутся в один и тот же
`xuogram.log`**, и плагины стартуют раньше, чем Telegram покажет первый
экран. Отказы вида `ProfileActivity class not found` или
`'dict' object has no attribute 'getParentActivity'` — это Android-специфика,
которую мы сознательно не эмулируем (см. раздел 5).

### Объём кода

* C++: 8 `.cpp` + 9 `.h`, ~109 КБ — `xuogram/src/`
* Python-рантайм: 74 модуля, из них 10 своих верхнеуровневых
  (`base_plugin`, `plugin_manager`, `client_utils`, `sandbox`, `settings_model`,
  `hook_utils`, `file_utils`, `android_utils`, `requests`, `exceptions`)
  и 7 пакетов-шимов (`android`, `androidx`, `com`, `dalvik`, `java`, `org`, `ui`)

---

## 3. Архитектура

```
Telegram.exe
  └── xuogram_force.h            принудительный include (тот же приём, что PCH)
        └── Xuogram::Startup     Q_COREAPP_STARTUP_FUNCTION, до первого Qt-цикла
              ├── SetDefaultDllDirectories(...)   первым делом в main()
              └── PluginHost
                    ├── HookRegistry              Before/After/Replace, до и после
                    ├── CPython 3.13              PyConfig с home = xuogram-runtime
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
  `.plugins_xuogram`** (ваш ответ №5). Обёртка над `open`, `os`, `shutil`,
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
   кэшированием — слой `xuogram/src/python/python_no_data.h`. Побочная деталь:
   в заголовках CPython `PyBool_Check`, `PyFloat_Check` и `PyModule_Check`
   написаны **через эти переменные**, хотя выглядят как функции, — их тоже
   пришлось переопределить на функции.
8. **«Python 3.13 требует `/MD`» — это неверно, проверено.** Утверждение
   всплыло как «отдельный дефект», хотя официальная сборка CPython для Windows
   линкует CRT статически. Разбор таблицы импортов обоих PE:

   | файл | импортов | зависимостей CRT |
   |---|---|---|
   | `python313.dll` | 386 | **нет** |
   | `Telegram.exe` | 326 | **нет** |

   `-MT` в tdesktop и в xuogram согласован, менять нечего. Проба:
   `xuogram/_scratch/crt_probe.py`.
9. **Взаимоблокировка GUI-потока при загрузке плагинов — самая трудная
   ошибка в проекте.** Клиент запускался, лог писал 38 строк и замолкал
   навсегда: процесс жил, окно авторизации не появлялось. При этом
   «мёртвый» процесс не означал упавший — приложение было полностью
   рабочим, просто пустым.

   **Как локализовал.** Первым делом убрал ложные версии: тот же самый
   `plugin_manager.py` вне клиента грузит все 16 плагинов за ~11 с
   (`_scratch/which_plugin_hangs.py`), значит дело не в самих плагинах. Потом
   инструментировал **развёрнутую** копию `plugin_manager.py` логом
   `load:`/`done:` через `xuogram_native.log` — намертво вставал шестой из
   шестнадцати, `chatlist_customizer`. И наконец снял дамп **всех** потоков
   через `faulthandler.dump_traceback_later(15)`. Снимок сразу показал
   оба конца:

   ```
   Поток GUI (main):
     plugin_manager.load_all:600 -> load:325 -> _call_lifecycle:473
       -> on_plugin_load:5612 -> on_plugin_loaded:5543
       -> _apply_settings:3970 -> _toggle_customizer:3909
       -> _start_refresh_worker:4259 -> Thread.start() -> ждёт рабочий поток

   Рабочий поток плагина:
     threading._run:992 -> chatlist_customizer:4120 _run
       -> client_utils.get_last_fragment:82
       -> _native.active_window()
       -> Qt::BlockingQueuedConnection в GUI-поток
   ```

   **Причина.** Плагин поднимает свой поток и из него просит у хоста заголовок
   активного окна (`client_utils.get_last_fragment()` → `_native.active_window()`).
   Ответ можно получить только в GUI-потоке, поэтому запрос уходит туда через
   `Qt::BlockingQueuedConnection` и ждёт. Пока `load_all()` крутится **прямо
   в GUI-потоке**, ответа не будет: GUI-поток сам стоит в `Thread.start()` и
   ждёт, пока рабочий поток плагина отработает. Оба ждут друг друга.

   Тонкость, которая стоила мне лишнюю пересборку: **перенос загрузки на
   `QTimer::singleShot(0, …)` не помогает.** Я сначала исправил именно так,
   рассуждая «цикл событий крутится, значит ответ дойдёт». Не дойдёт:
   обработка одного события занимает всю `load_all()` целиком, до возврата в
   цикл дело не доходит. Зависание осталось один в один.

   **Лечение** (`xuogram/src/plugin_host.cpp`): загрузка ушла в собственный
   поток `QThread`, который стартует на первом витке цикла событий.

   ```cpp
   QTimer::singleShot(0, [this] { startLoader(); });   // Host — не QObject
   ...
   QThread *raw = loader.get();
   QObject::connect(raw, &QThread::finished, raw, &QObject::deleteLater);
   raw->start([this] { loadEverything(); });
   ```

   GUI-поток свободен и обслуживает `BlockingQueuedConnection` из плагиновых
   потоков. Отдельно потребовалось подстраховаться в трёх местах:

   * `Host::stop()` ждёт поток загрузки (`wait(15000)`) и **пропускает**
     выгрузку, если он не завершился: выгружать Python, пока его трогает
     загрузчик, нельзя, а падать на `finalize()` хуже, чем оставить
     интерпретатор в памяти на выходе.
   * `updateBurgerMenuLabel()` перекладывает запись подписи в GUI-поток через
     `Qt::QueuedConnection` — её пишет поток загрузки, а читает кнопка меню.
   * Обход всех плагинов делается с `PyGILState_Ensure()` в каждой точке входа,
     а `PyEval_SaveThread()` вызывается после инициализации — поэтому
     интерпретатор корректно обслуживает потоки плагинов и новый поток
     загрузки.

   **Урок, который стоит запомнить.** «Отложить на таймер» и «вынести в
   отдельный поток» — не одно и то же. Для `BlockingQueuedConnection` важен
   именно второй вариант: важно не *когда* запланировано, а что поток-получатель
   занят. И проверять гипотезу о взаимоблокировке надо **дампом потоков**, а не
   рассуждением: версия «виноват GIL» сначала выглядела неверной, потому что
   симптом после первой правки сместился с шестого плагина на первый. Дамп
   показал буквально `[no Python frame]` у GUI-потока — и правый диагноз сразу
   стал очевиден. Смещение симптома — не опровержение гипотезы, а подтверждение,
   что круг замкнулся, просто в другом месте.
10. **Три грабли Qt, на которые ушла целая пересборка.** Все три — про
    `QThread`, все три молчат вместо того, чтобы сказать «я сломался»:
    * `QThread::create(func)` **не выполняет переданную функцию**. Возвращает
      валидный `QThread*`, ошибок ноль, поток даже не стартует. Лог показал
      «поток создан», но «вошли в поток» не появилось никогда.
    * `QThread::create()` **удаляет сам себя** по сигналу `finished`
      (`deleteLater()` внутри `QThread::create`). Сохранять указатель нельзя —
      он сразу станет висячим.
    * `QThread::start(std::function<void()>)` в этой сборке **недоступна**:
      `error C2664: "void QThread::start(QThread::Priority)": невозможно
      преобразовать аргумент 1` — перегрузка скрыта, потому что
      `QT_CONFIG(cxx11_future)` выключен.

    Итог: загрузка плагинов делается обычным `std::thread` + `join()`, и
    `Host::stop()` ждёт до 15 с, а по таймауту **не** делает `join()` (это
    `std::terminate`), а пишет в лог и выходит.
11. **`sys.executable` указывал на `Telegram.exe` — и pip перезапускал клиент.**
    Симптом был очень запутанный: загрузчик начинал работу дважды, строки в
    логе шли не по порядку, счётчик плагинов то появлялся, то нет. Настоящая
    причина: `Python::initialize()` задавал `config.program_name` и `config.home`,
    но **не** `config.executable`, поэтому `sys.executable == "Telegram.exe"`.
    Плагин `kangel_plugins_manager` в момент загрузки вызывает `pip install`
    через `subprocess` — тот запускал `Telegram.exe -m pip …`, то есть **наш же
    клиент как интерпретатор**. Ребёнок проходил ту же принудительную
    инициализацию (`Startup` → `Host::start()` → свой поток загрузки) и писал в
    тот же `xuogram.log`. Поймано так:

    ```text
    !!! появились новые pid: ['15704'] на t=30s
      pid=15704 ppid=14968
      cmd=…\Telegram.exe -m pip install --target …\site-packages --upgrade …
    ```

    Лечение: выставлять `config.executable` на `python.exe` рядом с
    интерпретатором, плюс копировать сам `python.exe` в `xuogram-python\` и
    добавить его в список маркеров актуальности `copy_python.cmake` (иначе на
    уже созданном каталоге копирование пропускалось и `python.exe` просто не
    появлялся). Побочный эффект был даже полезен: именно pip-ребёнок создавал
    `Window::MainMenu`, поэтому пункт меню в прогонах и наблюдался.
    **Отдельно:** `config.executable`, как и `config.home`, освобождается
    `PyConfig_Clear()`, поэтому строки выделяются **только** через
    `PyMem_RawMalloc`; `new[]` приводит к `STATUS_HEAP_CORRUPTION
    (0xC0000374)` на выходе — я на этом уже споткнулся с `config.home`.
12. **Грабли при диагностике, чтобы не тратить время повторно.**
    * Модуля `xuogram_native` в рантайме **нет** вообще (есть `android_utils`,
      `base_plugin`, `client_utils`, `exceptions`, `file_utils`,
      `hook_utils`, `plugin_manager`, `requests`, `sandbox`,
      `settings_model`). Обращение к нему даёт `NameError`, цикл загрузки
      падает на первом же плагине — и это **выглядит** как «загрузка
      не работает». Маркер должен быть `print`.
    * Python `print()` идёт в **stdout процесса**, а не в `xuogram.log`;
      в лог пишет только C++-сторона (`writeLog`). Поэтому диагностический
      вывод виден только в stdout запуска.
    * После вызова python-скрипта из PowerShell **всегда смотреть stderr** —
      иначе падение скрипта не видно.
    * Перед запуском клиента обязательно `Get-Process Telegram |
      Stop-Process -Force`, иначе `run_watch.py` падает с `PermissionError` на
      `os.remove(LOG)`: лог держит прошлый экземпляр.
    * «Зависание» из-за нескольких экземпляров — ложная версия, которая
      обесценила первые прогоны. Считать процессы надо явно
      (`tasklist /FI "IMAGENAME eq Telegram.exe" /FO CSV /NH`).
    * Сплайс в python-файле надо искать по индексам (`index()`), а не по точному
      многострочному тексту: отступ в `load_all` отличается от ожидаемого, и
      попытка «заменить блок» даёт `IndentationError`.

Все эти правки лежат в `xuogram/patches/` и `xuogram/tools/` и применяются
подготовительным шагом, а не в код апстрима.

### Чего стоит ждать при первой живой проверке

`xuogram.bat smoke` поднимает клиент на отдельном профиле (свой `-workdir`
и свой каталог состояния), ждёт `xuogram.log` и печатает его. Он никогда не
трогает ваш настоящий профиль Telegram. Полезные флаги: `--seconds 120`
(ждать дольше) и `--keep-open` (оставить клиент открытым).

---

## 7. Пункт в бургер-меню Telegram — сделано, без патча tdesktop

Вы ответили: нужен пункт «как Настройки и Избранное», внутри бургер-меню.
Я раньше утверждал, что это невозможно без патча. **Это было неверно** — патч
не нужен.

Как устроено бургер-меню в актуальном `dev`:

* каталога `SourceFiles/ui/menu` больше нет, меню — это виджет
  `Window::MainMenu` (`Telegram/SourceFiles/window/window_main_menu.h:49`);
* он строится так (`window_main_menu.cpp:306-344`): `_scroll` →
  `_inner = _scroll->setOwnedWidget(VerticalLayout)` → в `_inner` по порядку
  `_topShadowSkip`, `_accounts`, `_shadow`, **`_menu`**, `_footer` → затем
  `setupMenu()` (стр. 653), где пункты добавляются через
  `AddButtonWithIcon(_menu, …)`;
* конец списка: «Мои каналы» → «Избранное» → **«Настройки»** → «Ночной режим»;
* `MainWindow::showMainMenu()` (`mainwindow.cpp:401`) конструирует его с
  родителем `body()` главного окна.

Отсюда решение без единой правки апстрима:

1. Фильтр событий на `QApplication` ловит `QEvent::ChildAdded` и находит
   среди детей `Window::MainMenu` через **`dynamic_cast`**. Это принципиально:
   `Q_OBJECT` объявлен только у `Ui::RpWidget` (`lib_ui/ui/rp_widget.h:396`),
   а `Ui::LayerWidget` и `Ui::ScrollArea` его не имеют, поэтому
   `metaObject()->className()` у них возвращает `"Ui::RpWidget"`, и
   `qobject_cast`/`inherits`/`findChild` по ним не работают вообще. Спасает
   только RTTI.
2. Контейнер `_menu` находится эвристикой по структуре: `dynamic_cast<
   Ui::VerticalLayout*>` c `parentWidget()`, который тоже `Ui::VerticalLayout`,
   и у предков дошёл до `Ui::ScrollArea`. Проверка `count() >= 4` страхует от
   смены вёрстки — тогда пишется в лог «структура не распознана», а не падает.
3. **Вставка отложена на `QTimer::singleShot(0)`.** Это не косметика, а
   обязательное условие: `_menu` добавляется в `_inner` **до** вызова
   `setupMenu()`, поэтому на `ChildAdded` контейнер ещё пустой. Немедленная
   вставка дала бы `reorderRows(0, count-2)` с некорректными индексами
   (в `vertical_layout.cpp:50-64` на этом стоят `Expects`, то есть assert).
   Через 0 мс конструктор отработал целиком, строки на месте, а
   `reorderRows()` сам вызывает `resizeToWidth()`, так что подвал сразу
   учитывает высоту новой строки и не наезжает на меню. Пока таймер живёт,
   `QPointer` страхует от уничтожения виджета, а `QSet` от повторной
   планировки. Если строк всё равно мало — цепочка повторов
   `0 / 60 / 200 / 600 / 1500 мс`: `setupMenu()` на экране авторизации
   отрабатывает иначе, а часть пунктов добавляется асинхронно позже.
4. Строка добавляется публичным `Settings::AddButtonWithIcon(..., st::
   mainMenuButton, { &st::menuIconSettings })` и переносится
   `Ui::VerticalLayout::reorderRows(count-1, count-2)` — сразу после «Настройки».
5. Подпись обновляется после загрузки плагинов: `xuogram · 16 (5)`
   (`Python::pluginCounts()` парсит уже существующий `manager.summary()`).

Файлы: `xuogram/src/burger_menu.{h,cpp}`, правки в `plugin_host.cpp`,
`python_bridge.{h,cpp}`, `tdesktop_bridge.{h,cpp}`.

**Чем это уже подтверждено, а что осталось на глаза.** Инъекция наблюдалась в
логе дважды — сроком `строк: 12`, то есть контейнер найден, строка добавлена и
перенесена:

```
[xuogram/menu] пункт добавлен в бургер-меню, строк: 12
```

Оба раза это происходило в прогонах, где жил `pip`-ребёнок (§6, пункт 11):
он проходил то же самое загружение приложения и создавал **свой**
`Window::MainMenu`. Поэтому сейчас, когда ребёнок устранён, автотест этого
пункта не запускает: профиль `-workdir out\smoke-tdata` без аккаунта, бургер
никто не открывает, а на экране авторизации у Telegram **своё** меню, не
`Window::MainMenu`. Окончательный взгляд глазами — после входа в аккаунт.

Отдельно про «строк 0 — мало»: это не поломка, а честная диагностика.
Контейнер найден, но `setupMenu()` на экране без аккаунта не наполняет его.
Поэтому добавлена **цепочка повторов** `0 / 60 / 200 / 600 / 1500 мс`
(см. пункт 3 выше), а кандидат выбирается по **максимуму строк**, а не
«первый найденный»: пока `setupMenu()` не отработал, пустой `_menu` — такой же
валидный кандидат, как и заполненный, и «первый» был бы неверным ответом.
Жалоба в лог пишется только на последней попытке, иначе «не распознана»
ничего не объясняет.

### Разница между `dev` и `master`

Вопрос изначально стоял, отвечаю явно:

| | `master` | `dev` |
|---|---|---|
| что это | релизная ветка, то, что ставится обычным пользователям | ветка активной разработки |
| кто собирает `Telegram.slnx` в VS 2022 | да, это документированный сценарий | нет, требует более свежего toolset (VS 2026) |
| скорость фич | отстаёт на недели–месяцы | свежее |
| риск неожиданной поломки сборки | низкий | выше: апстрим может принести новые зависимости |
| сейчас собрано | — | **`dev`, `d8594c0`** |

Мы сознательно не открываем `Telegram.slnx` (оно требует VS 2026 и рассчитано на
`master`), а собираем через CMake + Ninja, поэтому ограничение `dev` нас не
касается. Ваш выбор: оставить `dev`.

---

## 8. Репозиторий

По вашему решению проект переименован в **xuogram**, а исходники подняты в
git-репозиторий `https://github.com/m4rker20-rgb/xuogram` (ветка `main`).

Что в репозитории: корневой `CMakeLists.txt`, `xuogram/` целиком (C++, Python,
тесты, инструменты, CMake-модули), `docs/`, скрипты `xuogram.bat`,
`configure_xuogram.bat`, `build_xuogram.bat`, `check_xuogram_objects.bat`,
`prepare_*.bat`, `qt_*.bat`, `seed_cache_keys.bat`, `.gitignore`, `.gitattributes`.

Что **не** в репозитории (`.gitignore`): `tdesktop/`, `out/`, `Libraries/`,
`ThirdParty/`, `_scratch/`. Это либо чистые клоны, либо результат сборки, либо
собирается скриптами заново. `tdesktop/` остаётся отдельным репозиторием
именно ради того, чтобы `git pull` в нём никогда не пересекался с нашими
коммитами.

Рабочий каталог сборки на диске по-прежнему `E:\moeGram` — переименовывать его
нельзя, иначе рассыпаются абсолютные пути в CMake-кэше и в `qt_install`. Имя
проекта в коде — `xuogram`, имя папки — `E:\moeGram`. Внутри tdesktop
различать нечего: он не знает ни о какой обвязке.

**Что осталось за мной:** сам push. На этой машине у git не настроены
`user.name`/`user.email`/`credential.helper`, а токен я у вас не запрашиваю.
Репозиторий собран, закоммичен и готов — достаточно один раз выполнить:

```
cd E:\moeGram
git push -u origin main
```

Git Credential Manager (он установлен) сам откроет окно входа GitHub.

---

## 9. Итог по открытым вопросам

| Вопрос | Ответ |
|---|---|
| `dev` или `master` | `dev` |
| коммитить ли раскладку в git | да, `github.com/m4rker20-rgb/xuogram` |
| меню плагинов | **пункт в бургер-меню Telegram**, реализовано без патча |
| `spam_collapse` | оставить честный отказ |

---

## 10. Шина уведомлений: как tdesktop заговорил с плагинами (октябрь 2026)

Долгое время все 16 плагинов грузились «без ошибок» и при этом молчали:
`auto_reply` не печатал свою строку `observer OK`. Виной были три
независимые причины, и каждую пришлось найти отдельно.

### 10.1. `NotificationCenter` в tdesktop не существует

Плагины написаны под Android и ждут `org.telegram.messenger.NotificationCenter`.
В tdesktop 7.2.10 такого класса **нет**: он удалён апстримом (ветка `dev`,
коммит `d8594c0`, `history/notification.h` на GitHub отдаёт 404).

Замена — `Data::Changes` (`tdesktop/Telegram/SourceFiles/data/data_changes.h:299`),
набор rpl-потоков на изменения. Он доступен как `Main::Session::changes()`
(`main/main_session.h:144-146`). Это **обычные публичные невиртуальные методы**,
объявленные в заголовке, — то есть подписаться можно из нашего `.cpp`, ни разу
не тронув `tdesktop/`. `HookRegistry` для этого не понадобился.

Важное ограничение: подписываться надо только на **батченые** `*Updates()`.
`data_changes.cpp:371-378` (`scheduleNotifications()` → `crl::on_main`) гарантирует,
что они всегда срабатывают в GUI-потоке. А вот `realtimeXUpdates()` стреляет в
потоке публикатора — это может быть сетевой поток MTP, и заходить в Python
оттуда нельзя. Флаги одной сущности при этом сливаются в одно событие
(`sendNotifications()`, `data_changes.cpp:85-89`).

### 10.2. Соответствие событий Android и tdesktop

| Событие плагина | Источник в tdesktop | Что получит плагин |
|---|---|---|
| `didReceiveNewMessages` | `MessageUpdate::Flag::NewAdded` (`history/history.cpp:1241`) | `args[0]` — bare-id диалога, `args[1]` — список сообщений |
| `dialogsNeedReload` | `EntryUpdate::Flag::*` | литерала «reload» в tdesktop не существует |
| `didSetNewWallpapper` (опечатка Telegram с двойной `p`) | `PeerUpdate::Flag::ChatWallPaper` (`data/data_peer.cpp:2011`) | `peer_id`, `user_id` |
| `userInfoDidLoad` | `PeerUpdate::Flag::FullInfo` (`api/api_updates.cpp:259` + 18 сайтов) | то же |
| `starUserGiftsLoaded` | `PeerUpdate::Flag::PeerGifts` (`data/data_user.cpp:214`) | то же |

### 10.3. Три бага, найденные по дороге

1. **Наблюдатель не регистрировался вовсе.** `_callback_for()` искал метод с
   именем события (`didReceiveNewMessages`), а Android доставляет всё через общий
   `didReceivedNotification(id, account, args)`. Метод не находился,
   `addObserver` превращался в no-op, и ни один плагин ничего не получал.
2. **Повторная подписка срабатывала N раз.** `addObserver` сравнивал
   bound-методы по `is`, а в CPython `obj.m is obj.m` — всегда `False`.
   Пришлось сравнивать по `__func__`/`__self__`.
3. **`_Args.__len__` уходил в бесконечную рекурсию.** Переопределённый `__len__`
   у подкласса `dict` делает `len(self)` рекурсивным — первый же
   `args.size()` из плагина давал `RecursionError`.

Отдельно: `args[1]` — это список, который строит C++ (обычный `list`), а плагин
зовёт на нём `.size()` и `.get(i)` — методы `java.util.List`. Поэтому в шиме
появился `_JavaList(list)`, а сообщения оборачиваются в `_Message`/`_MessageOwner`,
чтобы `msg.messageOwner.out` (как в `AutoOtVet.plugin:569-605`) работало.

### 10.4. Свой аккаунт: почему был `my_id=0`

У плагинов не было id собственного аккаунта. `user_name(0)` уходит в
`peerFromUser(UserId(0))`, а такого peer не существует, поэтому
`UserConfig.getClientUserId()` возвращал 0. Теперь у приложения есть
`HostCallbacks::currentUser`, отдающий словарь
`{id, first_name, last_name, username, phone, premium, verified, bot, photo}`,
а `client_utils.current_user()` его кэширует.

### 10.5. Плагины грузятся только после входа в аккаунт

`Startup` начинается намного раньше, чем появляется `Main::Session`. Если грузить
плагины сразу, все 16 одинаково получают пустые данные и одинаково молчат.
Теперь `Host::waitForAccount()` ждёт `accountReady()`
(`Main::Session` есть и `userId().bare != 0`), с потолком 180 секунд — если
залогиниться так и не вышло, плагины всё равно загрузятся, а в лог ляжет
предупреждение.

### 10.6. Живой результат

```
[xuogram] ждём аккаунт перед загрузкой плагинов
[xuogram/menu] шина уведомлений подключена
[xuogram/plugin] [auto_reply] load v1.5.0 my_id=8754539269
[xuogram/plugin] [auto_reply] observer OK
[xuogram] плагинов: 16, включено: 14
```

Два честных отказа остаются, и это не регрессия:
`spam_collapse` и часть `eblannft_dex` несут DEX-payload, а xuogram — это
CPython, не ART. Плагины, привязанные к Android-интерфейсу
(`ChatActivity`, `ActionBar`), пишут «не найден класс» и продолжают работу.

### 10.7. Грабли, на которые стоит наступить ещё раз

- `producer.start(lifetime, cb)` **не существует**. У rvalue есть только
  `start(onNext, onError, onDone)` (возвращает `lifetime` во временное значение)
  и `start(onNext, onError, onDone, lifetime&)`. Правильная идиома — та же, что
  в самом tdesktop: `producer | rpl::on_next(cb, lifetime)`.
- Заголовочный путь — `rpl/lifetime.h`, а **не** `lib_rpl/rpl/lifetime.h`.
- `PeerData::id` — публичное поле, а не метод. `UserData` в этой версии не имеет
  `firstName()`/`lastName()` вообще: есть только `PeerData::name()`, поэтому имя
  режется по первому пробелу.
- `PyArg_ParseTupleAndKeywords` требует, чтобы число спецификаторов формата
  совпадало с числом имён в `keywords[]`. Лишний `'s'` даёт
  `SystemError: more argument specifiers than keyword list entries`.
- **В `.bat` на этой машине — только ASCII и только CRLF.** Кириллица в `rem`
  плюс LF-only заставили `cmd.exe` исполнять сам файл как команды
  (`'xuogram.bat' is not recognized`, `'p' is not recognized`).
- `out/live/xuogram.log` **дописывается**, а не перезаписывается: старые прогоны
  остаются в начале файла и дают ложные `Traceback`. Читать надо хвост от
  последней временной метки.

### 10.8. Что ещё не сделано

- `starsBalanceDidLoad` и `starsBalanceUpdated` не публикуются: в tdesktop это
  не `Data::Changes`, а отдельный компонент `Data::Credits`
  (`Main::Session::credits()`, `main_session.h:186-188`). Плагин `RichNft`
  читает их через `getattr`, поэтому в обычном grep их не видно.
- `kangel_plugins_manager` просит `pip install kangelpluginsmanager==1.4.1`, а в
  раскладываемом `xuogram-python` модуля `pip` нет. Он ставится в
  `E:\moeGram\xuogram\cmake\copy_python.cmake`.
