//! One appearance preference for AppKit and the workspace. The web origin
//! changes at each launch, so WebKit storage isn't durable in the Mac app.
use serde::{Deserialize, Serialize};
use std::{fs, path::Path};
use tauri::{AppHandle, Emitter, Manager, Runtime, Theme};

#[derive(Clone, Copy, Debug, Default, Deserialize, Serialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum Appearance {
    #[default]
    System,
    Light,
    Dark,
}

fn read(dir: &Path) -> Appearance {
    fs::read(dir.join("appearance.json"))
        .ok()
        .and_then(|data| serde_json::from_slice(&data).ok())
        .unwrap_or_default()
}

fn save(dir: &Path, mode: Appearance) -> std::io::Result<()> {
    let tmp = dir.join("appearance.json.tmp");
    fs::write(&tmp, serde_json::to_vec(&mode)?)?;
    fs::rename(tmp, dir.join("appearance.json"))
}

#[cfg(target_os = "macos")]
struct Choices<R: Runtime>([(Appearance, tauri::menu::CheckMenuItem<R>); 3]);

#[cfg(target_os = "macos")]
pub fn submenu<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<tauri::menu::Submenu<R>> {
    use tauri::menu::{CheckMenuItem, Submenu};
    use Appearance::*;
    let menu = Submenu::new(app, "Appearance", true)?;
    let choice = |id, name, mode| -> tauri::Result<_> {
        let item = CheckMenuItem::with_id(app, id, name, true, mode == System, None::<&str>)?;
        menu.append(&item)?;
        Ok((mode, item))
    };
    app.manage(Choices([
        choice("appearance-system", "System", System)?,
        choice("appearance-light", "Light", Light)?,
        choice("appearance-dark", "Dark", Dark)?,
    ]));
    Ok(menu)
}

pub fn apply<R: Runtime>(app: &AppHandle<R>, dir: &Path) -> Appearance {
    let mode = read(dir);
    app.set_theme(match mode {
        Appearance::System => None,
        Appearance::Light => Some(Theme::Light),
        Appearance::Dark => Some(Theme::Dark),
    });
    #[cfg(target_os = "macos")]
    if let Some(choices) = app.try_state::<Choices<R>>() {
        for (value, item) in &choices.0 {
            let _ = item.set_checked(*value == mode);
        }
    }
    mode
}

fn change<R: Runtime>(
    app: &AppHandle<R>,
    dir: &Path,
    mode: Appearance,
) -> Result<Appearance, String> {
    let result = save(dir, mode);
    // An AppKit check item toggles itself, even on a failed or repeated choice.
    let current = apply(app, dir);
    if result.is_err() {
        let _ = app.emit("appearance-error", ());
        return Err("Couldn’t save appearance.".into());
    }
    let _ = app.emit("studio-appearance", current);
    Ok(current)
}

pub fn handle<R: Runtime>(app: &AppHandle<R>, id: &str) {
    let choice = match id {
        "appearance-system" => Appearance::System,
        "appearance-light" => Appearance::Light,
        "appearance-dark" => Appearance::Dark,
        _ => return,
    };
    if let Some(data) = app.try_state::<crate::DataDir>() {
        let _ = change(app, &data.0, choice);
    }
}

#[tauri::command]
pub fn photo_appearance(app: AppHandle, mode: Option<Appearance>) -> Result<Appearance, String> {
    let data = app.state::<crate::DataDir>();
    match mode {
        Some(value) => change(&app, &data.0, value),
        None => Ok(read(&data.0)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn appearance_round_trip_and_recovery() {
        let dir = std::env::temp_dir().join(format!("sy-appearance-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        assert_eq!(read(&dir), Appearance::System);
        for mode in [Appearance::Dark, Appearance::Light, Appearance::System] {
            save(&dir, mode).unwrap();
            assert_eq!(read(&dir), mode);
        }
        fs::write(dir.join("appearance.json"), b"broken").unwrap();
        assert_eq!(read(&dir), Appearance::System);
        fs::remove_dir_all(dir).unwrap();
    }
}
