//! Nonprivileged page-local display of historical enrollment observations.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RecoveryStatus {
    NotPrepared, PreparedCsr, AwaitingReview, ReviewedLeaf, ActivationUnconfirmed,
    HistoricalAcceptance, ReconciliationRequired, Unconfirmed,
}
impl RecoveryStatus {
    pub fn decode(reply: &[u8]) -> Self {
        match reply {
            b"NOT_PREPARED\n" => Self::NotPrepared,
            b"CSR_PREPARED\n" => Self::PreparedCsr,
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
            Self::PreparedCsr => "离线公有 CSR 已准备 · 等待独立配对批准",
            Self::AwaitingReview => "原待审核身份已核验 · 非远端状态",
            Self::ReviewedLeaf => "原公有证书已核验 · 非激活授权",
            Self::ActivationUnconfirmed => "激活未确认 · 保留原身份并核对",
            Self::HistoricalAcceptance => "历史激活成功记录已核验 · 非当前在线证明",
            Self::ReconciliationRequired => "需要管理员核对 · 禁止自动重试",
            Self::Unconfirmed => "本次核验未确认 · 保留原身份并核对",
        }
    }
}
/// Local display-only blockers, never accepted as Agent wire codes or action approval.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RecoveryBlocker {
    HostUnverified, AgentUnavailable, ApprovalUnavailable,
    DigestUnconfirmed, DataHomeUnavailable, QueryUnconfirmed,
}
impl RecoveryBlocker {
    pub const fn guidance(self) -> &'static str {
        match self {
            Self::HostUnverified => "请使用已支持的 Linux 普通用户桌面；不要以 root 启动客户端。",
            Self::AgentUnavailable => "请管理员核对现有受信 Agent 是否可用；不在客户端安装或替换程序。",
            Self::ApprovalUnavailable => "请管理员核对本次只读核验的独立批准；不要复用配对、导入或激活批准。",
            Self::DigestUnconfirmed => "请管理员核对已批准程序与摘要；不要自行更新摘要或跳过检查。",
            Self::DataHomeUnavailable => "请核对现有用户数据目录；不要移动、删除或创建替代设备身份。",
            Self::QueryUnconfirmed => "请管理员核对现有身份与核验结果；不要重新注册或自动重试业务操作。",
        }
    }
    pub const fn label(self) -> &'static str {
        match self {
            Self::HostUnverified => "本次核验未确认 · 本机环境或普通用户身份未核实",
            Self::AgentUnavailable => "本次核验未确认 · Agent 程序不可用或未通过安全检查",
            Self::ApprovalUnavailable => "本次核验未确认 · 独立核验批准缺失或无效",
            Self::DigestUnconfirmed => "本次核验未确认 · Agent 程序摘要未通过核验",
            Self::DataHomeUnavailable => "本次核验未确认 · 本地数据目录未通过核验",
            Self::QueryUnconfirmed => "本次核验未确认 · 未取得有效核验结果",
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RecoveryView {
    Unavailable, Ready, Consented, Running, Observed(RecoveryStatus), Blocked(RecoveryBlocker), Consumed,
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
        self.finish_detailed(status, None);
    }
    pub fn finish_detailed(&mut self, status: RecoveryStatus, blocker: Option<RecoveryBlocker>) {
        if *self != Self::Running { return; }
        *self = match blocker {
            Some(reason) => Self::Blocked(reason),
            None => Self::Observed(status),
        };
    }
    /// A completed blocker has no actionable observation. Only re-arm a
    /// fresh consent prompt; never invoke a query or restore a prior result.
    /// The caller must additionally enforce the ordinary idle-action scope.
    pub fn prepare_blocked_recheck(&mut self) -> bool {
        if !matches!(*self, Self::Blocked(_)) { return false; }
        *self = Self::Ready;
        true
    }
    pub const fn can_cancel(self) -> bool {
        matches!(self, Self::Consented | Self::Running | Self::Observed(_) | Self::Blocked(_))
    }
    pub fn cancel(&mut self) {
        match *self {
            Self::Consented => *self = Self::Ready,
            Self::Running | Self::Observed(_) | Self::Blocked(_) => *self = Self::Consumed,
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
            Self::Blocked(reason) => reason.label(),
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
            (&b"CSR_PREPARED\n"[..], RecoveryStatus::PreparedCsr),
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
    fn diagnostic_blocker_cannot_grant_action_or_restore_cancelled_result() {
        for blocker in [RecoveryBlocker::HostUnverified, RecoveryBlocker::AgentUnavailable,
            RecoveryBlocker::ApprovalUnavailable, RecoveryBlocker::DigestUnconfirmed,
            RecoveryBlocker::DataHomeUnavailable, RecoveryBlocker::QueryUnconfirmed] {
            let mut view = RecoveryView::new(true);
            view.consent(true);
            assert!(view.begin());
            // Even a contradictory success alongside a blocker remains blocked.
            view.finish_detailed(RecoveryStatus::NotPrepared, Some(blocker));
            assert_eq!(view, RecoveryView::Blocked(blocker));
            assert!(view.label().starts_with("本次核验未确认"));
            assert!(view.can_cancel());
            assert!(!view.begin());
            view.cancel();
            view.finish_detailed(RecoveryStatus::ReviewedLeaf, Some(blocker));
            view.finish(RecoveryStatus::HistoricalAcceptance);
            assert_eq!(view, RecoveryView::Consumed);
        }
    }

    #[test]
    fn completed_blocker_recheck_requires_fresh_consent_and_cannot_reset_other_states() {
        for initial in [RecoveryView::Unavailable, RecoveryView::Ready,
                        RecoveryView::Consented, RecoveryView::Running,
                        RecoveryView::Observed(RecoveryStatus::NotPrepared),
                        RecoveryView::Observed(RecoveryStatus::HistoricalAcceptance),
                        RecoveryView::Consumed] {
            let mut view = initial;
            assert!(!view.prepare_blocked_recheck());
            assert_eq!(view, initial);
        }
        for reason in [RecoveryBlocker::HostUnverified, RecoveryBlocker::AgentUnavailable,
                       RecoveryBlocker::ApprovalUnavailable, RecoveryBlocker::DigestUnconfirmed,
                       RecoveryBlocker::DataHomeUnavailable, RecoveryBlocker::QueryUnconfirmed] {
            assert!(!reason.guidance().is_empty());
            let mut view = RecoveryView::Blocked(reason);
            assert!(view.prepare_blocked_recheck());
            assert_eq!(view, RecoveryView::Ready);
            view.finish(RecoveryStatus::HistoricalAcceptance);
            assert_eq!(view, RecoveryView::Ready);
            assert!(!view.begin());
            view.consent(true);
            assert!(view.begin());
            view.finish_detailed(RecoveryStatus::Unconfirmed, Some(reason));
            assert_eq!(view, RecoveryView::Blocked(reason));
            view.cancel();
            assert!(!view.prepare_blocked_recheck());
        }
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
