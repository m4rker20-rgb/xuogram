//! manifest.toml плагина xuoGram — парсинг, валидация, резолв entrypoint.
//!
//! Формат (пример):
//!
//! ```toml
//! id = "message-translator"
//! author = "автор"
//! name = "Переводчик сообщений"
//! version = "1.2.0"
//! icon = "🔑"          # id стикера/эмодзи
//!
//! platforms = ["android", "windows", "linux"]
//!
//! [permissions]
//! read_messages = true
//! network = true
//!
//! [targets.android]
//! entrypoint = "wasm/android/main.wash"
//! hooks = ["on_outgoing_message", "on_incoming_message", "add_chat_action"]
//!
//! [targets.windows]
//! entrypoint = "wasm/windows/main.wash"
//! hooks = ["on_outgoing_message", "register_command", "add_settings_page"]
//! ```

use anyhow::{bail, ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

/// Хуки, которые умеет хост текущей минимальной версии.
/// Остальные — ошибка при установке (плагин собран под более новый хост).
pub const KNOWN_HOOKS: &[&str] = &[
    "on_incoming_message",
    "on_outgoing_message",
    "on_message_edit",
    "on_message_delete",
    "on_chat_action",
    "add_chat_action",
    "register_command",
    "add_settings_page",
    // Универсальные хост-точки волны 1 (платежи/балансы/подарки):
    "payments.send", // deny-хук: ПЕРЕД оплатой; {"action":"deny"} отменяет
    "payments.paid", // notify: после успешной оплаты
    "balance.updated", // notify: изменился баланс звёзд/TON
    "gift.update", // notify: приход/обновление подарков (NotifyGiftUpdate)
    "gift.send", // ask-хук: ПЕРЕД отправкой подарка из каталога;
    // {"action":"local"} = локальная карточка без оплаты, {"action":"deny"}
    // = отменить отправку
    "balance.get", // ask-хук: какой баланс показывать в интерфейсе клиента;
    // {"action":"override","stars":N,"ton":M} = показывать значения плагина
    "ui.ready", // notify+edits: интерфейс клиента построен; в payload — снимок
    // дерева виджетов, плагин отвечает правками через xuo.ui_set
    "ui.changed", // как ui.ready — окно пересоздано, правки применить заново
];

pub const KNOWN_PLATFORMS: &[&str] = &["android", "windows", "linux", "macos"];

/// Fallback-имя точки входа, если у платформы нет своей секции.
pub const FALLBACK_ENTRYPOINT: &str = "main.wash";

/// Типы элементов декларативной схемы настроек плагина.
pub const KNOWN_SETTING_TYPES: &[&str] =
    &["switch", "text", "number", "select", "slider", "header", "divider"];

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct Permissions {
    #[serde(default)]
    pub read_messages: bool,
    #[serde(default)]
    pub network: bool,
    #[serde(default)]
    pub send_messages: bool,
    #[serde(default)]
    pub modify_messages: bool,
    /// Доступ к снимку дерева виджетов (payload хуков ui.ready/ui.changed).
    #[serde(default)]
    pub ui_read: bool,
    /// Правки интерфейса (xuo.ui_set / xuo.ui_invoke) из хуков ui.*.
    #[serde(default)]
    pub ui_write: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Target {
    pub entrypoint: Option<String>,
    #[serde(default)]
    pub hooks: Vec<String>,
}

/// Секция [settings] манифеста: элементы задаются как [[settings.item]].
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct SettingsSection {
    #[serde(default)]
    pub item: Vec<SettingItem>,
}

/// Один элемент декларативной схемы настроек плагина.
///
/// TOML (пример):
/// ```toml
/// [[settings.item]]
/// type = "switch"
/// id = "logs_enabled"
/// title = "Логировать действия"
/// default = true
/// ```
///
/// Значения хранятся в песочнице плагина (plugins/<id>/settings.toml) и
/// читаются гостем через импорты xuo.setting_get / xuo.setting_set.
/// UI строит ХОСТ (нативный вид настроек тг) — плагин ничего не рисует.
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct SettingItem {
    /// "switch" | "text" | "number" | "select" | "slider" | "header" | "divider"
    #[serde(rename = "type")]
    pub kind: String,
    /// Ключ значения (для header/divider не нужен).
    #[serde(default)]
    pub id: String,
    /// Заголовок строки (для divider игнорируется).
    #[serde(default)]
    pub title: String,
    /// Значение по умолчанию: bool | int | float | string (index для select).
    #[serde(default)]
    pub default: Option<toml::Value>,
    /// Границы для number/slider.
    #[serde(default)]
    pub min: Option<f64>,
    #[serde(default)]
    pub max: Option<f64>,
    /// Варианты для select (default = индекс варианта).
    #[serde(default)]
    pub options: Vec<String>,
}

impl SettingItem {
    /// Нужен ли элементу ключ значения (value-типы vs декоративные).
    pub fn is_value_type(&self) -> bool {
        matches!(
            self.kind.as_str(),
            "switch" | "text" | "number" | "select" | "slider"
        )
    }

    /// Значение по умолчанию как JSON (None = нет в схеме).
    pub fn default_json(&self) -> Option<serde_json::Value> {
        json_from_toml(self.default.as_ref()?)
    }
}

/// toml::Value -> serde_json::Value (даты TOML не поддерживаются в схеме).
pub fn json_from_toml(v: &toml::Value) -> Option<serde_json::Value> {
    Some(match v {
        toml::Value::Boolean(b) => serde_json::Value::Bool(*b),
        toml::Value::Integer(i) => serde_json::Value::from(*i),
        toml::Value::Float(f) => serde_json::Value::from(*f),
        toml::Value::String(s) => serde_json::Value::from(s.clone()),
        _ => return None,
    })
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PluginManifest {
    pub id: String,
    pub author: String,
    pub name: String,
    pub version: String,
    #[serde(default)]
    pub icon: Option<String>,
    /// Описание для карточки установки (клик по .moi в чате).
    #[serde(default)]
    pub description: Option<String>,
    #[serde(default)]
    pub platforms: Vec<String>,
    #[serde(default)]
    pub permissions: Permissions,
    #[serde(default)]
    pub settings: SettingsSection,
    #[serde(default)]
    pub targets: BTreeMap<String, Target>,
}

impl PluginManifest {
    /// Распарсить и провалидировать manifest.toml из байтов.
    pub fn parse(bytes: &[u8]) -> Result<Self> {
        let m: PluginManifest = toml::from_str(std::str::from_utf8(bytes).context("manifest.toml не utf-8")?)
            .context("битый manifest.toml")?;
        m.validate()?;
        Ok(m)
    }

    /// Прочитать manifest.toml из корня установленного плагина.
    pub fn load_from(dir: &Path) -> Result<Self> {
        let raw = std::fs::read(dir.join("manifest.toml"))
            .with_context(|| format!("нет manifest.toml в {}", dir.display()))?;
        Self::parse(&raw)
    }

    pub fn validate(&self) -> Result<()> {
        validate_id(&self.id)?;
        ensure!(!self.name.trim().is_empty(), "пустое name");
        ensure!(!self.version.trim().is_empty(), "пустое version");
        ensure!(!self.platforms.is_empty(), "platforms пуст — плагин нигде не работает");

        for p in &self.platforms {
            ensure!(
                KNOWN_PLATFORMS.contains(&p.as_str()),
                "неизвестная платформа {p} (известны: {KNOWN_PLATFORMS:?})"
            );
        }

        for (plat, target) in &self.targets {
            ensure!(
                KNOWN_PLATFORMS.contains(&plat.as_str()),
                "targets: неизвестная платформа {plat}"
            );
            for h in &target.hooks {
                ensure!(
                    KNOWN_HOOKS.contains(&h.as_str()),
                    "неизвестный хук \"{h}\" (известны: {KNOWN_HOOKS:?})"
                );
            }
        }

        validate_settings(&self.settings)?;
        Ok(())
    }

    /// Есть ли у плагина настраиваемые параметры (для UI — шестерёнка).
    pub fn has_settings(&self) -> bool {
        !self.settings.item.is_empty()
    }

    /// Схема настроек как JSON-массив для UI-конструктора хоста:
    /// [{"type","id","title","default","min","max","options"}].
    pub fn settings_json(&self) -> String {
        let arr: Vec<serde_json::Value> = self
            .settings
            .item
            .iter()
            .map(|it| {
                let mut o = serde_json::json!({
                    "type": it.kind,
                    "id": it.id,
                    "title": it.title,
                });
                if let Some(d) = it.default_json() {
                    o["default"] = d;
                }
                if let Some(m) = it.min {
                    o["min"] = serde_json::Value::from(m);
                }
                if let Some(m) = it.max {
                    o["max"] = serde_json::Value::from(m);
                }
                if !it.options.is_empty() {
                    o["options"] = serde_json::Value::from(it.options.clone());
                }
                o
            })
            .collect();
        serde_json::to_string(&arr).unwrap_or_else(|_| "[]".into())
    }

    /// Платформа текущего запуска хоста (compile-time).
    pub fn current_platform() -> &'static str {
        if cfg!(target_os = "windows") {
            "windows"
        } else if cfg!(target_os = "linux") {
            "linux"
        } else if cfg!(target_os = "macos") {
            "macos"
        } else {
            "unknown"
        }
    }

    /// Работает ли плагин на текущей платформе?
    pub fn supports_current_platform(&self) -> bool {
        self.platforms.iter().any(|p| p == Self::current_platform())
    }

    /// Точка входа для текущей платформы:
    /// 1) targets.<platform>.entrypoint, 2) фоллбек main.wash.
    /// Возвращает относительный POSIX-путь внутри папки плагина.
    pub fn entrypoint_for_current_platform(&self) -> Result<String> {
        let plat = Self::current_platform();
        if let Some(t) = self.targets.get(plat) {
            if let Some(ep) = &t.entrypoint {
                return Ok(ep.clone());
            }
        }
        Ok(FALLBACK_ENTRYPOINT.to_string())
    }

    /// Хуки активной платформы (секция targets, если есть).
    pub fn hooks_for_current_platform(&self) -> Vec<String> {
        let plat = Self::current_platform();
        if let Some(t) = self.targets.get(plat) {
            return t.hooks.clone();
        }
        // Нет секции — собираем хуки со всех секций (кроссплатформенный плагин
        // с одним main.wash может перечислять разные хуки под разные ОС).
        let mut v = Vec::new();
        for t in self.targets.values() {
            for h in &t.hooks {
                if !v.contains(h) {
                    v.push(h.clone());
                }
            }
        }
        v
    }

    /// Абсолютный путь entrypoint внутри dir + проверка, что он
    /// НЕ выходит за пределы dir (канонизация, guard выхода).
    pub fn resolve_entrypoint(&self, dir: &Path) -> Result<PathBuf> {
        let rel = self.entrypoint_for_current_platform()?;
        // Запрещаем трюки с "..", ":", backslash ещё на уровне пути манифеста.
        crate::path_safety::validate_relative(&rel)?;
        let p = dir.join(&rel);
        let canon_dir = dir.canonicalize().context("папка плагина не существует")?;
        let canon = p
            .canonicalize()
            .with_context(|| format!("entrypoint {rel} не найден в {}", dir.display()))?;
        ensure!(canon.starts_with(&canon_dir), "entrypoint {rel} выходит за пределы папки плагина");
        Ok(canon)
    }
}

/// Валидация декларативной схемы настроек: типы, ключи, диапазоны.
fn validate_settings(s: &SettingsSection) -> Result<()> {
    let mut seen = BTreeSet::new();
    for it in &s.item {
        ensure!(
            KNOWN_SETTING_TYPES.contains(&it.kind.as_str()),
            "settings: неизвестный type \"{}\" (известны: {KNOWN_SETTING_TYPES:?})",
            it.kind
        );
        if !it.is_value_type() {
            continue; // header/divider — только title
        }
        ensure!(!it.id.is_empty(), "settings: пустой id у {}", it.kind);
        ensure!(
            it.id
                .chars()
                .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_'),
            "settings: id \"{}\" должен быть [a-z0-9_]",
            it.id
        );
        ensure!(seen.insert(it.id.clone()), "settings: дубликат id {}", it.id);
        ensure!(
            !it.title.trim().is_empty(),
            "settings: пустой title у {}",
            it.id
        );

        match it.kind.as_str() {
            "switch" => match &it.default {
                None => {}
                Some(toml::Value::Boolean(_)) => {}
                Some(_) => bail!("settings: default у switch {} должен быть bool", it.id),
            },
            "text" => match &it.default {
                None => {}
                Some(toml::Value::String(_)) => {}
                Some(_) => bail!("settings: default у text {} должен быть строкой", it.id),
            },
            "number" | "slider" => {
                let d = match &it.default {
                    None => None,
                    Some(toml::Value::Integer(i)) => Some(*i as f64),
                    Some(toml::Value::Float(f)) => Some(*f),
                    Some(_) => bail!("settings: default у {} {} должен быть числом", it.kind, it.id),
                };
                if let (Some(min), Some(max)) = (it.min, it.max) {
                    ensure!(min < max, "settings: min>=max у {}", it.id);
                }
                for b in [it.min, it.max] {
                    if let (Some(v), Some(min), Some(max)) = (b, it.min, it.max) {
                        ensure!(
                            v >= min && v <= max,
                            "settings: граница вне [min,max] у {}",
                            it.id
                        );
                    }
                }
                if let (Some(v), Some(min), Some(max)) = (d, it.min, it.max) {
                    ensure!(v >= min && v <= max, "settings: default вне диапазона у {}", it.id);
                }
            }
            "select" => {
                ensure!(
                    !it.options.is_empty(),
                    "settings: пустой options у select {}",
                    it.id
                );
                match &it.default {
                    None => {}
                    Some(toml::Value::Integer(i)) => ensure!(
                        (0..it.options.len() as i64).contains(i),
                        "settings: default-индекс вне options у {}",
                        it.id
                    ),
                    Some(_) => bail!("settings: default у select {} должен быть индексом", it.id),
                }
            }
            _ => unreachable!(),
        }
    }
    Ok(())
}

/// id обязан быть безопасным именем папки: [a-z0-9][a-z0-9_-]{1,63}
pub fn validate_id(id: &str) -> Result<()> {    let b = id.as_bytes();
    ensure!(
        (2..=64).contains(&b.len()),
        "id длиной {len}, требуется 2..=64",
        len = b.len()
    );
    let first = b[0];
    ensure!(
        first.is_ascii_lowercase() || first.is_ascii_digit(),
        "id должен начинаться с [a-z0-9]: {id}"
    );
    for &c in &b[1..] {
        ensure!(
            c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-' || c == b'_',
            "id содержит недопустимый символ: {id}"
        );
    }
    Ok(())
}

/// Проверка структуры пути внутри манифеста (entrypoint и т.п.).
pub mod path_safety {
    use super::*;

    /// Относительный POSIX-путь без выхода наверх, абсолютных путей,
    /// backslash, диска/ADS.
    pub fn validate_relative(path: &str) -> Result<()> {
        ensure!(!path.is_empty(), "пустой путь");
        ensure!(!path.starts_with('/') && !path.starts_with('\\'), "абсолютный путь: {path}");
        ensure!(!path.contains(':'), "диск/поток в пути: {path}");
        for part in path.split(['/', '\\']) {
            ensure!(part != "..", "выход за корень: {path}");
            ensure!(!part.is_empty(), "пустая секция пути: {path}");
        }
        Ok(())
    }
}
