use serde::Deserialize;
use std::fs;
use std::io::{self, Read};
use std::path::Path;
use thiserror::Error;

const MAX_CONFIG_BYTES: u64 = 64 * 1024;
const MIN_INTERVAL_SECONDS: u64 = 5;
const MAX_INTERVAL_SECONDS: u64 = 300;

/// Explicit, versioned, fail-closed configuration. Do not add secret material
/// or silently enable collection based on an environment variable.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AgentConfig {
    pub schema_version: u32,
    pub runtime: RuntimeConfig,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RuntimeConfig {
    pub cycle_seconds: u64,
}

#[derive(Debug, Error)]
pub enum ConfigError {
    #[error("agent configuration path must be absolute")]
    NonAbsolutePath,
    #[error("cannot read agent configuration")]
    Read(#[source] std::io::Error),
    #[error("agent configuration exceeds 64 KiB")]
    TooLarge,
    #[error("invalid agent TOML configuration")]
    Parse(#[source] toml::de::Error),
    #[error("unsupported config version or runtime interval")]
    InvalidPolicy,
}

impl AgentConfig {
    pub fn load(path: &Path) -> Result<Self, ConfigError> {
        if !path.is_absolute() {
            return Err(ConfigError::NonAbsolutePath);
        }
        let metadata = fs::metadata(path).map_err(ConfigError::Read)?;
        if !metadata.is_file() {
            return Err(ConfigError::InvalidPolicy);
        }
        if metadata.len() > MAX_CONFIG_BYTES {
            return Err(ConfigError::TooLarge);
        }
        // Also check the opened file, not only the earlier path metadata.
        let file = fs::File::open(path).map_err(ConfigError::Read)?;
        let opened = file.metadata().map_err(ConfigError::Read)?;
        if !opened.is_file() {
            return Err(ConfigError::InvalidPolicy);
        }
        if opened.len() > MAX_CONFIG_BYTES {
            return Err(ConfigError::TooLarge);
        }
        Self::read_bounded(file)
    }

    fn read_bounded(reader: impl Read) -> Result<Self, ConfigError> {
        // A regular file may grow after either metadata check. Read at most
        // one byte beyond the limit to distinguish a full valid file from
        // a truncated oversized file, and never parse a truncated prefix.
        let mut source = Vec::new();
        reader
            .take(MAX_CONFIG_BYTES + 1)
            .read_to_end(&mut source)
            .map_err(ConfigError::Read)?;
        if source.len() as u64 > MAX_CONFIG_BYTES {
            return Err(ConfigError::TooLarge);
        }
        let text = std::str::from_utf8(&source)
            .map_err(|_| ConfigError::Read(io::Error::from(io::ErrorKind::InvalidData)))?;
        Self::parse(text)
    }

    pub fn parse(text: &str) -> Result<Self, ConfigError> {
        if text.len() as u64 > MAX_CONFIG_BYTES {
            return Err(ConfigError::TooLarge);
        }
        let config: Self = toml::from_str(text).map_err(ConfigError::Parse)?;
        if config.schema_version != 1
            || !(MIN_INTERVAL_SECONDS..=MAX_INTERVAL_SECONDS)
                .contains(&config.runtime.cycle_seconds)
        {
            return Err(ConfigError::InvalidPolicy);
        }
        Ok(config)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SYNTHETIC: &str = include_str!("../config/agent.example.toml");

    #[test]
    fn strict_opt_in_config_loads_without_hidden_collection_defaults() {
        let config = AgentConfig::parse(SYNTHETIC).unwrap();
        assert_eq!(config.schema_version, 1);
        assert_eq!(config.runtime.cycle_seconds, 30);
    }

    #[test]
    fn desktop_preview_contract_uses_real_agent_parser() {
        // The lightweight desktop CI independently compiles the actual model
        // and compares all five generated previews byte-for-byte with this fixture.
        // Normalize only fixture framing: Windows Git checkout can use CRLF.
        // Exercise the unmodified production parser with both line endings.
        let fixture = include_str!("../tests/fixtures/desktop-config-v1.txt").replace("\r\n", "\n");
        let previews: Vec<_> = fixture.split("---\n").collect();
        let expected = [15, 30, 60, 120, 300];
        assert_eq!(previews.len(), expected.len());
        assert_eq!(
            AgentConfig::parse(SYNTHETIC).unwrap(),
            AgentConfig::parse(previews[1]).unwrap()
        );
        for (source, seconds) in previews.into_iter().zip(expected) {
            for line_ending in ["\n", "\r\n"] {
                let parsed = AgentConfig::parse(&source.replace('\n', line_ending)).unwrap();
                assert_eq!(parsed.schema_version, 1);
                assert_eq!(parsed.runtime.cycle_seconds, seconds);
            }
            // A UI draft is not permission to extend the persisted v1 schema.
            for extra in [
                "server_url = \"https://agent.lanveriq.internal\"\n",
                "ca_path = \"/example/unapproved-ca.pem\"\n",
                "client_key = \"not-a-real-key\"\n",
                "network_enabled = true\n",
                "capture_enabled = true\n",
                "\n[server]\norigin = \"https://agent.lanveriq.internal\"\n",
            ] {
                for line_ending in ["\n", "\r\n"] {
                    let invalid = format!("{source}{extra}").replace('\n', line_ending);
                    assert!(matches!(
                        AgentConfig::parse(&invalid),
                        Err(ConfigError::Parse(_))
                    ));
                }
            }
        }
    }

    #[test]
    fn unknown_fields_and_extra_collectors_are_refused() {
        assert!(matches!(
            AgentConfig::parse(&format!("{SYNTHETIC}capture_enabled = true\n")),
            Err(ConfigError::Parse(_))
        ));
        assert!(matches!(
            AgentConfig::parse(&format!("{SYNTHETIC}[audit]\ncommands = true\n")),
            Err(ConfigError::Parse(_))
        ));
    }

    #[test]
    fn version_interval_and_missing_configuration_fail_closed() {
        for source in [
            "schema_version = 0\n[runtime]\ncycle_seconds = 30\n",
            "schema_version = 2\n[runtime]\ncycle_seconds = 30\n",
            "schema_version = 1\n[runtime]\ncycle_seconds = 0\n",
            "schema_version = 1\n[runtime]\ncycle_seconds = 301\n",
            "schema_version = 1\n[runtime]\ncycle_seconds = 4\n",
        ] {
            assert!(matches!(
                AgentConfig::parse(source),
                Err(ConfigError::InvalidPolicy)
            ));
        }
        assert!(AgentConfig::parse("").is_err());
    }

    #[test]
    fn explicit_absolute_file_required() {
        assert!(matches!(
            AgentConfig::load(Path::new("agent.toml")),
            Err(ConfigError::NonAbsolutePath)
        ));
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("agent.toml");
        fs::write(&file, SYNTHETIC).unwrap();
        assert_eq!(AgentConfig::load(&file).unwrap().runtime.cycle_seconds, 30);
    }

    #[test]
    fn bounded_read_refuses_unbounded_input_and_accepts_exact_limit() {
        // Infinite synthetic source: no filesystem race or timing dependency.
        assert!(matches!(
            AgentConfig::read_bounded(io::repeat(b'x')),
            Err(ConfigError::TooLarge)
        ));

        let mut exact = SYNTHETIC.as_bytes().to_vec();
        exact.resize(MAX_CONFIG_BYTES as usize, b' ');
        assert_eq!(
            AgentConfig::read_bounded(exact.as_slice()).unwrap(),
            AgentConfig::parse(SYNTHETIC).unwrap()
        );
        // A valid prefix must not be accepted after hitting the byte limit.
        exact.push(b' ');
        assert!(matches!(
            AgentConfig::read_bounded(exact.as_slice()),
            Err(ConfigError::TooLarge)
        ));
    }

    #[test]
    fn load_rejects_oversized_files_directories_and_invalid_utf8() {
        let dir = tempfile::tempdir().unwrap();
        assert!(matches!(
            AgentConfig::load(dir.path()),
            Err(ConfigError::InvalidPolicy)
        ));
        let file = dir.path().join("agent.toml");
        fs::write(&file, vec![b' '; MAX_CONFIG_BYTES as usize + 1]).unwrap();
        assert!(matches!(
            AgentConfig::load(&file),
            Err(ConfigError::TooLarge)
        ));
        fs::write(&file, [0xff_u8]).unwrap();
        assert!(matches!(
            AgentConfig::load(&file),
            Err(ConfigError::Read(error)) if error.kind() == io::ErrorKind::InvalidData
        ));
    }

    #[test]
    fn oversized_configuration_rejected_before_parse() {
        assert!(matches!(
            AgentConfig::parse(&"x".repeat(65_537)),
            Err(ConfigError::TooLarge)
        ));
    }
}
