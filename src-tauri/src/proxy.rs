use std::fs;
use std::io::{Cursor, Read};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread::{self, JoinHandle};
use std::time::Duration;

use tiny_http::{Header, Method, Request, Response, Server, StatusCode};

use crate::error::Msg;

const MAX_BODY: u64 = 32 * 1024 * 1024;

pub struct Proxy {
    port: u16,
    stop: Arc<AtomicBool>,
    server: Arc<Server>,
    thread: Option<JoinHandle<()>>,
}

pub struct ProxyConfig {
    pub engine_port: u16,
    pub token: String,
    pub dist: PathBuf,
    pub shell_log: PathBuf,
}

impl Proxy {
    pub fn start(config: ProxyConfig) -> Result<Self, Msg> {
        let server = Server::http("127.0.0.1:0").map_err(|err| Msg::new(err.to_string()))?;
        let port = server
            .server_addr()
            .to_ip()
            .ok_or_else(|| Msg::new("UI proxy did not bind an IP address"))?
            .port();
        let server = Arc::new(server);
        let stop = Arc::new(AtomicBool::new(false));
        let thread_server = Arc::clone(&server);
        let thread_stop = Arc::clone(&stop);
        let thread = thread::spawn(move || accept_loop(thread_server, thread_stop, config, port));
        Ok(Self {
            port,
            stop,
            server,
            thread: Some(thread),
        })
    }

    pub fn port(&self) -> u16 {
        self.port
    }
}

impl Drop for Proxy {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::SeqCst);
        self.server.unblock();
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

fn accept_loop(server: Arc<Server>, stop: Arc<AtomicBool>, config: ProxyConfig, port: u16) {
    let host = format!("127.0.0.1:{port}");
    let origin = format!("http://{host}");
    let agent = ureq::AgentBuilder::new()
        // The local engine expires idle HTTP connections while the photographer
        // reviews an image. Use a fresh loopback socket rather than replay a POST.
        .max_idle_connections(0)
        .redirects(0)
        .timeout_connect(Duration::from_secs(2))
        .timeout_read(Duration::from_secs(300))
        .build();
    for request in server.incoming_requests() {
        if stop.load(Ordering::SeqCst) {
            break;
        }
        // Never forward an engine bearer on behalf of a different web origin.
        // A top-level navigation may have no Origin header.
        if header_value(&request, "host").as_deref() != Some(host.as_str())
            || header_value(&request, "origin").is_some_and(|value| value != origin)
            || header_value(&request, "sec-fetch-site")
                .is_some_and(|value| value != "same-origin" && value != "none")
        {
            let _ = request.respond(text_response(StatusCode(403), "Open Studio—Y Photo."));
            continue;
        }
        let agent = agent.clone();
        let token = config.token.clone();
        let dist = config.dist.clone();
        let shell_log = config.shell_log.clone();
        let engine_port = config.engine_port;
        thread::spawn(move || {
            let mut request = request;
            let response = dispatch(&mut request, &agent, engine_port, &token, &dist, &shell_log);
            let _ = request.respond(response);
        });
    }
}

fn dispatch(
    request: &mut Request,
    agent: &ureq::Agent,
    engine_port: u16,
    token: &str,
    dist: &Path,
    shell_log: &Path,
) -> Response<Cursor<Vec<u8>>> {
    let url = request.url().to_string();
    if let Some(upstream) = engine_upstream(engine_port, &url) {
        return proxy_engine(request, agent, &upstream, token, shell_log);
    }
    serve_static(request, dist, &url)
}

fn proxy_engine(
    request: &mut Request,
    agent: &ureq::Agent,
    upstream: &str,
    token: &str,
    shell_log: &Path,
) -> Response<Cursor<Vec<u8>>> {
    let Some(method) = method_name(request.method()) else {
        return text_response(StatusCode(405), "Method not allowed");
    };
    let mut body = Vec::new();
    if request
        .as_reader()
        .take(MAX_BODY)
        .read_to_end(&mut body)
        .is_err()
    {
        return text_response(StatusCode(400), "Could not read the request body.");
    }
    let content_type = header_value(request, "content-type");
    let mut outbound = agent
        .request(method, upstream)
        .set("Authorization", &format!("Bearer {token}"));
    if let Some(value) = content_type {
        outbound = outbound.set("Content-Type", &value);
    }
    let result = if body.is_empty() && matches!(method, "GET" | "HEAD" | "DELETE") {
        outbound.call()
    } else {
        outbound.send_bytes(&body)
    };
    match result {
        Ok(response) => forward_response(response),
        Err(ureq::Error::Status(_code, response)) => forward_response(response),
        Err(_) => {
            let tail = fs::read_to_string(shell_log).unwrap_or_default();
            let message = format!("Engine is not accepting connections.\n{tail}");
            text_response(StatusCode(502), &message)
        }
    }
}

fn forward_response(response: ureq::Response) -> Response<Cursor<Vec<u8>>> {
    let status = StatusCode(response.status());
    let cache = response.header("cache-control").map(str::to_owned);
    let content_type = response
        .header("content-type")
        .unwrap_or("application/octet-stream")
        .to_string();
    let mut bytes = Vec::new();
    if response
        .into_reader()
        .take(MAX_BODY)
        .read_to_end(&mut bytes)
        .is_err()
    {
        return text_response(StatusCode(502), "Engine response could not be read.");
    }
    let mut outgoing = Response::from_data(bytes).with_status_code(status);
    if let Ok(header) = Header::from_bytes(&b"Content-Type"[..], content_type.as_bytes()) {
        outgoing = outgoing.with_header(header);
    }
    // Keep private review previews out of the desktop webview’s disk cache.
    if let Some(value) = cache {
        if let Ok(header) = Header::from_bytes(&b"Cache-Control"[..], value.as_bytes()) {
            outgoing = outgoing.with_header(header);
        }
    }
    outgoing
}

fn serve_static(request: &Request, dist: &Path, raw_url: &str) -> Response<Cursor<Vec<u8>>> {
    if !matches!(request.method(), Method::Get | Method::Head) {
        return text_response(StatusCode(405), "Method not allowed");
    }
    let Some(relative) = static_relative(raw_url) else {
        return text_response(StatusCode(400), "Bad path");
    };
    match resolve_static(dist, &relative) {
        Ok(Some(path)) => file_response(&path),
        Ok(None) => text_response(StatusCode(404), "Not found"),
        Err(err) => text_response(StatusCode(500), &err.0),
    }
}

fn file_response(path: &Path) -> Response<Cursor<Vec<u8>>> {
    match fs::read(path) {
        Ok(bytes) => {
            let kind = content_type(path);
            let mut response = Response::from_data(bytes);
            if let Ok(header) = Header::from_bytes(&b"Content-Type"[..], kind.as_bytes()) {
                response = response.with_header(header);
            }
            if path.file_name().and_then(|name| name.to_str()) == Some("index.html") {
                if let Ok(header) = Header::from_bytes(&b"Cache-Control"[..], &b"no-cache"[..]) {
                    response = response.with_header(header);
                }
            }
            response
        }
        Err(_) => text_response(StatusCode(404), "Not found"),
    }
}

fn text_response(status: StatusCode, body: &str) -> Response<Cursor<Vec<u8>>> {
    let mut response = Response::from_data(body.as_bytes().to_vec()).with_status_code(status);
    if let Ok(header) = Header::from_bytes(&b"Content-Type"[..], &b"text/plain; charset=utf-8"[..])
    {
        response = response.with_header(header);
    }
    response
}

pub fn engine_upstream(port: u16, raw_url: &str) -> Option<String> {
    let suffix = strip_engine(raw_url)?;
    if suffix.contains('\n') || suffix.contains('\r') || suffix.contains(' ') {
        return None;
    }
    Some(format!("http://127.0.0.1:{port}{suffix}"))
}

pub fn strip_engine(raw_url: &str) -> Option<String> {
    let (path, query) = match raw_url.split_once('?') {
        Some((path, query)) => (path, Some(query)),
        None => (raw_url, None),
    };
    let rest = path.strip_prefix("/engine")?;
    if !rest.is_empty() && !rest.starts_with('/') {
        return None;
    }
    let path = if rest.is_empty() { "/" } else { rest };
    Some(match query {
        Some(query) => format!("{path}?{query}"),
        None => path.to_string(),
    })
}

pub fn static_relative(raw_url: &str) -> Option<String> {
    let path = raw_url.split('?').next().unwrap_or("");
    let decoded = percent_decode(path)?;
    if decoded.contains('\\') || decoded.contains('\0') {
        return None;
    }
    let mut parts = Vec::new();
    for segment in decoded.split('/') {
        if segment.is_empty() || segment == "." {
            continue;
        }
        if segment == ".." {
            return None;
        }
        parts.push(segment);
    }
    Some(parts.join("/"))
}

fn resolve_static(dist: &Path, relative: &str) -> Result<Option<PathBuf>, Msg> {
    let dist_canon = dist
        .canonicalize()
        .map_err(|_| Msg::new("UI dist is missing. Run the UI build before packaging."))?;
    if relative.is_empty() {
        return Ok(Some(dist_canon.join("index.html")));
    }
    let candidate = dist_canon.join(relative);
    if candidate.is_file() {
        let canon = candidate.canonicalize()?;
        if canon.starts_with(&dist_canon) {
            return Ok(Some(canon));
        }
        return Ok(None);
    }
    if candidate.is_dir() {
        return Ok(None);
    }
    if relative.contains('.') {
        Ok(None)
    } else {
        Ok(Some(dist_canon.join("index.html")))
    }
}

fn percent_decode(input: &str) -> Option<String> {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut index = 0;
    while index < bytes.len() {
        if bytes[index] == b'%' && index + 2 < bytes.len() {
            let high = from_hex(bytes[index + 1])?;
            let low = from_hex(bytes[index + 2])?;
            out.push((high << 4) | low);
            index += 3;
        } else {
            out.push(bytes[index]);
            index += 1;
        }
    }
    String::from_utf8(out).ok()
}

fn from_hex(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        b'A'..=b'F' => Some(byte - b'A' + 10),
        _ => None,
    }
}

fn method_name(method: &Method) -> Option<&'static str> {
    Some(match method {
        Method::Get => "GET",
        Method::Post => "POST",
        Method::Put => "PUT",
        Method::Delete => "DELETE",
        Method::Patch => "PATCH",
        Method::Head => "HEAD",
        Method::Options => "OPTIONS",
        _ => return None,
    })
}

fn header_value(request: &Request, name: &'static str) -> Option<String> {
    request.headers().iter().find_map(|header| {
        if header.field.equiv(name) {
            Some(header.value.as_str().to_string())
        } else {
            None
        }
    })
}

fn content_type(path: &Path) -> &'static str {
    match path
        .extension()
        .and_then(|ext| ext.to_str())
        .unwrap_or("")
        .to_ascii_lowercase()
        .as_str()
    {
        "html" => "text/html; charset=utf-8",
        "js" | "mjs" => "text/javascript; charset=utf-8",
        "css" => "text/css; charset=utf-8",
        "json" | "map" => "application/json",
        "svg" => "image/svg+xml",
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "webp" => "image/webp",
        "ico" => "image/x-icon",
        "woff" => "font/woff",
        "woff2" => "font/woff2",
        "ttf" => "font/ttf",
        _ => "application/octet-stream",
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    #[test]
    fn engine_prefix_rewrites_and_keeps_the_query() {
        assert_eq!(strip_engine("/engine/health").as_deref(), Some("/health"));
        assert_eq!(strip_engine("/engine").as_deref(), Some("/"));
        assert_eq!(
            strip_engine("/engine/frames/a/render?which=after&rev=1").as_deref(),
            Some("/frames/a/render?which=after&rev=1")
        );
        assert_eq!(strip_engine("/enginefoo"), None);
        assert_eq!(strip_engine("/shoots"), None);
    }

    #[test]
    fn static_paths_reject_traversal() {
        assert_eq!(
            static_relative("/shoots/one/cull").as_deref(),
            Some("shoots/one/cull")
        );
        assert_eq!(static_relative("/"), Some(String::new()));
        assert_eq!(static_relative("/%2e%2e/etc/passwd"), None);
        assert_eq!(static_relative("/assets/../index.html"), None);
        assert_eq!(
            static_relative("/favicon.svg").as_deref(),
            Some("favicon.svg")
        );
    }

    #[test]
    fn proxy_injects_the_token_and_serves_the_spa() {
        let upstream = Server::http("127.0.0.1:0").unwrap();
        let upstream_port = upstream.server_addr().to_ip().unwrap().port();
        let (peers, received) = std::sync::mpsc::channel();
        thread::spawn(move || {
            for request in upstream.incoming_requests() {
                peers.send(*request.remote_addr().unwrap()).unwrap();
                let authorized = request.headers().iter().any(|header| {
                    header.field.equiv("Authorization")
                        && header.value.as_str() == "Bearer test-token"
                });
                let url = request.url().to_string();
                let (status, body) =
                    if url.starts_with("/health") || (url.starts_with("/status") && authorized) {
                        (200, br#"{"ok":true}"#.to_vec())
                    } else if url.starts_with("/status") {
                        (401, br#"{"detail":"no"}"#.to_vec())
                    } else {
                        (404, b"no".to_vec())
                    };
                let response = Response::from_data(body)
                    .with_status_code(status)
                    .with_header(
                        Header::from_bytes(&b"Cache-Control"[..], &b"private, no-store"[..])
                            .unwrap(),
                    );
                let _ = request.respond(response);
            }
        });

        let dist = std::env::temp_dir().join(format!("aos-ui-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dist);
        fs::create_dir_all(dist.join("assets")).unwrap();
        fs::write(dist.join("index.html"), b"<p>AOS</p>").unwrap();
        fs::write(dist.join("assets").join("app.js"), b"console.log(1)").unwrap();
        let log = dist.join("shell.log");
        fs::write(&log, b"shell log\n").unwrap();

        let proxy = Proxy::start(ProxyConfig {
            engine_port: upstream_port,
            token: "test-token".into(),
            dist: dist.clone(),
            shell_log: log,
        })
        .unwrap();
        let base = format!("http://127.0.0.1:{}", proxy.port());
        for (header, value) in [
            ("Origin", "https://example.org"),
            ("Origin", "null"),
            ("Sec-Fetch-Site", "cross-site"),
            ("Host", "elsewhere.invalid"),
        ] {
            let response = ureq::post(&format!("{base}/engine/studio/agents"))
                .set(header, value)
                .send_string("{}");
            assert!(matches!(response, Err(ureq::Error::Status(403, _))));
        }
        let health = ureq::get(&format!("{base}/engine/health"))
            .set("Origin", &base)
            .call()
            .unwrap()
            .into_string()
            .unwrap();
        assert!(health.contains("\"ok\":true"));
        let response = ureq::get(&format!("{base}/engine/status")).call().unwrap();
        assert_eq!(response.header("cache-control"), Some("private, no-store"));
        let status = response.into_string().unwrap();
        assert!(status.contains("\"ok\":true"));
        let first = received.recv_timeout(Duration::from_secs(2)).unwrap();
        let second = received.recv_timeout(Duration::from_secs(2)).unwrap();
        assert_ne!(first, second, "must not reuse an idle engine socket");
        let page = ureq::get(&format!("{base}/shoots/sample/cull"))
            .call()
            .unwrap()
            .into_string()
            .unwrap();
        assert!(page.contains("AOS"));
        let script = ureq::get(&format!("{base}/assets/app.js"))
            .call()
            .unwrap()
            .into_string()
            .unwrap();
        assert!(script.contains("console.log"));
        let missing = ureq::get(&format!("{base}/assets/missing.js")).call();
        match missing {
            Err(ureq::Error::Status(404, _)) => {}
            other => panic!("expected 404, got {other:?}"),
        }
        drop(proxy);
        thread::sleep(Duration::from_millis(50));
        let _ = fs::remove_dir_all(&dist);
    }
}
