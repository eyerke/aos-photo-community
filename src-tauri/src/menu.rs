//! Extend the standard Mac menus and forward ordinary editing to AppKit.
use tauri::menu::{Menu, MenuEvent};
use tauri::{AppHandle, Emitter, Runtime};

pub fn native_menu<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<Menu<R>> {
    let menu = Menu::default(app)?;
    #[cfg(target_os = "macos")]
    {
        use tauri::menu::{MenuItem, PredefinedMenuItem};
        for (index, item) in menu.items()?.iter().enumerate() {
            let Some(submenu) = item.as_submenu() else {
                continue;
            };
            let command = |id: &str, label: &str, key: Option<&str>| {
                MenuItem::with_id(app, id, label, true, key)
            };
            // On macOS the first submenu is always the application menu.
            match submenu.text()?.as_str() {
                _ if index == 0 => submenu.insert_items(
                    &[
                        &command("studio-settings", "Settings…", Some("Cmd+,"))?,
                        &PredefinedMenuItem::separator(app)?,
                    ],
                    2,
                )?,
                "File" => submenu.insert_items(
                    &[
                        &command("studio-import", "Import Photos…", Some("Cmd+I"))?,
                        &PredefinedMenuItem::separator(app)?,
                    ],
                    0,
                )?,
                "Edit" => {
                    for (slot, entry) in submenu.items()?.iter().enumerate() {
                        let Some(item) = entry.as_predefined_menuitem() else {
                            continue;
                        };
                        if item.text()?.trim_start_matches('&') == "Paste" {
                            let paste = command("finder-paste", "Paste", Some("Cmd+V"))?;
                            submenu.remove_at(slot)?;
                            submenu.insert(&paste, slot)?;
                            break;
                        }
                    }
                }
                "View" => {
                    let home = std::env::var_os("HOME")
                        .map(std::path::PathBuf::from)
                        .unwrap_or_default();
                    let root = crate::paths::data_dir_from(
                        std::env::var("AOS_DATA_DIR").ok().as_deref(),
                        &home,
                        true,
                    );
                    if root.join("Portrait Versions").is_dir() {
                        submenu.insert(&command("studio-review", "Review & Profiles", None)?, 0)?;
                    }
                    submenu.insert_items(
                        &[
                            &command("studio-library", "Show Library", Some("Cmd+Alt+L"))?,
                            &command("studio-presets", "Show Presets", None)?,
                            &PredefinedMenuItem::separator(app)?,
                            &command("studio-cinema", "Toggle Cinema Mode", None)?,
                            &crate::appearance::submenu(app)?,
                            &PredefinedMenuItem::separator(app)?,
                        ],
                        0,
                    )?;
                }
                "Help" => submenu.append(&command("studio-keys", "Keyboard Shortcuts", None)?)?,
                _ => {}
            }
        }
    }
    Ok(menu)
}

pub fn handle_menu<R: Runtime>(app: &AppHandle<R>, event: MenuEvent) {
    let id = event.id().as_ref();
    #[cfg(target_os = "macos")]
    if id == "finder-paste" {
        return crate::finder::paste(app);
    }
    crate::appearance::handle(app, id);
    if let Some(command) = id.strip_prefix("studio-") {
        if let Err(err) = app.emit("studio-command", command) {
            eprintln!("Could not deliver menu command: {err}");
        }
    }
}
