# Спецификация API плагинов AyuGram / exteraGram (Telegram Android, Chaquopy)

**Цель документа.** Точная реконструкция Python↔Java API, который используют 16 файлов `*.plugin`,
чтобы спроектировать десктопный рантайм (мост Python→C++/Qt поверх Telegram Desktop).

**Объём анализа.** `C:\Users\user2\Desktop\Новая папка (10)\примеры` — 16 файлов, ≈32 965 строк,
все парсятся `ast` без ошибок (Python 3.13.3). README/документации в дереве **нет**.

**Легенда.** Всё, что ниже, извлечено статически из исходников. Всё, что является реконструкцией,
а не прямым чтением строки, помечено «гипотеза».

---

## 0. Сводка (TL;DR для архитектуры моста)

| Показатель | Значение |
|---|---|
| Файлов `.plugin` | 16 |
| Импортов всего / уникальных модулей | 232 / 74 |
| Строк хуков (всего целей перехвата) | **117** |
| Из них активны при загрузке | **83** |
| Приоритетов, переданных в `hook_method` | **0** во всех 16 файлах (кроме 2 вызовов с именованным `priority=` — см. §4.9) |
| Уникальных Java-классов под перехватом | 21 |
| Подклассов `MethodHook` / `MethodReplacement` | 41 / 9 |
| `create_settings` → виджетов | 8 типов, ~200 вызовов |
| Функций `ui.alert` / `ui.bulletin` | 4 + 11 методов билдера |
| Функций util-модулей | 21 |
| Механизмов установки хуков | **5 разных** (см. §4.10) |

> **Главный вывод для C++-реестра:** реестр обязан поддерживать
> (1) перехват по FQCN+имени с wildcard-сигнатурой, (2) перехват по FQCN+имени+точная сигнатура,
> (3) **несколько независимых обработчиков на одну (класс, метод)** — `RichNft` вешает до 4,
> (4) ручную рефлексию `getDeclaredMethods()` с самостоятельным отбором,
> (5) интерфейсные прокси через `java.lang.reflect.Proxy` / `dynamic_proxy`.

---

## 1. Полный инвентарь импортов

### 1.1 Внутренние модули плагиновой системы

| Модуль | Выражений импорта | Файлов | Импортируемые символы |
|---|---|---|---|
| `base_plugin` | 17 | **16 / 16** | `BasePlugin`×16, `MethodHook`×9, `MenuItemData`×4, `MenuItemType`×4, `HookResult`×3, `HookStrategy`×3, `MethodReplacement`×2 |
| `ui.settings` | 14 | 13 | `Header`×12, `Switch`×10, `Input`×10, `Text`×10, `Divider`×12, `Selector`×5, `EditText`×2, `Custom`×1, `SimpleSettingFactory`×1 |
| `client_utils` | 15 | 13 | `get_last_fragment`×11, `get_messages_controller`×5, `get_user_config`×3, `send_request`×2, `run_on_queue`×2, `send_text`×1, `get_send_messages_helper`×1, `get_connections_manager`×1, `get_account_instance`×1, `PLUGINS_QUEUE`×1 |
| `android_utils` | 13 | 11 | `run_on_ui_thread`×10, `log`×6, `OnClickListener`×4, `OnLongClickListener`×1, `copy_to_clipboard`×1, `set_private_field`/`get_private_field` (через `hook_utils`) |
| `ui.bulletin` | 9 | 9 | `BulletinHelper`×9 |
| `hook_utils` | 10 | 9 | `find_class`×9, `set_private_field`×2, `get_private_field`×2, `get_static_private_field`×1 |
| `ui.alert` | 7 | 7 | `AlertDialogBuilder`×7 |
| `file_utils` | 4 | 2 | `ensure_dir_exists`×2, `get_plugins_dir`×2, `get_files_dir`×1, `write_file`×1, `read_file`×1 |

### 1.2 Java-мост: `org.telegram.*`

| Модуль | Выражений | Файлов | Используемые символы |
|---|---|---|---|
| `org.telegram.messenger` | 22 | 12 | `AndroidUtilities`, `ApplicationLoader`, `UserConfig`, `NotificationCenter`, `LocaleController`, `R`, `MessagesController`, `UserObject`, `MessageObject`, `MessagesStorage`, `DialogObject`, `ChatObject`, `BotWebViewVibrationEffect`, `ImageLocation`, `MediaDataController` |
| `org.telegram.ui.ActionBar` | 11 | 5 | `Theme`×11, `BottomSheet`×2, `SimpleTextView`×1, `ActionBarPopupWindow`×1 |
| `org.telegram.tgnet` | 5 | 5 | `TLRPC`×4, `RequestDelegate`×1 |
| `org.telegram.ui.Components` | 7 | 4 | `LayoutHelper`×3, `LineProgressView`, `BackupImageView`, `AvatarDrawable`, `UItem` |
| `org.telegram.ui` | 1 | 1 | `ChatActivity` |
| `org.telegram.ui.Cells` | 1 | 1 | `ChatMessageCell` |
| `org.telegram.tgnet.tl` | 2 | 1 | `TL_stars`, `TL_bots` |
| `org.telegram.messenger.browser` | 1 | 1 | `Browser` |
| `org.telegram.messenger.voip` | 1 | 1 | `VoIPHelper` |

Плюс fork-специфичные: `com.exteragram.messenger.plugins.PluginSettingsActivity`, `com.exteragram.messenger.plugins.ui.PluginSettingsActivity`, `com.exteragram.messenger.plugins.PluginsController`, `com.exteragram.messenger.utils.LocaleUtils`.

### 1.3 Java-мост: `android.*` / `java.*`

| Модуль | Выражений | Файлов | Ключевые символы |
|---|---|---|---|
| `java` | 12 | 6 | `jclass`×6, `dynamic_proxy`×5, `cast`×3, `jarray`×3, `jint`×2, `jbyte`×1 |
| `java.util` | 7 | 6 | `Locale`×5, `ArrayList`×3, `HashMap`, `Calendar`, `TimeZone` |
| `java.io` | 7 | 2 | `File`×5, `BufferedReader`×2, `InputStreamReader`×2 |
| `java.lang` | 6 | 4 | `Boolean`, `Runnable`, `Integer`, `Long`, `Class` |
| `java.lang.reflect` | 1 | 1 | `Proxy`, `InvocationHandler` |
| `java.chaquopy` | 1 | 1 | `dynamic_proxy` |
| `android.graphics` | 16 | 4 | `Color`×9, `ImageDecoder`×4, `BitmapFactory`×3, `Bitmap`/`Canvas`/`Paint`/`Matrix`×2 |
| `android.graphics.drawable` | 17 | 5 | `GradientDrawable`×11, `BitmapDrawable`×3, `ColorDrawable`×3, `LayerDrawable`×2, `Drawable`, `AnimatedImageDrawable`, `InsetDrawable` |
| `android.view` | 14 | 7 | `View`×8, `Gravity`×7, `ViewGroup`×4, `MotionEvent` |
| `android.widget` | 7 | 6 | `FrameLayout`×5, `TextView`×4, `LinearLayout`×3, `ImageView`×3, `CheckBox`, `EditText`, `ScrollView`, `HorizontalScrollView`, `PopupWindow` |
| `android.os` | 2 | 2 | `Handler`, `Looper`, `Bundle` |
| `android.net` | 3 | 3 | `Uri` |
| `android.util` | 3 | 3 | `TypedValue` |
| `android.content` | 3 | 2 | `Intent`×2, `ClipData`, `Context` |
| `android.app` | 2 | 1 | `Activity` (`RESULT_OK`) |
| `dalvik.system` | 2 | 2 | `InMemoryDexClassLoader` |
| `java.net` | 1 | 1 | `URL`×2 |
| `java.nio` | 2 | 2 | `ByteBuffer` |
| `android.text` | 1 | 1 | `TextUtils` |
| `android.media` | 1 | 1 | `MediaPlayer` |

Внешние пакеты плагинов: `kangelpluginsmanager` → `KangelPluginsManagerPlugin`, `zwylib` → `JsonCacheFile`.

### 1.4 Сторонние пакеты

| Пакет | Файлов | Назначение |
|---|---|---|
| `requests` | 2 | HTTP (Last.fm / YouTube / Ko-fi — `chatlist_customizer.plugin`, `hook_inspector.plugin`) |

### 1.5 Стандартная библиотека

| Модуль | Файлов | Назначение | Модуль | Файлов | Назначение |
|---|---|---|---|---|---|
| `time` | 16 | тайминги, `time.time()`×53 | `os` | 16 | `os.path.join`×29, `os.path.exists`×15 |
| `os` | 16 | пути/файлы | `threading` | 14 | фоновые потоки, `Thread`/`Timer` |
| `random` | 13 | генерация | `typing` | 5 | `Any`×4, `List`×4, `Dict`×2, `Tuple` |
| `json` | 5 | сериализация | `traceback` | 5 | `traceback.format_exc`×35 |
| `re` | 4 | парсинг | `hashlib` | 4 | `hashlib.md5`×4 |
| `base64` | 3 | payload DEX | `shutil` | 2 | копирование |
| `datetime` | 2 | даты | `urllib.parse` | 2 | `urlparse`, `quote_plus` |
| `zlib` | 1 | распаковка payload | `zipfile` | 1 | распаковка payload |
| `sys` | 1 | `sys.platform` | `io` | 1 | буферы |
| `collections` | 1 | `deque` | `decimal` | 1 | `Decimal`, `getcontext` |
| `urllib.request` | 1 | `Request`, `urlopen` | | | |

---

## 2. Используемые символы внутри внутренних модулей

С учётом локальных алиасов. Столбец «Алиас» — как символ реально называется в коде.

### 2.1 `base_plugin`

| Символ | Файлов | Роль |
|---|---|---|
| `BasePlugin` | 16 (все) | базовый класс плагина |
| `MethodHook` | 9 | базовый класс перехватчика (before/after) |
| `MethodReplacement` | 2 | базовый класс полной замены метода |
| `MenuItemData` / `MenuItemType` | 3 | добавление пунктов в меню |
| `HookResult` / `HookStrategy` | 2 | перехват отправки сообщений |

Импорты всегда вида `from base_plugin import BasePlugin, MethodHook, MethodReplacement`
(`RichNft_1.1.3_local_fixed.plugin:27`). Ни один файл не импортирует `base_plugin` как модуль целиком.

### 2.2 `android_utils`

| Символ | Файлов | Вызовов | Ключевые файлы |
|---|---|---|---|
| `android_utils.log` | 5 | **349** | `RichNft`, `boykisser_meow`, `hook_inspector`, `animated_chat_wallpaper`, `chatlist_customizer` |
| `android_utils.run_on_ui_thread` | 10 | **134** | `eblannft_dex`, `animated_chat_wallpaper`, `dialogs_cleanup`, `chatlist_customizer`, `AutoOtVet` |
| `android_utils.OnClickListener` | 4 | 21 | `hook_inspector`, `chatlist_customizer`, `dialogs_cleanup`, `header_call_button` |
| `android_utils.copy_to_clipboard` | 1 | 1 | `RichNft:5787` |
| `android_utils.OnLongClickListener` | 1 | 1 | `dialogs_cleanup:1268` |

> `log` в 5 файлах импортируется ещё и напрямую (`from android_utils import log`) — алиасы `log`, `android_utils.log`.

### 2.3 `client_utils`

| Символ | Файлов | Вызовов | Типичные файлы |
|---|---|---|---|
| `get_last_fragment` | 10 | 99 | `AutoOtVet:181`, `chatlist_customizer`, `dialogs_cleanup` |
| `get_messages_controller` | 11 | 11 | `AutoOtVet:223`, `FakeMessage:246`, `chatlist_customizer` |
| `get_user_config` | 3 | 4 | `AutoOtVet:86`, `dialogs_cleanup:903` |
| `get_send_messages_helper` | 1 | 4 | `FakeMessage:202,228,237,273` |
| `send_text` | 1 | 2 | `AutoOtVet:635,637` |
| `send_request` | 1 | 1 | `AutoOtVet:666` |
| `run_on_queue` | 2 | 4 | `dialogs_cleanup:399,924,926`; `hook_inspector:1568` (с `PLUGINS_QUEUE`) |
| `PLUGINS_QUEUE` | 1 | 1 | константа-аргумент для `run_on_queue` |
| `get_account_instance`, `get_connections_manager` | 1 | 2 | по 1 вызову |

### 2.4 `hook_utils`

| Символ | Вызовов | Файлов | Ключевые файлы |
|---|---|---|---|
| `find_class` | 65 | 9 | `animated_chat_wallpaper`, `custom_chats_title`, `chatlist_customizer`, `header_call_button`, `hook_inspector`, `number_in_profile_randomizer_rn`, `LocalEdictor`, `boykisser_meow`, `RichNft` |
| `get_private_field` | 33 | 2 | `custom_chats_title`, `header_call_button` |
| `set_private_field` | 6 | 2 | `LocalEdictor:59,66,222`, `custom_chats_title:321,717,792` |
| `get_static_private_field` | 1 | 1 | `header_call_button:318` |

### 2.5 `file_utils`

| Символ | Вызовов | Файлов | Файлы |
|---|---|---|---|
| `get_plugins_dir` | 6 | 1 | `eblannft_dex:1098,1446,1894,1916` |
| `ensure_dir_exists` | 2 | 2 | `boykisser_meow:72`, `eblannft_dex:1091` |
| `write_file` | 1 | 1 | `eblannft_dex:1246` |
| `read_file` | 1 | 1 | `eblannft_dex:1334` |
| `get_files_dir` | 1 | 1 | `eblannft_dex` |

### 2.6 Прочие внутренние

| Символ | Вызовов | Файлов |
|---|---|---|
| `BulletinHelper` | 99 | 9 |
| `AlertDialogBuilder` | 21 | 7 |
| `KangelPluginsManagerPlugin` | 1 | 1 (`kangel_plugins_manager`) |
| `JsonCacheFile` (zwylib) | 1 | 1 (`LocalEdictor`) |

---

## 3. Структура `base_plugin`

### 3.1 `BasePlugin`

Конструктор: `BasePlugin.__init__(self)` — **без аргументов** во всех 14 файлах, где он определён.
Плагин всегда наследуется ровно одним базовым классом: `class X(BasePlugin)`.

#### 3.1.1 Методы, переопределяемые плагинами (по числу файлов)

| Метод | Файлов | Сигнатура (восстановлена) | Возврат |
|---|---|---|---|
| `__init__` | 14 | `def __init__(self)` | `None` |
| `on_plugin_load` | 15 | `def on_plugin_load(self)` | `None` |
| `on_plugin_unload` | 12 | `def on_plugin_unload(self)` | `None` |
| `create_settings` | 12 | `def create_settings(self) -> list` | список виджетов `ui.settings` |
| `on_send_message_hook` | 2 | `def on_send_message_hook(self, account: int, params: Any) -> HookResult` | `HookResult` |
| `modify_user_phone` | 1 | `def modify_user_phone(self, user_object)` — `number_in_profile_randomizer_rn.plugin:74` | строка/None «гипотеза» |
| `on_new_messages` | 1 | `def on_new_messages(self, account, args)` — `AutoOtVet.plugin:569` | None |
| `register_listener` | 1 | `def register_listener(self)` — `AutoOtVet.plugin:97` | None |
| `unregister_listener` | 1 | `def unregister_listener(self)` — `AutoOtVet.plugin:115` | None |
| `setup_hooks` | 1 | `def setup_hooks(self)` — `number_in_profile_randomizer_rn.plugin:172` | None |
| `on_plugin_loaded` | 1 | `def on_plugin_loaded(self)` — `chatlist_customizer.plugin:5551` (алиас канонического `on_plugin_load`) | None |
| `on_plugin_unloaded` | 1 | `def on_plugin_unloaded(self)` — `chatlist_customizer.plugin:5575` | None |
| `start` / `stop` | 1 | `def start(self)` / `def stop(self)` — `spam_collapse` | None |
| `_invoke_static` | 1 | `def _invoke_static(self, method_name, *args)` — `spam_collapse.plugin:65` | результат `Method.invoke` |
| `detach_view` | 1 | `def detach_view(self)` — `animated_chat_wallpaper` | None |
| `ensure_attached` | 1 | `def ensure_attached(self)` — `animated_chat_wallpaper` | None |
| `resolve_dialog` | 1 | `def resolve_dialog(self, ...)` — `RichNft` | Dialog |

> ⚠️ **Разнобой жизненного цикла.** `chatlist_customizer` реализует `on_plugin_loaded`/`on_plugin_unloaded`
> (с буквой «d»), остальные 15 — `on_plugin_load`/`on_plugin_unload`. Внутри самого файла
> `on_plugin_load` (`chatlist_customizer.plugin:5610`) делегирует в `on_plugin_loaded` (`:5612`).
> **Мост обязан вызывать обе пары** (или детектировать по `hasattr`).

#### 3.1.2 Методы экземпляра, которые НИКОГДА не определяются плагинами

Это и есть API, который должен предоставить рантайм. Отсортировано по числу вызовов.

| Метод | Вызовов | Файлов | Восстановленная сигнатура |
|---|---|---|---|
| `self.log` | 211 | 8 | `log(message)` |
| `self.get_setting` | **203** | **12** | `get_setting(key: str, default)` (202 вызова) / `get_setting(key)` (1 вызов) |
| `self.set_setting` | 64 | 8 | `set_setting(key, value)` (55) / `set_setting(key, value, reload_settings=True)` (9) |
| `self.hook_method` | 35 | 7 | `hook_method(java.lang.reflect.Method, hook)` (30) / `(m, h, priority)` (4) / `(m, h, priority=HOOK_PRIORITY)` (1) → возвращает **unhook-дескриптор** |
| `self.hook_all_methods` | 25 | 4 | `hook_all_methods(clazz, name: str, hook)` → возвращает **список** unhook-дескрипторов |
| `self.unhook_method` | 18 | 6 | `unhook_method(unhook_descriptor)` |
| `self.add_menu_item` | 5 | 3 | `add_menu_item(MenuItemData) -> item_id` |
| `self.add_on_send_message_hook` | 2 | 2 | `add_on_send_message_hook()` — включает `on_send_message_hook` |
| `self.remove_menu_item` | 2 | 2 | плагин определяет сам (`RichNft`, `hook_inspector`) — API рантайма «гипотеза» |
| `self.reload_settings` | 1 | 1 | плагин определяет сам (`chatlist_customizer`) — «гипотеза» |

Референс-строка `self.get_setting`:
`number_in_profile_randomizer_rn.plugin:84` → `self.get_setting("custom_numbers", "")`;
`:100` → `self.get_setting("country_code", default_code)`.

Референс `set_setting` с третьим аргументом: `dialogs_cleanup.plugin` / `chatlist_customizer`
(`set_setting(key, value, reload_settings=True)`).

Референс `hook_method` с приоритетом: `LocalEdictor.plugin:117`
`unhook = self.hook_method(method, SetMessageContentHook(self), priority=HOOK_PRIORITY)`,
где `HOOK_PRIORITY = 30` — константа самого плагина (`LocalEdictor.plugin:33`).

Референс `hook_all_methods` с числовым приоритетом: `hook_inspector.plugin:1416`
`self.hook_method(m, _ClickHook(self), 10)`.

### 3.2 `HookResult`

```python
HookResult(strategy: HookStrategy, params: Any = None)   # реконструкция
```

Фактические вызовы:

| Форма | Кол-во | Примеры |
|---|---|---|
| `HookResult()` | — | (по умолчанию — «пропустить») |
| `HookResult(strategy=HookStrategy.CANCEL)` | 6 | `FakeMessage.plugin:200,206,232,241,268,277` |
| `HookResult(strategy=HookStrategy.MODIFY, params=params)` | 1 | `songlinker.plugin:244` |

### 3.3 `HookStrategy`

Члены, реально используемые: `HookStrategy.CANCEL` (6), `HookStrategy.MODIFY` (1).
Семантика «гипотеза»: `CANCEL` — отмена отправки; `MODIFY` — подмена `params`; плюс неявный третий член
(«пропустить»), т.к. `HookResult()` вызывается без аргументов.

### 3.4 `MethodHook` / `MethodReplacement`

Точные сигнатуры (все 41 подкласс проверены):

```python
class MethodHook:
    def before_hooked_method(self, param): ...   # ровно 1 аргумент
    def after_hooked_method(self, param): ...    # ровно 1 аргумент

class MethodReplacement(MethodHook):
    def replace_hooked_method(self, param): ...  # ровно 1 аргумент
```

Покрытие: `before_hooked_method` — 9 файлов, `after_hooked_method` — 9 файлов,
`replace_hooked_method` — 2 файла (`RichNft`, `animated_chat_wallpaper`).

**Объект `param`** — то, что передаётся в хуки. Используемые члены:

| Член | Тип | Где |
|---|---|---|
| `param.args` | список аргументов | повсеместно, напр. `custom_chats_title.plugin:357` |
| `param.thisObject` | receiver метода | `eblannft_dex.plugin:217`, `custom_chats_title.plugin:103` |
| `param.method` | `java.lang.reflect.Method` | `eblannft_dex.plugin:381` (`param.method.getName()`) |
| `param.getResult()` | значение после вызова | `number_in_profile_randomizer_rn.plugin:138` |
| `param.setResult(x)` | принудительная подмена результата | `eblannft_dex.plugin:217,232,246,281,298,315,318,385` |
| мутация `param.args[i]` | замена аргумента на месте | `eblannft_dex.plugin:265` (`args[1] = False`) |

### 3.5 `MenuItemData` / `MenuItemType`

```python
MenuItemData(menu_type: MenuItemType, text: str, icon: Any = None,
             priority: int = 0, on_click: Callable[[ctx], None] = None)
MenuItemType.CHAT_ACTION_MENU
MenuItemType.MESSAGE_CONTEXT_MENU
MenuItemType.DRAWER_MENU
```

| Файл:строка | Тип меню | on_click |
|---|---|---|
| `chatlist_customizer.plugin:1668` | `CHAT_ACTION_MENU`, `priority=5` | `lambda ctx: ...` |
| `chatlist_customizer.plugin:1710` | `DRAWER_MENU` | `lambda ctx: ...` |
| `hook_inspector.plugin:1344` | `DRAWER_MENU` | `lambda ctx: ...` |
| `LocalEdictor.plugin:90` | `MESSAGE_CONTEXT_MENU` | — |
| `LocalEdictor.plugin:97` | `CHAT_ACTION_MENU` | — |

---

## 4. ХУКИ: полный реестр перехватов

> **Самая ценная часть.** 117 строк-целей по 21 Java-классу.
> Приоритет у всех — «—» (не передан), кроме двух мест, где передан `priority=` числом.

### 4.1 Сводка по файлам

| Файл | Целей | Активно | Call-site'ы установки | Механизм |
|---|---|---|---|---|
| `RichNft_1.1.3_local_fixed.plugin` | 54 | 49 | 15 (`:1883,1908,2253,3582,3629,3801,3821,3882,4061,4171,4296,5554,5635,5677,5705`) | `hook_all_methods` ×14 + `hook_method` ×1 |
| `animated_chat_wallpaper.plugin` | 18 | 7 | 16 (`:142…265`) | `getDeclaredMethod(name[,types])` + `hook_method` |
| `eblannft_dex.plugin` | 15 | 15 | 10 (`:1400,2103,4545,4547,4549,4551,5727,5729,5731,6596`) | `Class.forName` + цикл `getDeclaredMethods()` |
| `custom_chats_title.plugin` | 9 | 9 | 9 (`:881,885,891,895,899,907,911,919,927`) | `hook_all_methods` |
| `header_call_button.plugin` | 7 | 7 | 1 обёртка `_hook_all` (`:81-90`), вызовы `:58-68` | `hook_all_methods` |
| `number_in_profile_randomizer_rn.plugin` | 6 | 6 | 1 (таблица `:174-187`, установка `:187`) | `getDeclaredMethod` + `hook_method` |
| `hook_inspector.plugin` | 3 | 3 | 3 (`:1416,1427,1444/1456`) | `getDeclaredMethod` + `hook_method` (приоритет 10) |
| `chatlist_customizer.plugin` | 2 | 2 | 2 (`:1212,1218`) | ручной цикл `getDeclaredMethods()` + арность |
| `boykisser_meow.plugin` | 2 | 2 | 1 (`:344`) | `hook_all_methods` |
| `LocalEdictor.plugin` | 1 | 1 | 1 (`:117`) | `getDeclaredMethod` + `hook_method` (приоритет 30) |
| `AutoOtVet.plugin` | 0 | — | `register_listener()` `:92` | `NotificationCenter`-подписка |
| `FakeMessage.plugin` | 0 | — | `add_on_send_message_hook()` `:74` | перехват отправки |
| `songlinker.plugin` | 0 | — | `add_on_send_message_hook()` `:186` | перехват отправки |
| `spam_collapse.plugin` | 0 | — | — | чистая рефлексия `_invoke_static` |
| `dialogs_cleanup.plugin` | 0 | — | — | чистый UI-автомат |
| `kangel_plugins_manager.plugin` | 0 | — | — | UI |

### 4.2 `org.telegram.ui.ChatActivity` (13 целей, 4 файла)

| Метод | Сигнатура | Хук-класс | Вид | Файл:строка |
|---|---|---|---|---|
| `createView` | `Context` | `_ChatCreateViewHook` / lambda | after | `animated_chat_wallpaper.plugin:164`; `header_call_button.plugin:58` |
| `onResume` | `()` | `_ChatResumeHook` / `VisHook` / lambda | after | `animated_chat_wallpaper.plugin:142`; `RichNft:2253`; `header_call_button.plugin:58` |
| `onPause` | `()` | `_ChatPauseHook` | after | `animated_chat_wallpaper.plugin:146` |
| `onFragmentDestroy` | `()` | `_ChatDestroyHook` | after | `animated_chat_wallpaper.plugin:150` |
| `onActivityResult` | `int,int,android.content.Intent` | `_ChatActivityResultHook` | after | `animated_chat_wallpaper.plugin:156` |
| `setInPreviewMode` | — | lambda `self._refresh` | after | `header_call_button.plugin:59` |
| `didReceivedNotification` | — | lambda `self._on_notification` | after | `header_call_button.plugin:60` |
| `onBecomeFullyVisible` | wildcard | `VisHook` | after | `RichNft:2253` |
| `onTransitionAnimationEnd` | wildcard | `VisHook` | after | `RichNft:2253` |
| `getDialogId` | рефлексия (не хук) | — | — | `RichNft:509,916,2145,2242` |

⚠️ **Ловушка кода:** `animated_chat_wallpaper.plugin:156,179` и `:142-164` работают только при
`requestCode == 7788 && resultCode == android.app.Activity.RESULT_OK` → `intent.getData()`.
Файл выбирается через `startActivityForResult(intent, 7788)` (`:514,525,531,539,541,545,548,550`),
а **не** через broadcast. Мост обязан перехватывать `onActivityResult` с кодом **7788**.

### 4.3 `org.telegram.ui.ActionBar.ActionBar` (8 целей, 3 файла)

| Метод | Сигнатура | Хук-класс | Вид | Файл:строка |
|---|---|---|---|---|
| `setTitle` | все перегрузки | `SetTitleHook` | before | `custom_chats_title.plugin:881` |
| `setTitle` | **ровно 1 аргумент** | `_ActionBarTitleHook` #1 | after | `chatlist_customizer.plugin:1212` |
| `setTitleAnimated` | **ровно 3 аргумента** «гипотеза» | `_ActionBarTitleHook` #2 | after | `chatlist_customizer.plugin:1218` |
| `setTitleOverlayText` | все перегрузки | `TitleOverlayHook` | before | `custom_chats_title.plugin:885` |
| `onSearchFieldVisibilityChanged` | — | lambda `self._on_search_visibility` | after | `header_call_button.plugin:61` |
| `onMeasure` | — | lambda `self._on_action_bar_measure` | before | `header_call_button.plugin:64` |
| `getTitleTextView` | вызов, не хук | — | — | `chatlist_customizer.plugin:5654` |

> **Конфликт:** `setTitle` перехватывается дважды разными файлами с **разными правилами отбора**
> (wildcard vs «ровно 1 аргумент»). Реестр обязан уметь различать wildcard и точную арность.

### 4.4 `org.telegram.messenger.MessagesController` (7 целей)

| Метод | Хук-класс | Файл:строка | Примечание |
|---|---|---|---|
| `getUser` | табличный | `number_in_profile_randomizer_rn.plugin:174-186` | хук `:187` |
| `putUser` | табличный | там же | |
| `processUpdates` | `UFHook` | `RichNft:3801`; табличный в `number_in_profile` | **стек: UFHook** |
| `saveUserFull` | `UFHook` + `IdentityHook` | `RichNft:3801` и `:5635` | **2 обработчика на одном методе** |
| `putFullUser` | `UFHook` + `IdentityHook` | `RichNft:3801` и `:5635` | **стек из 2** |
| `loadFullUser` | `UFHook` + `IdentityHook` | `RichNft:3801` и `:5635` | **стек из 2** |
| `getUserFull` | `GetUFHook` + `IdentityHook` | `RichNft:3821` и `:5635` | **стек из 2** |
| `openByUserId` (вызов) | — | `chatlist_customizer.plugin:4612,5066` | не хук |

### 4.5 `org.telegram.ui.ProfileActivity` (14 целей, все в `RichNft`)

| Метод | Хук-класс | Файл:строка |
|---|---|---|
| `updateRows` | `RowsHook`, `PAHook`, `ProfileIdHook` | `RichNft:3882, 5554, 5677` — **3 обработчика** |
| `updateProfileData` | `RowsHook`, `PAHook`, `ProfileIdHook` | `RichNft:3882, 5554, 5677` — **3** |
| `createActionBarMenu` | `RowsHook` | `RichNft:3882` |
| `onFragmentCreate` | `RowsHook`, `PAHook`, `ProfileIdHook` | `RichNft:3882, 5554, 5677` — **3** |
| `updateItems` | `RowsHook`, `ProfileIdHook` | `RichNft:3882, 5677` — **2** |
| `onResume` | `PAHook`, `ProfileIdHook` | `RichNft:5554, 5677` — **2** |
| `onBecomeFullyVisible` | `PAHook`, `ProfileResumeHook` | `RichNft:5554, 5705` — **2** |
| `updateAvatarLayout` | `PAHook` | `RichNft:5554` |
| `rebuildRows` | рефлексия | `RichNft:3698` |

> **Максимальный стек — 3 независимых обработчика на один (класс, метод).**
> Реестр обязан хранить список, а не единственный указатель.

### 4.6 `org.telegram.ui.Stars.*` и `org.telegram.ui.Gifts.*` (30 целей)

| FQCN | Метод | Хук-класс | Вид | Файл:строка |
|---|---|---|---|---|
| `org.telegram.ui.Stars.StarsController` | `buyStarGift`, `buyGift`, `sendStarGift`, `buyResaleGift` | `BuyHook` | before | `RichNft:1891` |
| `org.telegram.ui.Stars.StarsController` | `getBalance(boolean, java.lang.Runnable, boolean)` | `VisualCurrencyBalanceHook` | **replace** | `RichNft:4171` (рефлексия `:4158-4160`) |
| `org.telegram.ui.Stars.StarsController` | *все методы, чьё имя содержит* `balance/enough/amount/ton/gram/stars` и **не** содержит `topup/showstars` | `BalHook` | after | `RichNft:4296` — **МЁРТВЫЙ** (`_hook_balance_bypass` не вызывается) |
| `org.telegram.ui.Stars.StarsController$GiftsList` | `notifyUpdate`, `load` | `ListHook` | after | `RichNft:4061` |
| `org.telegram.ui.Stars.StarGiftSheet` | `onBuyPressed`, `buy`, `buyPressed`, `send` | `BuyHook` | before | `RichNft:1895` |
| `org.telegram.ui.Stars.StarGiftSheet` | `doUpgrade` | `_DoUpgradeHook` | before | `eblannft_dex.plugin:4545` |
| `org.telegram.ui.Stars.StarGiftSheet` | `showCraft`, `canCraft` | `_CraftGateHook` | after | `eblannft_dex.plugin:4547` |
| `org.telegram.ui.Stars.StarGiftSheet` | `openCrafting` | `_OpenCraftHook` | before | `eblannft_dex.plugin:4549` |
| `org.telegram.ui.Stars.StarGiftSheet` | `set` (**все перегрузки**) | `_CraftSetHook` | after | `eblannft_dex.plugin:4551` |
| `org.telegram.ui.Stars.StarGiftSheet$GiftAttributeCell` | `setSelected(boolean,boolean)` | `_NoAnimSelectHook` | before | `eblannft_dex.plugin:6596` |
| `org.telegram.ui.Gifts.GiftAttributeCell` | `setSelected(boolean,boolean)` | `_NoAnimSelectHook` | before | `eblannft_dex.plugin:6596` (фолбэк-класс) |
| `org.telegram.ui.Gifts.SendGiftSheet` | `buyStarGift`, `send`, `sendGift`, `onSendPressed` | `BuyHook` | before | `RichNft:1893` |
| `org.telegram.ui.Gifts.SendGiftSheet` | `buyPremiumTier`, `buyPremiumGift` | `PremiumHook` | before | `RichNft:1901` — **МЁРТВЫЙ** |
| `org.telegram.ui.Gifts.GiftSheet` | `fillItems` | `FillHook` | after | `RichNft:1883` |
| `org.telegram.ui.Gifts.ResaleGiftsFragment` | `updateList`, `fillItems`, `onItemClick` | `_CatUpdateHook`/`_CatFillHook`/`_CatClickHook` | before | `eblannft_dex.plugin:5727,5729,5731` |
| `org.telegram.ui.Components.StarRatingView` | `onMeasure`/`onLayout` | `SRVHook` | after | `RichNft:5565` — **МЁРТВЫЙ** (отключён ради производительности) |

### 4.7 Остальные классы (полный список)

| FQCN | Метод | Хук-класс | Файл:строка |
|---|---|---|---|
| `org.telegram.ui.LaunchActivity` | `onActivityResult` | `_RootActivityResultHook` | `animated_chat_wallpaper.plugin:179` |
| `org.telegram.ui.LaunchActivity` | `onCreate`, `onResume` | `ActivityReadyHook` | `boykisser_meow.plugin:344` |
| `org.telegram.ui.DialogsActivity` | `setTitleOverlayText` | `DialogsTitleOverlayHook` | `custom_chats_title.plugin:891` |
| `org.telegram.ui.DialogsActivity` | `onResume`, `onBecomeFullyVisible` | `DialogsLifecycleHook` | `custom_chats_title.plugin:895,899` |
| `org.telegram.ui.Stories.DialogStoriesCell` | `setTitleOverlayText` | `StoriesCellOverlayHook` | `custom_chats_title.plugin:907` |
| `org.telegram.ui.Stories.DialogStoriesCell` | `updateItems(boolean animated)` | `StoriesCellUpdateItemsHook` | `custom_chats_title.plugin:911` |
| `org.telegram.ui.Components.AnimatedTextView` | `setText` | `StoriesAnimatedTextHook` | `custom_chats_title.plugin:919` |
| `org.telegram.ui.Components.AnimatedTextView$AnimatedTextDrawable` | `setText` | `StoriesAnimatedDrawableTextHook` | `custom_chats_title.plugin:927` |
| `org.telegram.ui.Components.VideoPlayer` | `maybeReportPlayerState`, `onVideoSizeChanged`, `onRenderedFirstFrame`, `onSurfaceTextureUpdated`, `onSurfaceDestroyed`, `onPlayerError`, `lambda$onPlayerError$1` | 7 `MethodReplacement`-классов | `animated_chat_wallpaper.plugin:201-265` — **11 целей, все OFF флагами** |
| `org.telegram.ui.ActionBar.Theme` | `getCachedWallpaper()` | `WallpaperOverrideHook` | `animated_chat_wallpaper.plugin:189` |
| `org.telegram.ui.ActionBar.ActionBarMenuItem` | `showSubItem`, `toggleSubMenu` | lambda | `header_call_button.plugin:67,68` |
| `org.telegram.messenger.UserConfig` | `getCurrentUser` | табличный | `number_in_profile_randomizer_rn.plugin:174-186` |
| `org.telegram.messenger.MessagesStorage` | `getUser`, `putUsersAndChats` | табличный | там же |
| `org.telegram.messenger.AndroidUtilities` | `openDocument` (3 params) | `_ProfileOpenHook` | `eblannft_dex.plugin:1400` |
| `org.telegram.messenger.AndroidUtilities` | `openForView` (4 params) | `_ProfileOpenHook` | `eblannft_dex.plugin:1400` |
| `org.telegram.messenger.ConnectionsManager` | `sendRequest` | `SendHook` | `RichNft:3582` (оба FQCN: `tgnet` + `messenger`) |
| `org.telegram.messenger.ConnectionsManager` | `getCurrentTime` | вызов, не хук | `RichNft:2123` |
| `*RequestDelegate (лямбда-класс)* | `run` | `LambdaRunHook` | `RichNft:3629` — **динамический класс**, дедуп по имени (`self._lambda_hooked`) |
| `com.exteragram.messenger.plugins[.ui].PluginSettingsActivity` | `fillItems` | `_SettingsHeaderHook` | `eblannft_dex.plugin:2103` (2 кандидата класса) |
| `org.telegram.ui.Cells.ChatMessageCell` | `setMessageContent` | `SetMessageContentHook` | `LocalEdictor.plugin:117`, приоритет 30 |
| `android.view.View` | `performClick` | `_ClickHook` | `hook_inspector.plugin:1416`, приоритет 10 |
| `android.view.View` | `performLongClick` | `_LongClickHook` | `hook_inspector.plugin:1427`, приоритет 10 |
| `android.view.View` | `dispatchTouchEvent(MotionEvent)` | `_DispatchTouchHook` | `hook_inspector.plugin:1444,1456`, приоритет 10 |

### 4.8 Цели по числу использований (для приоритизации реестра)

| Частота | Цель |
|---|---|
| 6 | `org.telegram.ui.ActionBar.ActionBar.setTitle` (разные правила отбора!) |
| 4 | `org.telegram.ui.Stars.StarsController.getBalance` · `org.telegram.ui.Stars.StarGiftSheet.set` · `org.telegram.ui.ProfileActivity.{onFragmentCreate, onResume, updateRows}` |
| 3 | `org.telegram.ui.Gifts.GiftSheet.fillItems` · `org.telegram.messenger.MessagesController.{processUpdates, saveUserFull, putFullUser, loadFullUser, getUserFull}` · `android.view.View.dispatchTouchEvent` |
| 2 | ~25 целей (см. §4.2–4.7) |
| 1 | ~55 целей |

### 4.9 Приоритеты

Приоритет передаётся ровно в **3 местах**:
`LocalEdictor.plugin:117` (`priority=HOOK_PRIORITY`, где `HOOK_PRIORITY=30`, `:33`),
`hook_inspector.plugin:1416,1427,1444/1456` (позиционный `10`).
Все остальные 113 целей — **без приоритета**. «гипотеза»: приоритет влияет на порядок вызова
обработчиков в одном методе; порядок по умолчанию — порядок регистрации.

### 4.10 Пять механизмов установки — что должен уметь реестр

| # | Механизм | Используют | Требует от реестра |
|---|---|---|---|
| 1 | `hook_all_methods(clazz, name, hook)` | `RichNft`, `custom_chats_title`, `header_call_button`, `boykisser_meow` | перехват по FQCN+имени, **wildcard по сигнатуре**, N обработчиков |
| 2 | `getDeclaredMethod(name[, types])` + `hook_method` | `animated_chat_wallpaper`, `LocalEdictor`, `hook_inspector`, `number_in_profile_*` | перехват **по точной сигнатуре** |
| 3 | цикл `getDeclaredMethods()` + `if m.getName()==…` | `eblannft_dex` | реестр должен **отдавать живой список методов** класса, включая все перегрузки |
| 4 | цикл `getDeclaredMethods()` + имя **и арность** | `chatlist_customizer` (`:1196,1199,1201`) | фильтрация по `getParameterTypes().length` |
| 5 | интерфейсные прокси `Proxy.newProxyInstance` / `dynamic_proxy` | `RichNft` (`Utilities$Callback`, `$Callback1`, `RequestDelegate`), `AutoOtVet` (`NotificationCenterDelegate`), `eblannft_dex` (`ViewTreeObserver$OnPreDrawListener`) | проксирование на уровне интерфейсов, не только методов |

### 4.11 Что НЕ является хуком (обязательно исключить из реестра)

| Объект | Файл:строка | Почему |
|---|---|---|
| `com.eblannft.core.Main.init(String,String,String)` | `eblannft_dex.plugin:760-761` | вызов DEX-класса через рефлексию |
| `com.eblannft.core.Main.shutdown()` | `eblannft_dex.plugin:873` | то же |
| `org.telegram.ui.Stars.StarsController.getXxx(...)` — отбор по имени+возврату | `eblannft_dex.plugin:5609-5671` | вызов, не перехват |
| `_dump_class(...)` | `eblannft_dex.plugin:7816-7855` | RE-интроспекция |
| `Theme.reloadWallpaper(True)` | `animated_chat_wallpaper.plugin:891` | прямой статический вызов |
| `startActivityForResult(intent, 7788)` | `animated_chat_wallpaper.plugin:525,527,539,541,548,550` | не хук; обработка в хуках `onActivityResult` |
| `PostNotificationName(...)` (5 событий) | `RichNft:2643,3948,4035,5334,5355,5361`; `animated_chat_wallpaper:896` | плагин **публикует**, а не подписывается |
| `StarsController.getCurrentTime()`, `UserConfig.getNewMessageId()` | `RichNft:2123,2112` | прямые вызовы |
| `getFilesDirFixed()` | `animated_chat_wallpaper.plugin:275` | статический вызов |
| `LocaleUtils.getActionBarTitle(...)` | `custom_chats_title.plugin:550` | `LocaleUtilsTitleHook:128` **мёртв** — цель не перехватывается |

### 4.12 Мёртвый код — исключить из реестра

| Класс | Файл:строка | Почему мёртв |
|---|---|---|
| `PremiumHook` | `RichNft:750` | `_hook_premium:1897` не вызывается из `on_plugin_load` |
| `BalHook` | `RichNft:4190` | `_hook_balance_bypass:4182` не вызывается |
| `SRVHook` | `RichNft:5565` | отключён ради производительности (`:5579-5581`) |
| `_wrap_request_delegate` | `RichNft:3457` | определён, но никогда не вызван |
| `LocaleUtilsTitleHook` | `custom_chats_title.plugin:128` | не инстанцируется |
| `_VideoPlayerErrorHook` | `animated_chat_wallpaper.plugin:2104` | не инстанцируется |
| 11 целей `VideoPlayer` | `animated_chat_wallpaper.plugin:201-265` | флаги `HOOK_STATE_GUARD=False` (`:65`), `HOOK_INTERNAL_CALLBACKS=False` (`:64`) |
| `_ensure_lambda_run_hook` цели | `RichNft:3629` | активна, но класс-цель **динамический** (зависит от рантайма) |

### 4.13 Подклассы `MethodHook` / `MethodReplacement` (41 класс)

| Файл | Класс | База | class:строка | Хук-метод | Активных целей |
|---|---|---|---|---|---|
| `RichNft` | `FillHook` | `MethodHook` | `:727` | `after` `:731` | 1 |
| `RichNft` | `BuyHook` | `MethodHook` | `:856` | `before` `:861` | 11 |
| `RichNft` | `VisualCurrencyBalanceHook` | **`MethodReplacement`** | `:982` | `replace` `:996` | 1 |
| `RichNft` | `VisHook` | `MethodHook` | `:2234` | `after` `:2235` | 3 |
| `RichNft` | `SendHook` | `MethodHook` | `:3536` | `before` `:3537` | 2 |
| `RichNft` | `LambdaRunHook` | `MethodHook` | `:3600` | `before` `:3601` | динам. |
| `RichNft` | `UFHook` | `MethodHook` | `:3770` | `after` `:3771` | 4 |
| `RichNft` | `GetUFHook` | `MethodHook` | `:3807` | `after` `:3808` | 1 |
| `RichNft` | `RowsHook` | `MethodHook` | `:3836` | `after` `:3837` | 5 |
| `RichNft` | `ListHook` | `MethodHook` | `:3970` | `after` `:3971` | 2 |
| `RichNft` | `BalHook` | `MethodHook` | `:4190` | `after` `:4191` | 0 (мёртв) |
| `RichNft` | `PAHook` | `MethodHook` | `:5467` | `after` `:5468` | 6 |
| `RichNft` | `SRVHook` | `MethodHook` | `:5565` | `after` `:5566` | 0 (мёртв) |
| `RichNft` | `IdentityHook` | `MethodHook` | `:5592` | `after` `:5593` | 4 |
| `RichNft` | `ProfileIdHook` | `MethodHook` | `:5642` | `after` `:5643` | 5 |
| `RichNft` | `ProfileResumeHook` | `MethodHook` | `:5683` | `after` `:5684` | 1 |
| `RichNft` | `PremiumHook` | `MethodHook` | `:750` | `before` `:755` | 0 (мёртв) |
| `eblannft_dex` | `_CatUpdateHook` | `MethodHook` | `:207` | `before` `:213` | 1 |
| `eblannft_dex` | `_CatFillHook` | `MethodHook` | `:221` | `before` `:227` | 1 |
| `eblannft_dex` | `_CatClickHook` | `MethodHook` | `:236` | `before` `:242` | 1 |
| `eblannft_dex` | `_NoAnimSelectHook` | `MethodHook` | `:252` | `before` `:261` | 3 |
| `eblannft_dex` | `_DoUpgradeHook` | `MethodHook` | `:269` | `before` `:278` | 1 |
| `eblannft_dex` | `_CraftGateHook` | `MethodHook` | `:287` | `after` `:293` | 2 |
| `eblannft_dex` | `_OpenCraftHook` | `MethodHook` | `:302` | `before` `:308` | 1 |
| `eblannft_dex` | `_CraftSetHook` | `MethodHook` | `:325` | `after` `:331` | 1 |
| `eblannft_dex` | `_SettingsHeaderHook` | `MethodHook` | `:345` | `after` `:353` | 1 |
| `eblannft_dex` | `_ProfileOpenHook` | `MethodHook` | `:363` | `before` `:370` | 2 |
| `custom_chats_title` | `SetTitleHook` | `MethodHook` | `:92` | `before` `:96` | 1 |
| `custom_chats_title` | `LocaleUtilsTitleHook` | `MethodHook` | `:128` | `after` `:132` | 0 (мёртв) |
| `custom_chats_title` | `TitleOverlayHook` | `MethodHook` | `:162` | `before` `:166` | 1 |
| `custom_chats_title` | `DialogsLifecycleHook` | `MethodHook` | `:196` | `after` `:201` | 2 |
| `custom_chats_title` | `DialogsTitleOverlayHook` | `MethodHook` | `:208` | `after` `:212` | 1 |
| `custom_chats_title` | `StoriesCellOverlayHook` | `MethodHook` | `:224` | `after` `:228` | 1 |
| `custom_chats_title` | `StoriesCellUpdateItemsHook` | `MethodHook` | `:238` | `after` `:242` | 1 |
| `custom_chats_title` | `StoriesAnimatedTextHook` | `MethodHook` | `:250` | `before` `:254` | 1 |
| `custom_chats_title` | `StoriesAnimatedDrawableTextHook` | `MethodHook` | `:285` | `before` `:289` | 1 |
| `animated_chat_wallpaper` | `_ChatResumeHook` | **нет (duck)** | `:1911` | `after` `:1915` | 1 |
| `animated_chat_wallpaper` | `_ChatCreateViewHook` | **нет (duck)** | `:1931` | `after` `:1935` | 1 |
| `animated_chat_wallpaper` | `_ChatPauseHook` | **нет (duck)** | `:1949` | `after` `:1953` | 1 |
| `animated_chat_wallpaper` | `_ChatDestroyHook` | **нет (duck)** | `:1979` | `after` `:1983` | 1 |
| `animated_chat_wallpaper` | `_ChatActivityResultHook` | **нет (duck)** | `:2000` | `after` `:2004` | 1 |
| `animated_chat_wallpaper` | `_RootActivityResultHook` | **нет (duck)** | `:2024` | `after` `:2028` | 1 |
| `animated_chat_wallpaper` | `_VideoPlayer*Hook` ×6 | `MethodReplacement` | `:2050-2116` | `replace` | 0 (OFF) |
| `animated_chat_wallpaper` | `WallpaperOverrideHook` | `MethodHook` | `:2127` | `before` `:2133` | 1 |
| `animated_chat_wallpaper` | `_VideoPlayerErrorHook` | `MethodReplacement` | `:2104` | `replace` `:2105` | 0 (мёртв) |
| `animated_chat_wallpaper` | `_VideoPlayerOnErrorLogHook` | **нет (duck)** | `:2095` | `after` `:2096` | 0 (OFF) |
| `chatlist_customizer` | `_ActionBarTitleHook` | **нет (duck)** | `:5623` | `after` `:5632` | 2 |
| `boykisser_meow` | `ActivityReadyHook` | `MethodHook` | — | — | 2 |
| `header_call_button` | `_Hook` | **нет (duck)** | — | `before`/`after` | 7 |
| `hook_inspector` | `_ClickHook` / `_LongClickHook` / `_DispatchTouchHook` | `MethodHook` | — | `before` | 3 |
| `LocalEdictor` | `SetMessageContentHook` | `MethodReplacement` | — | `replace` | 1 |
| `number_in_profile_*` | обработчики из таблицы `:174-186` | — | — | — | 6 |

> ⚠️ **12 классов вообще не наследуют `MethodHook`** (duck-typing): `_ChatResumeHook`,
> `_ChatPauseHook`, `_ChatDestroyHook`, `_ChatCreateViewHook`, `_ChatActivityResultHook`,
> `_RootActivityResultHook`, `_VideoPlayerOnErrorLogHook`, `_ActionBarTitleHook`, `_Hook` и др.
> **Мост не должен проверять базовый класс** — достаточно, чтобы объект имел метод с нужным именем.

---

## 5. API настроек (`ui.settings`)

### 5.1 Конструкторы виджетов

Все конструкторы — keyword-only на практике (позиционные передаются только в 5 случаях).

| Виджет | Сигнатура | Вызовов | Файлов |
|---|---|---|---|
| `Switch` | `Switch(key: str, text: str, default: bool, subtext: str = None, icon: Any = None, on_change: Callable[[Any], None] = None, link_alias: str = None)` | 49 | 8 |
| `Input` | `Input(key: str, text: str, subtext: str = None, default: str = None, icon: Any = None, on_change: Callable[[Any], None] = None, link_alias: str = None)` | 29 | 8 |
| `Selector` | `Selector(key: str, text: str, default: Any, items: list, icon: Any = None, link_alias: str = None, on_change: Callable[[Any], None] = None)` | 19 | 5 |
| `Text` | `Text(text: str, icon: Any = None, on_click: Callable[[view], None] = None, subtext: str = None, accent: Any = None, link_alias: str = None, create_sub_fragment: Callable = None, red: bool = False)` | 46 | 8 |
| `Divider` | `Divider(text: str = None)` | 40 | 9 |
| `Header` | `Header(text: str)` | 29 | 10 |
| `EditText` | `EditText(key: str, hint: str, default: str = None, multiline: bool = False, max_length: int = 0)` | 2 | 2 (`AutoOtVet:500`, `songlinker:546`) |
| `SimpleSettingFactory` | `SimpleSettingFactory(is_clickable: bool, is_shadow: bool)` | 2 | 1 (`RichNft:1576`, позиционно) |
| `Custom` | `Custom(...)` — сигнатура не восстанавливается | 1 | 1 (`RichNft:1623`) |

Частота kwargs: `key` 49+29+19, `text` 49+29+19+46, `default` 49+29+19, `subtext` 30+22+21,
`icon` 33+22+22+39, `on_change` 22+17+19, `link_alias` 17+8+8+8, `on_click` 30.

### 5.2 Сигнатуры колбэков (по факту вызовов)

| Параметр | Сигнатура | Примеры форм |
|---|---|---|
| `on_click` | `(view) -> Any` | `lambda view: ...`, `lambda ctx: ...`, `lambda _: ...` |
| `on_change` | `(new_value) -> Any` | `lambda v: ...` |
| `create_sub_fragment` | `() -> Fragment` «гипотеза» | 7 использований в `chatlist_customizer` |

### 5.3 `create_settings`

```python
def create_settings(self) -> list   # список виджетов ui.settings
```

| Файл | Строка | Аннотация |
|---|---|---|
| `boykisser_meow.plugin` | `:142` | `-> List[Any]` |
| `custom_chats_title.plugin` | `:952` | `-> List[Any]` |
| `songlinker.plugin` | `:499` | `-> List[Any]` |
| `hook_inspector.plugin` | `:3398` | `-> list` |
| остальные 8 | — | без аннотации |

Возвращаемое значение — **плоский Python-список** объектов `ui.settings.*`, в смеси `Header`,
`Divider`, `Switch`, `Input`, `Selector`, `Text` (пример: `number_in_profile_randomizer_rn.plugin:174+`).
Аннотация `-> List[Any]` означает, что рантайм должен принимать любые объекты и уметь их отрисовать.

---

## 6. Модули `ui.alert` и `ui.bulletin`

### 6.1 `ui.bulletin.BulletinHelper` (99 обращений, 9 файлов)

| Функция | Вызовов | Сигнатура (по факту) |
|---|---|---|
| `show_info` | 57 | `show_info(text: str[, fragment])` |
| `show_error` | 23 | `show_error(text: str[, fragment])` |
| `show_success` | 17 | `show_success(text: str[, fragment])` |
| `show_two_line` | 1 | `show_two_line(title: str, subtitle: str, icon_res: int, fragment)` — `chatlist_customizer.plugin:1516` |

Второй аргумент (необязательный): `get_last_fragment()` (99 вызовов `get_last_fragment`,
преимущественно как 2-й аргумент), `current_fragment`, `self._get_current_fragment()`,
`fragment`. Может отсутствовать (`dialogs_cleanup.plugin:870`).

### 6.2 `ui.alert.AlertDialogBuilder` (21 создание)

```python
AlertDialogBuilder(context)              # 1-й аргумент — Android Context / Fragment
    .set_title(str)                      # 21
    .set_message(str)                    # 8
    .set_negative_button(text, cb|None)  # 12
    .set_positive_button(text, cb|None)  # 12
    .set_items(list, cb)                 # 3
    .set_view(view)                      # 6
    .set_cancelable(bool)                # 1
    .make_button_red()                   # 2
    .show()                              # 5
```

Объект диалога: `dialog.dismiss()` — 11 вызовов.
Колбэки кнопок: `cb(dialog, view)` — 2 аргумента.

---

## 7. Модули `hook_utils`, `client_utils`, `android_utils`, `file_utils`

### 7.1 `hook_utils`

| Функция | Вызовов | Файлов | Аргументы по факту |
|---|---|---|---|
| `find_class(fqcn: str)` | 65 | 9 | `"org.telegram.ui.ChatActivity"`, `"android.widget.LinearLayout"`, `"java.util.ArrayList"`, `"android.webkit.WebView"`, … |
| `get_private_field(obj, name: str)` | 33 | 2 | `(obj, 'fieldName')`; поля TG: `currentTitle`, `parentFragment`, `menu`, `headerItem`, `dialogStoriesCell`, `actionBar`, `overlayTitleToSet`, `titleView`, `hasOverlayText`, `animatorHasTitleText`, `actionBarDefaultTitle`, `currentAccount`, `currentUser` |
| `set_private_field(obj, name: str, value)` | 6 | 2 | `(message_object, 'captionLayout', None)`, `(fragment, 'actionBarDefaultTitle', title)` |
| `get_static_private_field(cls, name: str)` | 1 | 1 | `(find_class('org.telegram.ui.ChatActivity'), 'call')` → int id |

> ⚠️ **Критично для моста:** `find_class()` возвращает **обёртку класса Chaquopy**, а не `java.lang.Class`.
> Вызов `.getClass()` нужен, чтобы получить `java.lang.Class` (`hook_inspector.plugin:1406-1409`).
> `animated_chat_wallpaper.plugin:198` делает это через `hasattr(obj, "getClass")`.
> ⚠️ **Баг в плагине:** `animated_chat_wallpaper.plugin:186` вызывает
> `find_class("org.telegram.ui.ActionBar.Theme").getClass()` — если `find_class` вернёт
> `java.lang.Class`, `.getClass()` даст сам `java.lang.Class`, `getDeclaredMethod` упадёт,
> исключение проглотится (`:191`), и хук **никогда не встанет**. «гипотеза»: мост должен
> реализовать `Theme.getCachedWallpaper` в любом случае.

### 7.2 `client_utils`

| Функция | Вызовов | Файлов | Аргументы |
|---|---|---|---|
| `get_last_fragment()` | 99 | 10 | без аргументов |
| `get_messages_controller()` | 11 | 11 | без аргументов |
| `get_user_config()` | 4 | 3 | без аргументов |
| `get_send_messages_helper()` | 4 | 1 | без аргументов |
| `send_text(peer_id, text)` | 2 | 1 | `AutoOtVet:635,637` |
| `send_request(req, on_done)` | 1 | 1 | `AutoOtVet:666` |
| `run_on_queue(fn)` / `run_on_queue(fn, queue)` | 4 | 2 | `hook_inspector:1568` — с `PLUGINS_QUEUE` |
| `get_account_instance()` | 1 | 1 | — |
| `get_connections_manager()` | 1 | 1 | — |
| `PLUGINS_QUEUE` | константа | 1 | идентификатор очереди |

### 7.3 `android_utils`

| Функция | Вызовов | Файлов | Аргументы |
|---|---|---|---|
| `log(message)` | 349 | 5 | строка (часто f-string) |
| `run_on_ui_thread(fn)` | 134 | 10 | `run_on_ui_thread(fn)`, `run_on_ui_thread(fn, delay_ms)` — задержки `120`, `420`, `500` мс в `eblannft_dex` |
| `OnClickListener(fn)` | 21 | 4 | `fn(view)` |
| `OnLongClickListener(fn)` | 1 | 1 | `fn(view)` |
| `copy_to_clipboard(text)` | 1 | 1 | `RichNft:5787` |

### 7.4 `file_utils`

| Функция | Вызовов | Аргументы |
|---|---|---|
| `get_plugins_dir()` | 6 | — |
| `ensure_dir_exists(path)` | 2 | строка пути |
| `write_file(path, content)` | 1 | `eblannft_dex:1246` |
| `read_file(path)` | 1 | `eblannft_dex:1334` |
| `get_files_dir()` | 1 | — |

---

## 8. Android-мост: top-30 самых частых символов

| # | Символ | Вхождений | Файлов |
|---|---|---|---|
| 1 | `AndroidUtilities.dp` | 418 | 7 |
| 2 | `LinearLayout.LayoutParams` | 134 | 3 |
| 3 | `Theme.getColor` | 120 | 5 |
| 4 | `TypedValue.COMPLEX_UNIT_DIP` | 65 | 3 |
| 5 | `Gravity.CENTER` | 57 | 4 |
| 6 | `FrameLayout.LayoutParams` | 42 | 5 |
| 7 | `LinearLayout.VERTICAL` | 36 | 6 |
| 8 | `LinearLayout.HORIZONTAL` | 29 | 4 |
| 9 | `ViewGroup.LayoutParams` | 28 | 1 |
| 10 | `Gravity.TOP` | 24 | 2 |
| 11 | `Theme.key_featuredStickers_addButton` | 23 | 2 |
| 12 | `Gravity.CENTER_VERTICAL` | 22 | 4 |
| 13 | `UserConfig.selectedAccount` | 21 | 2 |
| 14 | `LayoutHelper.createLinear` | 20 | 2 |
| 15 | `Theme.key_dialogTextBlack` | 20 | 3 |
| 16 | `ApplicationLoader.applicationContext` | 18 | 6 |
| 17 | `Theme.key_windowBackgroundWhiteGrayText` | 17 | 2 |
| 18 | `AndroidUtilities.bold` | 15 | 1 |
| 19 | `Gravity.START` | 15 | 2 |
| 20 | `Theme.key_windowBackgroundGray` | 14 | 1 |
| 21 | `UserConfig.getInstance` | 14 | 4 |
| 22 | `View.VISIBLE` | 14 | 4 |
| 23 | `MessagesController.getInstance` | 11 | 1 |
| 24 | `Theme.key_dialogTextBlue` | 11 | 1 |
| 25 | `AndroidUtilities.getTypeface` | 10 | 3 |
| 26 | `View.GONE` | 10 | 3 |
| 27 | `Gravity.RIGHT` | 9 | 2 |
| 28 | `Theme.key_dialogBackground` | 9 | 3 |
| 29 | `LayoutHelper.createFrame` | 8 | 2 |
| 30 | `MessagesStorage.getInstance` | 7 | 2 |

Частота «голых» классов: `AndroidUtilities` 459/7, `LinearLayout` 269/6, `Gravity`, `Theme`,
`TextView`, `FrameLayout`, `View`, `ViewGroup`, `ImageView`, `TypedValue`.

**Ключевые классы-синглтоны моста:** `ApplicationLoader.applicationContext`,
`UserConfig.getInstance()`, `MessagesController.getInstance()`, `MessagesStorage.getInstance()`,
`NotificationCenter.getInstance()/getGlobalInstance()`, `LocaleController.getInstance()/getString()`,
`Theme.getColor(key)`, `AndroidUtilities.{dp, getTypeface, bold, openUrl, runOnUIThread, displaySize, shakeView}`,
`MediaDataController.getInstance()`, `VoIPHelper.startCall()`, `Browser.openUrl()`,
`ImageLocation.getForDocument()`, `R.drawable.*`, `R.string.*`, `R.raw.msg_theme_remix`,
`R.attr.msg_theme_remix`.

**TL-классы:** `TLRPC.TL_message`, `TLRPC.TL_messageMediaPhoto/Document/WebPage`,
`TLRPC.TL_messageEntityTextUrl`, `TLRPC.TL_peerUser`, `TLRPC.TL_peerChat`,
`TLRPC.TL_inputReplyToMessage`, `TLRPC.Document/Photo/WebPage/TL_webPageEmpty/TL_webPagePending`,
`TLRPC.TL_messageActionPhoneCall` «гипотеза» (по `modify_user_phone`),
`TL_stars.StarsAmount`/`TL_starsTonAmount`, `TL_bots.botVerification`.

**NotificationCenter — мост должен ПУБЛИКОВАТЬ:** `didReceiveNewMessages`,
`dialogsNeedReload`, `didSetNewWallpapper`, `userInfoDidLoad`, `starUserGiftsLoaded`,
`starsBalanceDidLoad`, `starsBalanceUpdated`. Подписка (`addObserver`) есть только в `AutoOtVet`
(через `java.chaquopy.dynamic_proxy("org.telegram.messenger.NotificationCenterDelegate")`).

---

## 9. Версии, метаданные, требования

### 9.1 Метаданные

Присутствуют **во всех 16 файлах**: `__id__`, `__name__`, `__description__`, `__author__`,
`__version__`, `__icon__`, `__min_version__`.

### 9.2 Требования к версии приложения

| Файл | `__app_version__` | `__min_version__` | `__sdk_version__` | Строка |
|---|---|---|---|---|
| `RichNft_1.1.3_local_fixed.plugin` | `>=11.12.0` | `11.12.0` | `>=1.4.0` | `:8,:9` |
| `boykisser_meow.plugin` | `>=12.5.1` | `12.5.1` | `>=1.4.3.3` | `:22,:23` |
| `header_call_button.plugin` | `>=12.5.1` | `12.5.1` | — | `:14` |
| `songlinker.plugin` | `>=12.5.1` | `12.5.1` | — | `:26` |
| `AutoOtVet.plugin` | — | `11.9.1` | — | — |
| `FakeMessage.plugin` | — | `11.9.0` | — | — |
| `LocalEdictor.plugin` | — | `12.1.1` | — | — |
| `animated_chat_wallpaper.plugin` | — | `11.12.0` | — | — |
| `chatlist_customizer.plugin` | — | `11.12.1` | — | — |
| `custom_chats_title.plugin` | — | `12.5.1` | — | — |
| `dialogs_cleanup.plugin` | — | `11.12.0` | — | — |
| `eblannft_dex.plugin` | — | `11.9.0` | — | — |
| `hook_inspector.plugin` | — | `11.12.0` | — | — |
| `kangel_plugins_manager.plugin` | — | `12.5.1` | — | — |
| `number_in_profile_randomizer_rn.plugin` | — | `11.12.0` | — | — |
| `spam_collapse.plugin` | — | `12.5.1` | — | — |

Диапазон: приложение **11.9.0 … 12.5.1+**, SDK **1.4.0 … 1.4.3.3+**.
Нижняя граница (`>=11.9.0`) — это **AyuGram**; `>=12.5.1` — **exteraGram**.

### 9.3 Прочие требования

| Метаданные | Значение | Файл:строка |
|---|---|---|
| `__requirements__` | `"kangelpluginsmanager==1.4.1"` | `kangel_plugins_manager.plugin:62` |
| `__priority__` | `0` | `chatlist_customizer.plugin:35` |
| Импорты `com.exteragram.*` | признак поддержки exteraGram | `eblannft_dex`, `custom_chats_title`, `RichNft` |

### 9.4 README

**Локально README/документации НЕТ.** По дереву `C:\Users\user2\Desktop\Новая папка (10)`
(кроме самих `.plugin` и одного `.jpg`) файлов `.md`, `.txt`, `.json`, `.rst` не найдено.

### 9.5 Известные проблемы совместимости, зафиксированные в коде

| Проблема | Где | Решение в коде |
|---|---|---|
| Дрейф сигнатур между сборками | `eblannft_dex.plugin:2083` (комментарий) | перехват по имени без фильтра по типам |
| Переименование пакетов `TLRPC$` → `tl.TL_*` | `RichNft:669-670,704-707` | перебор кандидатов FQCN по очереди |
| Разные имена класса настроек | `eblannft_dex.plugin:2072-2073` | кортеж из 2 FQCN, берётся первый разрешившийся |
| Переименование `GiftAttributeCell` | `eblannft_dex.plugin:6571-6573` | кортеж из 3 FQCN |
| Неизвестный класс лямбды-делегата | `RichNft:3588-3597` | хук `run` на классе, полученном из аргументов, дедуп по имени |

---

## 10. Минимальное ядро: без чего не заработает НИ ОДИН плагин

### 10.1 Уровень 1 — обязателен для всех 16 файлов

| # | Символ | Обоснование |
|---|---|---|
| 1 | класс `BasePlugin` с `__init__(self)`, `on_plugin_load`, `on_plugin_unload` | 16/16 импортируют `BasePlugin` |
| 2 | `self.log(msg)` **или** `android_utils.log(msg)` | 349 + 211 вызовов, 8/16 файлов; без лога отладка невозможна, но плагины не падают |
| 3 | `self.get_setting(key, default)` | 203 вызова / 12 файлов — второй по частоте символ после `log` |
| 4 | `self.set_setting(key, value[, reload_settings=True])` | 64 вызова / 8 файлов |
| 5 | класс `MethodHook` | 9 файлов, 41 подкласс |
| 6 | `hook_method(java.lang.reflect.Method, hook[, priority])` → unhook-дескриптор | 35 вызовов / 7 файлов |
| 7 | `hook_all_methods(clazz, name: str, hook)` → список unhook | 25 вызовов / 4 файла |
| 8 | `unhook_method(unhook)` | 18 вызовов / 6 файлов |

### 10.2 Уровень 2 — обязателен для 8+ файлов

| # | Символ | Файлов |
|---|---|---|
| 9 | `ui.bulletin.BulletinHelper.show_info/show_error/show_success(text[, fragment])` | 9 |
| 10 | `ui.settings.Header`, `Divider`, `Switch`, `Input`, `Text` | 8–10 |
| 11 | `android_utils.run_on_ui_thread(fn[, delay_ms])` | 10 |
| 12 | `client_utils.get_last_fragment()` | 10 |
| 13 | `client_utils.get_messages_controller()` | 11 |
| 14 | `hook_utils.find_class(fqcn)` + `.getClass()` | 9 |
| 15 | `ui.alert.AlertDialogBuilder` + `set_title/set_message/set_positive_button/set_negative_button/show` | 7 |
| 16 | `android.view.Gravity`, `android.widget.LinearLayout`, `android.widget.FrameLayout`, `Theme.getColor`, `AndroidUtilities.dp` | 6–7 |
| 17 | `ApplicationLoader.applicationContext` | 6 |

### 10.3 Уровень 3 — обязателен для 2–5 файлов

| # | Символ | Файлов |
|---|---|---|
| 18 | `MethodReplacement` + `replace_hooked_method(param)` | 2 |
| 19 | `HookResult` / `HookStrategy.{CANCEL, MODIFY}` | 2 |
| 20 | `MenuItemData` / `MenuItemType` + `self.add_menu_item(item)` | 3 |
| 21 | `self.add_on_send_message_hook()` + `on_send_message_hook(account, params) -> HookResult` | 2 |
| 22 | `hook_utils.{get_private_field, set_private_field, get_static_private_field}` | 2 |
| 23 | `NotificationCenter` (публикация 7 событий) + подписка через `NotificationCenterDelegate` | 5 |
| 24 | `client_utils.{send_text, send_request, get_send_messages_helper, run_on_queue, PLUGINS_QUEUE}` | 1–2 |
| 25 | `file_utils.{get_plugins_dir, ensure_dir_exists, write_file, read_file, get_files_dir}` | 2 |
| 26 | `android_utils.{OnClickListener, OnLongClickListener, copy_to_clipboard}` | 4 |
| 27 | `java.jclass`, `java.dynamic_proxy` / `java.lang.reflect.Proxy` | 4–6 |
| 28 | `android.widget.TextView`, `android.view.View`, `android.view.ViewGroup`, `ImageView`, `TypedValue` | 4–7 |

### 10.4 Обязательные capability-фичи моста (не символы, а возможности)

1. **Реестр перехватов с N обработчиками на (класс, метод)** — иначе `RichNft` (4 стека) и `setTitle` (2 правила) сломаются.
2. **Различение wildcard-сигнатуры и точной арности** — `hook_all_methods` vs `getDeclaredMethod`.
3. **`getDeclaredMethods()` / `getDeclaredMethod()` / `setAccessible()` / `getParameterTypes()`** как API рефлексии для Python — без них не работают 3 из 5 механизмов установки.
4. **Интерфейсные прокси** (`java.lang.reflect.Proxy`, `chaquopy.dynamic_proxy`) — 5 классов интерфейсов.
5. **Очереди**: UI-поток (`run_on_ui_thread`) и фоновая (`run_on_queue` + `PLUGINS_QUEUE`).
6. **`param.setResult()`** — без него 8 мест с коротким замыканием не сработают.
7. **Обработка `onActivityResult` с кодом 7788** — файловый выбор в `animated_chat_wallpaper`.
8. **`InMemoryDexClassLoader` + `ByteBuffer.wrap`** — для `eblannft_dex` (загрузка встроенного DEX).
9. **Хранилище настроек** с колбэками `on_change` и связкой `link_alias` между виджетами.
10. **Полиморфизм lifecycle** — вызывать и `on_plugin_load`, и `on_plugin_loaded`.

---

## Приложение: артефакты анализа

| Файл | Содержимое |
|---|---|
| `_an/rep_imports.py` → `imports.txt` | построчный инвентарь импортов + агрегаты |
| `_an/rep_symbols.py` → `symbols.txt`, `symbols.json` | ранжированные символы с разрешением алиасов |
| `_an/rep_framework_api.py` → `framework.txt` | API `self.*`, не определённый плагинами |
| `_an/rep_widgets.py` → `widgets.txt` | конструкторы `ui.settings` |
| `_an/rep_shapes.py` → `shapes.txt`, `util_shapes.txt`, `bridge_freq.txt` | формы вызовов util-модулей + частота моста |
| `_an/rep_hookenv.py` → `hookenv.txt` | извлечение целей хуков |
| `_an/rep_hookreg.py` → `hookregions2.txt` | исходные регионы вокруг каждого хука |
| `_an/astdump.py` → `_dump.json` | полный AST: классы, методы, сигнатуры |
| `HOOK_REGISTRY_TABLE.md` | детальный реестр хуков по 3 файлам (animated_chat_wallpaper, custom_chats_title, chatlist_customizer) |