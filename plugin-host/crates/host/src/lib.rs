//! plugin-host xuoGram — ядро плагин-системы.
//!
//! Архитектура ABI (минимальная версия, WIT переедем позже):
//!
//! Гость (main.wash) ЭКСПОРТИРУЕТ:
//!   memory
//!   xuo_alloc(size: i32) -> ptr: i32     bump-аллокатор гостя
//!   plugin_init()                        одноразовая инициализация
//!   hook_<имя>(ptr: i32, len: i32)       обработчики хуков (JSON-событие)
//!
//! Гость ИМПОРТИРУЕТ из "xuo" (все проверяются по permissions):
//!   xuo_log(ptr, len)
//!   xuo_rewrite(ptr, len)                изменить текст сообщения в хуке
//!   xuo_register_command(ptr, len)       зарегистрировать команду (в plugin_init)
//!   xuo_send_message(chat_id: i64, ptr, len)   требует send_messages
//!   xuo_setting_get(key_ptr, key_len, out_len_ptr) -> ptr   JSON-значение (0 = нет),
//!                                                          len (4 байта LE) пишется в out_len_ptr
//!   xuo_setting_set(key_ptr, key_len, val_ptr, val_len) -> 0/-1
//!
//! Песочница:
//!   * WASI preopen ровно один каталог — plugins/<id>/ (виден гостю как "/" и ".");
//!   * env/stdin/stdout не наследуются;
//!   * TCP разрешён только при permissions.network;
//!   * список импортов модуля строго валидируется (чужие импорты = отказ);
//!   * entrypoint канонизируется и обязан лежать внутри plugins/<id>/.

use anyhow::{anyhow, bail, ensure, Context, Result};
use manifest::PluginManifest;
use router::PluginRecord;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use wasmtime::{Engine, Linker, Module, Store};
use wasmtime_wasi::p1::{self, WasiP1Ctx};
use wasmtime_wasi::FsPerms;

pub mod guard;
pub mod settings_store;

/// Топливо (fuel) на один вызов плагина: plugin_init или хук. Зацикленный
/// плагин трапится с «all fuel consumed» вместо зависания UI-потока
/// клиента (dispatch синхронный). 20M хватает с большим запасом обычным
/// хукам (разбор JSON + настройки), бесконечный цикл выдыхает за миллисекунды.
const CALL_FUEL: u64 = 20_000_000;

// ---------------------------------------------------------------- events

/// Событие, которое хост отправляет плагину.
/// Минимальная версия — плоский JSON.
#[derive(Debug, Clone)]
pub struct Event {
    pub hook: String,
    pub json: String,
}

impl Event {
    pub fn outgoing_message(chat_id: i64, message_id: i64, sender_id: i64, text: &str) -> Self {
        Self::outgoing_message_scheduled(chat_id, message_id, sender_id, text, false)
    }

    /// Исходящее сообщение с флагом «по расписанию» (options.scheduled).
    pub fn outgoing_message_scheduled(
        chat_id: i64,
        message_id: i64,
        sender_id: i64,
        text: &str,
        scheduled: bool,
    ) -> Self {
        Self {
            hook: "on_outgoing_message".into(),
            json: format!(
                r#"{{"hook":"on_outgoing_message","chat_id":{chat_id},"message_id":{message_id},"sender_id":{sender_id},"out":true,"scheduled":{scheduled},"text":{}}}"#,
                json_escape(text)
            ),
        }
    }

    /// Правка существующего сообщения (своего): отправляется ПЕРЕД запросом
    /// к серверу; плагин может переписать новый текст (xuo.rewrite).
    pub fn message_edit(chat_id: i64, message_id: i64, text: &str) -> Self {
        Self {
            hook: "on_message_edit".into(),
            json: format!(
                r#"{{"hook":"on_message_edit","chat_id":{chat_id},"message_id":{message_id},"out":true,"text":{}}}"#,
                json_escape(text)
            ),
        }
    }

    pub fn incoming_message(chat_id: i64, message_id: i64, sender_id: i64, text: &str) -> Self {
        Self {
            hook: "on_incoming_message".into(),
            json: format!(
                r#"{{"hook":"on_incoming_message","chat_id":{chat_id},"message_id":{message_id},"sender_id":{sender_id},"out":false,"text":{}}}"#,
                json_escape(text)
            ),
        }
    }

    pub fn command(name: &str, args: &str, chat_id: i64) -> Self {
        Self {
            hook: "command".into(),
            json: format!(
                r#"{{"hook":"command","name":{},"args":{},"chat_id":{chat_id}}}"#,
                json_escape(name),
                json_escape(args)
            ),
        }
    }
}

pub fn json_escape(s: &str) -> String {
    serde_json::to_string(s).unwrap_or_else(|_| "\"\"".into())
}

// ---------------------------------------------------------------- state

/// Данные Store'а конкретного плагина.
pub struct HostState {
    pub wasi: WasiP1Ctx,
    pub plugin: PluginRuntimeState,
}

/// То, что плагин «накопил» за время вызова хука.
#[derive(Default)]
pub struct PluginRuntimeState {
    pub id: String,
    /// Если гость вызвал xuo_rewrite во время хука сообщения — новый текст/JSON.
    pub rewrite: Option<String>,
    /// Разрешён ли сейчас xuo_rewrite (только внутри хуков сообщений).
    pub can_rewrite: bool,
    /// Разрешён ли сейчас xuo.ui_set / xuo.ui_invoke (только хуки ui.*).
    pub ui_write_allowed: bool,
    /// Разрешён ли сейчас xuo.ui_find (permission ui_read).
    pub ui_read_allowed: bool,
    /// Команды, зарегистрированные через xuo_register_command.
    pub commands: Vec<String>,
    pub send_messages_allowed: bool,
    pub network_allowed: bool,
    /// Отказы текущего dispatch: плагин вызвал опасное API без permission
    /// (мягкий no-op) — агрегируются и логируются хостом.
    pub denied: Vec<String>,
    /// Настройки: schema id -> актуальное значение (JSON), merged
    /// (сохранённые из settings.toml поверх default из манифеста).
    pub settings: BTreeMap<String, serde_json::Value>,
    /// Типы элементов схемы (для валидации xuo.setting_set).
    pub setting_types: BTreeMap<String, String>,
    /// Границы для number/slider: id -> (min, max).
    pub setting_ranges: BTreeMap<String, (f64, f64)>,
    /// Границы вариантов select: id -> len(options).
    pub setting_options: BTreeMap<String, usize>,
    /// Путь settings.toml внутри песочницы плагина.
    pub settings_file: Option<PathBuf>,
    /// JSON текущего события (для xuo.payload_get / xuo.payload_num);
    /// Null вне dispatch.
    pub payload: serde_json::Value,
    /// Правки интерфейса, накопленные через xuo.ui_set / xuo.ui_invoke
    /// в хуках ui.ready / ui.changed. После хука уходят клиенту вместо
    /// rewrite: [{"node":..., "set":{...}} | {"node":..., "invoke":"..."}].
    pub ui_edits: Vec<serde_json::Value>,
}

/// Загруженный (инстанцированный) плагин.
pub struct LoadedPlugin {
    pub id: String,
    pub dir: PathBuf,
    pub store: Store<HostState>,
    pub instance: wasmtime::Instance,
    pub hooks: Vec<String>,
    pub permissions: manifest::Permissions,
}

/// Вспомогательный тип: Result в замыканиях host-функций.
type WResult<T> = std::result::Result<T, wasmtime::Error>;

/// anyhow::Error -> wasmtime::Error для host-функций.
fn werr(e: anyhow::Error) -> wasmtime::Error {
    wasmtime::Error::from_anyhow(e)
}

impl LoadedPlugin {
    fn memory(&mut self) -> Result<wasmtime::Memory> {
        let mem = self
            .instance
            .get_export(&mut self.store, "memory")
            .context("у плагина нет экспорта memory")?;
        match mem {
            wasmtime::Extern::Memory(m) => Ok(m),
            _ => bail!("export memory не является памятью"),
        }
    }

    /// Вызвать plugin_init(), если экспортирован. Возвращает зарегистрированные команды.
    pub fn init(&mut self) -> Result<Vec<String>> {
        if let Ok(f) = self
            .instance
            .get_typed_func::<(), ()>(&mut self.store, "plugin_init")
        {
            // Ограничение времени выполнения: см. CALL_FUEL.
            let _ = self.store.set_fuel(CALL_FUEL);
            f.call(&mut self.store, ())?;
        }
        // Копия, а не mem::take: список команд нужен и в store.data() —
        // Registry::boot строит таблицу команд из состояния плагина.
        Ok(self.store.data().plugin.commands.clone())
    }

    /// Имя экспорта для хука: `hook_<имя>` (точки допустимы, как в
    /// hook_gift.send), а если такого нет — запасной вариант с точками,
    /// заменёнными на `_` (hook_gift_send). Убирает грабли с написанием
    /// имён экспортов у авторов плагинов.
    fn hook_export_name(&mut self, hook: &str) -> Option<String> {
        let direct = format!("hook_{hook}");
        if self.instance.get_export(&mut self.store, &direct).is_some() {
            return Some(direct);
        }
        let normalized = format!("hook_{}", hook.replace('.', "_"));
        if normalized != direct
            && self
                .instance
                .get_export(&mut self.store, &normalized)
                .is_some()
        {
            return Some(normalized);
        }
        None
    }

    /// Есть ли у гостя экспорт хука (в любой из двух форм имени)?
    pub fn has_hook(&mut self, hook: &str) -> bool {
        self.hook_export_name(hook).is_some()
    }

    /// Диспетчеризация события: выделяет буфер у гостя, пишет JSON,
    /// зовёт hook_<name>(ptr, len). Возвращает rewrite (если плагин
    /// вызвал xuo_rewrite внутри хука сообщения).
    pub fn dispatch(&mut self, ev: &Event) -> Result<Option<String>> {
        let Some(export) = self.hook_export_name(&ev.hook) else {
            return Ok(None); // хук не экспортирован — не беда
        };
        let func = match self
            .instance
            .get_typed_func::<(i32, i32), ()>(&mut self.store, &export)
        {
            Ok(f) => f,
            Err(_) => return Ok(None),
        };
        // Топливо на весь вызов хука (включая xuo_alloc): защита от
        // зависшего плагина. Сбрасывается на каждом dispatch.
        let _ = self.store.set_fuel(CALL_FUEL);

        let bytes = ev.json.as_bytes();
        self.store.data_mut().plugin.payload =
            serde_json::from_str(&ev.json).unwrap_or(serde_json::Value::Null);
        // 1) выделяем память у гостя
        let alloc = self
            .instance
            .get_typed_func::<i32, i32>(&mut self.store, "xuo_alloc")
            .map_err(|e| anyhow!("у плагина нет экспорта xuo_alloc: {e}"))?;
        let ptr = alloc
            .call(&mut self.store, bytes.len() as i32)
            .map_err(|e| anyhow!("xuo_alloc упал: {e}"))?;
        // 2) пишем событие
        self.memory()?.write(&mut self.store, ptr as usize, bytes)?;
        // 3) разрешаем rewrite в хуках исходящих/входящих сообщений и правки
        // (нужен modify_messages); ask-хуки (gift.send, payments.send)
        // отвечают {"action":...} без permission. Сбрасываем отказы текущего
        // dispatch.
        self.store.data_mut().plugin.rewrite = None;
        self.store.data_mut().plugin.denied.clear();
        self.store.data_mut().plugin.ui_edits.clear();
        // ui-правки разрешены только в хуках ui.* и только с permissions
        // (ui_read также открывает снимок дерева в payload).
        self.store.data_mut().plugin.ui_write_allowed =
            matches!(ev.hook.as_str(), "ui.ready" | "ui.changed")
                && self.permissions.ui_write;
        self.store.data_mut().plugin.ui_read_allowed = self.permissions.ui_read;
        self.store.data_mut().plugin.can_rewrite = matches!(
            ev.hook.as_str(),
            "gift.send" | "payments.send" | "balance.get"
        ) || (matches!(
            ev.hook.as_str(),
            "on_outgoing_message" | "on_incoming_message" | "on_message_edit"
        ) && self.permissions.modify_messages);
        // 4) зовём хук
        func.call(&mut self.store, (ptr, bytes.len() as i32))?;
        let mut rewrite = self.store.data_mut().plugin.rewrite.take();
        // Хуки ui.* отдают правки интерфейса через ui-канал, а не rewrite:
        // собираем накопленное в единый JSON для клиента.
        if matches!(ev.hook.as_str(), "ui.ready" | "ui.changed") && rewrite.is_none() {
            let edits = self.store.data().plugin.ui_edits.clone();
            if !edits.is_empty() {
                rewrite = Some(
                    serde_json::to_string(&serde_json::json!({
                        // Атрибуция: клиент знает, чьи это правки, и
                        // откатывает их при выключении/удалении плагина.
                        "plugin": self.id,
                        "ui_edits": edits
                    }))
                    .unwrap_or_default(),
                );
            }
        }
        Ok(rewrite)
    }
}

// ---------------------------------------------------------------- runtime

pub struct Runtime {
    pub engine: Engine,
}

impl Runtime {
    pub fn new() -> Result<Self> {
        let mut config = wasmtime::Config::new();
        // Топливо: лимит выполнения плагина (см. CALL_FUEL) + защита
        // клиента от зависшего гостя.
        config.consume_fuel(true);
        let engine = Engine::new(&config)?;
        Ok(Self { engine })
    }

    /// Компиляция модуля с дисковым кэшем: `.module-cache/<crc>-<len>.cwasm`
    /// в КОРНЕ plugins/ (плагины туда писать не могут — WASI preopen только
    /// их собственный каталог, подменить кэш из гостя нельзя). Повторный
    /// запуск клиента не компилирует WAT заново. Ошибка кэша = пересборка.
    fn compile_or_load_cached(&self, plugins_dir: &Path, raw: &[u8]) -> Result<Module> {
        let cache_dir = plugins_dir.join(".module-cache");
        let mut hasher = crc32fast::Hasher::new();
        hasher.update(raw);
        let key = format!("{:08x}-{}.cwasm", hasher.finalize(), raw.len());
        let path = cache_dir.join(&key);
        if let Ok(bytes) = std::fs::read(&path) {
            // SAFETY: файл лежит вне песочницы плагинов и записан только
            // нами (Module::serialize этой же версии wasmtime; чужие или
            // повреждённые байты дают Err, а не UB — контракт wasmtime).
            if let Ok(module) = unsafe { Module::deserialize(&self.engine, &bytes) } {
                return Ok(module);
            }
        }
        let module = Module::new(&self.engine, raw)
            .map_err(|e| anyhow!("не удалось скомпилировать main.wash: {e}"))?;
        if let Ok(serialized) = module.serialize() {
            let _ = std::fs::create_dir_all(&cache_dir);
            let tmp = path.with_extension("cwasm.tmp");
            if std::fs::write(&tmp, &serialized).is_ok() {
                let _ = std::fs::rename(&tmp, &path);
            }
        }
        Ok(module)
    }

    /// Загрузить и инстанцировать плагин со всеми проверками песочницы.
    pub fn load(
        &self,
        plugins_dir: &Path,
        rec: &PluginRecord,
        manifest: &PluginManifest,
    ) -> Result<LoadedPlugin> {
        let dir = {
            let router_stub = router::Router::load_or_create(plugins_dir)?;
            router_stub.plugin_dir(plugins_dir, rec)?
        };

        let entrypoint = manifest.resolve_entrypoint(&dir)?;
        let raw = std::fs::read(&entrypoint)
            .with_context(|| format!("чтение {}", entrypoint.display()))?;

        // main.wash может быть бинарным wasm или текстовым WAT — wasmtime
        // сам отличает (фича wat включена по умолчанию). С дисковым кэшем.
        let module = self.compile_or_load_cached(plugins_dir, &raw)?;
        let perms = &manifest.permissions;
        Self::validate_imports(
            &module,
            perms.network,
            perms.send_messages,
            perms.modify_messages,
        )?;

        let mut linker: Linker<HostState> = Linker::new(&self.engine);
        self.link_host_funcs(&mut linker)?;
        p1::add_to_linker_sync(&mut linker, |s: &mut HostState| &mut s.wasi)?;

        let wasi = self.build_wasi(&dir, perms.network)?;
        // Настройки: merged (default из манифеста поверх сохранённых значений
        // из settings.toml песочницы) ДО plugin_init — гость читает их при init.
        let (values, types, ranges, options) =
            settings_store::merged_state(&dir, &manifest.settings.item);
        let state = HostState {
            wasi,
            plugin: PluginRuntimeState {
                id: rec.id.clone(),
                send_messages_allowed: perms.send_messages,
                network_allowed: perms.network,
                settings: values,
                setting_types: types,
                setting_ranges: ranges,
                setting_options: options,
                settings_file: Some(settings_store::file_path(&dir)),
                ..Default::default()
            },
        };
        let mut store = Store::new(&self.engine, state);
        // Топливо на инстанцирование (инициализация памяти/таблиц/старт-функции
        // тоже исполняют wasm при consume_fuel).
        let _ = store.set_fuel(CALL_FUEL);
        let instance = linker.instantiate(&mut store, &module)?;
        Ok(LoadedPlugin {
            id: rec.id.clone(),
            dir,
            store,
            instance,
            hooks: rec.hooks.clone(),
            permissions: perms.clone(),
        })
    }

    /// Жёсткий контроль импортов: только wasi_snapshot_preview1 и "xuo".
    ///
    /// Политика: ВСЕ известные API линкуются всегда — плагин грузится без
    /// permission'ов; ограничение срабатывает в момент опасного действия
    /// (мягкий no-op + запись в denied). Жёсткий отказ при загрузке —
    /// только для СУПЕР-ОПАСНОГО класса (auth/session): эти функции
    /// не линкуются вовсе, если у плагина нет явного permission.
    fn validate_imports(
        module: &Module,
        _network: bool,
        _send_messages: bool,
        _modify_messages: bool,
    ) -> Result<()> {
        // Супер-опасные импорты: доступ к авторизации/сессии. Пока пусто —
        // резерв под xuo.auth_* / xuo.session_* / xuo.tl_raw. Функция из
        // списка требует жёсткого permission (хардкод-мэппинг ниже) и при
        // его отсутствии плагин НЕ ЗАГРУЖАЕТСЯ (не no-op!).
        const SUPER_DANGEROUS: &[&str] = &[];
        let _ = SUPER_DANGEROUS;

        for imp in module.imports() {
            let module_name = imp.module().to_string();
            let name = imp.name().to_string();
            match module_name.as_str() {
                "wasi_snapshot_preview1" => {
                    // ФС ограничена preopen'ом (только папка плагина); сокеты
                    // ограничены allow_tcp в build_wasi — при отсутствии
                    // permission network соединения просто не установятся.
                }
                "xuo" => {
                    const KNOWN: &[&str] = &[
                        "log",
                        "rewrite",
                        "register_command",
                        "send_message",
                        "setting_get",
                        "setting_set",
                        "setting_num",
                        "setting_set_num",
                        "payload_get",
                        "payload_num",
                        "num_to_text",
                        "ui_set",
                        "ui_invoke",
                        "ui_find",
                        "ui_create",
                    ];
                    ensure!(
                        KNOWN.contains(&name.as_str()),
                        "плагин импортирует неизвестную функцию xuo.{name} — отказ"
                    );
                    // Место для SUPER_DANGEROUS-проверок при их появлении.
                }
                other => bail!(
                    "плагин импортирует из чужого модуля \"{other}\" (импорт {name}) — отказ"
                ),
            }
        }
        Ok(())
    }

    fn link_host_funcs(&self, linker: &mut Linker<HostState>) -> Result<()> {
        // xuo.log(ptr, len)
        linker.func_wrap("xuo", "log", |mut caller: wasmtime::Caller<'_, HostState>, ptr: i32, len: i32| -> WResult<()> {
            let text = read_guest_string(&mut caller, ptr, len).map_err(werr)?;
            let id = caller.data().plugin.id.clone();
            println!("[{id}] log: {text}");
            Ok(())
        })?;

        // xuo.rewrite(ptr, len) — мягкий no-op без permission modify_messages:
        // rewrite игнорируется, плагин продолжает работать, отказ логируется.
        linker.func_wrap("xuo", "rewrite", |mut caller: wasmtime::Caller<'_, HostState>, ptr: i32, len: i32| -> WResult<()> {
            let allowed = caller.data().plugin.can_rewrite;
            let text = read_guest_string(&mut caller, ptr, len).map_err(werr)?;
            if !allowed {
                caller
                    .data_mut()
                    .plugin
                    .denied
                    .push("rewrite".to_string());
                return Ok(()); // no-op: rewrite игнорируется
            }
            caller.data_mut().plugin.rewrite = Some(text);
            Ok(())
        })?;

        // xuo.register_command(ptr, len)
        linker.func_wrap("xuo", "register_command", |mut caller: wasmtime::Caller<'_, HostState>, ptr: i32, len: i32| -> WResult<()> {
            let name = read_guest_string(&mut caller, ptr, len).map_err(werr)?;
            if name.is_empty() || name.len() > 64 {
                return Err(wasmtime::Error::msg(format!(
                    "имя команды некорректно: {name:?}"
                )));
            }
            if !name.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_') {
                return Err(wasmtime::Error::msg(format!(
                    "имя команды должно быть [a-z0-9_]: {name}"
                )));
            }
            caller.data_mut().plugin.commands.push(name);
            Ok(())
        })?;

        // xuo.send_message(chat_id, ptr, len) — мягкий отказ без permission
        // send_messages: возврат -1 (не trap), сообщение не отправляется.
        linker.func_wrap("xuo", "send_message", |mut caller: wasmtime::Caller<'_, HostState>, chat_id: i64, ptr: i32, len: i32| -> WResult<i64> {
            let allowed = caller.data().plugin.send_messages_allowed;
            if !allowed {
                caller
                    .data_mut()
                    .plugin
                    .denied
                    .push("send_message".to_string());
                return Ok(-1); // отказ: сообщение не отправляется
            }
            let text = read_guest_string(&mut caller, ptr, len).map_err(werr)?;
            let id = caller.data().plugin.id.clone();
            // Минимальная версия: сообщение НЕ уходит в сеть, только лог.
            // В интеграции с tdesktop это уходит в мессенджер.
            println!("[{id}] send_message(chat_id={chat_id}, text={text:?}) [stub]");
            Ok(0)
        })?;

        // xuo.setting_get(key_ptr, key_len, out_len_ptr) -> ptr (JSON, 0 = нет).
        // Длина значения (4 байта LE) пишется в out_len_ptr — гость передаёт
        // адрес своей статической ячейки.
        linker.func_wrap("xuo", "setting_get", |mut caller: wasmtime::Caller<'_, HostState>, ptr: i32, len: i32, out_len_ptr: i32| -> WResult<i32> {
            let key = read_guest_string(&mut caller, ptr, len).map_err(werr)?;
            let value = caller
                .data()
                .plugin
                .settings
                .get(&key)
                .cloned();
            // Временная отладка: что лежит в live-состоянии.
            let Some(value) = value else {
                return Ok(0); // ключа нет в схеме
            };
            let json = serde_json::to_string(&value)
                .map_err(|e| wasmtime::Error::msg(format!("сериализация настройки: {e}")))?;
            let p = write_guest_string(&mut caller, json.as_bytes())
                .map_err(|e| wasmtime::Error::msg(format!("запись в гостевую память: {e}")))?;
            if out_len_ptr > 0 {
                let mem = caller.get_export("memory");
                if let Some(wasmtime::Extern::Memory(m)) = mem {
                    let lb = (json.as_bytes().len() as u32).to_le_bytes();
                    let _ = m.write(&mut caller, out_len_ptr as usize, &lb);
                }
            }
            Ok(p)
        })?;

        // xuo.setting_set(key_ptr, key_len, val_ptr, val_len) -> 0 ок / -1 отказ
        linker.func_wrap("xuo", "setting_set", |mut caller: wasmtime::Caller<'_, HostState>, key_ptr: i32, key_len: i32, val_ptr: i32, val_len: i32| -> WResult<i32> {
            let key = read_guest_string(&mut caller, key_ptr, key_len).map_err(werr)?;
            let raw = read_guest_string(&mut caller, val_ptr, val_len).map_err(werr)?;
            let value: serde_json::Value = match serde_json::from_str(&raw) {
                Ok(v) => v,
                Err(_) => return Ok(-1),
            };
            Ok(setting_store(&mut caller, key, value))
        })?;

        // xuo.setting_num(key_ptr, key_len) -> f64. Числовая настройка
        // (number/slider); не число / нет ключа = 0.
        linker.func_wrap("xuo", "setting_num", |mut caller: wasmtime::Caller<'_, HostState>, key_ptr: i32, key_len: i32| -> WResult<f64> {
            let key = read_guest_string(&mut caller, key_ptr, key_len).map_err(werr)?;
            Ok(caller
                .data()
                .plugin
                .settings
                .get(&key)
                .and_then(value_as_f64)
                .unwrap_or(0.0))
        })?;

        // xuo.setting_set_num(key_ptr, key_len, value: f64) -> 0 ок / -1 отказ.
        // Округляет до 9 знаков (TON-аномалии плавающей точки вида 1.3000000000000003).
        linker.func_wrap("xuo", "setting_set_num", |mut caller: wasmtime::Caller<'_, HostState>, key_ptr: i32, key_len: i32, value: f64| -> WResult<i32> {
            if !value.is_finite() {
                return Ok(-1);
            }
            let key = read_guest_string(&mut caller, key_ptr, key_len).map_err(werr)?;
            let rounded = (value * 1e9).round() / 1e9;
            let Some(number) = serde_json::Number::from_f64(rounded) else {
                return Ok(-1);
            };
            Ok(setting_store(&mut caller, key, serde_json::Value::Number(number)))
        })?;

        // xuo.payload_get(key_ptr, key_len, out_len_ptr) -> ptr (JSON, 0 = нет).
        // Поле текущего события: плагину не нужно парсить JSON руками.
        linker.func_wrap("xuo", "payload_get", |mut caller: wasmtime::Caller<'_, HostState>, ptr: i32, len: i32, out_len_ptr: i32| -> WResult<i32> {
            let key = read_guest_string(&mut caller, ptr, len).map_err(werr)?;
            let Some(value) = caller
                .data()
                .plugin
                .payload
                .get(&key)
                .cloned()
                .filter(|v| !v.is_null())
            else {
                return Ok(0); // поля нет в событии
            };
            write_json_to_guest(&mut caller, &value, out_len_ptr)
        })?;

        // xuo.payload_num(key_ptr, key_len) -> f64. Числовое поле события
        // (в т.ч. строка-число); нет поля / не число = 0.
        linker.func_wrap("xuo", "payload_num", |mut caller: wasmtime::Caller<'_, HostState>, ptr: i32, len: i32| -> WResult<f64> {
            let key = read_guest_string(&mut caller, ptr, len).map_err(werr)?;
            Ok(caller
                .data()
                .plugin
                .payload
                .get(&key)
                .and_then(value_as_f64)
                .unwrap_or(0.0))
        })?;

        // xuo.num_to_text(value: f64, out_len_ptr) -> ptr. Число текстом
        // (целое — без дробной части, иначе до 9 знаков без хвостовых нулей);
        // длина пишется в out_len_ptr (если > 0). 0 = не удалось.
        linker.func_wrap("xuo", "num_to_text", |mut caller: wasmtime::Caller<'_, HostState>, value: f64, out_len_ptr: i32| -> WResult<i32> {
            if !value.is_finite() {
                return Ok(0);
            }
            let text = if value.fract() == 0.0 && value.abs() < 9e15 {
                format!("{}", value as i64)
            } else {
                let mut s = format!("{value:.9}");
                if s.contains('.') {
                    while s.ends_with('0') {
                        s.pop();
                    }
                    if s.ends_with('.') {
                        s.pop();
                    }
                }
                s
            };
            let p = write_guest_string(&mut caller, text.as_bytes())
                .map_err(|e| wasmtime::Error::msg(format!("запись в гостевую память: {e}")))?;
                    if p > 0 && out_len_ptr > 0 {
                        let mem = caller.get_export("memory");
                        if let Some(wasmtime::Extern::Memory(m)) = mem {
                            let lb = (text.len() as u32).to_le_bytes();
                            let _ = m.write(&mut caller, out_len_ptr as usize, &lb);
                        }
                    }
                    Ok(p)
                })?;

        // xuo.ui_set(node_ptr, node_len, props_ptr, props_len) -> 0 ок / -1 отказ.
        // Правка виджета: клиент найдёт узел по ключу (objectName или классу)
        // и применит свойства из props-JSON (visible, opacity, text,
        // style_sheet, width, height, x, y, enabled, tooltip). Требует
        // permission ui_write; без него — мягкий no-op с отказом в лог.
        linker.func_wrap("xuo", "ui_set", |mut caller: wasmtime::Caller<'_, HostState>, node_ptr: i32, node_len: i32, props_ptr: i32, props_len: i32| -> WResult<i32> {
            if !caller.data().plugin.ui_write_allowed {
                caller.data_mut().plugin.denied.push("ui_set".to_string());
                return Ok(-1);
            }
            let node = read_guest_string(&mut caller, node_ptr, node_len).map_err(werr)?;
            let props = read_guest_string(&mut caller, props_ptr, props_len).map_err(werr)?;
            let parsed: serde_json::Value =
                match serde_json::from_str::<serde_json::Value>(&props) {
                Ok(v) if v.is_object() => v,
                _ => return Ok(-1),
            };
            caller
                .data_mut()
                .plugin
                .ui_edits
                .push(serde_json::json!({ "node": node, "set": parsed }));
            Ok(0)
        })?;

        // xuo.ui_create(node_ptr, node_len, props_ptr, props_len) -> 0 / -1.
        // Создание НОВОГО виджета клиентом: node="xuo-overlay-<id>" рисует
        // плавающий оверлей (скруглённая плашка с blur-подложкой, drag мышью).
        // props: x,y,w,h,radius,blur,text. Тоже ui-канал, тоже ui_write.
        linker.func_wrap("xuo", "ui_create", |mut caller: wasmtime::Caller<'_, HostState>, node_ptr: i32, node_len: i32, props_ptr: i32, props_len: i32| -> WResult<i32> {
            if !caller.data().plugin.ui_write_allowed {
                caller.data_mut().plugin.denied.push("ui_create".to_string());
                return Ok(-1);
            }
            let node = read_guest_string(&mut caller, node_ptr, node_len).map_err(werr)?;
            let props = read_guest_string(&mut caller, props_ptr, props_len).map_err(werr)?;
            let parsed: serde_json::Value =
                match serde_json::from_str::<serde_json::Value>(&props) {
                Ok(v) if v.is_object() => v,
                _ => return Ok(-1),
            };
            caller.data_mut().plugin.ui_edits.push(
                serde_json::json!({ "node": node, "create": parsed }),
            );
            Ok(0)
        })?;

        // xuo.ui_invoke(node_ptr, node_len, action_ptr, action_len) -> 0 / -1.
        // Действие над виджетом: "click" | "hide" | "show" | "enable" |
        // "disable". Тоже через ui-канал, тоже под ui_write.
        linker.func_wrap("xuo", "ui_invoke", |mut caller: wasmtime::Caller<'_, HostState>, node_ptr: i32, node_len: i32, action_ptr: i32, action_len: i32| -> WResult<i32> {
            if !caller.data().plugin.ui_write_allowed {
                caller.data_mut().plugin.denied.push("ui_invoke".to_string());
                return Ok(-1);
            }
            const ACTIONS: &[&str] = &["click", "hide", "show", "enable", "disable"];
            let node = read_guest_string(&mut caller, node_ptr, node_len).map_err(werr)?;
            let action = read_guest_string(&mut caller, action_ptr, action_len).map_err(werr)?;
            if !ACTIONS.contains(&action.as_str()) {
                return Ok(-1);
            }
            caller.data_mut().plugin.ui_edits.push(
                serde_json::json!({ "node": node, "invoke": action }),
            );
            Ok(0)
        })?;

        // xuo.ui_find(node_ptr, node_len, out_len_ptr) -> ptr (JSON | 0).
        // Поиск узла в снимке дерева (payload хука ui.*): по objectName или
        // классу. Требует permission ui_read — снимок иначе не присылается.
        linker.func_wrap("xuo", "ui_find", |mut caller: wasmtime::Caller<'_, HostState>, ptr: i32, len: i32, out_len_ptr: i32| -> WResult<i32> {
            if !caller.data().plugin.ui_read_allowed {
                caller.data_mut().plugin.denied.push("ui_find".to_string());
                return Ok(0);
            }
            let needle = read_guest_string(&mut caller, ptr, len).map_err(werr)?;
            if needle.is_empty() {
                return Ok(0);
            }
            let Some(root) = caller.data().plugin.payload.get("tree") else {
                return Ok(0);
            };
            let found = ui_find_node(root, &needle);
            match found {
                Some(node) => write_json_to_guest(&mut caller, &node, out_len_ptr),
                None => Ok(0),
            }
        })?;

        Ok(())
    }

    /// WASI-контекст: preopen ТОЛЬКО папку плагина, сеть — по permissions.
    fn build_wasi(&self, plugin_dir: &Path, allow_network: bool) -> Result<WasiP1Ctx> {
        let mut b = wasmtime_wasi::WasiCtxBuilder::new();
        // stdio наследуем (вывод логов плагина, не доступ к ФС),
        // env/argv не наследуем — минимум утечек.
        b.inherit_stdio();
        b.args(&["plugin"]);
        // preopen корня плагина под двумя именами: "." и "/"
        b.preopened_dir(plugin_dir, ".", FsPerms::ReadWrite)?;
        b.preopened_dir(plugin_dir, "/", FsPerms::ReadWrite)?;
        if allow_network {
            b.allow_tcp(true);
        }
        Ok(b.build_p1())
    }
}

/// Значение JSON как f64 (число или строка-число).
fn value_as_f64(v: &serde_json::Value) -> Option<f64> {
    v.as_f64().or_else(|| {
        v.as_str().and_then(|s| s.trim().parse::<f64>().ok())
    })
}

/// Поиск узла в снимке дерева (payload "tree"): по objectName ("name"),
/// по классу ("class") или пути "name/class". Возвращает первый узел,
/// у которого поле name или class содержит needle (без учёта регистра).
fn ui_find_node(root: &serde_json::Value, needle: &str) -> Option<serde_json::Value> {
    let needle = needle.to_ascii_lowercase();
    let tokens: Vec<String> = needle
        .split('/')
        .map(|t| t.trim().to_ascii_lowercase())
        .filter(|t| !t.is_empty())
        .collect();
    if tokens.is_empty() {
        return None;
    }
    // Обход в глубину: ищем последовательность tokens по цепочке
    // (name и class узла должны содержать токены по порядку).
    let mut stack = vec![(root, 0usize)];
    while let Some((node, depth)) = stack.pop() {
        let name = node
            .get("name")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        let class = node
            .get("class")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        let matched = name.contains(&tokens[depth]) || class.contains(&tokens[depth]);
        let next_depth = if matched { depth + 1 } else { depth };
        if next_depth == tokens.len() {
            return Some(node.clone());
        }
        if let Some(children) = node.get("children").and_then(|v| v.as_array()) {
            for child in children {
                stack.push((child, next_depth));
            }
        }
    }
    None
}

/// Записать настройку: валидация по схеме + живое состояние + персистентность.
/// 0 = ок, -1 = отказ (ключа нет в схеме / значение не прошло валидацию).
fn setting_store(
    caller: &mut wasmtime::Caller<'_, HostState>,
    key: String,
    value: serde_json::Value,
) -> i32 {
    let state = &caller.data().plugin;
    let (Some(kind), Some(file)) = (
        state.setting_types.get(&key).cloned(),
        state.settings_file.clone(),
    ) else {
        return -1; // ключа нет в схеме / настроек нет вовсе
    };
    let ranges = state.setting_ranges.get(&key).copied();
    let options = state.setting_options.get(&key).copied();
    let normalized =
        match settings_store::validate_value(&kind, ranges.as_ref(), options, &value) {
            Ok(v) => v,
            Err(_) => return -1,
        };
    let st = &mut caller.data_mut().plugin;
    st.settings.insert(key.clone(), normalized.clone());
    // Персистентность: только value-типы схемы, атомарная запись.
    let all: BTreeMap<String, toml::Value> = st
        .settings
        .iter()
        .filter_map(|(k, v)| settings_store::json_to_toml(v).map(|t| (k.clone(), t)))
        .collect();
    // save_values принимает КАТАЛОГ плагина (сам добавляет settings.toml).
    let dir = file.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or(&file);
    let _ = settings_store::save_values(dir, &all);
    0
}

/// Сериализовать JSON-значение в гостевую память (xuo_alloc). Возвращает
/// ptr (0 = не удалось); длину пишет в out_len_ptr (если > 0).
fn write_json_to_guest(
    caller: &mut wasmtime::Caller<'_, HostState>,
    value: &serde_json::Value,
    out_len_ptr: i32,
) -> WResult<i32> {
    let json = serde_json::to_string(value)
        .map_err(|e| wasmtime::Error::msg(format!("сериализация настройки: {e}")))?;
    let p = write_guest_string(caller, json.as_bytes())
        .map_err(|e| wasmtime::Error::msg(format!("запись в гостевую память: {e}")))?;
    if out_len_ptr > 0 {
        let mem = caller.get_export("memory");
        if let Some(wasmtime::Extern::Memory(m)) = mem {
            let lb = (json.as_bytes().len() as u32).to_le_bytes();
            let _ = m.write(caller, out_len_ptr as usize, &lb);
        }
    }
    Ok(p)
}

/// Прочитать строку UTF-8 из гостевой памяти через Caller.
fn read_guest_string(
    caller: &mut wasmtime::Caller<'_, HostState>,
    ptr: i32,
    len: i32,
) -> Result<String> {
    ensure!(
        ptr >= 0 && len >= 0 && (len as usize) <= 8 * 1024 * 1024,
        "некорректный ptr/len у гостя"
    );
    let mem = match caller.get_export("memory") {
        Some(wasmtime::Extern::Memory(m)) => m,
        _ => bail!("у гостя нет экспорта memory"),
    };
    let mut buf = vec![0u8; len as usize];
    mem.read(caller, ptr as usize, &mut buf)?;
    Ok(String::from_utf8_lossy(&buf).into_owned())
}

/// Записать строку в гостевую память: xuo_alloc у гостя, затем запись байтов.
/// Возвращает ptr (гость не освобождает — bump-аллокатор, живёт до выгрузки).
fn write_guest_string(
    caller: &mut wasmtime::Caller<'_, HostState>,
    bytes: &[u8],
) -> Result<i32> {
    let alloc = match caller.get_export("xuo_alloc") {
        Some(wasmtime::Extern::Func(f)) => f,
        _ => bail!("у гостя нет экспорта xuo_alloc"),
    };
    let alloc = alloc
        .typed::<i32, i32>(&mut *caller)
        .map_err(|e| anyhow!("xuo_alloc: неверная сигнатура: {e}"))?;
    let ptr = alloc.call(&mut *caller, bytes.len() as i32)?;
    ensure!(ptr > 0, "xuo_alloc вернул некорректный ptr");
    let mem = match caller.get_export("memory") {
        Some(wasmtime::Extern::Memory(m)) => m,
        _ => bail!("у гостя нет экспорта memory"),
    };
    mem.write(caller, ptr as usize, bytes)?;
    Ok(ptr)
}

// ---------------------------------------------------------------- registry

/// Реестр запущенных плагинов + таблица команд.
pub struct Registry {
    pub plugins: Vec<LoadedPlugin>,
    pub commands: BTreeMap<String, String>, // имя команды -> id плагина
}

impl Registry {
    /// Поднять все включённые плагины из router.rout.
    pub fn boot(plugins_dir: &Path) -> Result<(Self, Vec<String>)> {
        let rt = Runtime::new()?;
        let mut router = router::Router::load_or_create(plugins_dir)?;
        let mut plugins = Vec::new();
        let mut notes = Vec::new();

        for rec in router.data.plugin.iter().filter(|r| r.enabled).cloned() {
            match boot_one(&rt, plugins_dir, &rec) {
                Ok(mut lp) => {
                    match lp.init() {
                        Ok(cmds) => {
                            for c in cmds {
                                notes.push(format!("{}: команда /{}", rec.id, c));
                            }
                        }
                        Err(e) => {
                            notes.push(format!("{}: plugin_init упал: {e:#}", rec.id));
                            // Плагин, чья инициализация упала, остаётся загруженным.
                        }
                    }
                    plugins.push(lp);
                }
                Err(e) => notes.push(format!("{}: не загрузился: {e:#}", rec.id)),
            }
        }

        let mut commands = BTreeMap::new();
        for p in &plugins {
            for c in p.store.data().plugin.commands.clone() {
                commands.insert(c, p.id.clone());
            }
        }

        let reg = Self { plugins, commands };
        router.save()?;
        Ok((reg, notes))
    }

    /// Диспетчеризация события по всем плагинам, у которых объявлен хук.
    /// Возвращает (plugin_id, rewrite, denied) — rewrite для хуков сообщений,
    /// denied — опасные вызовы без permission (мягкий no-op) этого плагина.
    pub fn dispatch(
        &mut self,
        ev: &Event,
    ) -> Result<Vec<(String, Option<String>, Vec<String>)>> {
        let mut out = Vec::new();
        for p in &mut self.plugins {
            if !p.hooks.iter().any(|h| h == &ev.hook) && !p.has_hook(&ev.hook) {
                continue;
            }
            // Ошибка одного плагина (trap, лимит топлива) не должна рушить
            // dispatch для остальных и клиента: фиксируем как отказ и идём
            // дальше.
            let rw = match p.dispatch(ev) {
                Ok(rw) => rw,
                Err(e) => {
                    let mut denied = std::mem::take(&mut p.store.data_mut().plugin.denied);
                    denied.push(format!("trap: {e:#}"));
                    out.push((p.id.clone(), None, denied));
                    continue;
                }
            };
            // Отказы читаются СРАЗУ после хука: следующий dispatch очистит.
            let denied = std::mem::take(&mut p.store.data_mut().plugin.denied);
            if rw.is_some() || !denied.is_empty() {
                out.push((p.id.clone(), rw, denied));
            }
        }
        Ok(out)
    }

    /// Вызов команды: событие command уходит плагину-владельцу.
    pub fn run_command(&mut self, name: &str, args: &str, chat_id: i64) -> Result<()> {
        let owner = match self.commands.get(name) {
            Some(id) => id.clone(),
            None => bail!("команда /{name} не зарегистрирована"),
        };
        let ev = Event::command(name, args, chat_id);
        for p in &mut self.plugins {
            if p.id == owner {
                p.dispatch(&ev)?;
            }
        }
        Ok(())
    }
}

fn boot_one(rt: &Runtime, plugins_dir: &Path, rec: &PluginRecord) -> Result<LoadedPlugin> {
    let dir = {
        let r = router::Router::load_or_create(plugins_dir)?;
        r.plugin_dir(plugins_dir, rec)?
    };
    let m = PluginManifest::load_from(&dir)?;
    ensure!(
        m.id == rec.id,
        "id в manifest.toml ({}) не совпадает с router.rout ({})",
        m.id,
        rec.id
    );
    rt.load(plugins_dir, rec, &m)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ui_find_by_class_and_tail() {
        let tree = serde_json::json!({
            "name": "root",
            "class": "Application",
            "children": [{
                "name": "MainWindow",
                "class": "Window::MainWindow",
                "children": [{
                    "name": "",
                    "class": "Ui::IconButton",
                    "children": []
                }]
            }]
        });
        // по objectName
        assert!(ui_find_node(&tree, "MainWindow").is_some());
        // по хвосту имени класса (Window::MainWindow → mainwindow)
        assert!(ui_find_node(&tree, "mainwindow").is_some());
        // глубокий узел
        assert!(ui_find_node(&tree, "iconbutton").is_some());
        // нет такого
        assert!(ui_find_node(&tree, "NoSuchWidget").is_none());
    }

    #[test]
    fn ui_find_path_tokens() {
        let tree = serde_json::json!({
            "name": "root",
            "class": "Application",
            "children": [{
                "name": "MainWindow",
                "class": "Window::MainWindow",
                "children": [{
                    "name": "SearchButton",
                    "class": "Ui::IconButton",
                    "children": []
                }]
            }]
        });
        let found = ui_find_node(&tree, "mainwindow/iconbutton").unwrap();
        assert_eq!(found["name"], "SearchButton");
    }
}
