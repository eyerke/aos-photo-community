use std::fs;
use std::path::{Path, PathBuf};

use crate::error::Msg;

pub const DEV_TOKEN: &str = "aos-dev-token";
pub const DEFAULT_PORT: u16 = 18921;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TokenDecision {
    /// Use this token. Do not rewrite engine.token.
    Existing(String),
    /// Release launch with no token yet. Caller writes engine.token.
    CreateNew,
}

/// Env wins. A debug build then uses the Vite dev token so the proxy matches.
/// A release build uses the install file, or asks the caller to create one.
pub fn resolve_token(
    env_token: Option<&str>,
    file_token: Option<&str>,
    debug_build: bool,
) -> TokenDecision {
    if let Some(value) = nonempty(env_token) {
        return TokenDecision::Existing(value.to_string());
    }
    if debug_build {
        return TokenDecision::Existing(DEV_TOKEN.to_string());
    }
    if let Some(value) = nonempty(file_token) {
        return TokenDecision::Existing(value.to_string());
    }
    TokenDecision::CreateNew
}

pub fn data_dir_from(env_value: Option<&str>, home: &Path, macos: bool) -> PathBuf {
    if let Some(value) = nonempty(env_value) {
        return PathBuf::from(value);
    }
    if macos {
        home.join("Library")
            .join("Application Support")
            .join("AOS Photo")
    } else {
        home.join(".local").join("share").join("aos-photo")
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Launch {
    Binary(PathBuf),
    Python {
        python: PathBuf,
        pythonpath: PathBuf,
    },
    Missing(String),
}

#[derive(Debug, Clone)]
pub struct LaunchQuery<'a> {
    pub engine_bin: Option<&'a str>,
    pub engine_python: Option<&'a str>,
    pub allow_system_python: bool,
    pub resource_dir: Option<&'a Path>,
    pub repo_root: &'a Path,
}

pub fn mac_resources(exe: &Path) -> Option<PathBuf> {
    let contents = exe.parent()?.parent()?;
    if !exe.parent()?.ends_with("MacOS") || !contents.ends_with("Contents")
        || contents.parent()?.extension()? != "app"
    {
        return None;
    }
    Some(contents.join("Resources"))
}

pub fn locate_engine(query: &LaunchQuery<'_>) -> Launch {
    if let Some(path) = nonempty(query.engine_bin) {
        let path = PathBuf::from(path);
        if path.is_file() {
            return Launch::Binary(path);
        }
        return Launch::Missing(format!("AOS_ENGINE_BIN is not a file ({})", path.display()));
    }
    if let Some(resource) = query.resource_dir {
        let bundled = resource.join("engine").join("aos-engine");
        if bundled.is_file() {
            return Launch::Binary(bundled);
        }
    }
    let built = query
        .repo_root
        .join("src-tauri")
        .join("resources")
        .join("engine")
        .join("aos-engine");
    if built.is_file() {
        return Launch::Binary(built);
    }
    if query.allow_system_python {
        if let Some(python) = nonempty(query.engine_python) {
            let python = PathBuf::from(python);
            if python.is_file() {
                return Launch::Python {
                    python,
                    pythonpath: query.repo_root.join("engine"),
                };
            }
        }
        for relative in [
            "engine/.venv/bin/python",
            "src-tauri/.packaging-venv/bin/python",
        ] {
            let python = query.repo_root.join(relative);
            if python.is_file() {
                return Launch::Python {
                    python,
                    pythonpath: query.repo_root.join("engine"),
                };
            }
        }
    }
    Launch::Missing(
        "Frozen engine binary was not found. On a Mac, run bash scripts/build-macos.sh. The packaged app does not use a system Python.".into(),
    )
}

pub fn fixture_dir(
    resource_dir: Option<&Path>,
    repo_root: &Path,
    env_value: Option<&str>,
) -> Option<PathBuf> {
    if let Some(value) = nonempty(env_value) {
        let path = PathBuf::from(value);
        if path.is_dir() {
            return Some(path);
        }
    }
    if let Some(resource) = resource_dir {
        let bundled = resource.join("fixtures").join("sample-shoot");
        if bundled.is_dir() {
            return Some(bundled);
        }
    }
    let dev = repo_root
        .join("tests")
        .join("fixtures")
        .join("raws")
        .join("sample-shoot");
    if dev.is_dir() {
        Some(dev)
    } else {
        None
    }
}

pub fn exiftool_dir(resource_dir: Option<&Path>, repo_root: &Path) -> Option<PathBuf> {
    let candidates = [
        resource_dir.map(|dir| dir.join("exiftool")),
        Some(
            repo_root
                .join("src-tauri")
                .join("resources")
                .join("exiftool"),
        ),
    ];
    candidates
        .into_iter()
        .flatten()
        .find(|candidate| candidate.join("exiftool").is_file())
}

pub fn write_secret(path: &Path, value: &str) -> Result<(), Msg> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    fs::write(path, value)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(path, fs::Permissions::from_mode(0o600))?;
    }
    Ok(())
}

pub fn read_trimmed(path: &Path) -> Option<String> {
    let text = fs::read_to_string(path).ok()?;
    nonempty(Some(text.trim())).map(str::to_string)
}

fn nonempty(value: Option<&str>) -> Option<&str> {
    value.map(str::trim).filter(|value| !value.is_empty())
}

pub fn random_token() -> Result<String, Msg> {
    let mut bytes = [0u8; 32];
    let mut file = fs::File::open("/dev/urandom")?;
    use std::io::Read;
    file.read_exact(&mut bytes)?;
    let mut out = String::with_capacity(64);
    for byte in bytes {
        out.push_str(&format!("{byte:02x}"));
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn debug_token_matches_vite_and_ignores_the_install_file() {
        let decision = resolve_token(None, Some("strong-token"), true);
        assert_eq!(decision, TokenDecision::Existing(DEV_TOKEN.into()));
    }

    #[test]
    fn env_token_wins_over_the_file() {
        let decision = resolve_token(Some(" from-env "), Some("file"), false);
        assert_eq!(decision, TokenDecision::Existing("from-env".into()));
    }

    #[test]
    fn release_uses_the_install_file() {
        let decision = resolve_token(None, Some("file-token"), false);
        assert_eq!(decision, TokenDecision::Existing("file-token".into()));
    }

    #[test]
    fn release_without_a_token_creates_one() {
        assert_eq!(resolve_token(None, None, false), TokenDecision::CreateNew);
        assert_eq!(
            resolve_token(Some("  "), None, false),
            TokenDecision::CreateNew
        );
    }

    #[test]
    fn macos_data_dir_matches_the_engine() {
        let home = Path::new("/Users/photographer");
        let dir = data_dir_from(None, home, true);
        assert_eq!(
            dir,
            PathBuf::from("/Users/photographer/Library/Application Support/AOS Photo")
        );
        let overridden = data_dir_from(Some("/tmp/aos"), home, true);
        assert_eq!(overridden, PathBuf::from("/tmp/aos"));
    }

    #[test]
    fn bundle_resources_follow_the_executable_even_under_target() {
        let root = Path::new("/tmp/target/release/bundle/macos/AOS Photo.app/Contents");
        assert_eq!(mac_resources(&root.join("MacOS/aos-photo")), Some(root.join("Resources")));
        assert_eq!(mac_resources(Path::new("/tmp/target/debug/aos-photo")), None);
    }

    #[test]
    fn locate_prefers_an_explicit_binary() {
        let repo = Path::new("/workspace");
        let query = LaunchQuery {
            engine_bin: Some("missing-binary"),
            engine_python: None,
            allow_system_python: true,
            resource_dir: None,
            repo_root: repo,
        };
        match locate_engine(&query) {
            Launch::Missing(message) => assert!(message.contains("AOS_ENGINE_BIN")),
            other => panic!("unexpected {other:?}"),
        }
    }
}
