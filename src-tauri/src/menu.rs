//! Native menu bar for the desktop shell.
//!
//! Tauri already installs this default menu on macOS when none is set. The
//! shell still builds it explicitly so Copy, Paste, Undo, Redo, Select All,
//! Quit, Minimize, and Full Screen keep their standard accelerators next to
//! the webview.

use tauri::menu::Menu;
use tauri::{AppHandle, Runtime};

pub fn native_menu<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<Menu<R>> {
    Menu::default(app)
}
