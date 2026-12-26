//! macOS-only AppKit and Foundation calls.
//!
//! Not compiled on Linux. NSOpenPanel and NSURL bookmarks run on the main
//! thread. `NSProcessInfo.beginActivity` runs on the power-watcher thread.
//! Nothing in this file was executed in the Linux harness. A Mac has to
//! confirm the panel, bookmark resolution, and that a long export stays out
//! of App Nap.
//!
//! Security-scoped bookmarks are requested first (read-only). An unsandboxed
//! app often cannot create that scope, so the plain bookmark is the fallback.
//! The blob is stored either way. Entitlements are unchanged.

use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use objc2::rc::{autoreleasepool, Retained};
use objc2::runtime::{Bool, ProtocolObject};
use objc2::MainThreadMarker;
use objc2_app_kit::{NSModalResponseOK, NSOpenPanel};
use objc2_foundation::{
    NSActivityOptions, NSData, NSError, NSObjectProtocol, NSProcessInfo, NSString, NSURL,
    NSURLBookmarkCreationOptions, NSURLBookmarkResolutionOptions,
};
use tauri::AppHandle;

use crate::bookmarks::{self, Draft, PickedFolder, RefreshReport};
use crate::power::{self, PowerAction, PowerGate};

static HELD_URLS: Mutex<Vec<Retained<NSURL>>> = Mutex::new(Vec::new());

pub fn show_launch_error(message: &str) {
    if let Some(mtm) = MainThreadMarker::new() {
        let alert = objc2_app_kit::NSAlert::new(mtm);
        alert.setMessageText(&NSString::from_str("Studio—Y Photo couldn’t start"));
        alert.setInformativeText(&NSString::from_str(message));
        alert.runModal();
    }
}

pub fn pick_folder_on_main(app: &AppHandle, data_dir: PathBuf) -> Result<PickedFolder, String> {
    let (tx, rx) = std::sync::mpsc::channel();
    app.run_on_main_thread(move || {
        let _ = tx.send(pick_directory(&data_dir));
    })
    .map_err(|err| err.to_string())?;
    rx.recv().map_err(|err| err.to_string())?
}

pub fn refresh_stored(data_dir: &Path) -> Result<RefreshReport, String> {
    let mut refreshed = 0usize;
    let mut failed = 0usize;
    bookmarks::update(data_dir, |store| {
        for entry in &mut store.bookmarks {
            let Some(encoded) = entry.bookmark_b64.clone() else {
                continue;
            };
            let bytes = match bookmarks::decode_bookmark(&encoded) {
                Ok(bytes) => bytes,
                Err(_) => {
                    entry.stale = true;
                    failed += 1;
                    continue;
                }
            };
            match resolve_blob(&bytes, entry.security_scoped) {
                Ok(resolved) => {
                    entry.resolved_path = resolved.path.display().to_string();
                    entry.stale = resolved.stale || !resolved.path.is_dir();
                    entry.platform = "macos".to_string();
                    refreshed += 1;
                    if entry.stale {
                        failed += 1;
                    }
                }
                Err(_) => {
                    entry.stale = true;
                    failed += 1;
                }
            }
        }
    })
    .map_err(|err| err.to_string())?;
    Ok(RefreshReport {
        refreshed,
        failed,
        platform: "macos",
    })
}

pub fn spawn_power_watcher(data_dir: PathBuf) {
    thread::spawn(move || {
        let mut gate = PowerGate::default();
        let mut token: Option<Retained<ProtocolObject<dyn NSObjectProtocol>>> = None;
        let file = data_dir.join("power-activity.json");
        loop {
            match gate.apply(power::read_power_signal(&file)) {
                PowerAction::Begin(reason) => {
                    token = Some(begin_user_activity(&reason));
                }
                PowerAction::End => {
                    if let Some(current) = token.take() {
                        end_user_activity(&current);
                    }
                }
                PowerAction::None => {}
            }
            thread::sleep(Duration::from_millis(400));
        }
    });
}

// Transient picks never create bookmarks or start a security scope.
pub fn choose_photo_folder(app: &AppHandle, purpose: String) -> Result<Option<String>, String> {
    let (tx, rx) = std::sync::mpsc::channel();
    app.run_on_main_thread(move || {
        let result = choose_local_item(&purpose).and_then(|choice| {
            choice.as_deref().map(url_path).transpose()
                .map(|path| path.map(|p| p.to_string_lossy().into_owned()))
        });
        let _ = tx.send(result);
    })
    .map_err(|err| err.to_string())?;
    rx.recv().map_err(|err| err.to_string())?
}

fn choose_local_item(purpose: &str) -> Result<Option<Retained<NSURL>>, String> {
    let (message, create) = match purpose {
        "source" => ("Choose the folder containing your photos", false),
        "primary" => ("Choose the primary backup destination", true),
        "secondary" => ("Choose the second backup destination", true),
        "training" => ("Choose a folder of examples for your personal style", false),
        "catalog" => ("Choose a closed Lightroom Classic catalog (.lrcat)", false),
        _ => return Err("Unknown picker purpose".into()),
    };
    let mtm = MainThreadMarker::new().ok_or("NSOpenPanel must run on the main thread")?;
    let panel = NSOpenPanel::openPanel(mtm);
    let catalog = purpose == "catalog";
    panel.setCanChooseFiles(catalog);
    panel.setCanChooseDirectories(!catalog);
    if catalog {
        use objc2_foundation::NSArray;
        use objc2_uniform_type_identifiers::UTType;
        let kind = UTType::typeWithFilenameExtension(&NSString::from_str("lrcat"))
            .ok_or("Could not identify Lightroom catalogs.")?;
        panel.setAllowedContentTypes(&NSArray::from_retained_slice(&[kind]));
        panel.setAllowsOtherFileTypes(false);
    }
    panel.setAllowsMultipleSelection(false);
    panel.setCanCreateDirectories(create);
    let prompt = NSString::from_str("Choose");
    let message = NSString::from_str(message);
    panel.setPrompt(Some(&prompt));
    panel.setMessage(Some(&message));
    if panel.runModal() != NSModalResponseOK {
        return Ok(None);
    }
    let url = panel
        .URL()
        .ok_or_else(|| "The panel did not return a selection.".to_string())?;
    Ok(Some(url))
}

fn pick_directory(data_dir: &Path) -> Result<PickedFolder, String> {
    let url = choose_local_item("source")?.ok_or("cancelled")?;
    let fallback = url_path(&url)?;
    if !fallback.is_dir() {
        return Err("Choose a folder of raw files.".into());
    }
    let (bytes, security_scoped) = match bookmark_bytes(&url) {
        Ok((bytes, scoped)) => (Some(bytes), scoped),
        Err(err) => {
            eprintln!("Studio—Y Photo bookmark: {err}");
            (None, false)
        }
    };
    let (path, stale, encoded) = if let Some(bytes) = bytes {
        let encoded = bookmarks::encode_bookmark(&bytes);
        match resolve_blob(&bytes, security_scoped) {
            Ok(resolved) => (resolved.path, resolved.stale, Some(encoded)),
            Err(err) => {
                eprintln!("Studio—Y Photo bookmark resolve: {err}");
                (fallback, false, Some(encoded))
            }
        }
    } else {
        (fallback, false, None)
    };
    let label = path
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("Folder")
        .to_string();
    bookmarks::insert(
        data_dir,
        Draft {
            label,
            resolved_path: path,
            bookmark_b64: encoded,
            security_scoped,
            stale,
            platform: "macos",
        },
    )
    .map_err(|err| err.to_string())
}

fn bookmark_bytes(url: &NSURL) -> Result<(Vec<u8>, bool), String> {
    let scoped = NSURLBookmarkCreationOptions::WithSecurityScope
        | NSURLBookmarkCreationOptions::SecurityScopeAllowOnlyReadAccess;
    match url.bookmarkDataWithOptions_includingResourceValuesForKeys_relativeToURL_error(
        scoped, None, None,
    ) {
        Ok(data) => Ok((data.to_vec(), true)),
        Err(scoped_err) => {
            let plain = NSURLBookmarkCreationOptions::empty();
            match url.bookmarkDataWithOptions_includingResourceValuesForKeys_relativeToURL_error(
                plain, None, None,
            ) {
                Ok(data) => Ok((data.to_vec(), false)),
                Err(err) => Err(format!(
                    "security-scoped bookmark failed ({}); plain bookmark failed ({})",
                    ns_error(&scoped_err),
                    ns_error(&err)
                )),
            }
        }
    }
}

struct ResolvedBookmark {
    path: PathBuf,
    stale: bool,
}

fn resolve_blob(bytes: &[u8], security_scoped: bool) -> Result<ResolvedBookmark, String> {
    let data = unsafe { NSData::dataWithBytes_length(bytes.as_ptr().cast(), bytes.len()) };
    let mut stale = Bool::NO;
    let mut options = NSURLBookmarkResolutionOptions::WithoutUI;
    if security_scoped {
        options |= NSURLBookmarkResolutionOptions::WithSecurityScope;
    }
    let url = unsafe {
        NSURL::URLByResolvingBookmarkData_options_relativeToURL_bookmarkDataIsStale_error(
            &data,
            options,
            None,
            std::ptr::addr_of_mut!(stale),
        )
    }
    .map_err(|err| ns_error(&err))?;
    if security_scoped {
        let started = unsafe { url.startAccessingSecurityScopedResource() };
        if started {
            if let Ok(mut held) = HELD_URLS.lock() {
                held.push(url.clone());
            }
        }
    }
    let path = url_path(&url)?;
    Ok(ResolvedBookmark {
        path,
        stale: stale.as_bool(),
    })
}

fn url_path(url: &NSURL) -> Result<PathBuf, String> {
    autoreleasepool(|pool| {
        let Some(path) = url.path() else {
            return Err("Bookmark resolved without a path.".into());
        };
        let text = unsafe { path.to_str(pool) };
        if text.is_empty() {
            return Err("Bookmark resolved to an empty path.".into());
        }
        Ok(PathBuf::from(text))
    })
}

fn ns_error(err: &NSError) -> String {
    autoreleasepool(|pool| {
        let description = err.localizedDescription();
        unsafe { description.to_str(pool).to_string() }
    })
}

fn begin_user_activity(reason: &str) -> Retained<ProtocolObject<dyn NSObjectProtocol>> {
    let info = NSProcessInfo::processInfo();
    let reason = NSString::from_str(reason);
    let options = NSActivityOptions::UserInitiated | NSActivityOptions::IdleSystemSleepDisabled;
    info.beginActivityWithOptions_reason(options, &reason)
}

fn end_user_activity(token: &ProtocolObject<dyn NSObjectProtocol>) {
    unsafe {
        NSProcessInfo::processInfo().endActivity(token);
    }
}

pub fn share_delivery(window: tauri::WebviewWindow, paths: Vec<String>) -> Result<(), String> {
    let (tx, rx) = std::sync::mpsc::channel();
    let owner = window.clone();
    window.run_on_main_thread(move || {
        let _ = tx.send(present_share_picker(&owner, paths));
    }).map_err(|e| e.to_string())?;
    rx.recv().map_err(|e| e.to_string())?
}

fn present_share_picker(window: &tauri::WebviewWindow, paths: Vec<String>) -> Result<(), String> {
    use objc2::AnyThread;
    use objc2_app_kit::{NSSharingServicePicker, NSWindow};
    use objc2_foundation::{NSArray, NSPoint, NSRect, NSRectEdge, NSSize};
    let ptr = window.ns_window().map_err(|e| e.to_string())?;
    // The owning webview is retained throughout the main-thread callback.
    let native = unsafe { ptr.cast::<NSWindow>().as_ref() }.ok_or("Window closed.")?;
    let view = native.contentView().ok_or("View closed.")?;
    let urls: Vec<_> = paths.iter().map(|path| {
        NSURL::fileURLWithPath_isDirectory(&NSString::from_str(path), false)
    }).collect();
    let items = NSArray::from_retained_slice(&urls);
    // NSURL implements NSPasteboardWriting. Erase the collection's generic type only.
    let picker = unsafe {
        let items: Retained<NSArray> = Retained::cast_unchecked(items);
        NSSharingServicePicker::initWithItems(NSSharingServicePicker::alloc(), &items)
    };
    let size = view.bounds().size;
    let anchor = NSRect::new(NSPoint::new(size.width / 2.0, size.height / 2.0), NSSize::new(1.0, 1.0));
    picker.showRelativeToRect_ofView_preferredEdge(anchor, &view, NSRectEdge::MinY);
    Ok(())
}
