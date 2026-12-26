use std::fs::{self, OpenOptions};
use std::io::Write;
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde_json::Value;

use crate::error::Msg;
use crate::paths::{self, Launch, TokenDecision};

/// How long an owned sidecar may take to exit after SIGTERM before SIGKILL.
pub const SHUTDOWN_GRACE: Duration = Duration::from_secs(2);

static TRACKED_SIDECAR: AtomicU32 = AtomicU32::new(0);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ShutdownPlan {
    /// No child handle. Nothing to stop.
    None,
    /// The process was already running. Leave it alone.
    Detach,
    /// This launch started the sidecar. SIGTERM, then SIGKILL.
    Terminate,
}

/// Decide how quit should treat the sidecar handle.
pub fn shutdown_plan(owned: bool, has_child: bool) -> ShutdownPlan {
    if !has_child {
        ShutdownPlan::None
    } else if owned {
        ShutdownPlan::Terminate
    } else {
        ShutdownPlan::Detach
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PortChoice {
    Spawn,
    Reuse,
    Refuse,
}

/// Nothing on the port: start the sidecar.
/// Our token works: use that process and do not kill it on quit.
/// Anything else: do not attach and do not spawn on that port.
pub fn decide_port(occupied: bool, health_ok: bool, token_ok: bool) -> PortChoice {
    if !occupied {
        PortChoice::Spawn
    } else if health_ok && token_ok {
        PortChoice::Reuse
    } else {
        PortChoice::Refuse
    }
}

pub struct EngineSupervisor {
    child: Option<Child>,
    pub port: u16,
    pub owned: bool,
    pub ready: bool,
    pub note: String,
    log_path: PathBuf,
}

impl EngineSupervisor {
    pub fn shutdown(&mut self) {
        let Some(mut child) = self.child.take() else {
            forget_sidecar();
            return;
        };
        match shutdown_plan(self.owned, true) {
            ShutdownPlan::Terminate => {
                let id = child.id();
                terminate_child(&mut child, id, SHUTDOWN_GRACE);
            }
            ShutdownPlan::None | ShutdownPlan::Detach => drop(child),
        }
        forget_sidecar();
    }
}

impl Drop for EngineSupervisor {
    fn drop(&mut self) {
        self.shutdown();
    }
}

pub struct BootRequest<'a> {
    pub data_dir: &'a Path,
    pub launch: Launch,
    pub port: u16,
    pub token: String,
    pub fixture_dir: Option<&'a Path>,
    pub exiftool_dir: Option<&'a Path>,
    pub health_timeout: Duration,
}

pub fn boot(request: BootRequest<'_>) -> Result<EngineSupervisor, Msg> {
    fs::create_dir_all(request.data_dir.join("logs"))?;
    let log_path = request.data_dir.join("logs").join("sidecar.log");
    let shell_log = request.data_dir.join("logs").join("shell.log");
    let occupied = port_open(request.port);
    let health_ok = occupied && health_is_ok(request.port);
    let token_ok = health_ok && token_is_ok(request.port, &request.token);
    let choice = decide_port(occupied, health_ok, token_ok);
    match choice {
        PortChoice::Reuse => {
            let note = format!(
                "127.0.0.1:{} already serves this install. The app will use it and will not stop it on quit.",
                request.port
            );
            append_log(&shell_log, &note)?;
            Ok(EngineSupervisor {
                child: None,
                port: request.port,
                owned: false,
                ready: true,
                note,
                log_path,
            })
        }
        PortChoice::Refuse => {
            let note = format!(
                "Another process is using local port {}. If another copy of Studio—Y Photo is running, let its jobs finish and quit it before reopening this copy. You can also set AOS_ENGINE_PORT to an unused port.",
                request.port
            );
            append_log(&shell_log, &note)?;
            Ok(EngineSupervisor {
                child: None,
                port: request.port,
                owned: false,
                ready: false,
                note,
                log_path,
            })
        }
        PortChoice::Spawn => {
            let child = spawn_child(&request, &log_path)?;
            remember_sidecar(child.id());
            let mut supervisor = EngineSupervisor {
                child: Some(child),
                port: request.port,
                owned: true,
                ready: false,
                note: String::new(),
                log_path,
            };
            match wait_until_healthy(&mut supervisor, &request.token, request.health_timeout) {
                Ok(()) => {
                    supervisor.ready = true;
                    supervisor.note = format!("engine healthy on 127.0.0.1:{}", request.port);
                    append_log(&shell_log, &supervisor.note)?;
                }
                Err(err) => {
                    supervisor.ready = false;
                    supervisor.note = err.0;
                    append_log(&shell_log, &supervisor.note)?;
                    supervisor.shutdown();
                }
            }
            Ok(supervisor)
        }
    }
}

pub fn load_token(data_dir: &Path, debug_build: bool) -> Result<String, Msg> {
    let env_token = std::env::var("AOS_ENGINE_TOKEN").ok();
    let file = paths::read_trimmed(&data_dir.join("engine.token"));
    match paths::resolve_token(env_token.as_deref(), file.as_deref(), debug_build) {
        TokenDecision::Existing(token) => Ok(token),
        TokenDecision::CreateNew => {
            let token = paths::random_token()?;
            paths::write_secret(&data_dir.join("engine.token"), &token)?;
            Ok(token)
        }
    }
}

fn spawn_child(request: &BootRequest<'_>, log_path: &Path) -> Result<Child, Msg> {
    let (program, args, pythonpath) = match &request.launch {
        Launch::Binary(path) => (path.clone(), Vec::<std::ffi::OsString>::new(), None),
        Launch::Python { python, pythonpath } => (
            python.clone(),
            vec!["-m".into(), "aos_engine".into()],
            Some(pythonpath.clone()),
        ),
        Launch::Missing(message) => return Err(Msg::new(message.clone())),
    };
    let mut log = OpenOptions::new()
        .create(true)
        .append(true)
        .open(log_path)?;
    writeln!(
        log,
        "\n--- sidecar start {} port={} ---",
        utc_stamp(),
        request.port
    )?;
    let stderr = log.try_clone()?;
    let mut cmd = Command::new(&program);
    cmd.args(&args)
        // Child owns the write end until shutdown. A crash closes it even
        // when the separate engine process group survives the desktop.
        .stdin(Stdio::piped())
        .env("AOS_HOST_PIPE", "1")
        .stdout(Stdio::from(log))
        .stderr(Stdio::from(stderr))
        .current_dir(request.data_dir)
        .env("AOS_ENGINE_TOKEN", &request.token)
        .env("AOS_ENGINE_PORT", request.port.to_string())
        .env("AOS_DATA_DIR", request.data_dir)
        // Single-row tree inference should not start a team per slider.
        .env("OMP_NUM_THREADS", std::env::var("OMP_NUM_THREADS").unwrap_or_else(|_| "1".into()))
        .env("PATH", child_path(request.exiftool_dir))
        .env_remove("AOS_PRINT_TOKEN");
    if let Some(pythonpath) = pythonpath {
        cmd.env("PYTHONPATH", pythonpath);
    }
    if let Some(fixture) = request.fixture_dir {
        cmd.env("AOS_FIXTURE_DIR", fixture);
    }
    if let Some(exif) = request.exiftool_dir {
        let lib = exif.join("lib");
        if lib.is_dir() {
            cmd.env("PERL5LIB", &lib);
        }
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }
    cmd.spawn()
        .map_err(|err| Msg::new(format!("could not start {}: {err}", program.display())))
}

fn child_path(exiftool_dir: Option<&Path>) -> String {
    let mut parts = Vec::new();
    if let Some(dir) = exiftool_dir {
        parts.push(dir.display().to_string());
    }
    for dir in ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"] {
        parts.push(dir.to_string());
    }
    if let Some(current) = std::env::var_os("PATH") {
        parts.push(current.to_string_lossy().into_owned());
    }
    parts.join(":")
}

fn wait_until_healthy(
    supervisor: &mut EngineSupervisor,
    token: &str,
    timeout: Duration,
) -> Result<(), Msg> {
    let started = Instant::now();
    loop {
        if let Some(child) = supervisor.child.as_mut() {
            match child.try_wait() {
                Ok(Some(status)) => {
                    supervisor.child = None;
                    let tail = log_tail(&supervisor.log_path, 40);
                    return Err(Msg::new(format!("engine exited early ({status}). {tail}")));
                }
                Ok(None) => {}
                Err(err) => return Err(Msg::new(format!("engine wait failed: {err}"))),
            }
        }
        if health_is_ok(supervisor.port) && token_is_ok(supervisor.port, token) {
            return Ok(());
        }
        if started.elapsed() > timeout {
            let tail = log_tail(&supervisor.log_path, 40);
            return Err(Msg::new(format!(
                "engine did not pass GET /health within {}s. {tail}",
                timeout.as_secs()
            )));
        }
        thread::sleep(Duration::from_millis(200));
    }
}

fn port_open(port: u16) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    TcpStream::connect_timeout(&addr, Duration::from_millis(200)).is_ok()
}

fn health_is_ok(port: u16) -> bool {
    let url = format!("http://127.0.0.1:{port}/health");
    let Ok(response) = ureq::get(&url).timeout(Duration::from_secs(2)).call() else {
        return false;
    };
    if response.status() != 200 {
        return false;
    }
    let Ok(text) = response.into_string() else {
        return false;
    };
    serde_json::from_str::<Value>(&text)
        .ok()
        .and_then(|value| value.get("ok")?.as_bool())
        == Some(true)
}

fn token_is_ok(port: u16, token: &str) -> bool {
    if token.is_empty() {
        return false;
    }
    let url = format!("http://127.0.0.1:{port}/status");
    let response = ureq::get(&url)
        .timeout(Duration::from_secs(2))
        .set("Authorization", &format!("Bearer {token}"))
        .call();
    match response {
        Ok(response) => response.status() == 200,
        Err(ureq::Error::Status(code, _)) => code == 200,
        Err(_) => false,
    }
}

pub fn append_log(path: &Path, message: &str) -> Result<(), Msg> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let mut file = OpenOptions::new().create(true).append(true).open(path)?;
    writeln!(file, "{} {message}", utc_stamp())?;
    Ok(())
}

fn log_tail(path: &Path, lines: usize) -> String {
    let Ok(text) = fs::read_to_string(path) else {
        return "(no sidecar log)".into();
    };
    let kept: Vec<&str> = text.lines().rev().take(lines).collect();
    let mut kept = kept;
    kept.reverse();
    kept.join("\n")
}

fn terminate_child(child: &mut Child, pid: u32, grace: Duration) {
    signal_group(pid, Signal::Term);
    let started = Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(_)) => return,
            Ok(None) if started.elapsed() > grace => {
                signal_group(pid, Signal::Kill);
                let _ = child.kill();
                let _ = child.wait();
                return;
            }
            Ok(None) => thread::sleep(Duration::from_millis(50)),
            Err(_) => {
                signal_group(pid, Signal::Kill);
                let _ = child.kill();
                let _ = child.wait();
                return;
            }
        }
    }
}

#[derive(Clone, Copy)]
enum Signal {
    Term,
    Kill,
}

fn signal_group(pid: u32, signal: Signal) {
    if pid == 0 {
        return;
    }
    #[cfg(unix)]
    {
        let signo = match signal {
            Signal::Term => libc::SIGTERM,
            Signal::Kill => libc::SIGKILL,
        };
        let raw = pid as libc::pid_t;
        unsafe {
            let _ = libc::kill(-raw, signo);
            let _ = libc::kill(raw, signo);
        }
    }
    #[cfg(not(unix))]
    {
        let _ = (pid, signal);
    }
}

fn remember_sidecar(pid: u32) {
    TRACKED_SIDECAR.store(pid, Ordering::SeqCst);
}

fn forget_sidecar() {
    TRACKED_SIDECAR.store(0, Ordering::SeqCst);
}

/// Kill a tracked sidecar immediately. Used from the panic hook, where a
/// graceful wait is not safe.
pub fn kill_tracked_sidecar() {
    let pid = TRACKED_SIDECAR.swap(0, Ordering::SeqCst);
    if pid != 0 {
        signal_group(pid, Signal::Kill);
    }
}

pub fn install_panic_hook() {
    let previous = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        kill_tracked_sidecar();
        previous(info);
    }));
}

pub fn utc_stamp() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    format_unix_utc(secs)
}

pub fn format_unix_utc(secs: u64) -> String {
    let secs = secs as i64;
    let days = secs.div_euclid(86_400);
    let tod = secs.rem_euclid(86_400) as u32;
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let mut year = yoe as i64 + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    if month <= 2 {
        year += 1;
    }
    let hour = tod / 3600;
    let minute = (tod % 3600) / 60;
    let second = tod % 60;
    format!("{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}Z")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn port_policy_refuses_a_foreign_listener() {
        assert_eq!(decide_port(false, false, false), PortChoice::Spawn);
        assert_eq!(decide_port(true, true, true), PortChoice::Reuse);
        assert_eq!(decide_port(true, true, false), PortChoice::Refuse);
        assert_eq!(decide_port(true, false, false), PortChoice::Refuse);
        assert_eq!(decide_port(true, false, true), PortChoice::Refuse);
    }

    #[test]
    fn unix_epoch_formats_as_utc() {
        assert_eq!(format_unix_utc(0), "1970-01-01T00:00:00Z");
        assert_eq!(format_unix_utc(1_700_000_000), "2023-11-14T22:13:20Z");
    }

    #[test]
    fn shutdown_plan_terminates_only_an_owned_child() {
        assert_eq!(shutdown_plan(true, true), ShutdownPlan::Terminate);
        assert_eq!(shutdown_plan(false, true), ShutdownPlan::Detach);
        assert_eq!(shutdown_plan(true, false), ShutdownPlan::None);
        assert_eq!(shutdown_plan(false, false), ShutdownPlan::None);
    }

    fn spawn_sleeper(ignore_term: bool) -> Child {
        let mut cmd = if ignore_term {
            let mut cmd = Command::new("python3");
            cmd.args([
                "-c",
                "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)",
            ]);
            cmd
        } else {
            let mut cmd = Command::new("sleep");
            cmd.arg("30");
            cmd
        };
        cmd.stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        #[cfg(unix)]
        {
            use std::os::unix::process::CommandExt;
            cmd.process_group(0);
        }
        let child = cmd.spawn().expect("spawn sleeper");
        if ignore_term {
            thread::sleep(Duration::from_millis(150));
        }
        child
    }

    fn pid_alive(pid: u32) -> bool {
        #[cfg(unix)]
        {
            unsafe { libc::kill(pid as libc::pid_t, 0) == 0 }
        }
        #[cfg(not(unix))]
        {
            let _ = pid;
            false
        }
    }

    fn supervisor_with(child: Child, owned: bool) -> EngineSupervisor {
        EngineSupervisor {
            child: Some(child),
            port: 0,
            owned,
            ready: true,
            note: String::new(),
            log_path: PathBuf::from("/tmp/aos-sidecar-test.log"),
        }
    }

    #[test]
    fn shutdown_stops_an_owned_sidecar() {
        let child = spawn_sleeper(false);
        let pid = child.id();
        remember_sidecar(pid);
        let mut supervisor = supervisor_with(child, true);
        supervisor.shutdown();
        assert!(supervisor.child.is_none());
        assert!(!pid_alive(pid), "owned sidecar {pid} still running after shutdown");
        supervisor.shutdown();
    }

    #[test]
    fn shutdown_kills_a_sidecar_that_ignores_sigterm() {
        let child = spawn_sleeper(true);
        let pid = child.id();
        let mut supervisor = supervisor_with(child, true);
        let started = Instant::now();
        supervisor.shutdown();
        assert!(started.elapsed() >= SHUTDOWN_GRACE);
        assert!(!pid_alive(pid), "sidecar {pid} ignored SIGTERM and survived SIGKILL");
    }

    #[test]
    fn drop_stops_an_owned_sidecar() {
        let child = spawn_sleeper(false);
        let pid = child.id();
        {
            let _supervisor = supervisor_with(child, true);
        }
        thread::sleep(Duration::from_millis(50));
        assert!(!pid_alive(pid), "Drop left sidecar {pid} running");
    }

    #[test]
    fn shutdown_leaves_a_reused_sidecar_running() {
        let child = spawn_sleeper(false);
        let pid = child.id();
        let mut supervisor = supervisor_with(child, false);
        supervisor.shutdown();
        assert!(pid_alive(pid), "reused sidecar {pid} was killed");
        signal_group(pid, Signal::Kill);
        #[cfg(unix)]
        unsafe {
            let _ = libc::waitpid(pid as libc::pid_t, std::ptr::null_mut(), 0);
        }
    }
}
