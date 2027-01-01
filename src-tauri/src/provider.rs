// Saved secrets travel directly from Keychain to the authenticated local engine.
// No command accepts a destination URL or returns the key to the web view.
#[cfg(target_os = "macos")]
use serde_json::json;
use serde_json::Value;
use tauri::Manager;

pub struct AppOrigin(pub url::Origin);

fn check_window(window: &tauri::WebviewWindow) -> Result<(), String> {
    let url = window.url().map_err(|_| "Window unavailable.")?;
    if window.label() != "main" || url.origin() != window.state::<AppOrigin>().0 {
        return Err("Use the main window.".into());
    }
    Ok(())
}

#[tauri::command]
pub fn open_resource(window: tauri::WebviewWindow, resource: String) -> Result<(), String> {
    check_window(&window)?;
    let url = match resource.as_str() {
        "keys" => "https://platform.openai.com/api-keys",
        "feedback" => "https://github.com/eyerke/aos-photo-community/issues/new",
        "film" => "https://studioy.co/images/photo/welcome.mp4",
        _ => return Err("Unknown resource.".into()),
    };
    if cfg!(target_os = "macos")
        && std::process::Command::new("/usr/bin/open")
            .arg(url)
            .status()
            .is_ok_and(|s| s.success())
    {
        return Ok(());
    }
    Err("Open the link in your browser.".into())
}

#[cfg(target_os = "macos")]
extern "C" {
    fn sy_key_save(bytes: *const u8, length: usize) -> i32;
    fn sy_key_read(bytes: *mut u8, capacity: usize) -> i32;
    fn sy_key_delete() -> i32;
}

#[cfg(target_os = "macos")]
fn saved_request(
    action: &str,
    frame: Option<String>,
    digest: Option<String>,
    consent: Option<bool>,
) -> Result<(String, Value), String> {
    if action == "director" && consent == Some(true) {
        let data = frame.as_deref().filter(|s| s.len() <= 1_600_000)
            .ok_or("Check the assistant request.")?;
        let request: Value = serde_json::from_str(data).map_err(|_| "Check the assistant request.")?;
        if request.is_object() {
            return Ok(("/studio/director".into(), json!({"consent":true, "request":request})));
        }
    }
    if action == "plan" && consent == Some(true) {
        if let Some(text) = frame.as_deref() {
            if !text.trim().is_empty() && text.chars().count() <= 600 && !text.contains("sk-") {
                return Ok(("/studio/plan".into(), json!({"consent":true,"prompt":text})));
            }
        }
    }
    if action == "check" && consent == Some(true) {
        return Ok(("/providers/openai/check".into(), json!({"confirm":true})));
    }
    if let ("send", Some(id), Some(hash), Some(true)) = (action, frame, digest, consent) {
        if id.starts_with("frm_")
            && id.len() <= 80
            && id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
            && hash.len() == 64
            && hash.bytes().all(|b| b.is_ascii_hexdigit())
        {
            return Ok((
                format!("/frames/{id}/critique"),
                json!({"consent":true,"digest":hash}),
            ));
        }
    }
    Err("Confirm the current preview first.".into())
}

#[tauri::command]
pub async fn photo_key(
    window: tauri::WebviewWindow,
    action: String,
    key: Option<String>,
    frame: Option<String>,
    digest: Option<String>,
    consent: Option<bool>,
) -> Result<Value, String> {
    check_window(&window)?;
    #[cfg(not(target_os = "macos"))]
    {
        let _ = (action, key, frame, digest, consent);
        Err("Keychain requires macOS.".into())
    }
    #[cfg(target_os = "macos")]
    {
        let engine = window.state::<crate::DeliveryEngine>();
        let (port, token) = (engine.0, engine.1.clone());
        tauri::async_runtime::spawn_blocking(move || {
            const MISSING: i32 = -25300;
            let unavailable = "Couldn’t access Keychain. Unlock it or use a session key.";
            match action.as_str() {
                "status" => {
                    return match unsafe { sy_key_read(std::ptr::null_mut(), 0) } {
                        0 => Ok(json!(true)),
                        MISSING => Ok(json!(false)),
                        _ => Err(unavailable.into()),
                    }
                }
                "forget" => {
                    return match unsafe { sy_key_delete() } {
                        0 | MISSING => Ok(json!(false)),
                        _ => Err(unavailable.into()),
                    }
                }
                "save" => {
                    let value = key.ok_or("Enter a key.")?;
                    if !(12..=512).contains(&value.len())
                        || !value.bytes().all(|b| b.is_ascii_graphic())
                    {
                        return Err("Check your key.".to_string());
                    }
                    return match unsafe { sy_key_save(value.as_ptr(), value.len()) } {
                        0 => Ok(json!(true)),
                        -25299 => Err("A key is already saved. Forget it first.".into()),
                        _ => Err(unavailable.into()),
                    };
                }
                _ => (),
            }
            let (route, mut body) = saved_request(&action, frame, digest, consent)?;
            let mut buf = [0u8; 512];
            let n = unsafe { sy_key_read(buf.as_mut_ptr(), buf.len()) };
            if !(12..=512).contains(&n) {
                return Err(unavailable.into());
            }
            body["key"] = json!(std::str::from_utf8(&buf[..n as usize]).map_err(|_| unavailable)?);
            buf.fill(0);
            let response = ureq::AgentBuilder::new()
                .redirects(0)
                .build()
                .post(&format!("http://127.0.0.1:{port}{route}"))
                .timeout(std::time::Duration::from_secs(60))
                .set("Authorization", &format!("Bearer {token}"))
                .set("Content-Type", "application/json")
                .send_bytes(&serde_json::to_vec(&body).map_err(|_| unavailable)?);
            let failure = "Connection interrupted. Check API usage before trying again.";
            let response = match response {
                Ok(r) => r,
                Err(ureq::Error::Status(_, r)) => r,
                Err(_) => return Err(failure.into()),
            };
            let ok = response.status() == 200;
            let data: Value =
                serde_json::from_reader(response.into_reader()).map_err(|_| failure)?;
            let field = if !ok {
                "detail"
            } else if action == "plan" || action == "director" {
                "plan"
            } else if action == "check" {
                "model"
            } else {
                "feedback"
            };
            let text = data[field]
                .as_str()
                .ok_or(failure)?
                .replace(body["key"].as_str().ok_or(unavailable)?, "[redacted]");
            if !ok {
                return Err(text);
            }
            Ok(json!({(field):text}))
        })
        .await
        .map_err(|_| "Keychain request interrupted.")?
    }
}

#[test]
#[cfg(target_os = "macos")]
fn saved_key_requires_consent_and_fixed_routes() {
    assert!(saved_request("plan", Some("My story".into()), None, None).is_err());
    assert_eq!(
        saved_request("plan", Some("Make an album".into()), None, Some(true))
            .unwrap()
            .0,
        "/studio/plan"
    );
    let hash = Some("0".repeat(64));
    for id in ["frm_../bad", "frm_?x", "http://example.org", "frm_a/b"] {
        assert!(saved_request("send", Some(id.into()), hash.clone(), Some(true)).is_err());
    }
    assert!(saved_request("check", None, None, None).is_err());
    assert!(saved_request("send", Some("frm_a".into()), hash.clone(), Some(false)).is_err());
    assert_eq!(
        saved_request("send", Some("frm_a".into()), hash, Some(true))
            .unwrap()
            .0,
        "/frames/frm_a/critique"
    );
}
