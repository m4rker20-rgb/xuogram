use anyhow::{anyhow, bail, ensure, Result};
use std::collections::BTreeMap;

use crate::{HostState, WResult};
use crate::settings_store;

/// Записать настройку: валидация по схеме + живое состояние + персистентность.
/// 0 = ок, -1 = отказ (ключа нет в схеме / значение не прошло валидацию).
pub fn setting_store(
    caller: &mut wasmtime::Caller<'_, HostState>,
    key: String,
    value: serde_json::Value,
) -> i32 {
    let state = &caller.data().plugin;
    let (Some(kind), Some(file)) = (
        state.setting_types.get(&key).cloned(),
        state.settings_file.clone(),
    ) else {
        return -1;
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
    let all: BTreeMap<String, toml::Value> = st
        .settings
        .iter()
        .filter_map(|(k, v)| settings_store::json_to_toml(v).map(|t| (k.clone(), t)))
        .collect();
    let dir = file.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or(&file);
    let _ = settings_store::save_values(dir, &all);
    0
}

/// Сериализовать JSON-значение в гостевую память (xuo_alloc).
pub fn write_json_to_guest(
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
pub fn read_guest_string(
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
pub fn write_guest_string(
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