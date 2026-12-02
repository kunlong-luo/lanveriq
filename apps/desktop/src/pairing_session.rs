//! Page-local synthetic pairing. A reply never grants activation or installation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PairingState {
    Unavailable, Ready, Consented, Running, Pending, Rejected, Unconfirmed, Consumed,
}
impl PairingState {
    pub fn new(session: bool) -> Self {
        if session { Self::Ready } else { Self::Unavailable }
    }
    pub fn consent(&mut self, checked: bool) {
        if matches!(*self, Self::Ready | Self::Consented) {
            *self = if checked { Self::Consented } else { Self::Ready };
        }
    }
    pub fn begin(&mut self) -> bool {
        if *self != Self::Consented { return false; }
        *self = Self::Running;
        true
    }
    pub fn finish(&mut self, result: Self) {
        if *self == Self::Running {
            *self = match result {
                Self::Pending | Self::Rejected | Self::Unconfirmed => result,
                _ => Self::Unconfirmed,
            };
        }
    }
    pub const fn can_cancel(self) -> bool {
        matches!(self, Self::Consented | Self::Running | Self::Pending | Self::Rejected | Self::Unconfirmed)
    }
    pub fn cancel(&mut self) {
        *self = match *self {
            Self::Unavailable | Self::Ready => *self,
            Self::Consented => Self::Ready,
            _ => Self::Consumed,
        };
    }
    pub const fn label(self) -> &'static str {
        match self {
            Self::Unavailable => "普通启动 · 配对不可用",
            Self::Ready => "等待明确同意 · 未配对",
            Self::Consented => "已同意一次隔离配对 · 未配对",
            Self::Running => "正在提交 · 注册未确认",
            Self::Pending => "隔离配对回执已确认 · 等待审核（非激活）",
            Self::Rejected => "本次配对被拒绝 · 不自动重试",
            Self::Unconfirmed => "配对结果未确认 · 保留原密钥并核对",
            Self::Consumed => "本次会话结束 · 服务器结果须独立核对",
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ordinary_mode_and_withdrawn_consent_never_submit() {
        let mut offline = PairingState::new(false);
        offline.consent(true);
        assert!(!offline.begin());
        let mut state = PairingState::new(true);
        assert!(!state.begin());
        state.consent(true);
        state.consent(false);
        assert!(!state.begin());
        state.consent(true);
        state.cancel();
        assert!(!state.begin());
    }
    #[test]
    fn one_submission_only_and_late_reply_ignored() {
        for outcome in [PairingState::Pending, PairingState::Rejected, PairingState::Unconfirmed] {
            let mut state = PairingState::new(true);
            state.consent(true);
            assert!(state.begin());
            assert!(!state.begin());
            state.finish(outcome);
            assert_eq!(state, outcome);
            state.consent(true);
            assert!(!state.begin());
            state.cancel();
            state.finish(PairingState::Pending);
            assert_eq!(state, PairingState::Consumed);
        }
        let mut state = PairingState::new(true);
        state.consent(true);
        assert!(state.begin());
        state.cancel();
        state.finish(PairingState::Pending);
        assert_eq!(state, PairingState::Consumed);
        assert!(!state.begin());
    }
}
