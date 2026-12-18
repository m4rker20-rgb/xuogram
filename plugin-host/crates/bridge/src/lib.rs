//! bridge — extern «C»-мост между C++ (Telegram Desktop) и plugin-host.
//!
//! Собирается в двух вариантах: cdylib `xuo_plugin_host.dll` (CLI-тесты,
//! загрузка через LoadLibrary) и staticlib `xuo_plugin_host.lib` — вшивается
//! прямо в Telegram.exe (линковка через #pragma comment(lib, ...) в
//! Telegram/SourceFiles/gram/plugins_bridge.cpp). Все строки — UTF-8, len в байтах.
//!
//! Коды возврата (0 = успех):
//!   -1  некорректные аргументы (NULL / гигантский len) либо boot ещё не звался
//!   -2  буфер мал для xuo_list_json (требуемый размер с учётом NUL — в *out_len);
//!       xuo_install: файл не читается или не .moi-контейнер
//!   -3  плагин не найден в router.rout;
//!       xuo_install: manifest.toml из архива невалиден
//!   -4  внутренняя ошибка (I/O, TOML, wasmtime)
//!   -99 паника поймана catch_unwind (паниковать через FFI запрещено)
//!
//! Никаких println!: DLL живёт в GUI-процессе tdesktop.

use std::panic::{catch_unwind, AssertUnwindSafe};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard, PoisonError};

use anyhow::Context as _;
use manifest::path_safety;
use moi::MoiArchive;
use router::Router;

/// Последняя агрегированная строка отказов dispatch ("id: op, op; id2: op").
/// Читается C++ через xuo_last_denied после каждого dispatch — лог denied.
static DENIED_LAST: Mutex<String> = Mutex::new(String::new());

/// Обновить DENIED_LAST из результата Registry::dispatch.
fn record_denied(results: &[(String, Option<String>, Vec<String>)]) {
    let mut parts = Vec::new();
    for (id, _rw, denied) in results {
        if !denied.is_empty() {
            parts.push(format!("{}: {}", id, denied.join(", ")));
        }
    }
    let text = if parts.is_empty() {
        String::new()
    } else {
        parts.join("; ")
    };
    if let Ok(mut guard) = DENIED_LAST.lock() {
        *guard = text;
    }
}

const OK: i32 = 0;
const ERR_ARGS: i32 = -1;
const ERR_CAP: i32 = -2;
const ERR_NOT_FOUND: i32 = -3;
const ERR_INTERNAL: i32 = -4;
const ERR_PANIC: i32 = -99;
// xuo_install: те же значения, отдельные имена по смыслу.
const ERR_NOT_MOI: i32 = -2; // файл не читается / не .moi-контейнер
const ERR_BAD_MANIFEST: i32 = -3; // manifest.toml из архива невалиден

/// Защита от мусорного len из C++: максимум 16 МиБ на входную строку.
const MAX_INPUT: usize = 16 * 1024 * 1024;

/// str_from_raw с anyhow-ошибкой (для string_out_impl-замыканий).
///
/// # Safety
/// Читает ровно len байт по ptr; корректность указателя — на вызывающем (C++).
unsafe fn arg_string(ptr: *const u8, len: u32) -> anyhow::Result<String> {
    unsafe { str_from_raw(ptr, len) }.map_err(|_| anyhow::anyhow!("некорректные аргументы"))
}

/// Состояние моста: путь к plugins/ и живой реестр загруженных плагинов.
pub struct RuntimeState {
    pub plugins_dir: PathBuf,
    pub registry: Option<xuo_host::Registry>,
}

static STATE: Mutex<Option<RuntimeState>> = Mutex::new(None);

fn lock() -> MutexGuard<'static, Option<RuntimeState>> {
    // Отравление мьютекса после пойманной паники не должно хоронить мост:
    // Option-состояние остаётся консистентным.
    STATE.lock().unwrap_or_else(PoisonError::into_inner)
}

/// ptr+len -> String (UTF-8, lossy). NULL или слишком большой len — Err.
///
/// # Safety
/// Читает ровно len байт по ptr; корректность указателя — на вызывающем (C++).
unsafe fn str_from_raw(ptr: *const u8, len: u32) -> Result<String, ()> {
    if ptr.is_null() || (len as usize) > MAX_INPUT {
        return Err(());
    }
    let slice = unsafe { std::slice::from_raw_parts(ptr, len as usize) };
    Ok(String::from_utf8_lossy(slice).into_owned())
}

// ---------------------------------------------------------------- xuo_boot

/// Задать путь к plugins/ и поднять реестр (Registry::boot, как CLI `run`).
/// Повторный вызов — перезагрузка: старый реестр сбрасывается до нового boot.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_boot(plugins_dir_ptr: *const u8, plugins_dir_len: u32) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe { boot_impl(plugins_dir_ptr, plugins_dir_len) }))
        .unwrap_or(ERR_PANIC)
}

/// # Safety
/// plugins_dir_ptr должен указывать на plugins_dir_len байт читаемой памяти.
unsafe fn boot_impl(dir_ptr: *const u8, dir_len: u32) -> i32 {
    let dir = match unsafe { str_from_raw(dir_ptr, dir_len) } {
        Ok(s) => PathBuf::from(s),
        Err(_) => return ERR_ARGS,
    };

    let mut guard = lock();
    // Перезагрузка: сначала сбрасываем старый реестр (все Store'ы/инстансы
    // выгружаются здесь), затем поднимаем новый.
    *guard = Some(RuntimeState {
        plugins_dir: dir.clone(),
        registry: None,
    });
    match xuo_host::Registry::boot(&dir) {
        Ok((registry, _notes)) => {
            if let Some(st) = guard.as_mut() {
                st.registry = Some(registry);
            }
            OK
        }
        Err(_) => {
            // Путь зафиксирован, но реестра нет: список/set_enabled работают,
            // повторный xuo_boot может поднять всё заново.
            ERR_INTERNAL
        }
    }
}

// ---------------------------------------------------------------- xuo_list_json

/// Записать в out_buf UTF-8 JSON-массив всех плагинов из router.rout:
/// [{"id","name","version","enabled","icon"}]. name/icon — из manifest.toml
/// плагина; если манифест не читается — name=id, icon="".
///
/// Успех: *out_len = число записанных байт (без завершающего NUL, он тоже
/// пишется). Если cap мал: -2, *out_len = требуемый размер ВМЕСТЕ с NUL.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_list_json(out_buf: *mut u8, cap: u32, out_len: *mut u32) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe { list_impl(out_buf, cap, out_len) }))
        .unwrap_or(ERR_PANIC)
}

/// # Safety
/// out_buf/cap — записываемый буфер, out_len — валидный указатель.
unsafe fn list_impl(buf: *mut u8, cap: u32, out_len: *mut u32) -> i32 {
    if buf.is_null() || out_len.is_null() {
        return ERR_ARGS;
    }
    let dir = {
        let guard = lock();
        match guard.as_ref() {
            Some(st) => st.plugins_dir.clone(),
            None => return ERR_ARGS, // xuo_boot ещё не вызывался
        }
    };
    let json = match build_list_json(&dir) {
        Ok(j) => j,
        Err(_) => return ERR_INTERNAL,
    };

    let bytes = json.as_bytes();
    let need = bytes.len() + 1; // + NUL
    if need > cap as usize {
        unsafe { *out_len = need as u32 };
        return ERR_CAP;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, bytes.len());
        *buf.add(bytes.len()) = 0;
        *out_len = bytes.len() as u32;
    }
    OK
}

/// [{id, name, version, enabled, icon, has_settings}] по router.rout.
fn build_list_json(plugins_dir: &Path) -> anyhow::Result<String> {
    let router = Router::load_or_create(plugins_dir)?;
    let mut arr = Vec::with_capacity(router.data.plugin.len());
    for rec in &router.data.plugin {
        let (name, icon, has_settings) = manifest_info(plugins_dir, rec);
        arr.push(serde_json::json!({
            "id": rec.id,
            "name": name,
            "version": rec.version,
            "enabled": rec.enabled,
            "icon": icon,
            "has_settings": has_settings,
        }));
    }
    Ok(serde_json::to_string(&arr)?)
}

/// name/icon/has_settings из manifest.toml папки плагина; при любой
/// ошибке — (id, "", false).
fn manifest_info(plugins_dir: &Path, rec: &router::PluginRecord) -> (String, String, bool) {
    let fallback = || (rec.id.clone(), String::new(), false);
    if path_safety::validate_relative(&rec.path).is_err() {
        return fallback();
    }
    let dir = plugins_dir.join(&rec.path);
    match manifest::PluginManifest::load_from(&dir) {
        Ok(m) => (
            m.name.clone(),
            m.icon.clone().unwrap_or_default(),
            m.has_settings(),
        ),
        Err(_) => fallback(),
    }
}

// ---------------------------------------------------------------- xuo_set_enabled

/// Включить/выключить плагин в router.rout и ТОЧЕЧНО применить к живому
/// реестру (если он поднят для этого plugins_dir): выгрузить/загрузить
/// только этот плагин, не перезапуская остальные.
/// plugins_dir передаётся каждый раз (мост stateless для путей).
#[unsafe(no_mangle)]
pub extern "C" fn xuo_set_enabled(
    plugins_dir_ptr: *const u8,
    plugins_dir_len: u32,
    id_ptr: *const u8,
    id_len: u32,
    enabled: i32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe {
        set_enabled_impl(plugins_dir_ptr, plugins_dir_len, id_ptr, id_len, enabled)
    }))
    .unwrap_or(ERR_PANIC)
}

/// # Safety
/// Оба указателя должны указывать на len байт читаемой памяти.
unsafe fn set_enabled_impl(
    dir_ptr: *const u8,
    dir_len: u32,
    id_ptr: *const u8,
    id_len: u32,
    enabled: i32,
) -> i32 {
    let dir = match unsafe { str_from_raw(dir_ptr, dir_len) } {
        Ok(s) => PathBuf::from(s),
        Err(_) => return ERR_ARGS,
    };
    let id = match unsafe { str_from_raw(id_ptr, id_len) } {
        Ok(s) => s,
        Err(_) => return ERR_ARGS,
    };

    let mut router = match Router::load_or_create(&dir) {
        Ok(r) => r,
        Err(_) => return ERR_INTERNAL,
    };
    if router.set_enabled(&id, enabled != 0).is_err() {
        return ERR_NOT_FOUND;
    }

    // Живой реестр: применяем только к изменённому плагину (остальные
    // плагины и их состояние не трогаем — никакого полного BootPlugins).
    {
        let mut guard = lock();
        if let Some(st) = guard.as_mut() {
            if st.registry.is_some() && st.plugins_dir == dir {
                let res = st
                    .registry
                    .as_mut()
                    .expect("registry проверен выше")
                    .apply_enabled(&dir, &id, enabled != 0);
                if res.is_err() {
                    // Не удалось загрузить/применить — откатываем роутер.
                    let _ = router.set_enabled(&id, enabled == 0);
                    return ERR_INTERNAL;
                }
            }
        }
    }

    match router.save() {
        Ok(()) => OK,
        Err(_) => ERR_INTERNAL,
    }
}

// ---------------------------------------------------------------- xuo_inspect

/// Прочитать manifest.toml из .moi-контейнера (БЕЗ установки) и выдать
/// карточке JSON: {"id","name","version","author","description","icon"}.
/// Панель установки из чата заполняет поля карточки до распаковки.
///
/// Коды: 0 — успех, *out_len = байты JSON (без NUL); -1 — аргументы;
/// -2 — файл не читается / не .moi; -3 — manifest невалиден;
/// ERR_CAP(-2 не отличим — используй -2 и требуемый размер в *out_len
/// для повторного вызова с большим буфером); -99 — паника.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_inspect(
    moi_path_ptr: *const u8,
    moi_path_len: u32,
    out_buf: *mut u8,
    cap: u32,
    out_len: *mut u32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe {
        inspect_impl(moi_path_ptr, moi_path_len, out_buf, cap, out_len)
    }))
    .unwrap_or(ERR_PANIC)
}

/// # Safety
/// moi_path_ptr — len байт UTF-8 пути; out_buf/cap — записываемый буфер;
/// out_len — валидный указатель.
unsafe fn inspect_impl(
    path_ptr: *const u8,
    path_len: u32,
    buf: *mut u8,
    cap: u32,
    out_len: *mut u32,
) -> i32 {
    if buf.is_null() || out_len.is_null() {
        return ERR_ARGS;
    }
    let path = match unsafe { str_from_raw(path_ptr, path_len) } {
        Ok(s) => PathBuf::from(s),
        Err(_) => return ERR_ARGS,
    };
    let raw = match std::fs::read(&path) {
        Ok(r) => r,
        Err(_) => return ERR_NOT_MOI,
    };
    let archive = match MoiArchive::parse(&raw) {
        Ok(a) => a,
        Err(_) => return ERR_NOT_MOI,
    };
    let manifest_bytes = match archive
        .entries
        .iter()
        .find(|e| e.path == "manifest.toml")
    {
        Some(e) => &e.content,
        None => return ERR_BAD_MANIFEST,
    };
    let manifest = match manifest::PluginManifest::parse(manifest_bytes) {
        Ok(m) => m,
        Err(_) => return ERR_BAD_MANIFEST,
    };
    let json = serde_json::json!({
        "id": manifest.id,
        "name": manifest.name,
        "version": manifest.version,
        "author": manifest.author,
        "description": manifest.description.unwrap_or_default(),
        "icon": manifest.icon.unwrap_or_default(),
    })
    .to_string();

    let bytes = json.as_bytes();
    let need = bytes.len() + 1;
    if need > cap as usize {
        unsafe { *out_len = need as u32 };
        return ERR_CAP;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, bytes.len());
        *buf.add(bytes.len()) = 0;
        *out_len = bytes.len() as u32;
    }
    OK
}

// ------------------------------------------------------- xuo_dispatch_outgoing

/// Диспетчеризация события on_outgoing_message по всем включённым плагинам.
/// Вызывается из C++ ПЕРЕД отправкой текстового сообщения в сеть:
///   1) собирается Event::outgoing_message(chat_id, 0, 0, text);
///   2) registry.dispatch(&ev) — у каждого плагина с хуком есть шанс
///      вызвать xuo.rewrite внутри хука;
///   3) если хотя бы один плагин вернул rewrite — новый текст (UTF-8)
///      пишется в out_buf, *out_len = байты БЕЗ NUL, возврат 1.
///
/// Коды: 1 — текст переписан (он в out_buf); 0 — ни один плагин не
/// переписал (сообщение уходит как есть); -1 — аргументы или реестра нет
/// (boot ещё не звался / упал); -2 — буфер мал (требуемый размер ВМЕСТЕ
/// с NUL в *out_len, как у xuo_list_json); -4 — ошибка dispatch;
/// -99 — паника поймана catch_unwind.
///
/// Fail-open по договорённости с C++: любые отрицательные коды трактуются
/// там как «нет rewrite», сообщение отправляется без изменений.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_dispatch_outgoing(
    text_ptr: *const u8,
    text_len: u32,
    chat_id: i64,
    out_buf: *mut u8,
    cap: u32,
    out_len: *mut u32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe {
        dispatch_outgoing_impl(text_ptr, text_len, chat_id, out_buf, cap, out_len)
    }))
    .unwrap_or(ERR_PANIC)
}

/// # Safety
/// text_ptr — len байт читаемой памяти; out_buf/cap — записываемый буфер;
/// out_len — валидный указатель.
unsafe fn dispatch_outgoing_impl(
    text_ptr: *const u8,
    text_len: u32,
    chat_id: i64,
    buf: *mut u8,
    cap: u32,
    out_len: *mut u32,
) -> i32 {
    if buf.is_null() || out_len.is_null() {
        return ERR_ARGS;
    }
    let text = match unsafe { str_from_raw(text_ptr, text_len) } {
        Ok(s) => s,
        Err(_) => return ERR_ARGS,
    };

    // Registry живёт под STATE-lock; dispatch мутирует Store'ы — берём
    // &mut через guard и отпускаем lock до записи в out_buf (буфер C++ —
    // наша память, под lockом она не нужна).
    let rewritten = {
        let mut guard = lock();
        let registry = match guard.as_mut().and_then(|st| st.registry.as_mut()) {
            Some(r) => r,
            // xuo_boot ещё не звался (или упал) — плагинов нет: сообщаем
            // «нет rewrite», но отличаем это от мусорных аргументов кодом -1.
            None => return ERR_ARGS,
        };
        let ev = xuo_host::Event::outgoing_message(chat_id, 0, 0, &text);
        match registry.dispatch(&ev) {
            Ok(results) => {
                record_denied(&results);
                results
                    .into_iter()
                    .find_map(|(_plugin_id, rw, _denied)| rw) // первый Some
            }
            Err(_) => return ERR_INTERNAL,
        }
    };

    let Some(new_text) = rewritten else {
        // Ни один плагин не вызвал xuo.rewrite — сообщение уходит как есть.
        return 0;
    };

    let bytes = new_text.as_bytes();
    let need = bytes.len() + 1; // + NUL
    if need > cap as usize {
        unsafe { *out_len = need as u32 };
        return ERR_CAP;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, bytes.len());
        *buf.add(bytes.len()) = 0;
        *out_len = bytes.len() as u32;
    }
    1
}

// ------------------------------------------------------- xuo_dispatch_event

/// Универсальная диспетчеризация события по hook-имени: C++ сам строит
/// JSON (события исходящих, правки, будущих хуков), мост рассылает его
/// всем включённым плагинам с таким хуком и возвращает rewrite.
///   hook_ptr/len  — имя хука ("on_outgoing_message", "on_message_edit", ...)
///   payload_ptr/len — полный JSON события ({"hook":...,"text":...})
/// Возврат: 1 — rewrite (JSON в out_buf), 0 — не переписан, <0 — ошибки
/// (fail-open: C++ отправляет как есть). Требует permission modify_messages
/// — проверяется в host (can_rewrite).
#[unsafe(no_mangle)]
pub extern "C" fn xuo_dispatch_event(
    hook_ptr: *const u8,
    hook_len: u32,
    payload_ptr: *const u8,
    payload_len: u32,
    out_buf: *mut u8,
    cap: u32,
    out_len: *mut u32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe {
        dispatch_event_impl(
            hook_ptr,
            hook_len,
            payload_ptr,
            payload_len,
            out_buf,
            cap,
            out_len,
        )
    }))
    .unwrap_or(ERR_PANIC)
}

/// # Safety
/// Все указатели должны указывать на len байт читаемой/записываемой памяти.
unsafe fn dispatch_event_impl(
    hook_ptr: *const u8,
    hook_len: u32,
    payload_ptr: *const u8,
    payload_len: u32,
    buf: *mut u8,
    cap: u32,
    out_len: *mut u32,
) -> i32 {
    if buf.is_null() || out_len.is_null() {
        return ERR_ARGS;
    }
    let hook = match unsafe { str_from_raw(hook_ptr, hook_len) } {
        Ok(s) => s,
        Err(_) => return ERR_ARGS,
    };
    let payload = match unsafe { str_from_raw(payload_ptr, payload_len) } {
        Ok(s) => s,
        Err(_) => return ERR_ARGS,
    };

    let rewritten = {
        let mut guard = lock();
        let registry = match guard.as_mut().and_then(|st| st.registry.as_mut()) {
            Some(r) => r,
            None => return ERR_ARGS, // boot ещё не звался
        };
        let ev = xuo_host::Event {
            hook,
            json: payload,
        };
        let is_ui = ev.hook == "ui.ready" || ev.hook == "ui.changed";
        match registry.dispatch(&ev) {
            Ok(results) => {
                record_denied(&results);
                if is_ui {
                    // Правки ВСЕХ ответивших плагинов (find_map затирал всех,
                    // кроме первого — ui-play и overlay «путались»).
                    let mut merged: Vec<serde_json::Value> = Vec::new();
                    for (id, rw, _denied) in &results {
                        let Some(rw) = rw else { continue };
                        let Ok(v) = serde_json::from_str::<serde_json::Value>(rw) else { continue };
                        let Some(arr) = v.get("ui_edits").and_then(|e| e.as_array()) else { continue };
                        for e in arr {
                            let mut e = e.clone();
                            if let Some(o) = e.as_object_mut() {
                                o.insert(
                                    "owner".into(),
                                    serde_json::Value::String(id.clone()),
                                );
                            }
                            merged.push(e);
                        }
                    }
                    if merged.is_empty() {
                        None
                    } else {
                        Some(
                            serde_json::to_string(&serde_json::json!({
                                "ui_edits": merged
                            }))
                            .unwrap_or_default(),
                        )
                    }
                } else {
                    results.into_iter().find_map(|(_id, rw, _denied)| rw)
                }
            }
            Err(_) => return ERR_INTERNAL,
        }
    };

    let Some(new_text) = rewritten else {
        return 0;
    };
    // Deny-ответ: {"action":"deny"} — плагин запретил действие (payments.send
    // и другие deny-хуки). Код 2, C++ сам решает, что отменять.
    let trimmed = new_text.trim();
    if trimmed.starts_with('{') {
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(trimmed) {
            if v.get("action").and_then(|a| a.as_str()) == Some("deny") {
                return 2;
            }
        }
    }
    let bytes = new_text.as_bytes();
    let need = bytes.len() + 1;
    if need > cap as usize {
        unsafe { *out_len = need as u32 };
        return ERR_CAP;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, bytes.len());
        *buf.add(bytes.len()) = 0;
        *out_len = bytes.len() as u32;
    }
    1
}

// ---------------------------------------------------------------- xuo_last_denied

/// Отдать C++ последнюю строку отказов dispatch ("id: op, op; ...").
/// Пустая строка = отказов не было. C++ логирует её в xuogram.log.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_last_denied(out_buf: *mut u8, cap: u32, out_len: *mut u32) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe { last_denied_impl(out_buf, cap, out_len) }))
        .unwrap_or(ERR_PANIC)
}

/// # Safety
/// out_buf/cap — записываемый буфер, out_len — валидный указатель.
unsafe fn last_denied_impl(buf: *mut u8, cap: u32, out_len: *mut u32) -> i32 {
    if buf.is_null() || out_len.is_null() {
        return ERR_ARGS;
    }
    let text = DENIED_LAST
        .lock()
        .map(|g| g.clone())
        .unwrap_or_default();
    let bytes = text.as_bytes();
    let need = bytes.len() + 1;
    if need > cap as usize {
        unsafe { *out_len = need as u32 };
        return ERR_CAP;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, bytes.len());
        *buf.add(bytes.len()) = 0;
        *out_len = bytes.len() as u32;
    }
    OK
}

// ---------------------------------------------------------------- xuo_shutdown

/// Выгрузить реестр (все Store'ы/инстансы drop'аются здесь).
#[unsafe(no_mangle)]
pub extern "C" fn xuo_shutdown() {
    // Панике нельзя покидать extern "C" fn (возвращаем void) — глушим.
    let _ = catch_unwind(AssertUnwindSafe(|| {
        let mut guard = lock();
        *guard = None;
    }));
}

// ---------------------------------------------------------------- xuo_install

/// Установить плагин из .moi-контейнера (клик по файлу в чате):
///   1) прочитать файл, MoiArchive::parse (magic MOI1 + CRC каждого файла);
///   2) найти manifest.toml в корне архива, распарсить и провалидировать;
///   3) распаковать в plugins_dir/<id>/ (старая папка плагина удаляется);
///   4) router upsert записи (enabled=true) + router.rout save.
///
/// Коды: 0 — успех, -1 — аргументы, -2 — файл не читается / не .moi,
/// -3 — manifest.toml невалиден, -4 — I/O при распаковке/реестре, -99 — паника.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_install(
    moi_path_ptr: *const u8,
    moi_path_len: u32,
    plugins_dir_ptr: *const u8,
    plugins_dir_len: u32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe {
        install_impl(moi_path_ptr, moi_path_len, plugins_dir_ptr, plugins_dir_len)
    }))
    .unwrap_or(ERR_PANIC)
}

/// # Safety
/// Оба указателя должны указывать на len байт читаемой памяти.
unsafe fn install_impl(
    moi_path_ptr: *const u8,
    moi_path_len: u32,
    plugins_dir_ptr: *const u8,
    plugins_dir_len: u32,
) -> i32 {
    let moi_path = match unsafe { str_from_raw(moi_path_ptr, moi_path_len) } {
        Ok(s) => PathBuf::from(s),
        Err(_) => return ERR_ARGS,
    };
    let plugins_dir = match unsafe { str_from_raw(plugins_dir_ptr, plugins_dir_len) } {
        Ok(s) => PathBuf::from(s),
        Err(_) => return ERR_ARGS,
    };
    match install_from(&moi_path, &plugins_dir) {
        Ok(()) => OK,
        Err(InstallError::NotMoi) => ERR_NOT_MOI,
        Err(InstallError::BadManifest) => ERR_BAD_MANIFEST,
        Err(InstallError::Internal) => ERR_INTERNAL,
    }
}

/// Ошибки установки: классифицируются в коды FFI.
enum InstallError {
    /// Файл не читается или это не .moi (магия/CRC/обрыв архива).
    NotMoi,
    /// manifest.toml отсутствует / не читается / не проходит валидацию.
    BadManifest,
    /// I/O при распаковке или при обновлении router.rout.
    Internal,
}

impl From<anyhow::Error> for InstallError {
    fn from(_: anyhow::Error) -> Self {
        // Общие anyhow-ошибки чтения/записи — внутренние; классификация
        // «не .moi» / «манифест» делается в install_from по шагам конвейера.
        Self::Internal
    }
}

/// Вся логика установки в одном месте: удобно тестировать и не тащить
/// unsafe-внешность. Паники перехватываются в xuo_install.
fn install_from(moi_path: &Path, plugins_dir: &Path) -> Result<(), InstallError> {
    // 1) читаем файл-контейнер.
    let raw = std::fs::read(moi_path).map_err(|_| InstallError::NotMoi)?;

    // 2) парсим архив (магия MOI1, версия, CRC каждого файла).
    let archive = MoiArchive::parse(&raw).map_err(|_| InstallError::NotMoi)?;

    // 3) manifest.toml обязан лежать в корне архива и быть валидным.
    let manifest_bytes = archive
        .entries
        .iter()
        .find(|e| e.path == "manifest.toml")
        .ok_or(InstallError::BadManifest)?
        .content
        .clone();
    let manifest = manifest::PluginManifest::parse(&manifest_bytes)
        .map_err(|_| InstallError::BadManifest)?;

    // 4) распаковка в plugins_dir/<id>/ с заменой старой установки.
    // id уже провалидирован validate_id() — безопасное имя папки
    // ([a-z0-9][a-z0-9_-]{1,63}), выхода за plugins_dir быть не может.
    //
    // ВАЖНО: сначала выгружаем СТАРЫЙ экземпляр плагина из живого реестра,
    // иначе wasmtime держит mmap main.wash и Windows запрещает удаление
    // папки (os error 32) — та самая rc=-4 при переустановке.
    let dest = plugins_dir.join(&manifest.id);
    {
        let mut guard = lock();
        if let Some(st) = guard.as_mut() {
            if let Some(registry) = st.registry.as_mut() {
                registry.plugins.retain(|p| p.id != manifest.id);
            }
        }
    }
    if dest.exists() {
        std::fs::remove_dir_all(&dest).map_err(anyhow::Error::from)?;
    }
    archive.unpack_into(&dest).map_err(anyhow::Error::from)?;

    // 5) реестр: upsert (enabled=true) + save. Повторная установка того же
    // id перезаписывает строку (путь, версию, хуки). Права НЕ пишутся в
    // реестр — они в самом плагине (manifest.toml), хост читает их при boot.
    let mut router = Router::load_or_create(plugins_dir).map_err(anyhow::Error::from)?;
    router.upsert(router::PluginRecord {
        id: manifest.id.clone(),
        path: manifest.id.clone(),
        enabled: true,
        version: manifest.version.clone(),
        hooks: manifest.hooks_for_current_platform(),
    });
    router.save().map_err(anyhow::Error::from)?;
    Ok(())
}

// ---------------------------------------------------------------- xuo_uninstall

/// Удалить плагин: выгрузить из живого реестра (иначе wasmtime держит mmap
/// и папку не удалить), убрать запись из router.rout, удалить папку
/// plugins/<id>/ вместе с settings.toml. 0 = успех, -3 = не найден.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_uninstall(
    plugins_dir_ptr: *const u8,
    plugins_dir_len: u32,
    id_ptr: *const u8,
    id_len: u32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe {
        uninstall_impl(plugins_dir_ptr, plugins_dir_len, id_ptr, id_len)
    }))
    .unwrap_or(ERR_PANIC)
}

/// # Safety
/// Оба указателя должны указывать на len байт читаемой памяти.
unsafe fn uninstall_impl(
    dir_ptr: *const u8,
    dir_len: u32,
    id_ptr: *const u8,
    id_len: u32,
) -> i32 {
    let dir = match unsafe { str_from_raw(dir_ptr, dir_len) } {
        Ok(s) => PathBuf::from(s),
        Err(_) => return ERR_ARGS,
    };
    let id = match unsafe { str_from_raw(id_ptr, id_len) } {
        Ok(s) => s,
        Err(_) => return ERR_ARGS,
    };
    let plugins_dir = Path::new(&dir);

    // 1) выгрузка из живого реестра (mmap отпускается здесь).
    {
        let mut guard = lock();
        if let Some(st) = guard.as_mut() {
            if let Some(registry) = st.registry.as_mut() {
                registry.plugins.retain(|p| p.id != id);
            }
        }
    }

    // 2) router.rout: удалить запись.
    let mut router = match Router::load_or_create(plugins_dir) {
        Ok(r) => r,
        Err(_) => return ERR_INTERNAL,
    };
    // Папка: достаём path ДО удаления записи.
    let rec_path = router.get(&id).map(|r| r.path.clone());
    if router.remove(&id).is_err() {
        return ERR_NOT_FOUND;
    }
    if router.save().is_err() {
        return ERR_INTERNAL;
    }

    // 3) папка плагина. Если записи не было/путь битый — удаляем <id>.
    let target = rec_path
        .filter(|p| path_safety::validate_relative(p).is_ok())
        .map(|p| plugins_dir.join(p))
        .unwrap_or_else(|| plugins_dir.join(&id));
    if target.exists() {
        if std::fs::remove_dir_all(&target).is_err() {
            return ERR_INTERNAL;
        }
    }
    OK
}

// ------------------------------------------------- settings (декларативные)

/// Найти папку плагина по id (router.rout + validate_relative).
fn plugin_dir_by_id(plugins_dir: &Path, id: &str) -> anyhow::Result<PathBuf> {
    let router = Router::load_or_create(plugins_dir)?;
    let rec = router.get(id).context("плагин не найден в router.rout")?.clone();
    router.plugin_dir(plugins_dir, &rec)
}

/// JSON-схема настроек плагина (из manifest.toml):
/// [{"type","id","title","default","min","max","options"}]. "[]" = нет настроек.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_settings_schema_json(
    plugins_dir_ptr: *const u8,
    plugins_dir_len: u32,
    id_ptr: *const u8,
    id_len: u32,
    out_buf: *mut u8,
    cap: u32,
    out_len: *mut u32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe {
        string_out_impl(out_buf, cap, out_len, || {
            let dir = unsafe { arg_string(plugins_dir_ptr, plugins_dir_len)? };
            let id = unsafe { arg_string(id_ptr, id_len)? };
            let pdir = plugin_dir_by_id(Path::new(&dir), &id)?;
            let m = manifest::PluginManifest::load_from(&pdir)?;
            Ok(m.settings_json())
        })
    }))
    .unwrap_or(ERR_PANIC)
}

/// Текущие значения настроек плагина (merged: default + сохранённые):
/// {"key": value, ...}.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_settings_values_json(
    plugins_dir_ptr: *const u8,
    plugins_dir_len: u32,
    id_ptr: *const u8,
    id_len: u32,
    out_buf: *mut u8,
    cap: u32,
    out_len: *mut u32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe {
        string_out_impl(out_buf, cap, out_len, || {
            let dir = unsafe { arg_string(plugins_dir_ptr, plugins_dir_len)? };
            let id = unsafe { arg_string(id_ptr, id_len)? };
            let pdir = plugin_dir_by_id(Path::new(&dir), &id)?;
            let m = manifest::PluginManifest::load_from(&pdir)?;
            let (values, _types, _ranges, _options) =
                xuo_host::settings_store::merged_state(&pdir, &m.settings.item);
            Ok(serde_json::to_string(&values)?)
        })
    }))
    .unwrap_or(ERR_PANIC)
}

/// Записать значение настройки плагина (клик в UI настроек):
/// валидация по схеме, запись settings.toml в песочнице, обновление
/// живого реестра (если плагин загружен). 0 = успех.
#[unsafe(no_mangle)]
pub extern "C" fn xuo_settings_set(
    plugins_dir_ptr: *const u8,
    plugins_dir_len: u32,
    id_ptr: *const u8,
    id_len: u32,
    key_ptr: *const u8,
    key_len: u32,
    value_ptr: *const u8,
    value_len: u32,
) -> i32 {
    catch_unwind(AssertUnwindSafe(|| unsafe {
        settings_set_impl(
            plugins_dir_ptr,
            plugins_dir_len,
            id_ptr,
            id_len,
            key_ptr,
            key_len,
            value_ptr,
            value_len,
        )
    }))
    .unwrap_or(ERR_PANIC)
}

/// # Safety
/// Все указатели должны указывать на len байт читаемой памяти.
unsafe fn settings_set_impl(
    dir_ptr: *const u8,
    dir_len: u32,
    id_ptr: *const u8,
    id_len: u32,
    key_ptr: *const u8,
    key_len: u32,
    val_ptr: *const u8,
    val_len: u32,
) -> i32 {
    let dir = match unsafe { str_from_raw(dir_ptr, dir_len) } {
        Ok(s) => PathBuf::from(s),
        Err(_) => return ERR_ARGS,
    };
    let id = match unsafe { str_from_raw(id_ptr, id_len) } {
        Ok(s) => s,
        Err(_) => return ERR_ARGS,
    };
    let key = match unsafe { str_from_raw(key_ptr, key_len) } {
        Ok(s) => s,
        Err(_) => return ERR_ARGS,
    };
    let raw = match unsafe { str_from_raw(val_ptr, val_len) } {
        Ok(s) => s,
        Err(_) => return ERR_ARGS,
    };
    let value: serde_json::Value = match serde_json::from_str(&raw) {
        Ok(v) => v,
        Err(_) => return ERR_ARGS,
    };

    let plugins_dir = Path::new(&dir);
    let pdir = match plugin_dir_by_id(plugins_dir, &id) {
        Ok(p) => p,
        Err(_) => return ERR_NOT_FOUND,
    };
    let manifest = match manifest::PluginManifest::load_from(&pdir) {
        Ok(m) => m,
        Err(_) => return ERR_BAD_MANIFEST,
    };

    // Валидация по схеме + запись в песочницу плагина.
    let item = match manifest.settings.item.iter().find(|i| i.id == key) {
        Some(i) => i.clone(),
        None => return ERR_NOT_FOUND, // ключа нет в схеме
    };
    let ranges = if let (Some(min), Some(max)) = (item.min, item.max) {
        Some((min, max))
    } else {
        None
    };
    let normalized = match xuo_host::settings_store::validate_value(
        &item.kind,
        ranges.as_ref(),
        Some(item.options.len()),
        &value,
    ) {
        Ok(v) => v,
        Err(_) => return ERR_ARGS, // неверный тип/диапазон значения
    };

    // merged-карта: сохранённые поверх default; подменяем наш ключ.
    let (mut values, _t, _r, _o) =
        xuo_host::settings_store::merged_state(&pdir, &manifest.settings.item);
    values.insert(key.clone(), normalized.clone());

    // zig-guard protect: settings.toml обязан лежать в песочнице этого
    // плагина; чужие settings.toml / router.rout / manifest.toml — DENY.
    let settings_file = xuo_host::settings_store::file_path(&pdir);
    if xuo_host::guard::zig_guard_protect(plugins_dir, &id, &settings_file).is_err() {
        return ERR_ARGS; // запись отклонена стражем песочницы (недопустимый запрос)
    }
    if xuo_host::settings_store::save_json_values(&pdir, &values).is_err() {
        return ERR_INTERNAL;
    }

    // Живой реестр: обновляем in-memory настройки загруженного плагина,
    // чтобы plugin_init/хуки сразу видели новое значение (без ре-boot).
    {
        let mut guard = lock();
        if let Some(st) = guard.as_mut() {
            if let Some(registry) = st.registry.as_mut() {
                for p in &mut registry.plugins {
                    if p.id == id {
                        let plug = &mut p.store.data_mut().plugin;
                        if plug.settings.contains_key(&key) {
                            plug.settings.insert(key.clone(), normalized.clone());
                        }
                    }
                }
            }
        }
    }
    OK
}

/// Общий каркас «строка -> буфер C++» с двухфазным размером.
/// Замыкание возвращает UTF-8 строку либо anyhow-ошибку (маппится в коды).
fn string_out_impl(
    buf: *mut u8,
    cap: u32,
    out_len: *mut u32,
    produce: impl FnOnce() -> anyhow::Result<String>,
) -> i32 {
    if buf.is_null() || out_len.is_null() {
        return ERR_ARGS;
    }
    let json = match produce() {
        Ok(s) => s,
        Err(e) => {
            return map_anyhow_err(e);
        }
    };
    let bytes = json.as_bytes();
    let need = bytes.len() + 1;
    if need > cap as usize {
        unsafe { *out_len = need as u32 };
        return ERR_CAP;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, bytes.len());
        *buf.add(bytes.len()) = 0;
        *out_len = bytes.len() as u32;
    }
    OK
}

/// Маппинг anyhow-ошибки в код FFI (по тексту — грубая, но честная карта).
fn map_anyhow_err(e: anyhow::Error) -> i32 {
    let text = format!("{e:#}").to_lowercase();
    if text.contains("не найден") || text.contains("нет manifest.toml") {
        ERR_NOT_FOUND
    } else if text.contains("битый") || text.contains("невалид") || text.contains("manifest") {
        ERR_BAD_MANIFEST
    } else {
        ERR_INTERNAL
    }
}
