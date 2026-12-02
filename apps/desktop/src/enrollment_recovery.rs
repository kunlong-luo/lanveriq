//! Nonprivileged page-local display of historical enrollment observations.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RecoveryStatus {
    NotPrepared, AwaitingReview, ReviewedLeaf, ActivationUnconfirmed,
    HistoricalAcceptance, ReconciliationRequired, Unconfirmed,
}
impl RecoveryStatus {
    pub fn decode(reply: &[u8]) -> Self {
        match reply {
            b"NOT_PREPARED\n" => Self::NotPrepared,
            b"AWAITING_REVIEW\n" => Self::AwaitingReview,
            b"REVIEWED_LEAF\n" => Self::ReviewedLeaf,
            b"ACTIVATION_UNCONFIRMED\n" => Self::ActivationUnconfirmed,
            b"HISTORICAL_ACCEPTANCE\n" => Self::HistoricalAcceptance,
            b"RECONCILIATION_REQUIRED\n" => Self::ReconciliationRequired,
            _ => Self::Unconfirmed,
        }
    }
    pub const fn label(self) -> &'static str {
        match self {
            Self::NotPrepared => "尚未准备本地身份 · 非注册授权",
            Self::AwaitingReview => "原待审核身份已核验 · 非远端状态",
            Self::ReviewedLeaf => "原公有证书已核验 · 非激活授权",
            Self::ActivationUnconfirmed => "激活未确认 · 保留原身份并核对",
            Self::HistoricalAcceptance => "历史激活成功记录已核验 · 非当前在线证明",
            Self::ReconciliationRequired => "需要管理员核对 · 禁止自动重试",
            Self::Unconfirmed => "本次核验未确认 · 保留原身份并核对",
        }
    }
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RecoveryView {
    Unavailable, Ready, Consented, Running, Observed(RecoveryStatus), Consumed,
}
impl RecoveryView {
    pub const fn new(enabled: bool) -> Self {
        if enabled { Self::Ready } else { Self::Unavailable }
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
    pub fn finish(&mut self, status: RecoveryStatus) {
        if *self == Self::Running { *self = Self::Observed(status); }
    }
    pub const fn can_cancel(self) -> bool {
        matches!(self, Self::Consented | Self::Running | Self::Observed(_))
    }
    pub fn cancel(&mut self) {
        match *self {
            Self::Consented => *self = Self::Ready,
            Self::Running | Self::Observed(_) => *self = Self::Consumed,
            _ => {}
        }
    }
    pub fn invalidate(&mut self) {
        if *self != Self::Unavailable { *self = Self::Consumed; }
    }
    pub const fn label(self) -> &'static str {
        match self {
            Self::Unavailable => "普通启动 · 未核验",
            Self::Ready => "等待明确同意 · 未核验",
            Self::Consented => "已同意本次只读核验",
            Self::Running => "核验进行中 · 尚未确认",
            Self::Observed(status) => status.label(),
            Self::Consumed => "本次核验结束 · 结果已清除",
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_codes_only_never_online_or_activate() {
        for (wire, expected) in [
            (&b"NOT_PREPARED\n"[..], RecoveryStatus::NotPrepared),
            (&b"AWAITING_REVIEW\n"[..], RecoveryStatus::AwaitingReview),
            (&b"REVIEWED_LEAF\n"[..], RecoveryStatus::ReviewedLeaf),
            (&b"ACTIVATION_UNCONFIRMED\n"[..], RecoveryStatus::ActivationUnconfirmed),
            (&b"HISTORICAL_ACCEPTANCE\n"[..], RecoveryStatus::HistoricalAcceptance),
            (&b"RECONCILIATION_REQUIRED\n"[..], RecoveryStatus::ReconciliationRequired),
            (&b"HISTORICAL_ACCEPTANCE\nextra"[..], RecoveryStatus::Unconfirmed),
            (&b"ACTIVE\n"[..], RecoveryStatus::Unconfirmed),
            (&b""[..], RecoveryStatus::Unconfirmed),
        ] { assert_eq!(RecoveryStatus::decode(wire), expected); }
    }
    #[test]
    fn explicit_once_and_cancelled_result_never_restored() {
        let mut view = RecoveryView::new(false);
        view.consent(true);
        assert!(!view.begin());
        view = RecoveryView::new(true);
        assert!(!view.begin());
        view.consent(true);
        view.consent(false);
        assert!(!view.begin());
        view.consent(true);
        assert!(view.begin());
        assert!(!view.begin());
        view.invalidate();
        view.finish(RecoveryStatus::HistoricalAcceptance);
        assert_eq!(view, RecoveryView::Consumed);
        view.consent(true);
        assert!(!view.begin());
        view = RecoveryView::new(true);
        view.consent(true);
        assert!(view.begin());
        view.finish(RecoveryStatus::HistoricalAcceptance);
        assert_eq!(view, RecoveryView::Observed(RecoveryStatus::HistoricalAcceptance));
        assert!(!view.begin());
        view.cancel();
        assert_eq!(view, RecoveryView::Consumed);
    }
}
