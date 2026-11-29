//! Page-local synthetic rehearsal state; never an authorization or credential.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Rehearsal {
    Unavailable,
    Ready,
    Consented,
    Running,
    Prepared,
    Rejected,
    Consumed,
}
impl Rehearsal {
    pub fn new(session: bool) -> Self {
        if session { Self::Ready } else { Self::Unavailable }
    }
    pub fn consent(&mut self, value: bool) {
        if matches!(*self, Self::Ready | Self::Consented) {
            *self = if value { Self::Consented } else { Self::Ready };
        }
    }
    pub fn begin(&mut self) -> bool {
        if *self != Self::Consented { return false; }
        *self = Self::Running;
        true
    }
    pub fn finish(&mut self, result: Self) {
        if *self == Self::Running {
            *self = if result == Self::Prepared { Self::Prepared } else { Self::Rejected };
        }
    }
    pub fn cancel(&mut self) {
        *self = match *self {
            Self::Unavailable => Self::Unavailable,
            Self::Ready | Self::Consented => Self::Ready,
            _ => Self::Consumed,
        };
    }
    pub const fn label(self) -> &'static str {
        match self {
            Self::Unavailable => "普通启动 · 演练不可用",
            Self::Ready => "等待明确同意 · 未注册",
            Self::Consented => "仅同意合成演练 · 未注册",
            Self::Running => "正在演练 · 未注册",
            Self::Prepared => "合成 CSR 演练及清理完成 · 未注册",
            Self::Rejected => "演练失败或清理未确认 · 未注册",
            Self::Consumed => "演练已结束或结果已清除 · 未注册",
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn consent_is_explicit_and_single_use() {
        let mut unavailable = Rehearsal::new(false);
        unavailable.consent(true);
        assert!(!unavailable.begin());
        let mut state = Rehearsal::new(true);
        assert!(!state.begin());
        state.consent(true);
        assert!(state.begin());
        assert!(!state.begin());
        state.finish(Rehearsal::Prepared);
        assert_eq!(state, Rehearsal::Prepared);
        assert!(!state.begin());
    }
    #[test]
    fn cancel_before_and_after_start_never_restores_stale_success() {
        let mut state = Rehearsal::new(true);
        state.consent(true);
        state.cancel();
        assert!(!state.begin());
        state.consent(true);
        assert!(state.begin());
        state.cancel();
        state.finish(Rehearsal::Prepared);
        assert_eq!(state, Rehearsal::Consumed);
        state.consent(true);
        assert!(!state.begin());
    }
}
