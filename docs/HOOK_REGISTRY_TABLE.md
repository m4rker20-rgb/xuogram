# Java/Android hook-target registry — 3 AyuGram/exteraGram `.plugin` files

Source dir: `C:\Users\user2\Desktop\Новая папка (10)\примеры\`
Scope: static read of the **hook/registry surface only** (no feature description).

| File | Lines | Total hook targets | Live at load | Compile-time disabled |
|---|---|---|---|---|
| `custom_chats_title.plugin` | 974 | 9 | 9 | 0 |
| `animated_chat_wallpaper.plugin` | 2187 | 18 | 7 | 11 |
| `chatlist_customizer.plugin` | 5682 | 2 | 2 | 0 |
| **TOTAL** | — | **29** | **18** | **11** |

Global facts:
- **No priority argument is passed anywhere** in these 3 files. `hook_method(m, hook)` and
  `hook_all_methods(cls, name, hook)` are always called with 2 / 3 args. Priority column is `—` everywhere.
- **Zero `hook_all_constructors` / constructor hooks.**
- **Zero `NotificationCenter.addObserver` / `removeObserver`** in all 3 files.
- **Zero `Context.registerReceiver` / `IntentFilter`** in all 3 files.

---

## 1. `custom_chats_title.plugin` — 9 targets, all live

| # | File | Java class (FQN) | Method name | Param types (if visible) | Hook class | Hook kind | Priority | file:line |
|---|---|---|---|---|---|---|---|---|
| 1 | `custom_chats_title.plugin` | `org.telegram.ui.ActionBar.ActionBar` | `setTitle` | не видны (все перегрузки) | `SetTitleHook` | `before_hooked_method` | — | `custom_chats_title.plugin:881` |
| 2 | `custom_chats_title.plugin` | `org.telegram.ui.ActionBar.ActionBar` | `setTitleOverlayText` | не видны (все перегрузки) | `TitleOverlayHook` | `before_hooked_method` | — | `custom_chats_title.plugin:885` |
| 3 | `custom_chats_title.plugin` | `org.telegram.ui.DialogsActivity` | `setTitleOverlayText` | не видны (все перегрузки) | `DialogsTitleOverlayHook` | `after_hooked_method` | — | `custom_chats_title.plugin:891` |
| 4 | `custom_chats_title.plugin` | `org.telegram.ui.DialogsActivity` | `onResume` | `()` | `DialogsLifecycleHook(plugin, "onResume")` | `after_hooked_method` | — | `custom_chats_title.plugin:895` |
| 5 | `custom_chats_title.plugin` | `org.telegram.ui.DialogsActivity` | `onBecomeFullyVisible` | `()` | `DialogsLifecycleHook(plugin, "onBecomeFullyVisible")` | `after_hooked_method` | — | `custom_chats_title.plugin:899` |
| 6 | `custom_chats_title.plugin` | `org.telegram.ui.Stories.DialogStoriesCell` | `setTitleOverlayText` | не видны (все перегрузки) | `StoriesCellOverlayHook` | `after_hooked_method` | — | `custom_chats_title.plugin:907` |
| 7 | `custom_chats_title.plugin` | `org.telegram.ui.Stories.DialogStoriesCell` | `updateItems` | `param.args[0]` трактуется как `boolean animated` | `StoriesCellUpdateItemsHook` | `after_hooked_method` | — | `custom_chats_title.plugin:911` |
| 8 | `custom_chats_title.plugin` | `org.telegram.ui.Components.AnimatedTextView` | `setText` | не видны (все перегрузки; `param.args[0]` = `CharSequence`) | `StoriesAnimatedTextHook` | `before_hooked_method` | — | `custom_chats_title.plugin:919` |
| 9 | `custom_chats_title.plugin` | `org.telegram.ui.Components.AnimatedTextView$AnimatedTextDrawable` | `setText` | не видны (все перегрузки; `param.args[0]` = `CharSequence`) | `StoriesAnimatedDrawableTextHook` | `before_hooked_method` | — | `custom_chats_title.plugin:927` |

**Unhook targets** (соответствующие): `custom_chats_title.plugin:944` — `self.unhook_method(unhook)`
в цикле `for unhook in self._unhooks:` (L942). Список наполняется хелпером
`_store_unhooks` (L578-583) → `self._unhooks.extend(stored_unhooks)` (L581).
Все 9 групп unhook-ов именуются в `_reset_runtime_state` (L585-604) и разводятся по атрибутам:
`_set_title_unhooks` (L587), `_overlay_title_unhooks` (L588), `_dialogs_overlay_unhooks` (L589),
`_dialogs_resume_unhooks` (L590), `_dialogs_visible_unhooks` (L591), `_stories_cell_overlay_unhooks` (L592),
`_stories_cell_update_unhooks` (L593), `_animated_text_unhooks` (L594), `_animated_text_drawable_unhooks` (L595).

### Классы, найденные через `find_class`, но НЕ захукаенные (важно для C++-регистра)

| # | File | Java class (FQN) | Как используется вместо хука | file:line |
|---|---|---|---|---|
| A1 | `custom_chats_title.plugin` | `org.telegram.messenger.LocaleController` | прямое чтение статич. поля `LocaleController.isRTL` в L513 | `custom_chats_title.plugin:872` |
| A2 | `custom_chats_title.plugin` | `com.exteragram.messenger.utils.LocaleUtils` | прямой вызов `LocaleUtils.getActionBarTitle(*args)` в L550 | `custom_chats_title.plugin:873` |

> A2 — критично: класс `LocaleUtilsTitleHook` (L128, `after_hooked_method` L132, вызывает
> `param.setResult(custom_title)` L158) **написан, но ни разу не инстанцирован**. Хука
> `LocaleUtils.getActionBarTitle` в реестре НЕТ. Если C++-bridge захочет этот интерцепт, его
> надо регистрировать вручную — Python-плагин его не ставит.

### Механизм хуков `custom_chats_title.plugin`

Все 9 целей ставятся одним способом: `hook_all_methods(<Class expr>, "<method name>", <hook instance>)`
из `BasePlugin` — то есть хук вешается **на все одноимённые перегрузки**, перечисление
`getDeclaredMethods()` делает сама runtime-библиотека. Python-код передаёт **строковый литерал**
имя метода, поэтому резолвить переменные не нужно — кроме случая `DialogsLifecycleHook`, где
`hook_name` (L199) — это строка `"onResume"` / `"onBecomeFullyVisible"`, подставленная как
**имя метода** в `hook_all_methods` (L895 / L899), а экземпляр класса переиспользуется для обоих
хуков через параметр конструктора.

Классы резолвятся **лениво и один раз**, в `on_plugin_load` (L868), без кэша между вызовами:
`find_class("org.telegram.ui.ActionBar.ActionBar")` → L875; `find_class("org.telegram.ui.DialogsActivity")`
→ L888; `find_class("org.telegram.ui.Stories.DialogStoriesCell")` → L904;
`find_class("org.telegram.ui.Components.AnimatedTextView")` → L916;
`find_class("org.telegram.ui.Components.AnimatedTextView$AnimatedTextDrawable")` → L924.
Результат кладётся в локальные переменные (`action_bar_class`, `dialogs_activity_class`,
`stories_cell_class`, `animated_text_class`, `animated_text_drawable_class`) и используется
**ровно один раз** в соответствующем `hook_all_methods` — повторного кэширования в полях нет.
Резолвинг вложенного класса выполнен **строковой конкатенацией в FQN**: `"org.telegram.ui.Components.AnimatedTextView$AnimatedTextDrawable"`.

Порядок жёсткий: `ActionBar` — обязательный, при `None` плагин делает ранний `return` (L876-878) и
**не ставит ни один из 8 остальных хуков**. Остальные 4 класса — опциональны, каждый в своём
`if ... else` (L889, L905, L917, L925) с логом в `else`; отсутствие класса пропускает только
его собственный хук-группу. Хуков `DialogsActivity.onResume` / `onBecomeFullyVisible` в C++-регистре
нужно моделировать как «при наличии класса `DialogsActivity`», иначе 3 из 9 целей исчезают.

Ранжирования приоритетов нет; порядок регистрации = порядок строк 881→927, а
`hook_all_methods` возвращает **список** unhook-ов, который разворачивается в глобальный
`self._unhooks` (L581) и обходится при выгрузке (L942-946).

---

## 2. `animated_chat_wallpaper.plugin` — 18 targets (7 live / 11 disabled)

### 2.1 Живые цели (регистрируются при каждом `on_plugin_load`)

| # | File | Java class (FQN) | Method name | Param types (if visible) | Hook class | Hook kind | Priority | file:line |
|---|---|---|---|---|---|---|---|---|
| 10 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.ChatActivity` | `onResume` | `()` | `_ChatResumeHook` | `after_hooked_method` | — | `animated_chat_wallpaper.plugin:142` |
| 11 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.ChatActivity` | `onPause` | `()` | `_ChatPauseHook` | `after_hooked_method` | — | `animated_chat_wallpaper.plugin:146` |
| 12 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.ChatActivity` | `onFragmentDestroy` | `()` | `_ChatDestroyHook` | `after_hooked_method` | — | `animated_chat_wallpaper.plugin:150` |
| 13 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.ChatActivity` | `onActivityResult` | `int, int, android.content.Intent` (`Integer.TYPE, Integer.TYPE, IntentCls`) | `_ChatActivityResultHook` | `after_hooked_method` | — | `animated_chat_wallpaper.plugin:156` |
| 14 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.ChatActivity` | `createView` | `android.content.Context` | `_ChatCreateViewHook` | `after_hooked_method` | — | `animated_chat_wallpaper.plugin:164` |
| 15 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.LaunchActivity` | `onActivityResult` | `int, int, android.content.Intent` (`IntegerType, IntegerType, IntentCls`) | `_RootActivityResultHook` | `after_hooked_method` | — | `animated_chat_wallpaper.plugin:179` |
| 16 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.ActionBar.Theme` | `getCachedWallpaper` | `()` | `WallpaperOverrideHook` | `before_hooked_method` | — | `animated_chat_wallpaper.plugin:189` |

### 2.2 VideoPlayer-цели, ЗАКОММЕНТИРОВАННЫЕ флагом (регистрируются только при ручной правке)

Флаг A: `HOOK_STATE_GUARD = False` (`animated_chat_wallpaper.plugin:65`), условие
`if True and HOOK_STATE_GUARD:` — `animated_chat_wallpaper.plugin:195`.
Флаг B: `HOOK_INTERNAL_CALLBACKS = False` (`animated_chat_wallpaper.plugin:64`), условие
`if HOOK_INTERNAL_CALLBACKS:` — `animated_chat_wallpaper.plugin:220`.
Флаг C: `HOOK_PLAYER_ERROR = True` (`animated_chat_wallpaper.plugin:63`) — вложен в блок B.

| # | File | Java class (FQN) | Method name | Param types (if visible) | Hook class | Hook kind | Priority | file:line | Статус |
|---|---|---|---|---|---|---|---|---|---|
| 17 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `maybeReportPlayerState` | `()` | `_VideoPlayerStateHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:201` | OFF (флаг A) |
| 18 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `onVideoSizeChanged` | `com.google.android.exoplayer2.video.VideoSize` | `_VideoPlayerSizeHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:206` | OFF (флаг A) |
| 19 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `onRenderedFirstFrame` | `()` | `_VideoPlayerFirstFrameHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:212` | OFF (флаг A) |
| 20 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `onSurfaceTextureUpdated` | `android.graphics.SurfaceTexture` | `_VideoPlayerTexUpdateHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:235` | OFF (флаг B) |
| 21 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `maybeReportPlayerState` | `()` | `_VideoPlayerStateHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:235` | OFF (флаг B), дубль №17 |
| 22 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `onRenderedFirstFrame` | `()` | `_VideoPlayerFirstFrameHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:235` | OFF (флаг B), дубль №19 |
| 23 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `onVideoSizeChanged` | `com.google.android.exoplayer2.video.VideoSize` | `_VideoPlayerSizeHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:241` | OFF (флаг B), дубль №18 |
| 24 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `onSurfaceDestroyed` | `android.graphics.SurfaceTexture` | `_VideoPlayerSurfaceDestroyedHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:247` | OFF (флаг B) |
| 25 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `onPlayerError` | `com.google.android.exoplayer2.PlaybackException` | `_VideoPlayerOnErrorLogHook` | `after_hooked_method` | — | `animated_chat_wallpaper.plugin:253` | OFF (флаг B) |
| 26 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `lambda$onPlayerError$1` | `com.google.android.exoplayer2.PlaybackException` | `_VideoPlayerErrorLambdaHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:260` | OFF (флаги B+C) |
| 27 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.Components.VideoPlayer` | `lambda$onPlayerError$1` | `()` — fallback, если 1-арг версия не найдена | `_VideoPlayerErrorLambdaHook` | `replace_hooked_method` | — | `animated_chat_wallpaper.plugin:265` | OFF (флаги B+C) |

### 2.3 Резолв переменного имени метода (цикл L224-228) — обязателен для C++-регистра

```python
# animated_chat_wallpaper.plugin:224-228
for name, hook in [
    ("onSurfaceTextureUpdated", _VideoPlayerTexUpdateHook()),
    ("maybeReportPlayerState",  _VideoPlayerStateHook()),
    ("onRenderedFirstFrame",    _VideoPlayerFirstFrameHook()),
]:
    if name == "onSurfaceTextureUpdated":
        m = VPClass.getDeclaredMethod(name, jclass("android.graphics.SurfaceTexture"))
    else:
        m = VPClass.getDeclaredMethod(name)
```

| `name` (литерал) | Параметры | Hook-объект (создаётся ДО цикла, один на итерацию) | Строка цикла |
|---|---|---|---|
| `onSurfaceTextureUpdated` | `android.graphics.SurfaceTexture` | `_VideoPlayerTexUpdateHook()` (L225) | `animated_chat_wallpaper.plugin:225` |
| `maybeReportPlayerState` | `()` | `_VideoPlayerStateHook()` (L226) | `animated_chat_wallpaper.plugin:226` |
| `onRenderedFirstFrame` | `()` | `_VideoPlayerFirstFrameHook()` (L227) | `animated_chat_wallpaper.plugin:227` |

Ключевой момент: все 3 hook-объекта создаются **до** входа в цикл (список литералов вычисляется
целиком), т.е. это **три разных инстанса**, а не один переиспользуемый. `self.hook_method(m, hook)`
на L235 **не сохраняет возвращённый ref** — эти 3 хука (плюс L241, L247, L253, L260, L265) снять
нельзя, утечка при `on_plugin_unload`.

### 2.4 Non-hook `NotificationCenter` / broadcast / View-поверхности

| # | File | Java class (FQN) | Событие / метод | Hook kind | file:line | Комментарий |
|---|---|---|---|---|---|---|
| N1 | `animated_chat_wallpaper.plugin` | `org.telegram.messenger.NotificationCenter` | `didSetNewWallpapper` (поле-константа) | **НЕ хук** — `postNotificationName` | `animated_chat_wallpaper.plugin:896` | Единственное обращение к `NotificationCenter` во всех 3 файлах. `addObserver` **не вызывается нигде**. Регистрировать как broadcast-сигнал «обновить превью обоев», не как интерцепт. |
| N2 | `animated_chat_wallpaper.plugin` | `android.app.Activity` | `RESULT_OK` | **НЕ хук** — читается как константа | `animated_chat_wallpaper.plugin:2010`, `:2034` | Фильтр для хуков №13 и №15: `requestCode == 7788 && resultCode == RESULT_OK` → `intent.getData()` → `plugin._handle_picked_uri(...)`. |
| N3 | `animated_chat_wallpaper.plugin` | `android.content.Intent` | `ACTION_OPEN_DOCUMENT` (L514), `ACTION_GET_CONTENT` (L531), `ACTION_PICK` (L545) | **НЕ хук** — `startActivityForResult(..., 7788)` | `animated_chat_wallpaper.plugin:525`, `:527`, `:539`, `:541`, `:548`, `:550` | `registerReceiver`/`IntentFilter` в файле отсутствуют: файловый выбор идёт через **activity-result канал с кодом 7788**, а не через broadcast. C++-bridge должен эмулировать именно перехват `onActivityResult` с кодом `7788`. |
| N4 | `animated_chat_wallpaper.plugin` | `org.telegram.ui.ActionBar.Theme` | `reloadWallpaper(boolean)` | **НЕ хук** — прямой статич. вызов | `animated_chat_wallpaper.plugin:891-892` | Рядом с хуком №16 на `getCachedWallpaper`; вызывается из `_PlayerHolder._force_wallpaper_refresh` (L888). |
| N5 | `animated_chat_wallpaper.plugin` | `android.view.View`, `android.view.SurfaceView`, `android.view.TextureView` | — | **хуков НЕТ** | `animated_chat_wallpaper.plugin:1162`, `:1175`, `:1327`, `:1337`, `:1347`, `:996`, `:1157`, `:1242` | `View`/`SurfaceView`/`TextureView` используются **только как конструкторы и сеттеры** (`setSurfaceView` L985/1014/1062/1140/1662/1710/1744/1811, `setTextureView` L989/1018/1066/1144/1664/1712/1746/1813, `setSkipBackgroundDrawing` L1971, `setAlpha` L917). **Ни один метод `android.view.View` / `SurfaceView` не перехватывается.** |

### 2.5 Рефлективные (не-hook) обращения — НЕ включать в реестр интерцептов

| # | File | Что | file:line |
|---|---|---|---|
| R1 | `animated_chat_wallpaper.plugin` | `cls.getDeclaredField("trackSelector")` + `f.setAccessible(True)` — поле ExoPlayer | `animated_chat_wallpaper.plugin:607`, `:727`, `:1596` |
| R2 | `animated_chat_wallpaper.plugin` | `cls.getDeclaredField("delegate")` + `f.setAccessible(True)` — поле делегата | `animated_chat_wallpaper.plugin:1803`, `:2074` |
| R3 | `animated_chat_wallpaper.plugin` | `cls.getDeclaredMethod("getDelegate")` + `m.setAccessible(True)` + `m.invoke(this_obj)` — **рефлективный ВЫЗОВ**, не хук | `animated_chat_wallpaper.plugin:2079-2081` |

### 2.6 Unhook-цели `animated_chat_wallpaper.plugin`

`on_plugin_unload` (L759) содержит 10 блоков `self.unhook_method(ref)`:

| # | Ref-поле | Соответствующая цель (строка хука) | Строка unhook | Состояние |
|---|---|---|---|---|
| U1 | `self._chat_resume_ref` | №10 `ChatActivity.onResume` (L142) | `animated_chat_wallpaper.plugin:762` | ✅ снимается |
| U2 | `self._chat_pause_ref` | №11 `ChatActivity.onPause` (L146) | `animated_chat_wallpaper.plugin:768` | ✅ |
| U3 | `self._chat_destroy_ref` | №12 `ChatActivity.onFragmentDestroy` (L150) | `animated_chat_wallpaper.plugin:774` | ✅ |
| U4 | `self._chat_create_view_ref` | №14 `ChatActivity.createView` (L164) | `animated_chat_wallpaper.plugin:780` | ✅ |
| U5 | `self._vp_tex_hook_ref` | №20 `VideoPlayer.onSurfaceTextureUpdated` (L235) | `animated_chat_wallpaper.plugin:786` | ⚠️ ref **никогда не присваивается** (L235 не сохраняет) |
| U6 | `self._vp_state_hook_ref` | №17/№21 `VideoPlayer.maybeReportPlayerState` (L201/L235) | `animated_chat_wallpaper.plugin:792` | ⚠️ снимает только ветку A (L201) |
| U7 | `self._vp_size_hook_ref` | №18/№23 `VideoPlayer.onVideoSizeChanged` (L206/L241) | `animated_chat_wallpaper.plugin:798` | ⚠️ только ветка A |
| U8 | `self._vp_first_frame_hook_ref` | №19/№22 `VideoPlayer.onRenderedFirstFrame` (L212/L235) | `animated_chat_wallpaper.plugin:804` | ⚠️ только ветка A |
| U9 | `self._vp_error_hook_ref` | — | `animated_chat_wallpaper.plugin:810` | ⚠️ поле инициализировано `None` (L114) и **больше нигде не заполняется** — мёртвый unhook |
| U10 | `self._vp_error_lambda_hook_ref` | №26/№27 `VideoPlayer.lambda$onPlayerError$1` (L260/L265) | `animated_chat_wallpaper.plugin:816` | ⚠️ ref **никогда не присваивается** (L260/L265 не сохраняют) |
| U11 | `self._vp_surface_destroy_hook_ref` | №24 `VideoPlayer.onSurfaceDestroyed` (L247) | `animated_chat_wallpaper.plugin:822` | ⚠️ через `getattr(self, ..., None)`; ref не присваивается |
| U12 | `self._vp_error_log_ref` | №25 `VideoPlayer.onPlayerError` (L253) | `animated_chat_wallpaper.plugin:838` | ⚠️ через `getattr(self, ..., None)`; ref не присваивается |

**Хуки без unhook вообще (реальная утечка):**

| # | File | Ref-поле | Цель | Строка установки |
|---|---|---|---|---|
| L1 | `animated_chat_wallpaper.plugin` | `self._chat_activity_result_ref` | №13 `ChatActivity.onActivityResult` | `animated_chat_wallpaper.plugin:156` |
| L2 | `animated_chat_wallpaper.plugin` | `self._root_activity_result_ref` | №15 `LaunchActivity.onActivityResult` | `animated_chat_wallpaper.plugin:179` |
| L3 | `animated_chat_wallpaper.plugin` | `self._wallpaper_hook_ref` | №16 `Theme.getCachedWallpaper` | `animated_chat_wallpaper.plugin:189` |

### Механизм хуков `animated_chat_wallpaper.plugin`

Здесь **другая модель**, чем в `custom_chats_title`: цели ставятся **поштучно**, каждая через
классическую тройку `find_class` → `getDeclaredMethod(name[, params])` → `method.setAccessible(True)`
→ `self.hook_method(method, hook_instance)`. `hook_all_methods` в этом файле **не используется
ни разу** — следовательно, всегда хукается **ровно одна сигнатура** (точное совпадение по имени
И по списку типов), а не «все перегрузки». Для C++-регистра это ключевое различие с первым файлом.

Классы не кэшируются в полях плагина: каждый `on_plugin_load` (L128) делает **свежий `find_class`
на каждый хук** — `org.telegram.ui.ChatActivity` (L135), `android.content.Intent` (L153),
`android.content.Context` (L161), `org.telegram.ui.LaunchActivity` (L173),
`android.content.Intent` (L175) + `java.lang.Integer` (L176), `org.telegram.ui.ActionBar.Theme` (L186),
`org.telegram.ui.Components.VideoPlayer` (L197 и снова L222). Классы-«детали» параметров
(`android.content.Intent`, `android.content.Context`, `java.lang.Integer`) резолвятся отдельно и
передаются в `getDeclaredMethod` как объекты-типы; для `int` используется поле
`java.lang.Integer.TYPE` (L176), а в первом хуке — литерал `Integer.TYPE` из
`from java.lang import Runnable, Integer` (L38), т.е. **примитивный `int`, а не `Integer`**.

`getDeclaredMethods()` **нигде не используется** — цикла перебора нет ни в одном из 18 хуков.
Отбор делается исключительно по точному имени + точной сигнатуре. Никакого выбора хук-класса
по типу возврата или по имени цикла нет.

Каждый хук обёрнут в **свой `try/except Exception: pass`** — при промахе (метод не найден в данной
сборке) установка молча пропускается, и соответствующий ref остаётся `None`. Проверка
`if not ChatActivity: return` есть только для `ChatActivity` (L136-138) и
`if LaunchActivity:` для `LaunchActivity` (L174). Исключение — `Theme` (L186), где нет проверки
`None`.

⚠️ **Гипотеза о баге**: строка 186 делает `find_class("org.telegram.ui.ActionBar.Theme").getClass()`.
Если `hook_utils.find_class` возвращает `java.lang.Class`, то `.getClass()` вернёт
`java.lang.Class`, и `getDeclaredMethod("getCachedWallpaper")` упадёт с `NoSuchMethodException`,
который тут же проглотится (L191) — хук №16 фактически **никогда не ставится**.
Соседний код для VideoPlayer (L198) явно защищён от этого:
`VPClass = VPObj.getClass() if hasattr(VPObj, "getClass") else VPObj`. «гипотеза» — требует
проверки реальной реализацией `find_class`. C++-bridge должен корректно трактовать
`Theme.getCachedWallpaper` **независимо** от этой неоднозначности.

⚠️ **Гипотеза о `ActionBar.setTitleAnimated`/сигнатурах VideoPlayer**: точные перегрузки
`getCachedWallpaper`, `lambda$onPlayerError$1`, `onSurfaceDestroyed(SurfaceTexture)` зависят от
сборки ExoPlayer/TG; в реестре C++ их надо заводить с флагом «сигнатура не гарантирована».

Полный перечень `MethodHook`/`MethodReplacement` — в разделе 4.

---

## 3. `chatlist_customizer.plugin` — 2 targets, both live

| # | File | Java class (FQN) | Method name | Param types (if visible) | Hook class | Hook kind | Priority | file:line |
|---|---|---|---|---|---|---|---|---|
| 28 | `chatlist_customizer.plugin` | `org.telegram.ui.ActionBar.ActionBar` | `setTitle` | **ровно 1 параметр** — отбор `params_len == 1` (L1196, L1199) | `_ActionBarTitleHook` (экземпляр №1) | `after_hooked_method` (пишет `before_hooked_method` — заглушка `pass`, L5628-5630) | — | `chatlist_customizer.plugin:1212` |
| 29 | `chatlist_customizer.plugin` | `org.telegram.ui.ActionBar.ActionBar` | `setTitleAnimated` | **ровно 3 параметра** — отбор `params_len == 3` (L1196, L1201); типы не указаны «гипотеза» | `_ActionBarTitleHook` (экземпляр №2) | `after_hooked_method` (тот же класс) | — | `chatlist_customizer.plugin:1218` |

**Unhook-цели** (в `on_plugin_unloaded`, L5575):

| # | Ref-поле | Соответствующая цель | Строка unhook |
|---|---|---|---|
| U13 | `self._hook_set_title_ref` | №28 `ActionBar.setTitle` (L1212) | `chatlist_customizer.plugin:5590` |
| U14 | `self._hook_set_title_anim_ref` | №29 `ActionBar.setTitleAnimated` (L1218) | `chatlist_customizer.plugin:5593` |

### Резолв переменных целей `chatlist_customizer.plugin` — полный путь

```
chatlist_customizer.plugin:1181   ActionBarCls = find_class("org.telegram.ui.ActionBar.ActionBar")
chatlist_customizer.plugin:1187   methods = ActionBarCls.getClass().getDeclaredMethods()
chatlist_customizer.plugin:1191   for m in methods:
chatlist_customizer.plugin:1193       name = str(m.getName())
chatlist_customizer.plugin:1196       params_len = m.getParameterTypes().length
chatlist_customizer.plugin:1199       if name == "setTitle"           and params_len == 1: set_title      = m
chatlist_customizer.plugin:1201       elif name == "setTitleAnimated" and params_len == 3: set_title_anim = m
chatlist_customizer.plugin:1211   set_title.setAccessible(True)
chatlist_customizer.plugin:1212   self._hook_set_title_ref = self.hook_method(set_title, _ActionBarTitleHook(self))
chatlist_customizer.plugin:1217   set_title_anim.setAccessible(True)
chatlist_customizer.plugin:1218   self._hook_set_title_anim_ref = self.hook_method(set_title_anim, _ActionBarTitleHook(self))
```

Резюме для реестра C++:
- `setTitle` = любая перегрузка с **ровно 1** параметром → канонически `setTitle(CharSequence)`.
- `setTitleAnimated` = любая перегрузка с **ровно 3** параметрами «гипотеза» (в ExteraGram
  ожидается `setTitleAnimated(CharSequence, boolean, boolean)`, в upstream TG — 1 аргумент,
  т.е. цель не сматчится и останется незахукованной).

### Прочие `find_class` в файле — все НЕ хуки (проверено)

`chatlist_customizer.plugin:3224` `android.webkit.WebView` · `:3225` `android.view.View` ·
`:3226` `org.telegram.ui.Components.LayoutHelper` · `:3256` `android.webkit.WebSettings` ·
`:4954` WebView · `:5023` `android.graphics.drawable.GradientDrawable` ·
`:5070` `android.content.Intent` · `:5071` `android.net.Uri` · `:5195` WebView ·
`:5213` `android.webkit.WebViewClient` · `:5232` `org.telegram.messenger.browser.Browser` ·
`:5238` `org.telegram.messenger.AndroidUtilities` · `:5243` GradientDrawable ·
`:5287` GradientDrawable · `:5358` `android.widget.ImageView` ·
`:5359` `android.graphics.BitmapFactory` · `:5373` WebView · `:5410` WebView ·
`:5461` GradientDrawable · `:5678` `android.widget.LinearLayout` (модульный уровень, L5678) ·
`:5680` `org.telegram.messenger.browser.Browser` (модульный уровень, L5680).
`NotificationCenter`, `registerReceiver`, `IntentFilter`, `addObserver` в файле **отсутствуют**.

### Механизм хуков `chatlist_customizer.plugin`

Здесь единственный во всём наборе пример **ручного цикла по `getDeclaredMethods()`** вместо
`hook_all_methods`. `ActionBarCls.getClass().getDeclaredMethods()` (L1187) возвращает **только
объявленные** методы самого `ActionBar` (без унаследованных из суперкласса), и Python-код
перебирает их в цикле L1191-1204, отбирая **два** метода. Критерий отбора — **конъюнкция имени и
длины списка параметров**: `name == "setTitle" and params_len == 1` (L1199) и
`name == "setTitleAnimated" and params_len == 3` (L1201). **Отбора по типу возврата нет**;
**отбора по имени хук-класса нет**; **отбора по аннотациям/видимости нет**. Каждый элемент цикла
обёрнут в `try/except Exception: pass` (L1192-1203), так что битый `Method` просто пропускается.
Переменные-цели `set_title` / `set_title_anim` инициализируются в `None` (L1188-1189) и
заполняются только при совпадении — при отсутствии совпадения хук просто не ставится
(лог на L1225 «No ActionBar title methods hooked»). Каждая цель хукается **отдельным
экземпляром** `_ActionBarTitleHook(self)` (L1212 и L1218) — два независимых объекта, состояния
общего, кроме ссылки на плагин.

`getParameterTypes()` вызывается в защищённом блоке (L1195-1198) с фолбэком `params_len = 0` —
при исключении метод с тем же именем будет отброшен по длине, т.е. тихо не захукнется.

Установка происходит из `_setup_actionbar_hooks` (L1178), вызываемого из `on_plugin_loaded` (L5551);
`on_plugin_load` (L5610) — тонкая обёртка, делегирующая в `on_plugin_loaded` (L5612);
симметрично `on_plugin_unload` (L5616) → `on_plugin_unloaded` (L5618). Так что C++-bridge должен
вызывать **`on_plugin_loaded`/`on_plugin_unloaded`** (канонические имена AyuGram), а не
`on_plugin_load`/`on_plugin_unload` — обе пары работают, но `on_plugin_loaded` содержит тело.

Защита от рекурсии — флаг `self._is_setting_title` (инициализация L1174; проверка L5635;
установка L5649; сброс в `finally` L5664). Хук после `setTitle` берёт `get_last_fragment()`
(L5638), сравнивает имя класса с `"DialogsActivity"` / `"FilterChatlistActivity"`
(**substring**-матч, L5642, не `getSuperclass()`-обход) и затем пишет заголовок напрямую через
`action_bar.getTitleTextView().setText(...)` (L5654-5656) — то есть обходит собственный хук.

---

## 4. Все подклассы `MethodHook` / `MethodReplacement` в 3 файлах

### 4.1 `custom_chats_title.plugin` (все — `MethodHook`, импорт L3 `from base_plugin import BasePlugin, MethodHook`)

| Класс | `class` строка | Базовый класс | `__init__` | Hook-методы | Привязан к целям |
|---|---|---|---|---|---|
| `SetTitleHook` | `custom_chats_title.plugin:92` | `MethodHook` | `:93` | `before_hooked_method` `:96` | №1 (L881) |
| `LocaleUtilsTitleHook` | `custom_chats_title.plugin:128` | `MethodHook` | `:129` | `after_hooked_method` `:132` (тело: `param.setResult` L158) | **НЕТ — мёртвый, никогда не инстанцирован** |
| `TitleOverlayHook` | `custom_chats_title.plugin:162` | `MethodHook` | `:163` | `before_hooked_method` `:166` | №2 (L885) |
| `DialogsLifecycleHook` | `custom_chats_title.plugin:196` | `MethodHook` | `:197` (2-й арг `hook_name: str`, L199) | `after_hooked_method` `:201` | №4 (L895, `"onResume"`), №5 (L899, `"onBecomeFullyVisible"`) |
| `DialogsTitleOverlayHook` | `custom_chats_title.plugin:208` | `MethodHook` | `:209` | `after_hooked_method` `:212` | №3 (L891) |
| `StoriesCellOverlayHook` | `custom_chats_title.plugin:224` | `MethodHook` | `:225` | `after_hooked_method` `:228` | №6 (L907) |
| `StoriesCellUpdateItemsHook` | `custom_chats_title.plugin:238` | `MethodHook` | `:239` | `after_hooked_method` `:242` | №7 (L911) |
| `StoriesAnimatedTextHook` | `custom_chats_title.plugin:250` | `MethodHook` | `:251` | `before_hooked_method` `:254` | №8 (L919) |
| `StoriesAnimatedDrawableTextHook` | `custom_chats_title.plugin:285` | `MethodHook` | `:286` | `before_hooked_method` `:289` | №9 (L927) |

Итого 9 классов, 8 живых. `MethodReplacement` в этом файле **не используется**.

### 4.2 `animated_chat_wallpaper.plugin` (импорт L31 `from base_plugin import BasePlugin, MethodReplacement, MethodHook`)

| Класс | `class` строка | Базовый класс | `__init__` | Hook-методы | Привязан к целям |
|---|---|---|---|---|---|
| `_ChatResumeHook` | `animated_chat_wallpaper.plugin:1911` | **без базы** (duck-typed) | `:1912` | `after_hooked_method` `:1915` | №10 (L142) |
| `_ChatCreateViewHook` | `animated_chat_wallpaper.plugin:1931` | **без базы** | `:1932` | `after_hooked_method` `:1935` | №14 (L164) |
| `_ChatPauseHook` | `animated_chat_wallpaper.plugin:1949` | **без базы** | `:1950` | `after_hooked_method` `:1953` | №11 (L146) |
| `_ChatDestroyHook` | `animated_chat_wallpaper.plugin:1979` | **без базы** | `:1980` | `after_hooked_method` `:1983` | №12 (L150) |
| `_ChatActivityResultHook` | `animated_chat_wallpaper.plugin:2000` | **без базы** | `:2001` | `after_hooked_method` `:2004` | №13 (L156) |
| `_RootActivityResultHook` | `animated_chat_wallpaper.plugin:2024` | **без базы** | `:2025` | `after_hooked_method` `:2028` | №15 (L179) |
| `_VideoPlayerTexUpdateHook` | `animated_chat_wallpaper.plugin:2050` | `MethodReplacement` | — | `replace_hooked_method` `:2051` (тело: `return None`) | №20 (L235) — OFF |
| `_VideoPlayerStateHook` | `animated_chat_wallpaper.plugin:2053` | `MethodReplacement` | — | `replace_hooked_method` `:2054` (`return None`) | №17 (L201), №21 (L235) — OFF |
| `_VideoPlayerSizeHook` | `animated_chat_wallpaper.plugin:2056` | `MethodReplacement` | — | `replace_hooked_method` `:2057` (`return None`) | №18 (L206), №23 (L241) — OFF |
| `_VideoPlayerFirstFrameHook` | `animated_chat_wallpaper.plugin:2059` | `MethodReplacement` | — | `replace_hooked_method` `:2060` (`return None`) | №19 (L212), №22 (L235) — OFF |
| `_VideoPlayerSurfaceDestroyedHook` | `animated_chat_wallpaper.plugin:2062` | `MethodReplacement` | — | `replace_hooked_method` `:2063` (ручной прокси к `delegate.onSurfaceDestroyed` L2088) | №24 (L247) — OFF |
| `_VideoPlayerOnErrorLogHook` | `animated_chat_wallpaper.plugin:2095` | **без базы** | — | `after_hooked_method` `:2096` | №25 (L253) — OFF |
| `_VideoPlayerErrorHook` | `animated_chat_wallpaper.plugin:2104` | `MethodReplacement` | — | `replace_hooked_method` `:2105` (`return None`) | **НЕТ — мёртвый, никогда не инстанцирован** |
| `_VideoPlayerErrorLambdaHook` | `animated_chat_wallpaper.plugin:2115` | `MethodReplacement` | — | `replace_hooked_method` `:2116` (`return None`) | №26 (L260), №27 (L265) — OFF |
| `WallpaperOverrideHook` | `animated_chat_wallpaper.plugin:2127` | `MethodHook` | `:2128` (+ поля `cached_drawable` L2130, `cached_source` L2131) | `before_hooked_method` `:2133` (`param.setResult` L2183) | №16 (L189) |

Не хук-классы: `AnimatedChatWallpaperPlugin(BasePlugin)` `:102`; `_PlayerHolder` `:844`.
Итого 15 hook-классов, 14 живых (2 мёртвых: `LocaleUtilsTitleHook` в другом файле и
`_VideoPlayerErrorHook` здесь). Из них 8 — настоящие подклассы `MethodHook`/`MethodReplacement`
(1 `MethodHook` + 7 `MethodReplacement`), 6 — duck-typed без базового класса.

### 4.3 `chatlist_customizer.plugin` (ни `MethodHook`, ни `MethodReplacement` не импортированы!)

| Класс | `class` строка | Базовый класс | `__init__` | Hook-методы | Привязан к целям |
|---|---|---|---|---|---|
| `_ActionBarTitleHook` | `chatlist_customizer.plugin:5623` | **без базы** (duck-typed; импорт L4 = `BasePlugin, MenuItemData, MenuItemType`) | `:5625` | `before_hooked_method` `:5628` (тело `pass`), `after_hooked_method` `:5632` | №28 (L1212), №29 (L1218) |

Прочее: `ChatListCustomizerPlugin(BasePlugin)` `chatlist_customizer.plugin:1166`;
не-классовые хелперы: `tr` `:1154`, `_detect_lang` `:1142`, `_set_log_muted` `:40`,
`_log_wrapper` `:44`, `_apply_log_wrapper` `:50`. Метод `reload_settings` внутри
`_ActionBarTitleHook` — `:5669` (не hook-метод, вызывает `plugin._apply_settings()`).

---

## 5. Сводка для C++ intercept registry

| Модель установки | Файл | Семантика в реестре |
|---|---|---|
| `hook_all_methods(cls, "name", hook)` | `custom_chats_title.plugin` (9 целей) | Перехватывать **ВСЕ** перегрузки по имени. Аргумент-сигнатура игнорируется. |
| `getDeclaredMethod(name[, types])` + `hook_method` | `animated_chat_wallpaper.plugin` (18 целей) | Перехватывать **ровно одну** сигнатуру (имя + точный список типов). При промахе — молчаливый no-op. |
| `getDeclaredMethods()` + ручной цикл (имя + длина параметров) | `chatlist_customizer.plugin` (2 цели) | Перехватывать **только** `setTitle` с 1 аргументом и `setTitleAnimated` с 3 аргументами. |

Порядок жизненного цикла, который эмулировать:
1. `custom_chats_title.plugin` → `on_plugin_load` (`:868`) / `on_plugin_unload` (`:941`).
2. `animated_chat_wallpaper.plugin` → `on_plugin_load` (`:128`) / `on_plugin_unload` (`:759`).
3. `chatlist_customizer.plugin` → **`on_plugin_loaded` (`:5531`) / `on_plugin_unloaded` (`:5575`)**,
   плюс алиасы `on_plugin_load` (`:5610`) / `on_plugin_unload` (`:5616`).

Жёсткие зависимости (порядок важен):
- `custom_chats_title`: без класса `org.telegram.ui.ActionBar.ActionBar` теряются **все 9** хуков (ранний `return` на L878).
- `animated_chat_wallpaper`: без `org.telegram.ui.ChatActivity` — теряются **5** хуков (№10-14, ранний `return` на L138); остальные ставятся независимо.
- `chatlist_customizer`: хуки ставятся один-раз, повторный вызов `on_plugin_loaded` **перезапишет** `_hook_set_title_ref`/`_hook_set_title_anim_ref` (L1212/L1218) без снятия старых → утечка.

Приоритеты: **везде `—`** (все 3 файла). Если C++-bridge требует приоритет, вводить его нужно
на стороне bridge, порядок регистрации — по возрастанию строки хука.
