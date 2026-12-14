//! CLI plugin-host — установка, включение/выключение, листинг и прогон плагинов.

use anyhow::{bail, ensure, Context, Result};
use manifest::PluginManifest;
use moi::MoiArchive;
use router::{PluginRecord, Router, ROUTER_FILE};
use std::path::{Path, PathBuf};

fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        print_help();
        return Ok(());
    }

    // Глобальные флаги
    let mut plugins_dir = PathBuf::from("plugins");
    let mut plugins_dir_set = false;
    let mut rest = Vec::new();
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--plugins-dir" => {
                i += 1;
                plugins_dir = PathBuf::from(args.get(i).context("--plugins-dir требует путь")?);
                plugins_dir_set = true;
            }
            a => rest.push(a.to_string()),
        }
        i += 1;
    }
    let cmd = rest.first().map(String::as_str).unwrap_or("");
    let cmd_args = &rest[1.min(rest.len())..];

    match cmd {
        "pack" => {
            ensure!(cmd_args.len() == 2, "pack <dir> <out.moi>");
            moi::cli::pack(Path::new(&cmd_args[0]), Path::new(&cmd_args[1]))?;
        }
        "unpack" => {
            ensure!(cmd_args.len() == 2, "unpack <in.moi> <dest>");
            moi::cli::unpack(Path::new(&cmd_args[0]), Path::new(&cmd_args[1]))?;
        }
        "install" => {
            let mut enable = false;
            for a in &cmd_args[1..] {
                if a == "--enable" {
                    enable = true;
                }
            }
            install(&plugins_dir, Path::new(&cmd_args[0]), enable)?;
        }
        "uninstall" => {
            ensure!(!cmd_args.is_empty(), "uninstall <id>");
            uninstall(&plugins_dir, &cmd_args[0])?;
        }
        "enable" => {
            ensure!(!cmd_args.is_empty(), "enable <id>");
            toggle(&plugins_dir, &cmd_args[0], true)?;
        }
        "disable" => {
            ensure!(!cmd_args.is_empty(), "disable <id>");
            toggle(&plugins_dir, &cmd_args[0], false)?;
        }
        "list" => list(&plugins_dir)?,
        "run" => run(&plugins_dir)?,
        "calc" => {
            // calc [--raw] <слова...> — прогон плагина Calculator: pack+install
            // во временный каталог, boot, dispatch, печать rewrite.
            // Без --raw текст события: ".calc <слова>"; с --raw текст идёт
            // как есть (проверка, что не-.calc текст не рерайтится).
            let (raw, words) = match cmd_args.first().map(String::as_str) {
                Some("--raw") => (true, &cmd_args[1..]),
                _ => (false, cmd_args),
            };
            let text = words.join(" ");
            ensure!(!text.trim().is_empty(), "calc [--raw] <текст>, например: calc 2 + 2");
            let dir = if plugins_dir_set {
                plugins_dir
            } else {
                xuogram_root().join("tmp-calc-plugins")
            };
            calc_test(&dir, &text, raw)?;
        }
        "cfg" => {
            // cfg [--set key=value] [text] — тест Settings Demo: pack+install,
            // boot (значения из default), dispatch .cfg, при --set — запись
            // settings.toml, повторный boot, dispatch (новое значение).
            let mut set_kv: Option<(String, String)> = None;
            let mut words = Vec::new();
            let mut i = 0;
            while i < cmd_args.len() {
                if cmd_args[i] == "--set" {
                    i += 1;
                    let kv = cmd_args.get(i).context("--set требует key=value")?;
                    let (k, v) = kv.split_once('=').context("--set формат key=value")?;
                    set_kv = Some((k.to_string(), v.to_string()));
                } else {
                    words.push(cmd_args[i].clone());
                }
                i += 1;
            }
            let text = if words.is_empty() {
                ".cfg".to_string()
            } else {
                words.join(" ")
            };
            let dir = if plugins_dir_set {
                plugins_dir
            } else {
                xuogram_root().join("tmp-calc-plugins")
            };
            settings_test(&dir, text, set_kv)?;
        }
        "echo" => {
            // echo [--set key=value] <text> — тест Echo Reply: dispatch
            // ".echo <text>"; при --set запись настройки и второй boot.
            let mut set_kv: Option<(String, String)> = None;
            let mut words = Vec::new();
            let mut i = 0;
            while i < cmd_args.len() {
                if cmd_args[i] == "--set" {
                    i += 1;
                    let kv = cmd_args.get(i).context("--set требует key=value")?;
                    let (k, v) = kv.split_once('=').context("--set формат key=value")?;
                    set_kv = Some((k.to_string(), v.to_string()));
                } else {
                    words.push(cmd_args[i].clone());
                }
                i += 1;
            }
            let text = if words.is_empty() {
                ".echo привет".to_string()
            } else {
                let joined = words.join(" ");
                // Текст-команда передаётся как есть (.photo/…/произвольный);
                // без ведущей точки считаем это телом .echo.
                if joined.starts_with('.') {
                    joined
                } else {
                    format!(".echo {joined}")
                }
            };            let dir = if plugins_dir_set {
                plugins_dir
            } else {
                xuogram_root().join("tmp-calc-plugins")
            };
            echo_test(&dir, text, set_kv)?;
        }
        "gift" => {
            // gift [--set key=value] [звёзды] — тест Gift Test: dispatch
            // ".gift <звёзды>" и хост-точку gift.send; при --set второй boot.
            let mut set_kv: Option<(String, String)> = None;
            let mut words = Vec::new();
            let mut i = 0;
            while i < cmd_args.len() {
                if cmd_args[i] == "--set" {
                    i += 1;
                    let kv = cmd_args.get(i).context("--set требует key=value")?;
                    let (k, v) = kv.split_once('=').context("--set формат key=value")?;
                    set_kv = Some((k.to_string(), v.to_string()));
                } else {
                    words.push(cmd_args[i].clone());
                }
                i += 1;
            }
            let text = if words.is_empty() {
                "15".to_string()
            } else {
                words.join(" ")
            };
            let dir = if plugins_dir_set {
                plugins_dir
            } else {
                xuogram_root().join("tmp-calc-plugins")
            };
            gift_test(&dir, text, set_kv)?;
        }
        "ui" => {
            // ui [имя-примера] [--set key=value] — тест UI-плагина
            // (по умолчанию ui-play): dispatch ui.ready/ui.changed с деревом
            // виджетов; при --set второй boot.
            let mut set_kv: Option<(String, String)> = None;
            let mut name = "ui-play".to_string();
            let mut i = 0;
            while i < cmd_args.len() {
                if cmd_args[i] == "--set" {
                    i += 1;
                    let kv = cmd_args.get(i).context("--set требует key=value")?;
                    let (k, v) = kv.split_once('=').context("--set формат key=value")?;
                    set_kv = Some((k.to_string(), v.to_string()));
                } else {
                    // позиционный аргумент — имя примера (ui-play/overlay/…)
                    name = cmd_args[i].clone();
                }
                i += 1;
            }
            let dir = if plugins_dir_set {
                plugins_dir
            } else {
                xuogram_root().join("tmp-calc-plugins")
            };
            ui_test(&dir, &name, set_kv)?;
        }
        "help" | "--help" | "-h" => print_help(),
        other => {
            print_help();
            bail!("неизвестная команда: {other}");
        }
    }
    Ok(())
}

fn print_help() {
    println!(
        "xuoGram plugin-host

USAGE:
  plugin-host [--plugins-dir <dir>] <command> [args]

COMMANDS:
  pack <dir> <out.moi>          собрать .moi из папки плагина
  unpack <in.moi> <dest>        распаковать .moi
  install <file.moi> [--enable] установить плагин в plugins/<id>/
  uninstall <id>                удалить плагин и запись в router.rout
  enable <id> | disable <id>    вкл/выкл в router.rout
  list                          показать router.rout
  run                           поднять включённые плагины и прогнать демо-события
  calc [--raw] <text>           тест Calculator: pack+install во временный
                                каталог, boot, dispatch (без --raw текст
                                получает префикс .calc; пример: calc 10 / 4)
  cfg [--set k=v] [text]        тест Settings Demo: default'ы -> dispatch .cfg,
                                при --set запись settings.toml и второй boot
  echo [--set k=v] [text]       тест Echo Reply: dispatch .echo <text>,
                                настройки (enabled/prefix/case_mode) меняют
                                rewrite; при --set второй boot
  gift [--set k=v] [звёзды]     тест Gift Test: dispatch «.gift <звёзды>» и
                                хост-точку gift.send (подарок, NFT за звёзды
                                и за TON); списание виртуального баланса,
                                пример: gift --set balance_stars=50
  ui [--set k=v]                тест UI Play: dispatch ui.ready/ui.changed с
                                деревом виджетов; плагин ищет узел и отвечает
                                правками ui_edits, пример:
                                ui --set move_x=200

Песочница: плагин видит ФС только внутри plugins/<id>/, сеть — только при
permission network, импорты строго валидируются. Guard: zig-guard (XUOGRAM_ZIG_GUARD)."
    );
}

// ---------------------------------------------------------------- install

fn install(plugins_dir: &Path, moi_file: &Path, enable: bool) -> Result<()> {
    ensure!(moi_file.exists(), "нет файла {}", moi_file.display());
    let raw = std::fs::read(moi_file).context("чтение .moi")?;
    let arch = MoiArchive::parse(&raw).context("это не валидный .moi архив")?;

    // 1. manifest.toml должен быть внутри архива
    let manifest_entry = arch
        .entries
        .iter()
        .find(|e| e.path == "manifest.toml")
        .context("в .moi нет manifest.toml")?;
    let manifest = PluginManifest::parse(&manifest_entry.content)?;
    println!("плагин: {} v{} (id={})", manifest.name, manifest.version, manifest.id);

    // 2. платформенная совместимость
    ensure!(
        manifest.supports_current_platform(),
        "плагин не поддерживает платформу \"{}\" (platforms: {:?})",
        PluginManifest::current_platform(),
        manifest.platforms
    );

    // 3. главный файл: entrypoint платформы либо корневой main.wash
    let ep_rel = manifest.entrypoint_for_current_platform()?;
    let ep_entry = arch
        .entries
        .iter()
        .find(|e| e.path == ep_rel)
        .with_context(|| format!("в .moi нет главного файла {ep_rel}"))?;
    ensure!(
        is_wasm_like(&ep_entry.content),
        "главный файл {ep_rel} не похож на wasm/wat (main.wash)"
    );

    // 4. распаковка строго в plugins/<id>/ (старая установка заменяется)
    let plugin_dir = plugins_dir.join(&manifest.id);
    if plugin_dir.exists() {
        std::fs::remove_dir_all(&plugin_dir).context("не удалось удалить старую версию")?;
    }
    std::fs::create_dir_all(&plugin_dir)?;
    arch.unpack_into(&plugin_dir)?;

    // 5. повторная проверка на диске: entrypoint существует и внутри plugins/<id>/
    let ep_abs = manifest.resolve_entrypoint(&plugin_dir)?;
    zig_guard_check(plugins_dir, &ep_abs)?;

    // 6. регистрация в router.rout (права — в самом плагине, манифесте:
    // хост читает их оттуда при каждом boot, реестр хранит только состояние)
    let mut router = Router::load_or_create(plugins_dir)?;
    router.upsert(PluginRecord {
        id: manifest.id.clone(),
        path: manifest.id.clone(),
        enabled: enable,
        version: manifest.version.clone(),
        hooks: manifest.hooks_for_current_platform(),
    });
    router.save()?;

    println!(
        "установлено: plugins/{}/{}, entrypoint {}, router.rout обновлён (enabled={})",
        manifest.id, ROUTER_FILE, ep_rel, enable
    );
    Ok(())
}

fn is_wasm_like(b: &[u8]) -> bool {
    // бинарный wasm: \0asm magic, либо текстовый WAT (начинается с '(' или '(module')
    b.starts_with(&[0x00, b'a', b's', b'm']) || b.trim_ascii_start().starts_with(b"(")
}

/// Вызов zig-guard: проверка, что путь внутри plugins/.
/// Если бинарник не найден — предупреждение (Rust-проверка уже сделана).
fn zig_guard_check(plugins_dir: &Path, path: &Path) -> Result<()> {
    let guard = std::env::var("XUOGRAM_ZIG_GUARD")
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("zig-guard/zig-out/bin/zig-guard.exe"));
    if !guard.exists() {
        eprintln!("предупреждение: zig-guard не найден ({}), пропускаю внешний guard", guard.display());
        return Ok(());
    }
    let out = std::process::Command::new(guard)
        .arg("allow")
        .arg(plugins_dir)
        .arg(path)
        .output()
        .context("запуск zig-guard")?;
    ensure!(
        out.status.success(),
        "zig-guard DENY: {} {}",
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    );
    println!("zig-guard: ALLOW {}", path.display());
    Ok(())
}

/// Вызов zig-guard protect (реэкспорт из библиотеки для CLI).
fn zig_guard_protect_cli(plugins_dir: &Path, plugin_id: &str, path: &Path) -> Result<()> {
    xuo_host::guard::zig_guard_protect(plugins_dir, plugin_id, path)
}

// ---------------------------------------------------------------- ops

fn toggle(plugins_dir: &Path, id: &str, enabled: bool) -> Result<()> {
    let mut router = Router::load_or_create(plugins_dir)?;
    router.set_enabled(id, enabled)?;
    router.save()?;
    println!("{id}: enabled={enabled} (router.rout обновлён)");
    Ok(())
}

fn uninstall(plugins_dir: &Path, id: &str) -> Result<()> {
    let mut router = Router::load_or_create(plugins_dir)?;
    let rec = match router.get(id) {
        Some(r) => r.clone(),
        None => bail!("плагин {id} не найден"),
    };
    let dir = router.plugin_dir(plugins_dir, &rec)?;
    router.remove(id)?;
    router.save()?;
    if dir.exists() {
        std::fs::remove_dir_all(&dir).context("удаление папки плагина")?;
    }
    println!("{id}: удалён (папка + запись router.rout)");
    Ok(())
}

fn list(plugins_dir: &Path) -> Result<()> {
    let router = Router::load_or_create(plugins_dir)?;
    if router.data.plugin.is_empty() {
        println!("плагинов нет (router.rout пуст)");
        return Ok(());
    }
    for p in &router.data.plugin {
        // Права теперь в манифесте плагина; реестр хранит только состояние.
        let perms = PluginManifest::load_from(&plugins_dir.join(&p.path))
            .map(|m| m.permissions)
            .unwrap_or_default();
        println!(
            "{:<24} v{:<8} {:<3} hooks={:?} perms={{read_messages:{}, network:{}, send:{}, modify:{}}}",
            p.id,
            p.version,
            if p.enabled { "[on]" } else { "[off]" },
            p.hooks,
            perms.read_messages,
            perms.network,
            perms.send_messages,
            perms.modify_messages,
        );
    }
    Ok(())
}

fn run(plugins_dir: &Path) -> Result<()> {
    println!("== boot из {} ==", plugins_dir.join(ROUTER_FILE).display());
    let (mut reg, warnings) = xuo_host::Registry::boot(plugins_dir)?;
    for w in &warnings {
        println!("!! {w}");
    }
    if reg.plugins.is_empty() {
        println!("включённых плагинов нет — нечего прогонять");
        return Ok(());
    }

    println!("== демо-события ==");
    let evs = vec![
        xuo_host::Event::outgoing_message(42, 1001, 900001, "ping из демо-чата"),
        xuo_host::Event::incoming_message(42, 1002, 777000, "обычное входящее"),
        xuo_host::Event::outgoing_message(7, 1003, 900001, "второе исходящее"),
    ];
    for ev in &evs {
        println!("-> {ev:?}");
        let res = reg.dispatch(ev)?;
        for (id, rw, denied) in res {
            println!("<- {id} rewrite: {rw:?}");
            if !denied.is_empty() {
                println!("<- {id} DENIED: {}", denied.join(", "));
            }
        }
    }

    println!("== команды ==");
    for name in reg.commands.keys() {
        println!("зарегистрирована команда /{name}");
    }
    for name in reg.commands.keys().cloned().collect::<Vec<_>>() {
        if let Err(e) = reg.run_command(&name, "demo-args", 42) {
            eprintln!("!! команда /{name}: {e:#}");
        }
    }
    Ok(())
}

// ---------------------------------------------------------------- calc

/// Тест-прогон Echo Reply: pack+install examples/echo-reply, boot,
/// dispatch ".echo <text>"; при set_kv — запись settings.toml, второй boot
/// (проверка, что настройки реально влияют на rewrite).
fn echo_test(plugins_dir: &Path, text: String, set_kv: Option<(String, String)>) -> Result<()> {
    let example = xuogram_root().join("examples").join("echo-reply");
    ensure!(
        example.is_dir(),
        "нет каталога плагина {}",
        example.display()
    );

    std::fs::create_dir_all(plugins_dir)?;
    let moi_path = plugins_dir.join("echo-reply.moi");
    moi::cli::pack(&example, &moi_path)?;
    install(plugins_dir, &moi_path, true)?;

    let pdir = plugins_dir.join("echo-reply");
    let manifest = PluginManifest::load_from(&pdir)?;

    let dispatch_echo = |reg: &mut xuo_host::Registry| -> Result<()> {
        let ev = xuo_host::Event::outgoing_message(42, 1, 1, &text);
        let res = reg.dispatch(&ev)?;
        if res.is_empty() {
            println!("<- rewrite: none");
        }
        for (id, rw, denied) in res {
            println!("<- {id} rewrite: {}", rw.unwrap_or_else(|| "none".into()));
            if !denied.is_empty() {
                println!("<- {id} DENIED: {}", denied.join(", "));
            }
        }
        // edit-хук: ".edit <text>" -> "<prefix> [edited] <text>"
        let edit_text = text.replacen(".echo", ".edit", 1);
        let ev_edit = xuo_host::Event::message_edit(42, 555, &edit_text);
        let res_edit = reg.dispatch(&ev_edit)?;
        if res_edit.is_empty() {
            println!("<- edit-rewrite: none");
        }
        for (id, rw, denied) in res_edit {
            println!(
                "<- {id} edit-rewrite: {}",
                rw.unwrap_or_else(|| "none".into())
            );
            if !denied.is_empty() {
                println!("<- {id} DENIED: {}", denied.join(", "));
            }
        }
        Ok(())
    };

    println!("== boot 1 (default'ы из manifest.toml) ==");
    let (mut reg, warnings) = xuo_host::Registry::boot(plugins_dir)?;
    for w in &warnings {
        println!("!! {w}");
    }
    ensure!(!reg.plugins.is_empty(), "ни один плагин не загрузился");
    dispatch_echo(&mut reg)?;

    if let Some((key, raw)) = set_kv {
        let value = if raw == "true" || raw == "false" {
            serde_json::Value::Bool(raw == "true")
        } else if let Ok(n) = raw.parse::<i64>() {
            serde_json::Value::from(n)
        } else {
            serde_json::Value::from(raw.clone())
        };
        let (mut values, _t, _r, _o) =
            xuo_host::settings_store::merged_state(&pdir, &manifest.settings.item);
        values.insert(key.clone(), value);
        xuo_host::settings_store::save_json_values(&pdir, &values)?;
        println!("== setting_set({key}={raw}) -> boot 2 ==");
        let (mut reg2, w2) = xuo_host::Registry::boot(plugins_dir)?;
        for w in &w2 {
            println!("!! {w}");
        }
        dispatch_echo(&mut reg2)?;
    }
    Ok(())
}

// ---------------------------------------------------------------- gift

/// Тест-прогон Gift Test: pack+install examples/gift-test, boot, dispatch
/// `.gift <text>` (on_outgoing_message -> media gift) и хост-точку
/// gift.send (ожидается {"action":"local"}); при --set второй boot.
fn gift_test(plugins_dir: &Path, text: String, set_kv: Option<(String, String)>) -> Result<()> {
    let example = xuogram_root().join("examples").join("gift-test");
    ensure!(
        example.is_dir(),
        "нет каталога плагина {}",
        example.display()
    );

    std::fs::create_dir_all(plugins_dir)?;
    let moi_path = plugins_dir.join("gift-test.moi");
    moi::cli::pack(&example, &moi_path)?;
    install(plugins_dir, &moi_path, true)?;

    let pdir = plugins_dir.join("gift-test");
    let manifest = PluginManifest::load_from(&pdir)?;

    let dispatch_gift = |reg: &mut xuo_host::Registry| -> Result<()> {
        let text = if text.starts_with('.') {
            text.clone()
        } else {
            format!(".gift {text}")
        };
        let outgoing = xuo_host::Event::outgoing_message(42, 1, 1, &text);
        let gift_send = xuo_host::Event {
            hook: "gift.send".to_string(),
            json: r#"{"hook":"gift.send","kind":"gift","chat_id":42,"gift_id":"123","stars":15,"currency":"stars"}"#.to_string(),
        };
        // NFT с ресейла: обычная цена в звёздах и цена в TON.
        let resale_stars = xuo_host::Event {
            hook: "gift.send".to_string(),
            json: r#"{"hook":"gift.send","kind":"resale","chat_id":42,"currency":"stars","stars":100}"#.to_string(),
        };
        let resale_ton = xuo_host::Event {
            hook: "gift.send".to_string(),
            json: r#"{"hook":"gift.send","kind":"resale","chat_id":42,"currency":"ton","ton":2.5}"#.to_string(),
        };
        // Какой баланс плагин велит показывать в клиенте (после списаний).
        let balance_get = xuo_host::Event {
            hook: "balance.get".to_string(),
            json: r#"{"hook":"balance.get"}"#.to_string(),
        };
        for ev in [outgoing, gift_send, resale_stars, resale_ton, balance_get] {
            let res = reg.dispatch(&ev)?;
            if res.is_empty() {
                println!("<- {}: none", ev.hook);
            }
            for (id, rw, denied) in res {
                println!(
                    "<- {id} {}: {}",
                    ev.hook,
                    rw.unwrap_or_else(|| "none".into())
                );
                if !denied.is_empty() {
                    println!("<- {id} DENIED: {}", denied.join(", "));
                }
            }
        }
        // Виртуальный баланс после списаний (settings.toml плагина).
        let pdir = std::path::Path::new(plugins_dir).join("gift-test");
        if let Ok(s) = std::fs::read_to_string(pdir.join("settings.toml")) {
            let pick = |k: &str| {
                s.lines()
                    .find(|l| l.starts_with(k))
                    .map(|l| l.split('=').nth(1).unwrap_or("").trim().to_string())
                    .unwrap_or_else(|| "<default>".into())
            };
            println!(
                "<- баланс: stars={} ton={}",
                pick("balance_stars"),
                pick("balance_ton")
            );
        }
        Ok(())
    };

    println!("== boot 1 (default'ы из manifest.toml) ==");
    let (mut reg, warnings) = xuo_host::Registry::boot(plugins_dir)?;
    for w in &warnings {
        println!("!! {w}");
    }
    ensure!(!reg.plugins.is_empty(), "ни один плагин не загрузился");
    dispatch_gift(&mut reg)?;

    if let Some((key, raw)) = set_kv {
        let value = if raw == "true" || raw == "false" {
            serde_json::Value::Bool(raw == "true")
        } else if let Ok(n) = raw.parse::<i64>() {
            serde_json::Value::from(n)
        } else {
            serde_json::Value::from(raw.clone())
        };
        let (mut values, _t, _r, _o) =
            xuo_host::settings_store::merged_state(&pdir, &manifest.settings.item);
        values.insert(key.clone(), value);
        xuo_host::settings_store::save_json_values(&pdir, &values)?;
        println!("== setting_set({key}={raw}) -> boot 2 ==");
        let (mut reg2, w2) = xuo_host::Registry::boot(plugins_dir)?;
        for w in &w2 {
            println!("!! {w}");
        }
        dispatch_gift(&mut reg2)?;
    }
    Ok(())
}

// ---------------------------------------------------------------- ui

/// Тест-прогон UI-плагина: pack+install examples/<name>, boot, dispatch
/// ui.ready/ui.changed с деревом виджетов; при set_kv — запись settings.toml,
/// повторный boot, dispatch ещё раз. Ожидаем ответ {"ui_edits":[...]}.
fn ui_test(
    plugins_dir: &Path,
    name: &str,
    set_kv: Option<(String, String)>,
) -> Result<()> {
    let example = xuogram_root().join("examples").join(name);
    ensure!(
        example.is_dir(),
        "нет каталога плагина {}",
        example.display()
    );

    std::fs::create_dir_all(plugins_dir)?;
    let moi_path = plugins_dir.join(format!("{name}.moi"));
    moi::cli::pack(&example, &moi_path)?;
    install(plugins_dir, &moi_path, true)?;

    // Снимок дерева — имитация того, что клиент шлёт в payload
    // (объект без внешних скобок: вставляется внутрь {"hook":..., "tree":...}).
    // Классы с namespace и пустые objectName — как в реальном клиенте.
    let tree = r#""tree":{"name":"root","class":"Application","children":[{"name":"","class":"Window::MainWindow","visible":true,"children":[{"name":"","class":"Ui::RpWidget","visible":true},{"name":"","class":"Ui::TitleBar","visible":true,"children":[{"name":"","class":"Ui::IconButton","visible":true}]}]}]}"#.to_string();

    let dispatch_ui = |reg: &mut xuo_host::Registry| -> Result<()> {
        for hook in ["ui.ready", "ui.changed"] {
            let ev = xuo_host::Event {
                hook: hook.to_string(),
                json: format!(r#"{{"hook":"{hook}",{tree}}}"#),
            };
            let res = reg.dispatch(&ev)?;
            if res.is_empty() {
                println!("<- {hook}: none");
            }
            for (id, rw, denied) in res {
                println!(
                    "<- {id} {hook}: {}",
                    rw.unwrap_or_else(|| "none".into())
                );
                if !denied.is_empty() {
                    println!("<- {id} DENIED: {}", denied.join(", "));
                }
            }
        }
        Ok(())
    };

    println!("== boot 1 (default'ы из manifest.toml) ==");
    let (mut reg, warnings) = xuo_host::Registry::boot(plugins_dir)?;
    for w in &warnings {
        println!("!! {w}");
    }
    dispatch_ui(&mut reg)?;

    if let Some((key, raw)) = set_kv {
        let pdir = plugins_dir.join(name);
        let manifest = PluginManifest::load_from(&pdir)?;
        let item = manifest
            .settings
            .item
            .iter()
            .find(|i| i.id == key)
            .with_context(|| format!("ключа {key} нет в схеме {name}"))?;
        let value = if item.kind == "number" {
            let n: f64 = raw.parse().context("значение не число")?;
            serde_json::Value::from(n)
        } else if item.kind == "switch" {
            serde_json::Value::from(raw == "true" || raw == "1" || raw == "on")
        } else {
            serde_json::Value::from(raw.clone())
        };
        let (mut values, _t, _r, _o) =
            xuo_host::settings_store::merged_state(&pdir, &manifest.settings.item);
        values.insert(key.clone(), value);
        xuo_host::settings_store::save_json_values(&pdir, &values)?;
        println!("== setting_set({key}={raw}) -> boot 2 ==");
        let (mut reg2, w2) = xuo_host::Registry::boot(plugins_dir)?;
        for w in &w2 {
            println!("!! {w}");
        }
        dispatch_ui(&mut reg2)?;
    }
    Ok(())
}

// ---------------------------------------------------------------- cfg

/// Тест-прогон Settings Demo: pack+install examples/settings-demo, boot
/// (значения из default манифеста), dispatch ".cfg"; при set_kv — запись
/// settings.toml в песочнице, повторный boot, dispatch ещё раз.
fn settings_test(
    plugins_dir: &Path,
    text: String,
    set_kv: Option<(String, String)>,
) -> Result<()> {
    let example = xuogram_root().join("examples").join("settings-demo");
    ensure!(
        example.is_dir(),
        "нет каталога плагина {}",
        example.display()
    );

    std::fs::create_dir_all(plugins_dir)?;
    let moi_path = plugins_dir.join("settings-demo.moi");
    moi::cli::pack(&example, &moi_path)?;
    install(plugins_dir, &moi_path, true)?;

    let pdir = plugins_dir.join("settings-demo");
    let manifest = PluginManifest::load_from(&pdir)?;

    let dispatch_cfg = |reg: &mut xuo_host::Registry| -> Result<()> {
        let ev = xuo_host::Event::outgoing_message(42, 1, 1, &text);
        let res = reg.dispatch(&ev)?;
        if res.is_empty() {
            println!("<- rewrite: none");
        }
        for (id, rw, denied) in res {
            println!("<- {id} rewrite: {}", rw.unwrap_or_else(|| "none".into()));
            if !denied.is_empty() {
                println!("<- {id} DENIED: {}", denied.join(", "));
            }
        }
        // Проверка edit-хука: событие правки того же текста.
        let ev_edit = xuo_host::Event::message_edit(42, 555, &text);
        let res_edit = reg.dispatch(&ev_edit)?;
        for (id, rw, denied) in res_edit {
            println!(
                "<- {id} edit-rewrite: {}",
                rw.unwrap_or_else(|| "none".into())
            );
            if !denied.is_empty() {
                println!("<- {id} DENIED: {}", denied.join(", "));
            }
        }
        Ok(())
    };

    println!("== boot 1 (default'ы из manifest.toml) ==");
    let (mut reg, warnings) = xuo_host::Registry::boot(plugins_dir)?;
    for w in &warnings {
        println!("!! {w}");
    }
    ensure!(!reg.plugins.is_empty(), "ни один плагин не загрузился");
    dispatch_cfg(&mut reg)?;

    if let Some((key, raw)) = set_kv {
        let value = if raw == "true" || raw == "false" {
            serde_json::Value::Bool(raw == "true")
        } else if let Ok(n) = raw.parse::<i64>() {
            serde_json::Value::from(n)
        } else {
            serde_json::Value::from(raw.clone())
        };
        let (mut values, _t, _r, _o) =
            xuo_host::settings_store::merged_state(&pdir, &manifest.settings.item);
        values.insert(key.clone(), value);
        xuo_host::settings_store::save_json_values(&pdir, &values)?;
        println!("== setting_set({key}={raw}) -> settings.toml записан, boot 2 ==");
        let (mut reg2, w2) = xuo_host::Registry::boot(plugins_dir)?;
        for w in &w2 {
            println!("!! {w}");
        }
        dispatch_cfg(&mut reg2)?;
    }
    Ok(())
}

// ---------------------------------------------------------------- calc

/// Корень xuogram: crates/host -> ../.. = plugin-host -> ../ = xuogram.
fn xuogram_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("..")
}

/// Тест-прогон плагина Calculator:
///   1) pack всего каталога examples/calculator в tmp-calc-plugins/calculator.moi
///      (moi кладём во временный каталог, чтобы не паковать сам себя);
///   2) install --enable в plugins_dir;
///   3) boot из plugins_dir;
///   4) dispatch Event::outgoing_message(42, 1, 1, текст) — без raw текст
///      ".calc <expr>", с raw — как передали;
///   5) печать rewrite-результата.
fn calc_test(plugins_dir: &Path, text: &str, raw: bool) -> Result<()> {
    let example = xuogram_root().join("examples").join("calculator");
    ensure!(
        example.is_dir(),
        "нет каталога плагина {}",
        example.display()
    );

    // 1) pack
    std::fs::create_dir_all(plugins_dir)?;
    let moi_path = plugins_dir.join("calculator.moi");
    moi::cli::pack(&example, &moi_path)?;

    // 2) install (enabled)
    install(plugins_dir, &moi_path, true)?;

    // 3) boot
    println!("== boot из {} ==", plugins_dir.join(ROUTER_FILE).display());
    let (mut reg, warnings) = xuo_host::Registry::boot(plugins_dir)?;
    for w in &warnings {
        println!("!! {w}");
    }
    ensure!(!reg.plugins.is_empty(), "ни один плагин не загрузился");

    // 4) dispatch
    let ev = if raw {
        xuo_host::Event::outgoing_message(42, 1, 1, text)
    } else {
        xuo_host::Event::outgoing_message(42, 1, 1, &format!(".calc {text}"))
    };
    println!("-> {ev:?}");
    let res = reg.dispatch(&ev)?;

    // 5) результат
    if res.is_empty() {
        println!("<- rewrite: none");
    }
    for (id, rw, denied) in res {
        match rw {
            Some(json) => println!("<- {id} rewrite: {json}"),
            None => println!("<- {id} rewrite: none"),
        }
        if !denied.is_empty() {
            println!("<- {id} DENIED: {}", denied.join(", "));
        }
    }
    Ok(())
}
