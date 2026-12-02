//! Bounded one-shot enrollment input for a trusted executor adapter.
//! Parsing does not authorize any operation. No path, endpoint, CA, command
//! or private key is accepted from the pairing input. EOF is required;
//! the caller owns process deadlines and independently authenticated trust.

use crate::transport::valid_pairing_token;
use serde::Deserialize;
use std::io::Read;
use thiserror::Error;

const TOKEN_FRAME_BYTES: usize = 44;
const MAX_REVIEW_BYTES: usize = 32768;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum EnrollmentInputError {
    #[error("enrollment input unavailable")]
    Unavailable,
    #[error("enrollment input exceeds limit")]
    Oversized,
    #[error("invalid enrollment input")]
    Invalid,
}

// Intentionally neither Debug, Clone nor Serialize. The token is transient;
// this type does not promise zeroization of process or transport memory.
pub struct PairingToken(String);

impl PairingToken {
    pub fn read(reader: impl Read) -> Result<Self, EnrollmentInputError> {
        let mut bytes = read_bounded(reader, TOKEN_FRAME_BYTES)?;
        if bytes.len() != TOKEN_FRAME_BYTES || bytes.pop() != Some(b'\n') {
            return Err(EnrollmentInputError::Invalid);
        }
        let token = String::from_utf8(bytes).map_err(|_| EnrollmentInputError::Invalid)?;
        if !valid_pairing_token(&token) {
            return Err(EnrollmentInputError::Invalid);
        }
        Ok(Self(token))
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

// These fields are for the independently trusted review adapter, NOT an
// untrusted GUI. Parsing a fingerprint does not authenticate its origin.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReviewedLeafInput {
    pub fingerprint: String,
    pub pem: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReviewedInspectionInput {
    pub fingerprint: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecoveryInput {
    pub fingerprint: Option<String>,
}

pub enum ReviewInput {
    Import(ReviewedLeafInput),
    Inspect(ReviewedInspectionInput),
    Recovery(RecoveryInput),
}

#[derive(Clone, Copy)]
pub enum ReviewOperation {
    Import,
    Inspect,
    Recovery,
}

impl ReviewOperation {
    pub fn read(self, reader: impl Read) -> Result<ReviewInput, EnrollmentInputError> {
        let bytes = read_bounded(reader, MAX_REVIEW_BYTES)?;
        // Serde structs may also accept positional sequences. This protocol
        // only permits named JSON objects, not array-shaped requests.
        if bytes.iter().copied().find(|b| !b.is_ascii_whitespace()) != Some(b'{') {
            return Err(EnrollmentInputError::Invalid);
        }
        match self {
            Self::Import => serde_json::from_slice(&bytes).map(ReviewInput::Import),
            Self::Inspect => serde_json::from_slice(&bytes).map(ReviewInput::Inspect),
            Self::Recovery => serde_json::from_slice(&bytes).map(ReviewInput::Recovery),
        }
        .map_err(|_| EnrollmentInputError::Invalid)
    }
}

fn read_bounded(reader: impl Read, limit: usize) -> Result<Vec<u8>, EnrollmentInputError> {
    let mut bytes = Vec::new();
    reader
        .take((limit + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|_| EnrollmentInputError::Unavailable)?;
    if bytes.len() > limit {
        return Err(EnrollmentInputError::Oversized);
    }
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_single_pairing_frame_only() {
        let token = "A".repeat(43);
        let frame = format!("{token}\n");
        assert!(matches!(
            PairingToken::read(frame.as_bytes()),
            Ok(value) if value.as_str() == token
        ));
        for invalid in [
            token.clone(),
            format!("{token}\nextra"),
            format!("{token}\r\n"),
            format!("{}!\n", "A".repeat(42)),
            format!("{}B\n", "A".repeat(42)),
            format!("{}\n", "A".repeat(42)),
        ] {
            assert!(PairingToken::read(invalid.as_bytes()).is_err());
        }
        assert!(PairingToken::read(&b"\xff\n"[..]).is_err());
    }

    #[test]
    fn canonical_pairing_final_symbol_matches_server_encoding() {
        let alphabet = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
        for (index, symbol) in alphabet.iter().enumerate() {
            let frame = format!("{}{}\n", "A".repeat(42), char::from(*symbol));
            assert_eq!(PairingToken::read(frame.as_bytes()).is_ok(), index % 4 == 0);
        }
    }

    #[test]
    fn review_requests_are_operation_specific_and_bounded() {
        let import = br#"{"fingerprint":"review","pem":"public"}"#;
        let inspect = br#"{"fingerprint":"review"}"#;
        assert!(matches!(
            ReviewOperation::Import.read(&import[..]),
            Ok(ReviewInput::Import(_))
        ));
        assert!(matches!(
            ReviewOperation::Inspect.read(&inspect[..]),
            Ok(ReviewInput::Inspect(_))
        ));
        assert!(matches!(
            ReviewOperation::Recovery.read(&br#"{"fingerprint":null}"#[..]),
            Ok(ReviewInput::Recovery(RecoveryInput { fingerprint: None }))
        ));
        assert!(ReviewOperation::Inspect.read(&import[..]).is_err());
        assert!(ReviewOperation::Import.read(&inspect[..]).is_err());
        assert!(
            ReviewOperation::Import
                .read(&br#"["review","public"]"#[..])
                .is_err()
        );
        assert!(
            ReviewOperation::Inspect
                .read(&br#"["review"]"#[..])
                .is_err()
        );
        assert!(ReviewOperation::Recovery.read(&b"[]"[..]).is_err());
        assert!(ReviewOperation::Recovery.read(&b"[null]"[..]).is_err());
        for invalid in [
            &br#"{"fingerprint":"review","path":"/tmp/key"}"#[..],
            &br#"{"fingerprint":"a","fingerprint":"b"}"#[..],
            &br#"{"fingerprint":"review"}{}"#[..],
            &br#"{"fingerprint":"review","pem":null}"#[..],
        ] {
            assert!(ReviewOperation::Inspect.read(invalid).is_err());
        }
        assert!(matches!(
            ReviewOperation::Inspect.read(&vec![b' '; MAX_REVIEW_BYTES + 1][..]),
            Err(EnrollmentInputError::Oversized)
        ));
    }
}
