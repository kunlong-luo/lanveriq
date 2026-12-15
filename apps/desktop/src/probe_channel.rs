//! Local owner development channel, not a trusted authority or installed broker.
//! Ordinary launches stay offline; only fixed anonymous stdio messages cross
//! the process boundary except the explicitly gated synthetic pairing token.
//! No file path, command or address fields.
use crate::ServerDraft;
use std::io::{IsTerminal, Read, Write};

const REQUEST: &[u8] = b"LANVERIQ_LOCAL_PROBE_V1\n";
const REHEARSAL_REQUEST: &[u8] = b"LANVERIQ_SYNTHETIC_CSR_V1\n";
const PAIRING_REQUEST: &[u8] = b"LANVERIQ_SYNTHETIC_PAIRING_V1\n";
const IMPORT_REQUEST: &[u8] = b"LANVERIQ_SYNTHETIC_IMPORT_V1\n";
const ACTIVATE_REQUEST: &[u8] = b"LANVERIQ_SYNTHETIC_ACTIVATE_V1\n";
const RECOVERY_REQUEST: &[u8] = b"LANVERIQ_SYNTHETIC_STATUS_V1\n";

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ProbeState {
    Unavailable,
    Ready,
    Running,
    Observed,
    Rejected,
    Timeout,
    Unreachable,
    Consumed,
}

impl ProbeState {
    pub fn new(session: bool) -> Self {
        if session { Self::Ready } else { Self::Unavailable }
    }
    pub fn can_begin(self, draft: ServerDraft) -> bool {
        self == Self::Ready && draft == ServerDraft::ValidOffline
    }
    pub fn begin(&mut self, draft: ServerDraft) -> bool {
        if !self.can_begin(draft) { return false; }
        *self = Self::Running;
        true
    }
    pub fn finish(&mut self, result: Self) {
        if *self == Self::Running {
            *self = match result {
                Self::Observed | Self::Rejected | Self::Timeout | Self::Unreachable => result,
                _ => Self::Rejected,
            };
        }
    }
    pub fn invalidate(&mut self) {
        if !matches!(*self, Self::Unavailable | Self::Ready) {
            *self = Self::Consumed;
        }
    }
    pub const fn label(self) -> &'static str {
        match self {
            Self::Unavailable => "未启动维护者检测会话 · 未连接",
            Self::Ready => "等待手动检测 · 未连接",
            Self::Running => "检测中 · 尚未确认连接",
            Self::Observed => "本次 mTLS 身份观察通过 · 非在线证明",
            Self::Rejected => "检测被拒绝 · 未连接",
            Self::Timeout => "检测超时 · 未连接",
            Self::Unreachable => "TLS 或网络失败 · 未连接",
            Self::Consumed => "本次会话已使用或结果已清除 · 未连接",
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SessionMode { Offline, Probe, Rehearsal, Pairing, Import, Activate, Lifecycle, InputLifecycle, Recovery, Heartbeat }

fn parse_mode(first: Option<&str>, extra: bool) -> SessionMode {
    if extra { return SessionMode::Offline; }
    match first {
        Some("--local-probe-session") => SessionMode::Probe,
        Some("--local-heartbeat-session") => SessionMode::Heartbeat,
        Some("--local-enrollment-rehearsal") => SessionMode::Rehearsal,
        Some("--local-synthetic-pairing") => SessionMode::Pairing,
        Some("--local-synthetic-import") => SessionMode::Import,
        Some("--local-synthetic-activate") => SessionMode::Activate,
        Some("--local-synthetic-lifecycle") => SessionMode::Lifecycle,
        Some("--local-synthetic-input-lifecycle") => SessionMode::InputLifecycle,
        Some("--local-synthetic-status") => SessionMode::Recovery,
        _ => SessionMode::Offline,
    }
}

pub fn session_mode() -> SessionMode {
    let mut args = std::env::args_os().skip(1);
    let first = args.next();
    let mode = parse_mode(first.as_deref().and_then(|arg| arg.to_str()), args.next().is_some());
    // Only the gated disposable parent enables secret-bearing UI. This is
    // fixture gating, not authentication of a hostile same-user process.
    if matches!(mode, SessionMode::InputLifecycle | SessionMode::Heartbeat)
        && (std::io::stdin().is_terminal() || std::io::stdout().is_terminal()
            || (mode == SessionMode::InputLifecycle && std::env::var("LANVERIQ_SYNTHETIC_PF01_UI_INPUT").as_deref() != Ok("1"))) {
        return SessionMode::Offline;
    }
    // Ordinary launches never perform even the host-identity file check.
    if mode == SessionMode::Offline || !matches!(crate::host_identity::inspect_host_identity(), crate::host_identity::HostIdentity::PopOs24Amd64 | crate::host_identity::HostIdentity::Other) {
        SessionMode::Offline
    } else {
        mode
    }
}

fn decode(reply: &[u8]) -> ProbeState {
    match reply {
        b"OBSERVED\n" => ProbeState::Observed,
        b"REJECTED\n" => ProbeState::Rejected,
        b"TIMEOUT\n" => ProbeState::Timeout,
        b"UNREACHABLE\n" => ProbeState::Unreachable,
        _ => ProbeState::Rejected,
    }
}

fn exchange(mut writer: impl Write, reader: impl Read, request: &[u8]) -> Vec<u8> {
    if writer.write_all(request).and_then(|()| writer.flush()).is_err() {
        return Vec::new();
    }
    let mut bytes = Vec::new();
    if reader.take(32).read_to_end(&mut bytes).is_err() {
        return Vec::new();
    }
    bytes
}

// The lifecycle parent stays alive between the three actions. Each reply
// is one bounded exact line; there are no caller-controlled request fields.
fn exchange_frame(mut writer: impl Write, reader: impl Read, request: &[u8]) -> Vec<u8> {
    if writer.write_all(request).and_then(|()| writer.flush()).is_err() {
        return Vec::new();
    }
    read_reply_frame(reader)
}

fn read_reply_frame(mut reader: impl Read) -> Vec<u8> {
    let mut bytes = Vec::new();
    for _ in 0..32 {
        let mut byte = [0];
        if reader.read_exact(&mut byte).is_err() { return Vec::new(); }
        bytes.push(byte[0]);
        if byte[0] == b'\n' { return bytes; }
    }
    Vec::new()
}

fn stdio_exchange_inner(request: &[u8], framed: bool) -> Vec<u8> {
    let writer = std::io::stdout().lock();
    let reader = std::io::stdin().lock();
    if framed { exchange_frame(writer, reader, request) } else { exchange(writer, reader, request) }
}

fn stdio_exchange(request: &'static [u8]) -> Vec<u8> {
    stdio_exchange_inner(request, false)
}

pub fn valid_pairing_input(token: &str) -> bool {
    // Match the server's canonical 32-byte base64url encoding; the two
    // unused low bits of the final symbol must be zero.
    token.len() == 43 && token.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'-' || c == b'_')
        && b"AEIMQUYcgkosw048".contains(&token.as_bytes()[42])
}

/// Only the explicit disposable input lifecycle may send this secret frame.
/// No path, address, CA or other operation can be selected by the input.
pub fn request_input_pairing_once(token: String) -> crate::pairing_session::PairingState {
    if session_mode() != SessionMode::InputLifecycle || !valid_pairing_input(&token) {
        return crate::pairing_session::PairingState::Rejected;
    }
    let mut frame = b"LANVERIQ_SYNTHETIC_INPUT_PAIRING_V1\n".to_vec();
    frame.extend_from_slice(token.as_bytes());
    frame.push(b'\n');
    drop(token);
    let mut writer = std::io::stdout().lock();
    let sent = writer.write_all(&frame).and_then(|()| writer.flush()).is_ok();
    frame.fill(0);
    drop(writer);
    if !sent { return crate::pairing_session::PairingState::Unconfirmed; }
    decode_pairing(&read_reply_frame(std::io::stdin().lock()))
}

pub fn request_lifecycle_once(action: crate::pairing_session::CredentialAction) -> crate::pairing_session::PairingState {
    use crate::pairing_session::CredentialAction;
    match action {
        CredentialAction::Pair => decode_pairing(&stdio_exchange_inner(PAIRING_REQUEST, true)),
        CredentialAction::Import => decode_credential(&stdio_exchange_inner(IMPORT_REQUEST, true), action),
        CredentialAction::Activate => decode_credential(&stdio_exchange_inner(ACTIVATE_REQUEST, true), action),
    }
}

/// Invoke once, only from an explicitly started session and explicit click.
/// Parent closes its write pipe after one bounded mTLS operation.
pub fn request_once() -> ProbeState {
    decode(&stdio_exchange(REQUEST))
}

fn decode_rehearsal(reply: &[u8]) -> crate::enrollment_rehearsal::Rehearsal {
    use crate::enrollment_rehearsal::Rehearsal;
    if reply == b"PREPARED\n" { Rehearsal::Prepared } else { Rehearsal::Rejected }
}

pub fn request_rehearsal_once() -> crate::enrollment_rehearsal::Rehearsal {
    decode_rehearsal(&stdio_exchange(REHEARSAL_REQUEST))
}

fn decode_pairing(reply: &[u8]) -> crate::pairing_session::PairingState {
    use crate::pairing_session::PairingState;
    match reply {
        b"PENDING\n" => PairingState::Pending,
        b"REJECTED\n" => PairingState::Rejected,
        _ => PairingState::Unconfirmed,
    }
}

/// The explicit test parent owns the single token and trust root. This
/// fixed message carries no token, path, address or identity.
pub fn request_pairing_once() -> crate::pairing_session::PairingState {
    decode_pairing(&stdio_exchange(PAIRING_REQUEST))
}

fn decode_credential(reply: &[u8], action: crate::pairing_session::CredentialAction) -> crate::pairing_session::PairingState {
    use crate::pairing_session::{CredentialAction, PairingState};
    match (action, reply) {
        (CredentialAction::Import, b"IMPORTED\n") |
        (CredentialAction::Activate, b"ACCEPTED\n") => PairingState::Confirmed,
        (_, b"REJECTED\n") => PairingState::Rejected,
        _ => PairingState::Unconfirmed,
    }
}

/// Distinct fixed protocols; no secret, certificate, path or address crosses
/// this UI boundary. The independent parent owns all authorization and work.
pub fn request_credential_once(action: crate::pairing_session::CredentialAction) -> crate::pairing_session::PairingState {
    use crate::pairing_session::{CredentialAction, PairingState};
    match action {
        CredentialAction::Import => decode_credential(&stdio_exchange(IMPORT_REQUEST), action),
        CredentialAction::Activate => decode_credential(&stdio_exchange(ACTIVATE_REQUEST), action),
        CredentialAction::Pair => PairingState::Unconfirmed,
    }
}

/// One explicit read-only observation; the parent closes after the reply.
pub fn request_recovery_once() -> crate::enrollment_recovery::RecoveryStatus {
    crate::enrollment_recovery::RecoveryStatus::decode(&stdio_exchange(RECOVERY_REQUEST))
}

const HEARTBEAT_START: &[u8] = b"LANVERIQ_HEARTBEAT_START_V1\n";
const HEARTBEAT_STOP: &[u8] = b"LANVERIQ_HEARTBEAT_STOP_V1\n";

fn send_heartbeat_frame(frame: &'static [u8]) -> bool {
    if session_mode() != SessionMode::Heartbeat { return false; }
    let mut writer = std::io::stdout().lock();
    writer.write_all(frame).and_then(|()| writer.flush()).is_ok()
}

pub fn request_heartbeat_start() -> bool { send_heartbeat_frame(HEARTBEAT_START) }
pub fn request_heartbeat_stop() -> bool { send_heartbeat_frame(HEARTBEAT_STOP) }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum HeartbeatEvent { Queue(QueueObservation), Ack, Stopped, LimitReached, Refused }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum QueueGap { NoneRecorded, Risk, Saturated }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct QueueObservation { pub count: u16, pub bytes: u32, pub gap: QueueGap }

fn decode_queue(reply: &[u8]) -> Option<QueueObservation> {
    let body = std::str::from_utf8(reply).ok()?.strip_suffix('\n')?;
    let mut fields = body.split(' ');
    if fields.next()? != "QUEUE_V1" { return None; }
    let count_text = fields.next()?;
    let bytes_text = fields.next()?;
    let count: u16 = count_text.parse().ok()?;
    let bytes: u32 = bytes_text.parse().ok()?;
    let gap = match fields.next()? {
        "N" => QueueGap::NoneRecorded,
        "R" => QueueGap::Risk,
        "S" => QueueGap::Saturated,
        _ => return None,
    };
    if fields.next().is_some() || count > 2048 || bytes > 16 * 1024 * 1024
        || (count == 0) != (bytes == 0) || count.to_string() != count_text
        || bytes.to_string() != bytes_text {
        return None;
    }
    Some(QueueObservation { count, bytes, gap })
}

fn decode_heartbeat(reply: &[u8]) -> HeartbeatEvent {
    match reply {
        b"ACK\n" => HeartbeatEvent::Ack,
        b"STOPPED\n" => HeartbeatEvent::Stopped,
        b"LIMIT_REACHED\n" => HeartbeatEvent::LimitReached,
        _ => decode_queue(reply).map(HeartbeatEvent::Queue).unwrap_or(HeartbeatEvent::Refused),
    }
}

pub fn read_heartbeat_event() -> HeartbeatEvent {
    if session_mode() != SessionMode::Heartbeat { return HeartbeatEvent::Refused; }
    decode_heartbeat(&read_reply_frame(std::io::stdin().lock()))
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum HeartbeatPhase { Unavailable, Ready, Consented, Running, Stopping, Stopped, LimitReached, Refused }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct HeartbeatView { pub phase: HeartbeatPhase, pub accepted: u8, pub queue: Option<QueueObservation> }

impl HeartbeatView {
    pub fn new(available: bool) -> Self {
        Self { phase: if available { HeartbeatPhase::Ready } else { HeartbeatPhase::Unavailable }, accepted: 0, queue: None }
    }
    pub fn consent(&mut self, checked: bool) {
        if matches!(self.phase, HeartbeatPhase::Ready | HeartbeatPhase::Consented) {
            self.phase = if checked { HeartbeatPhase::Consented } else { HeartbeatPhase::Ready };
        }
    }
    pub fn begin(&mut self) -> bool {
        if self.phase != HeartbeatPhase::Consented { return false; }
        self.phase = HeartbeatPhase::Running;
        true
    }
    pub fn stop(&mut self) -> bool {
        if self.phase != HeartbeatPhase::Running { return false; }
        self.phase = HeartbeatPhase::Stopping;
        true
    }
    pub fn apply(&mut self, event: HeartbeatEvent) -> bool {
        if !matches!(self.phase, HeartbeatPhase::Running | HeartbeatPhase::Stopping) { return false; }
        match event {
            HeartbeatEvent::Queue(queue) if self.queue.is_none() && self.accepted == 0 => {
                self.queue = Some(queue);
                return true;
            }
            HeartbeatEvent::Ack if self.accepted < 12 => { self.accepted += 1; return true; }
            HeartbeatEvent::Stopped => self.phase = HeartbeatPhase::Stopped,
            HeartbeatEvent::LimitReached if self.accepted == 12 => self.phase = HeartbeatPhase::LimitReached,
            _ => self.phase = HeartbeatPhase::Refused,
        }
        false
    }
    /// Presentation only: before the session begins, zero is not an
    /// observed delivery result. After it begins, count exact ACKs only.
    pub fn ack_label(self) -> String {
        match self.phase {
            HeartbeatPhase::Unavailable | HeartbeatPhase::Ready | HeartbeatPhase::Consented =>
                "本次持久确认 ACK：尚未启动".into(),
            _ => format!("本次持久确认 ACK：{} / 12", self.accepted),
        }
    }
    pub fn stop_button_label(self) -> &'static str {
        if self.phase == HeartbeatPhase::Stopping { "正在停止…" } else { "停止心跳" }
    }
    pub fn queue_label(self) -> String {
        match self.queue {
            None => "合成事件队列：未知 · 缺口状态：未知".into(),
            Some(queue) => format!("启动前本机合成事件队列：{} 条 / {} B · {}", queue.count, queue.bytes,
                match queue.gap {
                    QueueGap::NoneRecorded => "未记录缺口风险（不代表数据完整）",
                    QueueGap::Risk => "已记录缺口风险（实际丢失量未知）",
                    QueueGap::Saturated => "缺口记录已达上限（实际丢失量未知）",
                }),
        }
    }
    pub fn label(self) -> &'static str {
        match self.phase {
            HeartbeatPhase::Unavailable => "普通启动 · 未授权运行",
            HeartbeatPhase::Ready => "等待本次明确同意",
            HeartbeatPhase::Consented => "已同意 · 尚未启动",
            HeartbeatPhase::Running => "会话执行中 · ACK 不等于持续在线",
            HeartbeatPhase::Stopping => "正在停止 · 等待当前尝试收尾",
            HeartbeatPhase::Stopped => "本次会话已停止",
            HeartbeatPhase::LimitReached => "本次会话达到次数上限",
            HeartbeatPhase::Refused => "会话拒绝或结果未确认 · 不自动重试",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn queue_observation_is_bounded_and_never_an_ack() {
        let frame = decode_heartbeat(b"QUEUE_V1 2048 16777216 S\n");
        let mut view = HeartbeatView::new(true);
        assert!(!view.apply(frame));
        assert!(view.queue.is_none());
        view.consent(true);
        assert!(view.begin());
        assert!(view.apply(frame));
        assert_eq!(view.accepted, 0);
        assert!(view.queue_label().contains("缺口记录已达上限"));
        assert!(!view.apply(HeartbeatEvent::Refused));
        assert_eq!(view.phase, HeartbeatPhase::Refused);
        assert!(view.queue_label().contains("实际丢失量未知"));
        for invalid in [b"QUEUE_V1 2049 1 R\n".as_slice(), b"QUEUE_V1 0 1 N\n",
            b"QUEUE_V1 1 16777217 R\n", b"QUEUE_V1 01 1 R\n",
            b"QUEUE_V1 1 1 X\n", b"QUEUE_V1 1 1 R EXTRA\n", b"QUEUE_V1 1 1 R"] {
            assert_eq!(decode_heartbeat(invalid), HeartbeatEvent::Refused);
        }
        let mut duplicate = HeartbeatView::new(true);
        duplicate.consent(true);
        assert!(duplicate.begin());
        assert!(duplicate.apply(frame));
        assert!(!duplicate.apply(frame));
        assert_eq!(duplicate.phase, HeartbeatPhase::Refused);
    }

    #[test]
    fn heartbeat_feedback_distinguishes_not_started_progress_and_stopping() {
        let unavailable = HeartbeatView::new(false);
        assert_eq!(unavailable.ack_label(), "本次持久确认 ACK：尚未启动");
        let mut view = HeartbeatView::new(true);
        assert_eq!(view.ack_label(), unavailable.ack_label());
        view.consent(true);
        assert_eq!(view.ack_label(), unavailable.ack_label());
        assert!(view.begin());
        assert_eq!(view.ack_label(), "本次持久确认 ACK：0 / 12");
        assert!(view.apply(HeartbeatEvent::Ack));
        assert_eq!(view.ack_label(), "本次持久确认 ACK：1 / 12");
        assert!(view.stop());
        assert_eq!(view.stop_button_label(), "正在停止…");
        assert!(view.apply(HeartbeatEvent::Ack));
        assert!(!view.apply(HeartbeatEvent::Stopped));
        assert_eq!(view.ack_label(), "本次持久确认 ACK：2 / 12");
        assert_eq!(view.stop_button_label(), "停止心跳");
        assert!(!view.apply(HeartbeatEvent::Ack));
        assert_eq!(view.ack_label(), "本次持久确认 ACK：2 / 12");
    }

    #[test]
    fn heartbeat_requires_consent_and_accepts_only_bounded_exact_receipts() {
        assert_eq!(parse_mode(Some("--local-heartbeat-session"), false), SessionMode::Heartbeat);
        assert_eq!(parse_mode(Some("--local-heartbeat-session"), true), SessionMode::Offline);
        let mut unavailable = HeartbeatView::new(false);
        unavailable.consent(true);
        assert!(!unavailable.begin());
        let mut view = HeartbeatView::new(true);
        assert!(!view.begin());
        view.consent(true);
        view.consent(false);
        assert!(!view.begin());
        view.consent(true);
        assert!(view.begin());
        assert!(!view.begin());
        assert!(view.apply(decode_heartbeat(b"ACK\n")));
        assert!(view.stop());
        assert!(!view.stop());
        assert!(view.apply(HeartbeatEvent::Ack));
        assert_eq!(view.phase, HeartbeatPhase::Stopping);
        assert!(!view.apply(HeartbeatEvent::Stopped));
        assert_eq!(view.accepted, 2);
        assert!(!view.apply(HeartbeatEvent::Ack));
        assert!(!view.begin());
        let mut bad = HeartbeatView::new(true);
        bad.consent(true);
        assert!(bad.begin());
        assert!(!bad.apply(decode_heartbeat(b"ACK\nEXTRA")));
        assert_eq!(bad.phase, HeartbeatPhase::Refused);
        assert_eq!(bad.accepted, 0);
        let mut bounded = HeartbeatView::new(true);
        bounded.consent(true);
        assert!(bounded.begin());
        for _ in 0..12 { assert!(bounded.apply(HeartbeatEvent::Ack)); }
        assert!(!bounded.apply(HeartbeatEvent::LimitReached));
        assert_eq!(bounded.phase, HeartbeatPhase::LimitReached);
    }

    #[test]
    fn session_modes_are_mutually_exclusive_and_exact() {
        assert_eq!(parse_mode(None, false), SessionMode::Offline);
        assert_eq!(parse_mode(Some("--local-probe-session"), false), SessionMode::Probe);
        assert_eq!(parse_mode(Some("--local-enrollment-rehearsal"), false), SessionMode::Rehearsal);
        assert_eq!(parse_mode(Some("--local-synthetic-pairing"), false), SessionMode::Pairing);
        assert_eq!(parse_mode(Some("--local-synthetic-import"), false), SessionMode::Import);
        assert_eq!(parse_mode(Some("--local-synthetic-activate"), false), SessionMode::Activate);
        assert_eq!(parse_mode(Some("--local-synthetic-lifecycle"), false), SessionMode::Lifecycle);
        assert_eq!(parse_mode(Some("--local-synthetic-input-lifecycle"), false), SessionMode::InputLifecycle);
        assert_eq!(parse_mode(Some("--local-synthetic-input-lifecycle"), true), SessionMode::Offline);
        assert_eq!(parse_mode(Some("--local-synthetic-status"), false), SessionMode::Recovery);
        for arg in ["--local-probe-session", "--local-enrollment-rehearsal", "--local-synthetic-pairing", "--local-synthetic-import", "--local-synthetic-activate", "--local-synthetic-lifecycle", "--local-synthetic-status"] {
            assert_eq!(parse_mode(Some(arg), true), SessionMode::Offline);
        }
        assert_eq!(parse_mode(Some("--local-enrollment-rehearsal=x"), false), SessionMode::Offline);
    }
    #[test]
    fn pairing_input_is_exact_ascii_without_trimming() {
        let valid = format!("{}A", "A_-".repeat(14));
        assert!(valid_pairing_input(&valid));
        for (index, symbol) in b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_".iter().enumerate() {
            let token = format!("{}{}", "A".repeat(42), char::from(*symbol));
            assert_eq!(valid_pairing_input(&token), index % 4 == 0);
        }
        for invalid in ["", "short", &format!("{valid} "), &format!("{valid}\n"), &"é".repeat(43)] {
            assert!(!valid_pairing_input(invalid));
        }
    }

    #[test]
    fn distinct_rehearsal_protocol_does_not_accept_probe_or_extra_data() {
        use crate::enrollment_rehearsal::Rehearsal;
        for (reply, expected) in [
            (&b"PREPARED\n"[..], Rehearsal::Prepared),
            (&b"OBSERVED\n"[..], Rehearsal::Rejected),
            (&b"PREPARED\nEXTRA"[..], Rehearsal::Rejected),
            (&b""[..], Rehearsal::Rejected),
        ] {
            let mut written = Vec::new();
            assert_eq!(decode_rehearsal(&exchange(&mut written, reply, REHEARSAL_REQUEST)), expected);
            assert_eq!(written, REHEARSAL_REQUEST);
        }
        assert_eq!(decode(b"PREPARED\n"), ProbeState::Rejected);
    }
    #[test]
    fn pairing_reply_is_exact_pending_or_fail_closed() {
        use crate::pairing_session::PairingState;
        for (reply, expected) in [
            (&b"PENDING\n"[..], PairingState::Pending),
            (&b"REJECTED\n"[..], PairingState::Rejected),
            (&b"ACTIVE\n"[..], PairingState::Unconfirmed),
            (&b"PREPARED\n"[..], PairingState::Unconfirmed),
            (&b"PENDING\nEXTRA"[..], PairingState::Unconfirmed),
            (&b""[..], PairingState::Unconfirmed),
        ] {
            let mut written = Vec::new();
            assert_eq!(decode_pairing(&exchange(&mut written, reply, PAIRING_REQUEST)), expected);
            assert_eq!(written, PAIRING_REQUEST);
        }
    }

    #[test]
    fn credential_replies_are_action_specific_and_never_active_state() {
        use crate::pairing_session::{CredentialAction, PairingState};
        for (action, request, reply) in [
            (CredentialAction::Import, IMPORT_REQUEST, &b"IMPORTED\n"[..]),
            (CredentialAction::Activate, ACTIVATE_REQUEST, &b"ACCEPTED\n"[..]),
        ] {
            let mut written = Vec::new();
            assert_eq!(decode_credential(&exchange(&mut written, reply, request), action), PairingState::Confirmed);
            assert_eq!(written, request);
            for wrong in [&b"ACTIVE\n"[..], &b"PENDING\n"[..], &b"IMPORTED\nextra"[..], &b""[..]] {
                assert_eq!(decode_credential(wrong, action), PairingState::Unconfirmed);
            }
        }
        assert_eq!(decode_credential(b"IMPORTED\n", CredentialAction::Activate), PairingState::Unconfirmed);
        assert_eq!(decode_credential(b"ACCEPTED\n", CredentialAction::Import), PairingState::Unconfirmed);
        assert_eq!(decode_credential(b"ACCEPTED\n", CredentialAction::Pair), PairingState::Unconfirmed);
    }

    #[test]
    fn lifecycle_frames_keep_distinct_replies_and_reject_truncation() {
        use crate::pairing_session::{CredentialAction, PairingState};
        let mut input = &b"PENDING\nIMPORTED\nACCEPTED\n"[..];
        let mut written = Vec::new();
        assert_eq!(decode_pairing(&exchange_frame(&mut written, &mut input, PAIRING_REQUEST)), PairingState::Pending);
        assert_eq!(decode_credential(&exchange_frame(&mut written, &mut input, IMPORT_REQUEST), CredentialAction::Import), PairingState::Confirmed);
        assert_eq!(decode_credential(&exchange_frame(&mut written, &mut input, ACTIVATE_REQUEST), CredentialAction::Activate), PairingState::Confirmed);
        assert_eq!(written, [PAIRING_REQUEST, IMPORT_REQUEST, ACTIVATE_REQUEST].concat());
        assert!(input.is_empty());
        for bad in [&b"PENDING"[..], &b"012345678901234567890123456789012345\n"[..], &b""[..]] {
            assert!(exchange_frame(Vec::new(), bad, PAIRING_REQUEST).is_empty());
        }
    }

    #[test]
    fn ordinary_launch_and_unvalidated_draft_cannot_start() {
        assert!(!ProbeState::new(false).begin(ServerDraft::ValidOffline));
        let mut state = ProbeState::new(true);
        assert!(!state.begin(ServerDraft::Unconfigured));
        assert!(!state.begin(ServerDraft::Rejected));
        assert!(state.begin(ServerDraft::ValidOffline));
        assert!(!state.begin(ServerDraft::ValidOffline));
        state.finish(ProbeState::Observed);
        assert_eq!(state, ProbeState::Observed);
        assert!(!state.begin(ServerDraft::ValidOffline));
    }

    #[test]
    fn stale_completion_and_navigation_never_restore_success() {
        let mut state = ProbeState::new(true);
        assert!(state.begin(ServerDraft::ValidOffline));
        state.invalidate();
        state.finish(ProbeState::Observed);
        assert_eq!(state, ProbeState::Consumed);
        assert!(!state.begin(ServerDraft::ValidOffline));
        let mut state = ProbeState::new(true);
        assert!(state.begin(ServerDraft::ValidOffline));
        state.finish(ProbeState::Timeout);
        state.invalidate();
        assert_eq!(state, ProbeState::Consumed);
    }

    #[test]
    fn fixed_message_and_exact_bounded_reply_only() {
        for (reply, expected) in [
            (&b"OBSERVED\n"[..], ProbeState::Observed),
            (&b"REJECTED\n"[..], ProbeState::Rejected),
            (&b"TIMEOUT\n"[..], ProbeState::Timeout),
            (&b"UNREACHABLE\n"[..], ProbeState::Unreachable),
            (&b"OBSERVED\nEXTRA"[..], ProbeState::Rejected),
            (&b"OBSERVED"[..], ProbeState::Rejected),
            (&b""[..], ProbeState::Rejected),
            (&b"OBSERVED\n                                "[..], ProbeState::Rejected),
        ] {
            let mut written = Vec::new();
            assert_eq!(decode(&exchange(&mut written, reply, REQUEST)), expected);
            assert_eq!(written, REQUEST);
        }
    }
}
