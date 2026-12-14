//! Контейнер плагинов xuoGram — формат `.moi`.
//!
//! Раскладка байтов (little-endian):
//!
//! ```text
//! offset  size  field
//! 0       4     magic "MOI1"
//! 4       2     format version (u16, = 1)
//! 6       2     reserved (u16, = 0)
//! 8       4     file_count (u32)
//! -- повторяется file_count раз:
//!    2+      u32      path_len
//!            path_len  path (utf-8, всегда '/' как разделитель, без '..' и ведущего '/')
//!            u32       crc32 содержимого
//!            u64       content_len
//!            content_len  content bytes
//! ```

use anyhow::{bail, ensure, Context, Result};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};

pub const MAGIC: &[u8; 4] = b"MOI1";
pub const VERSION: u16 = 1;

#[derive(Debug, Clone)]
pub struct MoiEntry {
    pub path: String,
    pub content: Vec<u8>,
}

#[derive(Debug)]
pub struct MoiArchive {
    pub entries: Vec<MoiEntry>,
}

impl MoiArchive {
    /// Собрать архив из директории (рекурсивно, все файлы).
    pub fn pack_dir(dir: &Path) -> Result<Vec<u8>> {
        ensure!(dir.is_dir(), "{} не является директорией", dir.display());
        let mut entries = Vec::new();
        collect(dir, dir, &mut entries)?;
        // Детерминированный порядок: по пути.
        entries.sort_by(|a, b| a.path.cmp(&b.path));
        Ok(pack_entries(&entries))
    }

    /// Распарсить архив из байтов, проверяя magic и CRC каждого файла.
    pub fn parse(bytes: &[u8]) -> Result<Self> {
        let mut cur = Cursor::new(bytes);
        let mut magic = [0u8; 4];
        cur.read_exact(&mut magic)?;
        ensure!(&magic == MAGIC, "не .moi архив (bad magic)");
        let version = cur.read_u16()?;
        ensure!(version == VERSION, "неподдерживаемая версия .moi: {version}");
        let _reserved = cur.read_u16()?;
        let count = cur.read_u32()?;
        let mut entries = Vec::with_capacity(count as usize);
        for _ in 0..count {
            let path_len = cur.read_u32()? as usize;
            ensure!(path_len <= 4096, "слишком длинный путь в архиве");
            let mut path_buf = vec![0u8; path_len];
            cur.read_exact(&mut path_buf)?;
            let path = String::from_utf8(path_buf).context("путь не utf-8")?;
            validate_entry_path(&path)?;
            let crc = cur.read_u32()?;
            let len = cur.read_u64()? as usize;
            ensure!(len <= bytes.len(), "битый архив: длина файла вылезает за контейнер");
            let mut content = vec![0u8; len];
            cur.read_exact(&mut content)?;
            let actual = crc32fast::hash(&content);
            ensure!(actual == crc, "CRC не сошёлся для {path}");
            entries.push(MoiEntry { path, content });
        }
        Ok(Self { entries })
    }

    /// Распаковать в dest. Пути уже валидированы при parse — писать
    /// можно только внутрь dest.
    pub fn unpack_into(&self, dest: &Path) -> Result<()> {
        // Страховка №2: лексическая проверка префикса. canonicalize() здесь
        // нельзя — файлы ещё НЕ существуют на диске (canonicalize падает и
        // оставляет относительный путь, который не начинается с корня).
        // Пути архива уже валидированы (без '..', backslash, абсолютных),
        // поэтому лексическая нормализация даёт корректный результат.
        let root_abs = normalize_lexical(&absolutize(dest));
        for e in &self.entries {
            let out = dest.join(&e.path);
            let out_abs = normalize_lexical(&absolutize(&out));
            ensure!(out_abs.starts_with(&root_abs), "путь {} вне директории назначения", e.path);
            if let Some(parent) = out.parent() {
                std::fs::create_dir_all(parent)?;
            }
            std::fs::write(&out, &e.content)
                .with_context(|| format!("запись {}", out.display()))?;
        }
        Ok(())
    }
}

/// Строгая валидация пути внутри архива: только относительный POSIX-путь
/// без выхода наверх и без абсолютных путей / дисков.
pub fn validate_entry_path(path: &str) -> Result<()> {    ensure!(!path.is_empty(), "пустой путь в архиве");
    ensure!(!path.starts_with('/'), "абсолютный путь в архиве: {path}");
    ensure!(!path.contains('\\'), "backslash в пути архива: {path}");
    ensure!(!path.contains(':'), "диск/поток в пути архива: {path}");
    for part in path.split('/') {
        ensure!(part != "..", "выход за корень архива: {path}");
        ensure!(!part.is_empty(), "пустая секция пути: {path}");
        ensure!(part != ".", "секция '.' в пути: {path}");
    }
    Ok(())
}

/// Абсолютизировать путь относительно cwd без требования существования.
fn absolutize(p: &Path) -> PathBuf {
    if p.is_absolute() {
        p.to_path_buf()
    } else {
        std::env::current_dir()
            .unwrap_or_else(|_| PathBuf::from("."))
            .join(p)
    }
}

/// Лексическая нормализация: убрать "." и ".." без обращения к ФС.
fn normalize_lexical(p: &Path) -> PathBuf {
    use std::path::Component;
    let mut out = PathBuf::new();
    for c in p.components() {
        match c {
            Component::CurDir => {}
            Component::ParentDir => {
                out.pop();
            }
            other => out.push(other.as_os_str()),
        }
    }
    out
}

fn collect(root: &Path, dir: &Path, out: &mut Vec<MoiEntry>) -> Result<()> {
    for e in std::fs::read_dir(dir)? {
        let e = e?;
        let ft = e.file_type()?;
        if ft.is_symlink() {
            // Символические ссылки в исходниках плагина не пакуем.
            continue;
        }
        let p = e.path();
        if ft.is_dir() {
            collect(root, &p, out)?;
        } else {
            let rel = p
                .strip_prefix(root)
                .expect("read_dir не выходит за корень");
            let rel_str = rel
                .components()
                .map(|c| c.as_os_str().to_string_lossy().replace('\\', "/"))
                .collect::<Vec<_>>()
                .join("/");
            validate_entry_path(&rel_str)?;
            let content = std::fs::read(&p)?;
            out.push(MoiEntry { path: rel_str, content });
        }
    }
    Ok(())
}

fn pack_entries(entries: &[MoiEntry]) -> Vec<u8> {
    let mut buf = Vec::with_capacity(1 << 16);
    buf.extend_from_slice(MAGIC);
    buf.extend_from_slice(&VERSION.to_le_bytes());
    buf.extend_from_slice(&0u16.to_le_bytes());
    buf.extend_from_slice(&(entries.len() as u32).to_le_bytes());
    for e in entries {
        let pb = e.path.as_bytes();
        buf.extend_from_slice(&(pb.len() as u32).to_le_bytes());
        buf.extend_from_slice(pb);
        buf.extend_from_slice(&crc32fast::hash(&e.content).to_le_bytes());
        buf.extend_from_slice(&(e.content.len() as u64).to_le_bytes());
        buf.extend_from_slice(&e.content);
    }
    buf
}

/// Простой LE-курсор с хелперами.
struct Cursor<'a> {
    data: &'a [u8],
    pos: usize,
}

impl<'a> Cursor<'a> {
    fn new(data: &'a [u8]) -> Self {
        Self { data, pos: 0 }
    }
    fn read_exact(&mut self, out: &mut [u8]) -> Result<()> {
        ensure!(self.pos + out.len() <= self.data.len(), "обрыв архива");
        out.copy_from_slice(&self.data[self.pos..self.pos + out.len()]);
        self.pos += out.len();
        Ok(())
    }
    fn read_u16(&mut self) -> Result<u16> {
        let mut b = [0u8; 2];
        self.read_exact(&mut b)?;
        Ok(u16::from_le_bytes(b))
    }
    fn read_u32(&mut self) -> Result<u32> {
        let mut b = [0u8; 4];
        self.read_exact(&mut b)?;
        Ok(u32::from_le_bytes(b))
    }
    fn read_u64(&mut self) -> Result<u64> {
        let mut b = [0u8; 8];
        self.read_exact(&mut b)?;
        Ok(u64::from_le_bytes(b))
    }
}

/// CLI-хелперы: pack/unpack файлов .moi.
pub mod cli {
    use super::*;

    pub fn pack(dir: &Path, out: &Path) -> Result<()> {
        let bytes = MoiArchive::pack_dir(dir)?;
        std::fs::write(out, bytes)?;
        println!("упаковано {} ({} байт)", out.display(), std::fs::metadata(out)?.len());
        Ok(())
    }

    pub fn unpack(moi: &Path, dest: &Path) -> Result<()> {
        let raw = std::fs::read(moi)?;
        let arch = MoiArchive::parse(&raw)?;
        std::fs::create_dir_all(dest)?;
        arch.unpack_into(dest)?;
        println!("распаковано {} записей в {}", arch.entries.len(), dest.display());
        Ok(())
    }
}
