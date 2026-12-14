//! `router.rout` — реестр плагинов xuoGram.
//!
//! Лежит в корне папки `plugins/`. Формат — TOML:
//!
//! ```toml
//! # xuoGram plugin router. Не редактируйте вручную без нужды.
//! [[plugin]]
//! id = "message-translator"
//! path = "message-translator"     # относительный путь от plugins/
//! enabled = true
//! version = "1.2.0"
//! hooks = ["on_outgoing_message", "register_command"]
//! permissions = { read_messages = true, network = true }
//! ```

use anyhow::{bail, ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::io::Write;
use std::path::{Path, PathBuf};

pub const ROUTER_FILE: &str = "router.rout";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PluginRecord {
    pub id: String,
    /// Путь папки плагина относительно plugins/ (обычно = id).
    pub path: String,
    pub enabled: bool,
    pub version: String,
    #[serde(default)]
    pub hooks: Vec<String>,
    // xuoGram: permissions ХРАНЯТСЯ В САМОМ ПЛАГИНЕ (manifest.toml) и
    // читаются хостом при каждом boot — их нельзя «подправить» в реестре.
    // router.rout хранит только состояние (вкл/выкл).
}

/// Плоская копия разрешений для router.rout (TOML inline table).
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct PermissionsRow {
    #[serde(default)]
    pub read_messages: bool,
    #[serde(default)]
    pub network: bool,
    #[serde(default)]
    pub send_messages: bool,
    #[serde(default)]
    pub modify_messages: bool,
}

#[derive(Debug, Default, Serialize, Deserialize)]
pub struct RouterFile {
    #[serde(default)]
    pub plugin: Vec<PluginRecord>,
}

pub struct Router {
    /// Путь к файлу router.rout (обычно plugins/router.rout).
    pub file: PathBuf,
    pub data: RouterFile,
}

impl Router {
    /// Загрузить router.rout из plugins_dir. Если файла нет — пустой роутер.
    pub fn load_or_create(plugins_dir: &Path) -> Result<Self> {
        std::fs::create_dir_all(plugins_dir)?;
        let file = plugins_dir.join(ROUTER_FILE);
        let data = if file.exists() {
            let raw = std::fs::read_to_string(&file).context("чтение router.rout")?;
            toml::from_str(&raw).context("битый router.rout")?
        } else {
            RouterFile::default()
        };
        Ok(Self { file, data })
    }

    /// Сохранить router.rout (атомарно: tmp + rename).
    pub fn save(&self) -> Result<()> {
        let body = format!(
            "# xuoGram plugin router — пути и состояние плагинов (вкл/выкл).\n# Генерируется plugin-host, ручные правки будут перезаписаны.\n\n{}",
            toml::to_string_pretty(&self.data).context("сериализация router.rout")?
        );
        let tmp = self.file.with_extension("rout.tmp");
        {
            let mut f = std::fs::File::create(&tmp).context("создание tmp router.rout")?;
            f.write_all(body.as_bytes())?;
            f.sync_all()?;
        }
        std::fs::rename(&tmp, &self.file).context("замена router.rout")?;
        Ok(())
    }

    /// Папка конкретного плагина (plugins_dir/<path>) с проверкой выхода.
    pub fn plugin_dir(&self, plugins_dir: &Path, rec: &PluginRecord) -> Result<PathBuf> {
        manifest::path_safety::validate_relative(&rec.path)?;
        let dir = plugins_dir.join(&rec.path);
        let canon = dir.canonicalize().context(format!("нет папки плагина {}", rec.id))?;
        let canon_root = plugins_dir.canonicalize()?;
        ensure!(canon.starts_with(&canon_root), "плагин {} вне plugins/: {}", rec.id, canon.display());
        Ok(canon)
    }

    pub fn get(&self, id: &str) -> Option<&PluginRecord> {
        self.data.plugin.iter().find(|p| p.id == id)
    }

    pub fn get_mut(&mut self, id: &str) -> Option<&mut PluginRecord> {
        self.data.plugin.iter_mut().find(|p| p.id == id)
    }

    /// Добавить/заменить запись. id уникален — повторная установка
    /// перезаписывает строку (путь, версию, хуки, права).
    pub fn upsert(&mut self, rec: PluginRecord) {
        match self.get_mut(&rec.id) {
            Some(old) => *old = rec,
            None => self.data.plugin.push(rec),
        }
    }

    pub fn remove(&mut self, id: &str) -> Result<()> {
        let before = self.data.plugin.len();
        self.data.plugin.retain(|p| p.id != id);
        if self.data.plugin.len() == before {
            bail!("плагин {id} не найден в router.rout");
        }
        Ok(())
    }

    pub fn set_enabled(&mut self, id: &str, enabled: bool) -> Result<()> {
        match self.get_mut(id) {
            Some(r) => {
                r.enabled = enabled;
                Ok(())
            }
            None => bail!("плагин {id} не найден в router.rout"),
        }
    }
}
