//! Page-local synthetic pairing. A reply never grants activation or installation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PairingState {
    Unavailable, Ready, Consented, Running, Pending, Confirmed, Rejected, Unconfirmed, Consumed,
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
                Self::Pending | Self::Confirmed | Self::Rejected | Self::Unconfirmed => result,
                _ => Self::Unconfirmed,
            };
        }
    }
    pub const fn can_cancel(self) -> bool {
        matches!(self, Self::Consented | Self::Running | Self::Pending | Self::Confirmed | Self::Rejected | Self::Unconfirmed)
    }
    pub fn cancel(&mut self) {
        *self = match *self {
            Self::Unavailable | Self::Ready => *self,
            Self::Consented => Self::Ready,
            _ => Self::Consumed,
        };
    }
    /// Clear a dependent ordinary enrollment action without re-arming it.
    /// A late worker result or stale consent must not revive the session.
    pub fn invalidate(&mut self) {
        if *self != Self::Unavailable { *self = Self::Consumed; }
    }
    pub const fn label(self) -> &'static str {
        match self {
            Self::Unavailable => "普通启动 · 配对不可用",
            Self::Ready => "等待明确同意 · 未配对",
            Self::Consented => "已同意一次隔离配对 · 未配对",
            Self::Running => "正在提交 · 注册未确认",
            Self::Pending => "隔离配对回执已确认 · 等待审核（非激活）",
            Self::Confirmed => "本次隔离操作回执已确认 · 非在线证明",
            Self::Rejected => "本次配对被拒绝 · 不自动重试",
            Self::Unconfirmed => "配对结果未确认 · 保留原密钥并核对",
            Self::Consumed => "本次会话结束 · 服务器结果须独立核对",
        }
    }
}
/// Each independent, single-use session exposes exactly one scoped action.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CredentialAction { Pair, Import, Activate }

impl CredentialAction {
    pub const fn next_after(self, result: PairingState) -> Option<Self> {
        match (self, result) {
            (Self::Pair, PairingState::Pending) => Some(Self::Import),
            (Self::Import, PairingState::Confirmed) => Some(Self::Activate),
            _ => None,
        }
    }
    pub const fn lifecycle_step(self) -> &'static str {
        match self {
            Self::Pair => "1 / 3 · 配对并生成设备身份",
            Self::Import => "2 / 3 · 配对已确认，等待管理员审核证书",
            Self::Activate => "3 / 3 · 公有证书已导入，等待明确激活",
        }
    }
    pub const fn title(self) -> &'static str {
        match self {
            Self::Pair => "在线设备配对 · 隔离候选",
            Self::Import => "审核证书导入 · 隔离候选",
            Self::Activate => "设备激活 · 隔离候选",
        }
    }
    pub const fn notice(self) -> &'static str {
        match self {
            Self::Pair => "仅限显式合成配对会话。由独立测试父进程提供一次性凭据与信任根；仅提交公有 CSR，不上传私钥或资产，不启动 Agent。",
            Self::Import => "独立执行端提供已审核公有证书、可信指纹与专用 CA。验证原身份，不替换私钥、不联网、不激活。",
            Self::Activate => "独立执行端核验已导入证书与原身份，保存激活意图并只发送一次 mTLS 激活。不启动 Agent。",
        }
    }
    pub const fn consent_label(self) -> &'static str {
        match self {
            Self::Pair => "已阅读告知并同意一次隔离配对",
            Self::Import => "同意一次已审核公有证书导入",
            Self::Activate => "同意一次隔离设备激活",
        }
    }
    pub const fn button(self) -> &'static str {
        match self {
            Self::Pair => "提交一次配对",
            Self::Import => "验证并导入证书",
            Self::Activate => "提交一次激活",
        }
    }
    pub const fn label(self, state: PairingState) -> &'static str {
        use PairingState::*;
        if matches!(self, Self::Pair) { return state.label(); }
        match (self, state) {
            (Self::Import, Confirmed) => "公有证书导入已确认 · 未激活",
            (Self::Activate, Confirmed) => "历史激活回执已确认 · 非当前在线证明",
            (_, Ready) => "等待明确同意 · 未执行",
            (_, Consented) => "已同意本次操作 · 未执行",
            (_, Running) => "操作执行中 · 尚未确认",
            (_, Rejected) => "本次操作被拒绝 · 不自动重试",
            (_, Unconfirmed | Pending) => "结果未确认 · 保留原身份并核对",
            (_, Consumed) => "本次会话结束 · 须独立核对结果",
            _ => "普通启动 · 不可操作",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn lifecycle_advances_only_after_the_matching_receipt_and_requires_new_consent() {
        use CredentialAction::*;
        use PairingState::*;
        assert_eq!(Pair.next_after(Pending), Some(Import));
        assert_eq!(Import.next_after(Confirmed), Some(Activate));
        for action in [Pair, Import, Activate] {
            for state in [Unavailable, Ready, Consented, Running, Rejected, Unconfirmed, Consumed] {
                assert_eq!(action.next_after(state), None);
            }
        }
        assert_eq!(Pair.next_after(Confirmed), None);
        assert_eq!(Import.next_after(Pending), None);
        assert_eq!(Activate.next_after(Confirmed), None);
        let mut state = PairingState::new(true);
        assert!(!state.begin());
        state.consent(true);
        assert!(state.begin());
        state.finish(Pending);
        assert_eq!(Pair.next_after(state), Some(Import));
        state = PairingState::new(true);
        assert!(!state.begin());
        state.consent(true);
        assert!(state.begin());
        state.cancel();
        state.finish(Confirmed);
        assert_eq!(Import.next_after(state), None);
    }

    #[test]
    fn invalidated_dependency_never_rearms_or_accepts_late_result() {
        use PairingState::*;
        for initial in [Unavailable, Ready, Consented, Running, Pending, Confirmed, Rejected, Unconfirmed, Consumed] {
            let mut state = initial;
            state.invalidate();
            let expected = if initial == Unavailable { Unavailable } else { Consumed };
            assert_eq!(state, expected);
            state.consent(true);
            assert!(!state.begin());
            state.finish(Pending);
            state.finish(Confirmed);
            state.cancel();
            assert_eq!(state, expected);
        }
    }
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
        for outcome in [PairingState::Pending, PairingState::Confirmed, PairingState::Rejected, PairingState::Unconfirmed] {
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
