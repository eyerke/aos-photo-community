//! Power-activity signal written by the Python engine.
//!
//! `power-activity.json` says whether a long render or export is running.
//! On macOS the shell turns that into `NSProcessInfo.beginActivity` so the
//! app process stays at user-initiated QoS and does not App Nap. This module
//! is the state machine. The Foundation call itself is macOS-only.

use std::fs;
use std::path::Path;

use serde_json::Value;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PowerSignal {
    Idle,
    Active(String),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PowerAction {
    None,
    Begin(String),
    End,
}

#[derive(Debug, Default)]
pub struct PowerGate {
    held: bool,
}

impl PowerGate {
    pub fn apply(&mut self, signal: PowerSignal) -> PowerAction {
        match signal {
            PowerSignal::Active(reason) if !self.held => {
                self.held = true;
                PowerAction::Begin(reason)
            }
            PowerSignal::Active(_) => PowerAction::None,
            PowerSignal::Idle if self.held => {
                self.held = false;
                PowerAction::End
            }
            PowerSignal::Idle => PowerAction::None,
        }
    }
}

pub fn parse_power_signal(text: &str) -> PowerSignal {
    let Ok(value) = serde_json::from_str::<Value>(text) else {
        return PowerSignal::Idle;
    };
    if value.get("active").and_then(Value::as_bool) == Some(true) {
        let reason = value
            .get("reason")
            .and_then(Value::as_str)
            .unwrap_or("Studio—Y Photo")
            .to_string();
        return PowerSignal::Active(reason);
    }
    PowerSignal::Idle
}

pub fn read_power_signal(path: &Path) -> PowerSignal {
    match fs::read_to_string(path) {
        Ok(text) => parse_power_signal(&text),
        Err(_) => PowerSignal::Idle,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn activity_begins_once_and_ends_when_idle() {
        let mut gate = PowerGate::default();
        assert_eq!(
            gate.apply(PowerSignal::Active("Exporting renders".into())),
            PowerAction::Begin("Exporting renders".into())
        );
        assert_eq!(
            gate.apply(PowerSignal::Active("Exporting renders".into())),
            PowerAction::None
        );
        assert_eq!(gate.apply(PowerSignal::Idle), PowerAction::End);
        assert_eq!(gate.apply(PowerSignal::Idle), PowerAction::None);
    }

    #[test]
    fn reads_the_engine_signal() {
        let signal = parse_power_signal(
            r#"{"active":true,"reason":"Exporting renders","depth":1,"backend":"noop"}"#,
        );
        assert_eq!(signal, PowerSignal::Active("Exporting renders".into()));
        assert_eq!(parse_power_signal("{}"), PowerSignal::Idle);
        assert_eq!(parse_power_signal("not json"), PowerSignal::Idle);
    }
}
