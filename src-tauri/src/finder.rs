//! Read Finder file URLs only from an explicit native Paste command. No
//! webview command can read the clipboard. Text fields use AppKit as usual.
use objc2::{sel, MainThreadMarker};
use objc2_app_kit::{NSApplication, NSPasteboard, NSPasteboardTypeFileURL};
use objc2_foundation::{NSString, NSURL};
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{AppHandle, Emitter, Listener, Manager, Runtime};

static FOLDER_TARGET: AtomicBool = AtomicBool::new(false);

pub fn listen<R: Runtime>(app: &AppHandle<R>) {
    app.listen("studio-folder-target", |event| {
        FOLDER_TARGET.store(event.payload() == "true", Ordering::Relaxed);
    });
}

// Finder commonly writes file:///.file/id=… references. Resolve them through
// Foundation, which tracks the item even after a rename. Never resolve a
// nonlocal host or turn a stale reference into a literal directory name.
fn path_url(value: &NSString) -> Option<String> {
    let url = NSURL::URLWithString(value)?;
    if !url.isFileURL()
        || url.host().is_some_and(|host| {
            let host = host.to_string();
            !host.is_empty() && !host.eq_ignore_ascii_case("localhost")
        })
    {
        return None;
    }
    if !url.isFileReferenceURL() {
        return Some(value.to_string());
    }
    let resolved = url.filePathURL()?;
    if resolved.isFileReferenceURL() {
        return None;
    }
    Some(resolved.absoluteString()?.to_string())
}

fn finder_urls() -> Option<Vec<String>> {
    let pasteboard = NSPasteboard::generalPasteboard();
    let revision = pasteboard.changeCount();
    let items = pasteboard.pasteboardItems()?;
    // SAFETY: AppKit exports this immutable type constant on all supported Macs.
    let kind = unsafe { NSPasteboardTypeFileURL };
    let first = items.iter().next()?.stringForType(kind)?;
    if items.count() != 1 || revision != pasteboard.changeCount() {
        // Show the one-folder warning without transferring any of the paths.
        return Some(Vec::new());
    }
    Some(path_url(&first).into_iter().collect())
}

pub fn paste<R: Runtime>(app: &AppHandle<R>) {
    let handle = app.clone();
    let _ = app.run_on_main_thread(move || {
        let Some(mtm) = MainThreadMarker::new() else {
            return;
        };
        if FOLDER_TARGET.load(Ordering::Relaxed) {
            if let Some(window) = handle.get_webview_window("main") {
                if window.is_focused().unwrap_or(false) {
                    if let Some(urls) = finder_urls() {
                        if window.emit_to("main", "studio-finder-paste", urls).is_ok() {
                            return;
                        }
                    }
                }
            }
        }
        // SAFETY: paste: is the standard single-sender responder action. A nil
        // target routes to the first responder, including native text fields.
        unsafe {
            NSApplication::sharedApplication(mtm).sendAction_to_from(sel!(paste:), None, None);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, path::PathBuf};
    use url::Url;

    #[test]
    fn copied_reference_follows_renamed_directory() {
        let root = std::env::temp_dir().join(format!("studio-finder-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let old = root.join("Before");
        let new = root.join("Café #1 & 2");
        fs::create_dir(&old).unwrap();
        let url =
            NSURL::fileURLWithPath_isDirectory(&NSString::from_str(old.to_str().unwrap()), true);
        let reference = url.fileReferenceURL().unwrap();
        assert!(reference.isFileReferenceURL());
        let value = reference.absoluteString().unwrap();
        fs::rename(old, &new).unwrap();
        let resolved = path_url(&value).unwrap();
        let received: PathBuf = Url::parse(&resolved).unwrap().to_file_path().unwrap();
        assert_eq!(
            received.canonicalize().unwrap(),
            new.canonicalize().unwrap()
        );
        fs::remove_dir(new).unwrap();
        assert!(path_url(&value).is_none());
        fs::remove_dir(root).unwrap();
    }

    #[test]
    fn ordinary_file_urls_are_preserved_and_remote_hosts_refused() {
        for invalid in [
            "https://example.org/test",
            "file://files.example.org/private",
            "not a URL",
        ] {
            assert!(path_url(&NSString::from_str(invalid)).is_none());
        }
        let url = "file:///Volumes/Photo%20Card/Day%201/";
        assert_eq!(path_url(&NSString::from_str(url)).as_deref(), Some(url));
    }
}
