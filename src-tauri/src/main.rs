// Studio—Y Photo desktop shell.
//
// Release builds serve the Vite UI on 127.0.0.1 and proxy /engine to the
// Python sidecar, attaching the bearer token the page never sees.
// Debug builds (`cargo tauri dev`) start the same sidecar and open the Vite
// dev server, which proxies /engine itself.
//
// The sidecar is a frozen binary when one is bundled. A debug build may fall
// back to a local virtualenv. A packaged app does not.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod bookmarks;
mod engine;
mod error;
#[cfg(target_os = "macos")]
mod finder;
#[cfg(target_os = "macos")]
mod macos;
#[cfg(target_os = "macos")]
mod photos;
#[cfg(target_os = "macos")]
use photos::{add_to_photos, photos_progress, stop_photos};

#[cfg(not(target_os = "macos"))]
#[tauri::command]
fn add_to_photos() -> Result<(), String> { Err("Requires macOS.".into()) }

#[cfg(not(target_os = "macos"))]
#[tauri::command]
fn stop_photos() {}

#[cfg(not(target_os = "macos"))]
#[tauri::command]
fn photos_progress() -> usize { 0 }
mod appearance;
mod menu;
mod paths;
#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
mod power;
mod proxy;
mod provider;

use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::Duration;

use tauri::Manager;
use tauri::RunEvent;
use tauri::WebviewUrl;
use tauri::WebviewWindowBuilder;
use tauri::WindowEvent;
use url::Url;

use crate::engine::{boot, load_token, BootRequest, EngineSupervisor};
use crate::error::Msg;
use crate::paths::{data_dir_from, exiftool_dir, fixture_dir, locate_engine, Launch, LaunchQuery};
use crate::proxy::{Proxy, ProxyConfig};

struct ShellState {
    engine: Mutex<Option<EngineSupervisor>>,
    proxy: Mutex<Option<Proxy>>,
}

struct DataDir(PathBuf);

#[cfg(target_os = "macos")]
struct DeliveryEngine(u16, String);

#[tauri::command]
async fn share_delivery(window: tauri::WebviewWindow, job: String, count: usize) -> Result<(), String> {
    #[cfg(target_os = "macos")]
    {
        let engine = window.state::<DeliveryEngine>();
        let (port, token) = (engine.0, engine.1.clone());
        if !job.starts_with("job_") || job.len() > 64
            || !job.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_') {
            return Err("Invalid export.".into());
        }
        tauri::async_runtime::spawn_blocking(move || {
            let url = format!("http://127.0.0.1:{port}/export/delivery/jobs/{job}/share-files");
            let response = ureq::AgentBuilder::new().redirects(0).build().get(&url)
                .timeout(Duration::from_secs(8))
                .set("Authorization", &format!("Bearer {token}"))
                .call().map_err(|_| "Export unavailable.")?;
            let paths: Vec<String> = serde_json::from_reader(response.into_reader())
                .map_err(|_| "Invalid export receipt.")?;
            if paths.is_empty() || paths.len() != count {
                return Err("Export count changed.".into());
            }
            macos::share_delivery(window, paths)
        }).await.map_err(|err| err.to_string())?
    }
    #[cfg(not(target_os = "macos"))]
    {
        let _ = (window, job, count);
        Err("Sharing requires macOS.".into())
    }
}

#[tauri::command]
async fn choose_photo_folder(app: tauri::AppHandle, purpose: String) -> Result<Option<String>, String> {
    #[cfg(target_os = "macos")]
    {
        tauri::async_runtime::spawn_blocking(move || macos::choose_photo_folder(&app, purpose))
            .await
            .map_err(|err| err.to_string())?
    }
    #[cfg(not(target_os = "macos"))]
    {
        let _ = (app, purpose);
        Err("native-picker-unavailable".into())
    }
}

#[tauri::command]
fn pick_folder(app: tauri::AppHandle, data: tauri::State<'_, DataDir>) -> Result<bookmarks::PickedFolder, String> {
    pick_folder_inner(&app, &data.0)
}

#[cfg(target_os = "macos")]
fn pick_folder_inner(app: &tauri::AppHandle, data_dir: &Path) -> Result<bookmarks::PickedFolder, String> {
    macos::pick_folder_on_main(app, data_dir.to_path_buf())
}

#[cfg(not(target_os = "macos"))]
fn pick_folder_inner(_app: &tauri::AppHandle, _data_dir: &Path) -> Result<bookmarks::PickedFolder, String> {
    Err("native-picker-unavailable".into())
}

#[tauri::command]
fn refresh_bookmarks(data: tauri::State<'_, DataDir>) -> Result<bookmarks::RefreshReport, String> {
    refresh_bookmarks_inner(&data.0)
}

#[cfg(target_os = "macos")]
fn refresh_bookmarks_inner(data_dir: &Path) -> Result<bookmarks::RefreshReport, String> {
    macos::refresh_stored(data_dir)
}

#[cfg(not(target_os = "macos"))]
fn refresh_bookmarks_inner(_data_dir: &Path) -> Result<bookmarks::RefreshReport, String> {
    Ok(bookmarks::RefreshReport {
        refreshed: 0,
        failed: 0,
        platform: "fallback",
    })
}

impl ShellState {
    fn shutdown(&self) {
        if let Ok(mut engine) = self.engine.lock() {
            if let Some(engine) = engine.as_mut() {
                engine.shutdown();
            }
        }
        if let Ok(mut proxy) = self.proxy.lock() {
            proxy.take();
        }
    }
}

fn shutdown_shell(app: &tauri::AppHandle) {
    if let Some(state) = app.try_state::<ShellState>() {
        state.shutdown();
    }
}

fn main() {
    engine::install_panic_hook();
    tauri::Builder::default()
        .menu(menu::native_menu)
        .on_menu_event(menu::handle_menu)
        .invoke_handler(tauri::generate_handler![provider::photo_key, provider::open_resource, appearance::photo_appearance, add_to_photos, photos_progress, stop_photos, share_delivery, choose_photo_folder, pick_folder, refresh_bookmarks])
        .setup(|app| {
            if let Err(err) = launch(app) {
                eprintln!("Studio—Y Photo startup failed: {err}");
                #[cfg(target_os = "macos")]
                macos::show_launch_error(&err.to_string());
                app.handle().exit(1);
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Studio—Y Photo")
        .run(|app, event| match event {
            RunEvent::Exit | RunEvent::ExitRequested { .. } => shutdown_shell(app),
            RunEvent::WindowEvent {
                event: WindowEvent::CloseRequested { .. },
                ..
            } => {
                shutdown_shell(app);
                // A photo window is the whole app. Closing it must not leave
                // the frozen engine running with no UI.
                app.exit(0);
            }
            _ => {}
        });
}

fn launch(app: &mut tauri::App) -> Result<(), Msg> {
    let debug_build = cfg!(debug_assertions);
    let home = std::env::var_os("HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."));
    let data_dir = data_dir_from(
        std::env::var("AOS_DATA_DIR").ok().as_deref(),
        &home,
        cfg!(target_os = "macos"),
    );
    std::fs::create_dir_all(data_dir.join("logs"))?;
    let shell_log = data_dir.join("logs").join("shell.log");
    // Resolve stored folders before the engine boots so it sees the new paths.
    #[cfg(target_os = "macos")]
    {
        match macos::refresh_stored(&data_dir) {
            Ok(report) => engine::append_log(
                &shell_log,
                &format!("bookmarks refreshed={} failed={}", report.refreshed, report.failed),
            )?,
            Err(err) => engine::append_log(&shell_log, &format!("bookmark refresh: {err}"))?,
        }
    }
    let token = load_token(&data_dir, debug_build)?;
    let port = std::env::var("AOS_ENGINE_PORT")
        .ok()
        .and_then(|value| value.parse::<u16>().ok())
        .unwrap_or(paths::DEFAULT_PORT);
    // A .app under a Cargo target directory can be mistaken for a dev
    // executable. Resolve it from Contents/MacOS before any checkout paths.
    let bundle = std::env::current_exe().ok().and_then(|exe| paths::mac_resources(&exe));
    if let Some(dir) = bundle.as_deref() {
        for relative in ["engine/aos-engine", "ui/index.html", "exiftool/exiftool"] {
            if !dir.join(relative).is_file() {
                return Err(Msg::new(format!("The app is missing {relative}. Reinstall Studio—Y Photo.")));
            }
        }
    }
    let resource_dir = bundle.or_else(|| app.path().resource_dir().ok());
    let repo_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."));
    let launch_plan = locate_engine(&LaunchQuery {
        engine_bin: std::env::var("AOS_ENGINE_BIN").ok().as_deref(),
        engine_python: std::env::var("AOS_ENGINE_PYTHON").ok().as_deref(),
        allow_system_python: debug_build
            || std::env::var("AOS_ALLOW_SYSTEM_PYTHON").ok().as_deref() == Some("1"),
        resource_dir: resource_dir.as_deref(),
        repo_root: &repo_root,
    });
    let fixture = fixture_dir(
        resource_dir.as_deref(),
        &repo_root,
        std::env::var("AOS_FIXTURE_DIR").ok().as_deref(),
    );
    let exiftool = exiftool_dir(resource_dir.as_deref(), &repo_root);
    let timeout = std::env::var("AOS_ENGINE_HEALTH_TIMEOUT_SECS")
        .ok()
        .and_then(|value| value.parse::<u64>().ok())
        .map(Duration::from_secs)
        .unwrap_or_else(|| Duration::from_secs(60));

    let engine = match launch_plan {
        Launch::Missing(message) => {
            engine::append_log(&shell_log, &message)?;
            if !debug_build {
                return Err(Msg::new(message));
            }
            None
        }
        other => Some(boot(BootRequest {
            data_dir: &data_dir,
            launch: other,
            port,
            token: token.clone(),
            fixture_dir: fixture.as_deref(),
            exiftool_dir: exiftool.as_deref(),
            health_timeout: timeout,
        })?),
    };

    if let Some(engine) = engine.as_ref() {
        if !engine.ready {
            let message = if engine.note.is_empty() {
                "The engine did not become healthy. See logs/shell.log and logs/sidecar.log.".into()
            } else {
                engine.note.clone()
            };
            engine::append_log(&shell_log, &message)?;
            return Err(Msg::new(message));
        }
    }

    let engine_port = engine.as_ref().map(|item| item.port).unwrap_or(port);
    let note = engine
        .as_ref()
        .map(|item| item.note.clone())
        .unwrap_or_else(|| "engine binary missing; dev window only".into());
    engine::append_log(&shell_log, &note)?;
    // Support older engines that publish power-activity.json.
    #[cfg(target_os = "macos")]
    macos::spawn_power_watcher(data_dir.clone());

    #[cfg(target_os = "macos")]
    app.manage(DeliveryEngine(engine_port, token.clone()));

    // An isolated local rehearsal can exercise the normal native proxy
    // and built UI without a second dev server or an installed bundle.
    let rehearsal = std::env::var("AOS_STUDIO_REHEARSAL").ok().filter(|id| {
        debug_build
            && id.starts_with("sht_")
            && id.len() < 80
            && id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
    });
    let (window_url, proxy) = if debug_build && rehearsal.is_none() {
        let url =
            std::env::var("AOS_DEV_URL").unwrap_or_else(|_| "http://127.0.0.1:43123".to_string());
        (url, None)
    } else {
        let dist = ui_dist(resource_dir.as_deref(), &repo_root)?;
        let started = Proxy::start(ProxyConfig {
            engine_port,
            token,
            dist,
            shell_log: shell_log.clone(),
        })?;
        let url = match rehearsal {
            Some(id) => format!(
                "http://127.0.0.1:{}/shoots/{id}/cull?studio=chat",
                started.port()
            ),
            None => format!("http://127.0.0.1:{}/", started.port()),
        };
        (url, Some(started))
    };
    engine::append_log(&shell_log, &format!("window {window_url}"))?;
    eprintln!("Studio—Y Photo {note}");
    eprintln!("Studio—Y Photo window {window_url}");

    let parsed = Url::parse(&window_url).map_err(|err| Msg::new(format!("window url: {err}")))?;
    #[cfg(target_os = "macos")]
    finder::listen(app.handle());
    appearance::apply(app.handle(), &data_dir);
    app.manage(DataDir(data_dir));
    app.manage(provider::AppOrigin(parsed.origin()));
    let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::External(parsed));
    // Keep AppKit’s actual window buttons. Align them with the 54pt workspace toolbar.
    #[cfg(target_os = "macos")]
    let window = window
        .title_bar_style(tauri::TitleBarStyle::Overlay)
        .hidden_title(true)
        .traffic_light_position(tauri::LogicalPosition::new(16.0, 20.0));
    window
        .title("Studio—Y Photo")
        .inner_size(1440.0, 900.0)
        .min_inner_size(1100.0, 720.0)
        .resizable(true)
        .center()
        .build()
        .map_err(|err| Msg::new(err.to_string()))?;

    app.manage(ShellState {
        engine: Mutex::new(engine),
        proxy: Mutex::new(proxy),
    });
    Ok(())
}

fn ui_dist(resource_dir: Option<&Path>, repo_root: &Path) -> Result<PathBuf, Msg> {
    if let Some(resource) = resource_dir {
        let bundled = resource.join("ui");
        if bundled.join("index.html").is_file() {
            return Ok(bundled);
        }
    }
    let dev = repo_root.join("ui").join("dist");
    if dev.join("index.html").is_file() {
        return Ok(dev);
    }
    Err(Msg::new(
        "UI build is missing. scripts/build-macos.sh builds ui/ before packaging.",
    ))
}
