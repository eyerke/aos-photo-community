#![cfg_attr(not(target_os = "macos"), allow(dead_code))]

//! Bookmark store shared with the Python engine.
//!
//! `bookmarks.json` in the data directory is the contract. The UI receives a
//! bookmark id. The resolved path stays in this file. On macOS the shell
//! fills `bookmark_b64` from NSURL. On Linux a typed path is a non-scoped
//! record with the same shape. Field names match `engine/aos_engine/bookmarks.py`.

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use base64::Engine;
use serde::{Deserialize, Serialize};

use crate::error::Msg;

pub const FILE_NAME: &str = "bookmarks.json";
const LOCK_NAME: &str = "bookmarks.lock";
const VERSION: u32 = 1;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Store {
    pub version: u32,
    pub bookmarks: Vec<BookmarkEntry>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct BookmarkEntry {
    pub id: String,
    pub label: String,
    pub resolved_path: String,
    pub bookmark_b64: Option<String>,
    pub security_scoped: bool,
    pub read_only: bool,
    pub platform: String,
    pub stale: bool,
}

/// What the UI is allowed to see. The resolved path is not included.
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct PickedFolder {
    pub bookmark_id: String,
    pub label: String,
}

#[derive(Debug, Clone, Copy, Serialize, PartialEq, Eq)]
pub struct RefreshReport {
    pub refreshed: usize,
    pub failed: usize,
    pub platform: &'static str,
}

pub struct Draft {
    pub label: String,
    pub resolved_path: PathBuf,
    pub bookmark_b64: Option<String>,
    pub security_scoped: bool,
    pub stale: bool,
    pub platform: &'static str,
}

impl Store {
    fn empty() -> Self {
        Self {
            version: VERSION,
            bookmarks: Vec::new(),
        }
    }
}

pub fn insert(data_dir: &Path, draft: Draft) -> Result<PickedFolder, Msg> {
    let resolved = draft.resolved_path.display().to_string();
    let label = if draft.label.is_empty() {
        draft
            .resolved_path
            .file_name()
            .and_then(|name| name.to_str())
            .unwrap_or("Folder")
            .to_string()
    } else {
        draft.label
    };
    update(data_dir, |store| {
        if let Some(existing) = store
            .bookmarks
            .iter_mut()
            .find(|entry| entry.resolved_path == resolved)
        {
            existing.label = label.clone();
            existing.stale = draft.stale;
            if draft.bookmark_b64.is_some() {
                existing.bookmark_b64 = draft.bookmark_b64.clone();
                existing.security_scoped = draft.security_scoped;
                existing.platform = draft.platform.to_string();
            }
            return PickedFolder {
                bookmark_id: existing.id.clone(),
                label: existing.label.clone(),
            };
        }
        let id = new_id();
        store.bookmarks.push(BookmarkEntry {
            id: id.clone(),
            label: label.clone(),
            resolved_path: resolved,
            bookmark_b64: draft.bookmark_b64.clone(),
            security_scoped: draft.security_scoped,
            read_only: true,
            platform: draft.platform.to_string(),
            stale: draft.stale,
        });
        PickedFolder {
            bookmark_id: id,
            label,
        }
    })
}

pub fn update<T>(data_dir: &Path, body: impl FnOnce(&mut Store) -> T) -> Result<T, Msg> {
    fs::create_dir_all(data_dir)?;
    let lock_path = data_dir.join(LOCK_NAME);
    let lock = OpenOptions::new()
        .create(true)
        .write(true)
        .truncate(false)
        .open(&lock_path)?;
    lock_exclusive(&lock)?;
    let path = data_dir.join(FILE_NAME);
    let mut store = read_store(&path)?;
    let value = body(&mut store);
    write_store(&path, &store)?;
    unlock(&lock)?;
    Ok(value)
}

#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
pub fn encode_bookmark(bytes: &[u8]) -> String {
    base64::engine::general_purpose::STANDARD.encode(bytes)
}

#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
pub fn decode_bookmark(text: &str) -> Result<Vec<u8>, Msg> {
    base64::engine::general_purpose::STANDARD
        .decode(text.trim())
        .map_err(|err| Msg::new(format!("bookmark bytes: {err}")))
}

fn read_store(path: &Path) -> Result<Store, Msg> {
    if !path.is_file() {
        return Ok(Store::empty());
    }
    let text = fs::read_to_string(path)?;
    if text.trim().is_empty() {
        return Ok(Store::empty());
    }
    let store: Store = serde_json::from_str(&text)?;
    if store.version != VERSION {
        return Err(Msg::new("bookmarks.json is not version 1"));
    }
    Ok(store)
}

fn write_store(path: &Path, store: &Store) -> Result<(), Msg> {
    let tmp = path.with_extension("json.tmp");
    let text = serde_json::to_string_pretty(store)?;
    {
        let mut file = OpenOptions::new()
            .create(true)
            .write(true)
            .truncate(true)
            .open(&tmp)?;
        file.write_all(text.as_bytes())?;
        file.write_all(b"\n")?;
    }
    fs::rename(&tmp, path)?;
    Ok(())
}

fn new_id() -> String {
    let mut bytes = [0u8; 6];
    if getrandom::fill(&mut bytes).is_err() {
        let tick = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_nanos())
            .unwrap_or(1);
        let raw = tick.to_le_bytes();
        bytes.copy_from_slice(&raw[..6]);
    }
    let mut hex = String::with_capacity(12);
    for byte in bytes {
        hex.push_str(&format!("{byte:02x}"));
    }
    format!("bk_{hex}")
}

fn lock_exclusive(file: &fs::File) -> Result<(), Msg> {
    #[cfg(unix)]
    {
        use std::os::unix::io::AsRawFd;
        let rc = unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX) };
        if rc != 0 {
            return Err(Msg::new("could not lock bookmarks"));
        }
    }
    #[cfg(not(unix))]
    {
        let _ = file;
    }
    Ok(())
}

fn unlock(file: &fs::File) -> Result<(), Msg> {
    #[cfg(unix)]
    {
        use std::os::unix::io::AsRawFd;
        let rc = unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_UN) };
        if rc != 0 {
            return Err(Msg::new("could not unlock bookmarks"));
        }
    }
    #[cfg(not(unix))]
    {
        let _ = file;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn scratch() -> PathBuf {
        // Parallel tests can share a clock tick. Never remove a directory
        // that another test may already be using.
        loop {
            let dir = std::env::temp_dir().join(format!("aos-bookmarks-{}", new_id()));
            match fs::create_dir(&dir) {
                Ok(()) => return dir,
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(e) => panic!("Could not create bookmark test folder: {e}"),
            }
        }
    }

    #[test]
    fn insert_hides_the_path_and_reuses_the_id() {
        let dir = scratch();
        let folder = dir.join("sample-shoot");
        fs::create_dir(&folder).unwrap();
        let first = insert(
            &dir,
            Draft {
                label: "sample-shoot".into(),
                resolved_path: folder.clone(),
                bookmark_b64: None,
                security_scoped: false,
                stale: false,
                platform: "fallback",
            },
        )
        .unwrap();
        let value = serde_json::to_value(&first).unwrap();
        assert!(value.get("resolved_path").is_none());
        assert!(value.get("path").is_none());
        assert_eq!(value["label"], "sample-shoot");
        assert!(first.bookmark_id.starts_with("bk_"));
        let raw = fs::read_to_string(dir.join(FILE_NAME)).unwrap();
        assert!(raw.contains("resolved_path"));
        assert!(raw.contains("\"platform\": \"fallback\""));
        assert!(raw.contains("\"read_only\": true"));
        let second = insert(
            &dir,
            Draft {
                label: "sample-shoot".into(),
                resolved_path: folder,
                bookmark_b64: Some("YQ==".into()),
                security_scoped: true,
                stale: false,
                platform: "macos",
            },
        )
        .unwrap();
        assert_eq!(second.bookmark_id, first.bookmark_id);
        let store = read_store(&dir.join(FILE_NAME)).unwrap();
        assert_eq!(store.bookmarks.len(), 1);
        assert_eq!(store.bookmarks[0].platform, "macos");
        assert!(store.bookmarks[0].security_scoped);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn reads_the_python_store() {
        let dir = scratch();
        fs::write(
            dir.join(FILE_NAME),
            r#"{
  "version": 1,
  "bookmarks": [{
    "id": "bk_abc123",
    "label": "sample-shoot",
    "resolved_path": "/tmp/sample-shoot",
    "bookmark_b64": null,
    "security_scoped": false,
    "read_only": true,
    "platform": "fallback",
    "stale": false
  }]
}
"#,
        )
        .unwrap();
        let store = read_store(&dir.join(FILE_NAME)).unwrap();
        assert_eq!(store.bookmarks[0].id, "bk_abc123");
        assert_eq!(store.bookmarks[0].bookmark_b64, None);
        assert!(!store.bookmarks[0].security_scoped);
        let _ = fs::remove_dir_all(&dir);
    }
}
