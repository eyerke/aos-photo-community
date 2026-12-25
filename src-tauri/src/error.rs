use std::fmt;

#[derive(Debug)]
pub struct Msg(pub String);

impl Msg {
    pub fn new(message: impl Into<String>) -> Self {
        Self(message.into())
    }
}

impl fmt::Display for Msg {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for Msg {}

impl From<String> for Msg {
    fn from(value: String) -> Self {
        Self(value)
    }
}

impl From<&str> for Msg {
    fn from(value: &str) -> Self {
        Self(value.to_string())
    }
}

impl From<std::io::Error> for Msg {
    fn from(value: std::io::Error) -> Self {
        Self(value.to_string())
    }
}

impl From<serde_json::Error> for Msg {
    fn from(value: serde_json::Error) -> Self {
        Self(value.to_string())
    }
}
