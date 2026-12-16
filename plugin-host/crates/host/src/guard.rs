//! guard — вызов внешнего стража песочницы (zig-guard).
//!
//! zig-guard компилируется из Zig (см. zig-guard/src/main.zig) и даёт
//! независимую от Rust проверку канонизации путей: realpath, границы
//! песочницы, запрет служебных файлов. Rust уже делает собственные
//! проверки; zig-guard — второй страж на случай ошибки в одной из них.
//!
//! Режимы zig-guard:
//!   allow   <plugins> <path>             — path внутри plugins/
//!   protect <plugins> <plugin_id> <path> — запись от лица плагина только
//!     в plugins/<plugin_id>/, без router.rout / чужих settings.toml /
//!     manifest.toml.

use anyhow::{bail, ensure, Context, Result};
use std::path::{Path, PathBuf};

/// Путь к бинарнику стража: XUOGRAM_ZIG_GUARD, затем рядом с exe
/// (zig-guard.exe / zig-guard/zig-guard.exe / tools/zig-guard/zig-guard.exe),
/// затем дефолт относительно CWD (dev-запуск из корня репозитория).
fn guard_binary() -> PathBuf {
    if let Ok(path) = std::env::var("XUOGRAM_ZIG_GUARD") {
        return PathBuf::from(path);
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            for rel in [
                "zig-guard.exe",
                "zig-guard/zig-guard.exe",
                "tools/zig-guard/zig-guard.exe",
            ] {
                let candidate = dir.join(rel);
                if candidate.is_file() {
                    return candidate;
                }
            }
        }
    }
    PathBuf::from("zig-guard/zig-out/bin/zig-guard.exe")
}

/// zig-guard protect: запись path от лица плагина plugin_id допустима
/// только внутри plugins/<plugin_id>/ и не трогает router.rout / чужие
/// settings.toml / manifest.toml. XUOGRAM_ZIG_GUARD_STRICT=1 делает
/// отсутствие бинарника ошибкой (для CI).
pub fn zig_guard_protect(plugins_dir: &Path, plugin_id: &str, path: &Path) -> Result<()> {
    let bin = guard_binary();
    if !bin.exists() {
        if std::env::var("XUOGRAM_ZIG_GUARD_STRICT").is_ok() {
            bail!("zig-guard не найден ({}) при STRICT-режиме", bin.display());
        }
        // Не фатально: Rust-проверки песочницы (validate_relative +
        // canonicalize-границы) уже отсекли основной вектор; zig-guard —
        // независимый второй страж.
        return Ok(());
    }
    // Запуск без shell: фиксированный список аргументов (Command API).
    let output = std::process::Command::new(&bin)
        .arg("protect")
        .arg(plugins_dir)
        .arg(plugin_id)
        .arg(path)
        .output()
        .with_context(|| format!("запуск {}", bin.display()))?;
    ensure!(
        output.status.success(),
        "zig-guard DENY (protect): {} {}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
    Ok(())
}
