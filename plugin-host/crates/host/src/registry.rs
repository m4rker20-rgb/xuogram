use anyhow::{bail, ensure, Context, Result};
use manifest::PluginManifest;
use router::PluginRecord;
use std::collections::BTreeMap;
use std::path::Path;

use crate::events::Event;
use crate::plugin::LoadedPlugin;
use crate::Runtime;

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
    pub fn dispatch(
        &mut self,
        ev: &Event,
    ) -> Result<Vec<(String, Option<String>, Vec<String>)>> {
        let mut out = Vec::new();
        for p in &mut self.plugins {
            if !p.hooks.iter().any(|h| h == &ev.hook) && !p.has_hook(&ev.hook) {
                continue;
            }
            let rw = match p.dispatch(ev) {
                Ok(rw) => rw,
                Err(e) => {
                    let mut denied = std::mem::take(&mut p.store.data_mut().plugin.denied);
                    denied.push(format!("trap: {e:#}"));
                    out.push((p.id.clone(), None, denied));
                    continue;
                }
            };
            let denied = std::mem::take(&mut p.store.data_mut().plugin.denied);
            if rw.is_some() || !denied.is_empty() {
                out.push((p.id.clone(), rw, denied));
            }
        }
        Ok(out)
    }

    /// Точечно применить включение/выключение плагина без перезагрузки
    /// остальных плагинов (router.rout к этому моменту уже обновлён).
    pub fn apply_enabled(
        &mut self,
        plugins_dir: &Path,
        id: &str,
        enabled: bool,
    ) -> Result<Vec<String>> {
        if !enabled {
            self.plugins.retain(|p| p.id != id);
            self.commands.retain(|_, owner| owner != id);
            return Ok(Vec::new());
        }
        if self.plugins.iter().any(|p| p.id == id) {
            return Ok(Vec::new());
        }
        let router = router::Router::load_or_create(plugins_dir)?;
        let rec = router
            .data
            .plugin
            .iter()
            .find(|r| r.id == id)
            .cloned()
            .with_context(|| format!("плагин {id} не найден в router.rout"))?;
        let rt = Runtime::new()?;
        let mut lp = boot_one(&rt, plugins_dir, &rec)?;
        let mut notes = Vec::new();
        if let Err(e) = lp.init() {
            notes.push(format!("{}: plugin_init упал: {e:#}", rec.id));
        }
        for c in lp.store.data().plugin.commands.clone() {
            self.commands.insert(c, lp.id.clone());
        }
        self.plugins.push(lp);
        Ok(notes)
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