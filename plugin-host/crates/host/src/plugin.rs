use anyhow::{anyhow, bail, Context, Result};
use std::collections::BTreeMap;
use std::path::PathBuf;
use wasmtime::Store;
use wasmtime_wasi::p1::WasiP1Ctx;

use crate::events::Event;

/// Данные Store'а конкретного плагина.
pub struct HostState {
    pub wasi: WasiP1Ctx,
    pub plugin: PluginRuntimeState,
}

/// То, что плагин «накопил» за время вызова хука.
#[derive(Default)]
pub struct PluginRuntimeState {
    pub id: String,
    pub rewrite: Option<String>,
    pub can_rewrite: bool,
    pub ui_write_allowed: bool,
    pub ui_read_allowed: bool,
    pub commands: Vec<String>,
    pub send_messages_allowed: bool,
    pub network_allowed: bool,
    pub denied: Vec<String>,
    pub settings: BTreeMap<String, serde_json::Value>,
    pub setting_types: BTreeMap<String, String>,
    pub setting_ranges: BTreeMap<String, (f64, f64)>,
    pub setting_options: BTreeMap<String, usize>,
    pub settings_file: Option<PathBuf>,
    pub payload: serde_json::Value,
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
pub type WResult<T> = std::result::Result<T, wasmtime::Error>;

/// anyhow::Error -> wasmtime::Error для host-функций.
pub fn werr(e: anyhow::Error) -> wasmtime::Error {
    wasmtime::Error::from_anyhow(e)
}

/// Топливо (fuel) на один вызов плагина.
pub const CALL_FUEL: u64 = 20_000_000;

impl LoadedPlugin {
    fn memory(&mut self) -> Result<wasmtime::Memory> {
        let mem = self.instance.get_export(&mut self.store, "memory")
            .context("у плагина нет экспорта memory")?;
        match mem {
            wasmtime::Extern::Memory(m) => Ok(m),
            _ => bail!("export memory не является памятью"),
        }
    }

    /// Вызвать plugin_init(), если экспортирован. Возвращает зарегистрированные команды.
    pub fn init(&mut self) -> Result<Vec<String>> {
        if let Ok(f) = self.instance.get_typed_func::<(), ()>(&mut self.store, "plugin_init") {
            let _ = self.store.set_fuel(CALL_FUEL);
            f.call(&mut self.store, ())?;
        }
        Ok(self.store.data().plugin.commands.clone())
    }

    /// Имя экспорта для хука: `hook_<имя>` либо запасной вариант с `_`.
    fn hook_export_name(&mut self, hook: &str) -> Option<String> {
        let direct = format!("hook_{hook}");
        if self.instance.get_export(&mut self.store, &direct).is_some() {
            return Some(direct);
        }
        let normalized = format!("hook_{}", hook.replace('.', "_"));
        if normalized != direct && self.instance.get_export(&mut self.store, &normalized).is_some() {
            return Some(normalized);
        }
        None
    }

    /// Есть ли у гостя экспорт хука?
    pub fn has_hook(&mut self, hook: &str) -> bool {
        self.hook_export_name(hook).is_some()
    }

    /// Диспетчеризация события.
    pub fn dispatch(&mut self, ev: &Event) -> Result<Option<String>> {
        let Some(export) = self.hook_export_name(&ev.hook) else {
            return Ok(None);
        };
        let func = match self.instance.get_typed_func::<(i32, i32), ()>(&mut self.store, &export) {
            Ok(f) => f,
            Err(_) => return Ok(None),
        };
        let _ = self.store.set_fuel(CALL_FUEL);

        let bytes = ev.json.as_bytes();
        self.store.data_mut().plugin.payload = serde_json::from_str(&ev.json).unwrap_or(serde_json::Value::Null);
        let alloc = self.instance.get_typed_func::<i32, i32>(&mut self.store, "xuo_alloc")
            .map_err(|e| anyhow!("у плагина нет экспорта xuo_alloc: {e}"))?;
        let ptr = alloc.call(&mut self.store, bytes.len() as i32)
            .map_err(|e| anyhow!("xuo_alloc упал: {e}"))?;
        self.memory()?.write(&mut self.store, ptr as usize, bytes)?;

        self.store.data_mut().plugin.rewrite = None;
        self.store.data_mut().plugin.denied.clear();
        self.store.data_mut().plugin.ui_edits.clear();
        self.store.data_mut().plugin.ui_write_allowed = matches!(ev.hook.as_str(), "ui.ready" | "ui.changed") && self.permissions.ui_write;
        self.store.data_mut().plugin.ui_read_allowed = self.permissions.ui_read;
        self.store.data_mut().plugin.can_rewrite = matches!(ev.hook.as_str(), "gift.send" | "payments.send" | "balance.get") ||
            (matches!(ev.hook.as_str(), "on_outgoing_message" | "on_incoming_message" | "on_message_edit") && self.permissions.modify_messages);

        func.call(&mut self.store, (ptr, bytes.len() as i32))?;
        let mut rewrite = self.store.data_mut().plugin.rewrite.take();
        if matches!(ev.hook.as_str(), "ui.ready" | "ui.changed") && rewrite.is_none() {
            let edits = self.store.data().plugin.ui_edits.clone();
            if !edits.is_empty() {
                rewrite = Some(serde_json::to_string(&serde_json::json!({
                    "plugin": self.id,
                    "ui_edits": edits
                })).unwrap_or_default());
            }
        }
        Ok(rewrite)
    }
}