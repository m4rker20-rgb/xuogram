//! settings_store — значения настроек плагина в его песочнице.
//!
//! Файл plugins/<id>/settings.toml:
//! ```toml
//! logs_enabled = true
//! prefix = "Ответ:"
//! delay_ms = 100
//! mode = 1
//! volume = 50.0
//! ```
//!
//! Гость читает/пишет через импорты xuo.setting_get / xuo.setting_set,
//! UI хоста (C++) — через bridge xuo_settings_values_json / xuo_settings_set.
//! Значения merged: сохранённые поверх default из манифеста. Всё это —
//! часть песочницы плагина (полный RW-доступ только к его папке).

use anyhow::{bail, ensure, Context, Result};
use manifest::{json_from_toml, SettingItem};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

/// Имя файла значений в папке плагина.
pub const FILE_NAME: &str = "settings.toml";

/// Обёртка для (де)сериализации плоской карты key = value.
#[derive(Default, serde::Serialize, serde::Deserialize)]
struct SettingsFile {
    #[serde(flatten)]
    values: BTreeMap<String, toml::Value>,
}

/// Путь к settings.toml плагина.
pub fn file_path(plugin_dir: &Path) -> PathBuf {
    plugin_dir.join(FILE_NAME)
}

/// Прочитать сохранённые значения (пустая карта, если файла нет / битый).
pub fn load_values(plugin_dir: &Path) -> BTreeMap<String, toml::Value> {
    let path = file_path(plugin_dir);
    let Ok(raw) = std::fs::read_to_string(&path) else {
        return BTreeMap::new();
    };
    match toml::from_str::<SettingsFile>(&raw) {
        Ok(f) => f.values,
        Err(_) => BTreeMap::new(), // битый файл = default'ы (fail-open)
    }
}

/// Сохранить значения (атомарно: tmp + rename). Только value-типы схемы.
pub fn save_values(plugin_dir: &Path, values: &BTreeMap<String, toml::Value>) -> Result<()> {
    let body = toml::to_string(&SettingsFile {
        values: values.clone(),
    })
    .context("сериализация settings.toml")?;
    let path = file_path(plugin_dir);
    let tmp = path.with_extension("toml.tmp");
    {
        let mut f = std::fs::File::create(&tmp).context("создание tmp settings.toml")?;
        use std::io::Write;
        f.write_all(body.as_bytes())?;
        f.sync_all()?;
    }
    std::fs::rename(&tmp, &path).context("замена settings.toml")?;
    Ok(())
}

/// Merged-состояние для гостя: default из схемы поверх сохранённых значений.
/// Возвращает (values, types, ranges, options) для PluginRuntimeState.
#[allow(clippy::type_complexity)]
pub fn merged_state(
    plugin_dir: &Path,
    schema: &[SettingItem],
) -> (
    BTreeMap<String, serde_json::Value>,
    BTreeMap<String, String>,
    BTreeMap<String, (f64, f64)>,
    BTreeMap<String, usize>,
) {
    let saved = load_values(plugin_dir);
    let mut values = BTreeMap::new();
    let mut types = BTreeMap::new();
    let mut ranges = BTreeMap::new();
    let mut options = BTreeMap::new();
    for it in schema {
        if !it.is_value_type() {
            continue;
        }
        types.insert(it.id.clone(), it.kind.clone());
        if let (Some(min), Some(max)) = (it.min, it.max) {
            ranges.insert(it.id.clone(), (min, max));
        }
        if it.kind == "select" {
            options.insert(it.id.clone(), it.options.len());
        }
        let v = saved
            .get(&it.id)
            .and_then(json_from_toml)
            .or_else(|| it.default_json())
            .unwrap_or(serde_json::Value::Null);
        values.insert(it.id.clone(), v);
    }
    (values, types, ranges, options)
}

/// Сохранить JSON-карту значений (конвертация в TOML внутри).
pub fn save_json_values(
    plugin_dir: &Path,
    values: &BTreeMap<String, serde_json::Value>,
) -> Result<()> {
    let all: BTreeMap<String, toml::Value> = values
        .iter()
        .filter_map(|(k, v)| json_to_toml(v).map(|t| (k.clone(), t)))
        .collect();
    save_values(plugin_dir, &all)
}

/// Значение как toml::Value (для settings.toml).
pub fn json_to_toml(v: &serde_json::Value) -> Option<toml::Value> {
    Some(match v {
        serde_json::Value::Bool(b) => toml::Value::Boolean(*b),
        serde_json::Value::Number(n) => {
            if let Some(i) = n.as_i64() {
                toml::Value::Integer(i)
            } else {
                toml::Value::Float(n.as_f64()?)
            }
        }
        serde_json::Value::String(s) => toml::Value::String(s.clone()),
        _ => return None,
    })
}

/// Валидация значения по схеме: тип, диапазон, границы select.
/// Возвращает нормализованное значение (числа number/slider приводятся).
pub fn validate_value(
    kind: &str,
    ranges: Option<&(f64, f64)>,
    options_len: Option<usize>,
    v: &serde_json::Value,
) -> Result<serde_json::Value> {
    match kind {
        "switch" => {
            ensure!(v.is_boolean(), "switch: ожидался bool");
            Ok(v.clone())
        }
        "text" => {
            ensure!(v.is_string(), "text: ожидалась строка");
            ensure!(
                v.as_str().unwrap().len() <= 16 * 1024,
                "text: слишком длинная строка"
            );
            Ok(v.clone())
        }
        "number" | "slider" => {
            let f = match v {
                serde_json::Value::Number(n) => n.as_f64(),
                _ => None,
            };
            let mut f = f.context("number/slider: ожидалось число")?;
            if let Some((min, max)) = ranges {
                f = f.clamp(*min, *max);
            }
            // Целые числа сохраняем целыми, чтобы TOML не плодил float.
            if f.fract() == 0.0 && f.abs() < 9e15 {
                Ok(serde_json::Value::from(f as i64))
            } else {
                Ok(serde_json::Value::from(f))
            }
        }
        "select" => {
            let i = match v {
                serde_json::Value::Number(n) => n.as_i64(),
                _ => None,
            };
            let i = i.context("select: ожидался индекс")?;
            ensure!(
                (0..options_len.unwrap_or(0) as i64).contains(&i),
                "select: индекс вне options"
            );
            Ok(serde_json::Value::from(i))
        }
        other => bail!("неизвестный тип настройки {other}"),
    }
}
