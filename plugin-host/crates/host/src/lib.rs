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

pub mod events;
pub mod guard;
pub mod hostio;
pub mod plugin;
pub mod registry;
pub mod settings_store;
pub mod ui;

pub use events::{json_escape, Event};
pub use hostio::{read_guest_string, setting_store, write_guest_string, write_json_to_guest};
pub use plugin::{CALL_FUEL, HostState, LoadedPlugin, PluginRuntimeState, WResult, werr};
pub use registry::Registry;
pub use ui::{ui_find_node, value_as_f64};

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
