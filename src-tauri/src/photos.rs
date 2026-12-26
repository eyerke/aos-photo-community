//! Add-only Apple Photos handoff. The webview supplies a job ID and count,
//! never files. Only the authenticated engine resolves the completed receipt.
use crate::{DataDir, DeliveryEngine};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    ffi::{c_char, CString},
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicBool, AtomicUsize, Ordering},
        Mutex,
    },
    time::Duration,
};
use tauri::Manager;

extern "C" {
    fn aos_photos_confirm(count: usize, stopped: extern "C" fn() -> i32) -> i32;
    fn aos_photos_save(bytes: *const u8, len: usize, name: *const c_char) -> i32;
}

static ACTIVE: Mutex<Option<String>> = Mutex::new(None);
static CURRENT: AtomicUsize = AtomicUsize::new(0);
static STOP: AtomicBool = AtomicBool::new(false);

extern "C" fn stopped() -> i32 {
    i32::from(STOP.load(Ordering::Acquire))
}

#[derive(Deserialize)]
struct Photo {
    path: PathBuf,
    size: u64,
    identity: [i128; 3],
}

impl Photo {
    fn read(&self) -> Option<(CString, Vec<u8>)> {
        let name = self.path.file_name()?.to_str()?;
        let ext = self.path.extension()?.to_str()?;
        if !matches!(ext.to_ascii_lowercase().as_str(), "jpg" | "jpeg")
            || !self.path.is_absolute()
            || !(3..=128 * 1024 * 1024).contains(&self.size)
        {
            return None;
        }
        let mut file = OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
            .open(&self.path)
            .ok()?;
        let intact = |file: &File| {
            file.metadata().is_ok_and(|s| {
                s.is_file()
                    && s.len() == self.size
                    && self.identity
                        == [
                            s.dev() as i128,
                            s.ino() as i128,
                            s.mtime() as i128 * 1_000_000_000 + s.mtime_nsec() as i128,
                        ]
            })
        };
        if !intact(&file) {
            return None;
        }
        let mut data = vec![0; self.size as usize];
        file.read_exact(&mut data).ok()?;
        if !intact(&file) || !data.starts_with(&[0xff, 0xd8, 0xff]) {
            return None;
        }
        Some((CString::new(name).ok()?, data))
    }
}

#[derive(Debug, Serialize, Default)]
pub(crate) struct Report {
    added: usize,
    skipped: usize,
    status: &'static str,
}

fn transfer(
    dir: &Path,
    photos: &[Photo],
    confirm: impl FnOnce(usize) -> i32,
    mut save: impl FnMut(&CString, &[u8]) -> bool,
    stop: &AtomicBool,
) -> Report {
    let status = match confirm(photos.len()) {
        1 => "done",
        0 => "cancelled",
        -1 => "denied",
        -3 => "timeout",
        _ => "unavailable",
    };
    let mut out = Report {
        status,
        ..Report::default()
    };
    if out.status != "done" {
        return out;
    }
    for (index, photo) in photos.iter().enumerate() {
        CURRENT.store(index + 1, Ordering::Release);
        if stop.load(Ordering::Acquire) {
            out.status = "cancelled";
            break;
        }
        let Some((name, bytes)) = photo.read() else {
            out.status = "changed";
            break;
        };
        let key = format!("{:x}", Sha256::digest(&bytes));
        if stop.load(Ordering::Acquire) {
            out.status = "cancelled";
            break;
        }
        // Reserve before calling PhotoKit. A crash between a successful import
        // and its receipt must never cause a silent duplicate on the next run.
        let path = dir.join(key);
        if fs::create_dir_all(dir).is_err() {
            out.status = "storage";
            break;
        }
        let mut marker = match OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&path)
        {
            Ok(file) => file,
            Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => {
                if fs::read(&path).is_ok_and(|v| v == b"added") {
                    out.skipped += 1;
                    continue;
                }
                out.status = "uncertain";
                break;
            }
            Err(_) => {
                out.status = "storage";
                break;
            }
        };
        if marker.sync_all().is_err() || File::open(dir).and_then(|d| d.sync_all()).is_err() {
            let _ = fs::remove_file(&path);
            out.status = "storage";
            break;
        }
        if stop.load(Ordering::Acquire) || !save(&name, &bytes) {
            let _ = fs::remove_file(&path);
            out.status = if stop.load(Ordering::Acquire) {
                "cancelled"
            } else {
                "failed"
            };
            break;
        }
        out.added += 1;
        if marker
            .write_all(b"added")
            .and_then(|_| marker.sync_all())
            .is_err()
        {
            out.status = "uncertain";
            break;
        }
    }
    out
}

#[tauri::command]
pub(crate) fn photos_progress(job: String) -> usize {
    if ACTIVE.lock().unwrap().as_deref() == Some(job.as_str()) {
        CURRENT.load(Ordering::Acquire)
    } else {
        0
    }
}

#[tauri::command]
pub(crate) fn stop_photos(job: String) {
    if ACTIVE.lock().unwrap().as_deref() == Some(job.as_str()) {
        STOP.store(true, Ordering::Release);
    }
}

#[tauri::command]
pub(crate) async fn add_to_photos(
    window: tauri::WebviewWindow,
    job: String,
    count: usize,
) -> Result<Report, String> {
    if !job.starts_with("job_")
        || job.len() > 64
        || !job.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
        || count == 0
    {
        return Err("Invalid export.".into());
    }
    let engine = window.state::<DeliveryEngine>();
    let (port, token) = (engine.0, engine.1.clone());
    let dir = window.state::<DataDir>().0.join("photos-receipts");
    tauri::async_runtime::spawn_blocking(move || {
        {
            let mut active = ACTIVE.lock().unwrap();
            if active.is_some() {
                return Err("Another Photos import is active.".into());
            }
            CURRENT.store(0, Ordering::Release);
            STOP.store(false, Ordering::Release);
            *active = Some(job.clone());
        }
        struct Reset;
        impl Drop for Reset {
            fn drop(&mut self) {
                *ACTIVE.lock().unwrap() = None;
            }
        }
        let _reset = Reset;
        let url = format!("http://127.0.0.1:{port}/export/delivery/jobs/{job}/photos-receipt");
        let response = ureq::AgentBuilder::new()
            .redirects(0)
            .build()
            .get(&url)
            .timeout(Duration::from_secs(30))
            .set("Authorization", &format!("Bearer {token}"))
            .call()
            .map_err(|_| "Export unavailable.")?;
        let photos: Vec<Photo> =
            serde_json::from_reader(response.into_reader()).map_err(|_| "Invalid receipt.")?;
        if photos.len() != count {
            return Err("Export count changed.".into());
        }
        if STOP.load(Ordering::Acquire) {
            return Ok(Report {
                status: "cancelled",
                ..Report::default()
            });
        }
        // Both FFI calls are synchronous on this worker. The immutable slices
        // and NUL-terminated filename live until Photos has copied the data.
        Ok(transfer(
            &dir,
            &photos,
            |n| unsafe { aos_photos_confirm(n, stopped) },
            |name, data| unsafe { aos_photos_save(data.as_ptr(), data.len(), name.as_ptr()) == 1 },
            &STOP,
        ))
    })
    .await
    .map_err(|err| err.to_string())?
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture(test: &str) -> (PathBuf, Vec<Photo>) {
        let root = std::env::temp_dir().join(format!("aos-photos-{}-{test}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let photos = (1..=3)
            .map(|n| {
                let path = root.join(format!("Café {n}.jpg"));
                fs::write(&path, [0xff, 0xd8, 0xff, n]).unwrap();
                let s = path.metadata().unwrap();
                Photo {
                    path,
                    size: 4,
                    identity: [
                        s.dev() as i128,
                        s.ino() as i128,
                        s.mtime() as i128 * 1_000_000_000 + s.mtime_nsec() as i128,
                    ],
                }
            })
            .collect();
        (root, photos)
    }

    #[test]
    fn cancellation_and_denial_create_no_files() {
        let (root, photos) = fixture("denial");
        for (code, status) in [
            (0, "cancelled"),
            (-1, "denied"),
            (-2, "unavailable"),
            (-3, "timeout"),
        ] {
            let result = transfer(
                &root.join("receipts"),
                &photos,
                |_| code,
                |_, _| panic!(),
                &AtomicBool::new(false),
            );
            assert_eq!(result.status, status);
            assert!(!root.join("receipts").exists());
        }
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn failed_import_retries_only_unsaved_and_skips_duplicate_bytes() {
        let (root, photos) = fixture("partial");
        let dir = root.join("receipts");
        let stop = AtomicBool::new(false);
        let result = transfer(
            &dir,
            &photos,
            |n| {
                assert_eq!(n, 3);
                1
            },
            |_, b| b[3] != 2,
            &stop,
        );
        assert_eq!((result.status, result.added), ("failed", 1));
        let result = transfer(
            &dir,
            &photos,
            |_| 1,
            |_, b| {
                assert_ne!(b[3], 1);
                true
            },
            &stop,
        );
        assert_eq!(
            (result.status, result.added, result.skipped),
            ("done", 2, 1)
        );
        let result = transfer(&dir, &photos, |_| 1, |_, _| panic!(), &stop);
        assert_eq!(result.skipped, 3);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn stop_finishes_current_photo_and_crash_reservation_blocks_retry() {
        let (root, photos) = fixture("stop");
        let dir = root.join("receipts");
        let stop = AtomicBool::new(false);
        let result = transfer(
            &dir,
            &photos,
            |_| 1,
            |_, _| {
                stop.store(true, Ordering::Release);
                true
            },
            &stop,
        );
        assert_eq!((result.status, result.added), ("cancelled", 1));
        stop.store(false, Ordering::Release);
        let marker = fs::read_dir(&dir).unwrap().next().unwrap().unwrap().path();
        fs::write(marker, b"").unwrap();
        let result = transfer(&dir, &photos, |_| 1, |_, _| panic!(), &stop);
        assert_eq!(result.status, "uncertain");
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn changed_or_linked_photo_stops_import() {
        let (root, photos) = fixture("changed");
        let dir = root.join("receipts");
        let path = &photos[0].path;
        let moved = path.with_extension("bak");
        fs::rename(path, &moved).unwrap();
        std::os::unix::fs::symlink(&moved, path).unwrap();
        assert!(photos[0].read().is_none());
        fs::remove_file(path).unwrap();
        fs::write(path, [0xff, 0xd8, 0xff, 3]).unwrap();
        let result = transfer(
            &dir,
            &photos,
            |_| 1,
            |_, _| panic!(),
            &AtomicBool::new(false),
        );
        assert_eq!(result.status, "changed");
        fs::remove_dir_all(root).unwrap();
    }
}
