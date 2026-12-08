pub mod graphics;
pub mod runtime_metadata;
use runtime_metadata::RuntimeMetadata;
pub mod host_identity;
use host_identity::HostIdentity;
pub mod review;
pub mod probe_channel;
pub mod enrollment_rehearsal;
pub mod pairing_session;
pub mod enrollment_recovery;
use review::{Notice, NoticeReview};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Page {
    Overview,
    Setup,
    Configuration,
    Enrollment,
    Service,
    Diagnostics,
    About,
}

impl Page {
    pub const ALL: [Self; 7] = [
        Self::Overview,
        Self::Setup,
        Self::Configuration,
        Self::Enrollment,
        Self::Service,
        Self::Diagnostics,
        Self::About,
    ];

    /// Navigation-only guidance; no network, credential or service action.
    pub const LOCAL_WORKFLOW: [(Self, &'static str); 4] = [
        (Self::Configuration, "workflow-configuration"),
        (Self::Enrollment, "workflow-enrollment"),
        (Self::Service, "workflow-service"),
        (Self::Diagnostics, "workflow-diagnostics"),
    ];

    pub const fn id(self) -> &'static str {
        match self {
            Self::Overview => "overview",
            Self::Setup => "setup",
            Self::Configuration => "configuration",
            Self::Enrollment => "enrollment",
            Self::Service => "service",
            Self::Diagnostics => "diagnostics",
            Self::About => "about",
        }
    }

    pub const fn label(self) -> &'static str {
        match self {
            Self::Overview => "设备概览",
            Self::Setup => "安装向导",
            Self::Configuration => "连接配置",
            Self::Enrollment => "设备注册",
            Self::Service => "代理服务",
            Self::Diagnostics => "安全诊断",
            Self::About => "关于软件",
        }
    }

    /// Each restricted action has exactly one destination. No capability is granted.
    pub const fn locked_actions(self) -> &'static [&'static str] {
        match self {
            Self::Setup => &["安装 Agent", "升级 Agent", "卸载 Agent"],
            Self::Configuration => &["保存配置", "连接检测"],
            Self::Enrollment => &["注册设备", "导入凭据"],
            Self::Service => &["启动服务", "停止服务", "开机自启"],
            Self::Overview | Self::Diagnostics | Self::About => &[],
        }
    }

    pub const fn description(self) -> &'static str {
        match self {
            Self::Overview => "本机系统与 Agent 状态可手动只读检测；服务器与注册状态未核验。",
            Self::Setup => "安装需要独立发行身份、受限权限代理和逐次授权。当前不可安装。",
            Self::Configuration => "固定 HTTPS 草稿与空闲周期；仅维护者专用单次会话可检测，不保存配置。",
            Self::Enrollment => "先核验原身份；准备、配对、导入及激活须独立批准，历史回执不代表在线。",
            Self::Service => "手动核验 systemd 元数据；获批前台心跳与系统服务启停相互独立。",
            Self::Diagnostics => "不读取日志、采集资产、发送诊断或改变系统权限。",
            Self::About => "Lanveriq · GPUI 原生候选 · 非发行版本",
        }
    }
}

/// GPUI viewport widths are logical pixels; do not multiply by monitor scale.
pub const fn compact_navigation(viewport_width: f32) -> bool {
    viewport_width < 760.0
}

/// In-memory appearance preference; never changes the system theme or writes configuration.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum ThemePreference {
    #[default]
    System,
    Light,
    Dark,
}

impl ThemePreference {
    pub const ALL: [Self; 3] = [Self::System, Self::Light, Self::Dark];

    pub const fn id(self) -> &'static str {
        match self {
            Self::System => "theme-system",
            Self::Light => "theme-light",
            Self::Dark => "theme-dark",
        }
    }

    pub const fn label(self) -> &'static str {
        match self {
            Self::System => "跟随系统",
            Self::Light => "浅色",
            Self::Dark => "深色",
        }
    }

    pub const fn is_dark(self, system_dark: bool) -> bool {
        match self {
            Self::System => system_dark,
            Self::Light => false,
            Self::Dark => true,
        }
    }
}

/// The same five reviewed choices as the existing desktop preview.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum IdleInterval {
    Seconds15,
    #[default]
    Seconds30,
    Seconds60,
    Seconds120,
    Seconds300,
}

impl IdleInterval {
    pub const ALL: [Self; 5] = [
        Self::Seconds15, Self::Seconds30, Self::Seconds60,
        Self::Seconds120, Self::Seconds300,
    ];

    pub const fn seconds(self) -> u64 {
        match self {
            Self::Seconds15 => 15,
            Self::Seconds30 => 30,
            Self::Seconds60 => 60,
            Self::Seconds120 => 120,
            Self::Seconds300 => 300,
        }
    }

    pub const fn id(self) -> &'static str {
        match self {
            Self::Seconds15 => "idle-15",
            Self::Seconds30 => "idle-30",
            Self::Seconds60 => "idle-60",
            Self::Seconds120 => "idle-120",
            Self::Seconds300 => "idle-300",
        }
    }

    pub const fn label(self) -> &'static str {
        match self {
            Self::Seconds15 => "15 秒",
            Self::Seconds30 => "30 秒（推荐）",
            Self::Seconds60 => "1 分钟",
            Self::Seconds120 => "2 分钟",
            Self::Seconds300 => "5 分钟",
        }
    }

    /// Only reviewed enum variants can produce a preview; no arbitrary text input.
    pub fn preview(self) -> String {
        format!("schema_version = 1\n\n[runtime]\ncycle_seconds = {}\n", self.seconds())
    }
}

/// Mirrors the only origin accepted by AgentTlsTransport. CI verifies that
/// the literal and the Agent's exact-origin guard remain aligned.
/// A matching draft is syntax/policy evidence only, never network approval.
pub const AGENT_DRAFT_ORIGIN: &str = "https://agent.lanveriq.internal";

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum ServerDraft {
    #[default]
    Unconfigured,
    ValidOffline,
    Rejected,
}

impl ServerDraft {
    pub fn validate(origin: &str) -> Self {
        if origin == AGENT_DRAFT_ORIGIN {
            Self::ValidOffline
        } else {
            Self::Rejected
        }
    }

    pub const fn label(self) -> &'static str {
        match self {
            Self::Unconfigured => "未配置 · 未连接",
            Self::ValidOffline => "草稿校验通过 · 未连接",
            Self::Rejected => "地址不符合固定 HTTPS 策略 · 未连接",
        }
    }
}

/// Page-local action review only. No plan token, command, or OS authority.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum PackageReview {
    #[default]
    Install,
    Upgrade,
    Remove,
}

impl PackageReview {
    pub const ALL: [Self; 3] = [Self::Install, Self::Upgrade, Self::Remove];
    pub const fn id(self) -> &'static str {
        match self {
            Self::Install => "review-package-install",
            Self::Upgrade => "review-package-upgrade",
            Self::Remove => "review-package-remove",
        }
    }
    pub const fn label(self) -> &'static str {
        match self {
            Self::Install => "安装说明",
            Self::Upgrade => "升级说明",
            Self::Remove => "卸载说明",
        }
    }
    pub const fn impact(self) -> &'static str {
        match self {
            Self::Install => "仅安装批准版本的 Agent 软件包；不启动服务、不注册设备、不启用联网。",
            Self::Upgrade => "仅更新批准版本的软件包；不得覆盖已有配置、凭据或持久数据。",
            Self::Remove => "仅卸载软件包；默认保留本机配置、凭据和持久数据，不执行清除。",
        }
    }
    pub const fn requirement(self) -> &'static str {
        match self {
            Self::Install => "需独立发行批准、已核验未安装状态和逐次管理员授权。",
            Self::Upgrade => "需已核验旧版本、停止且未启用的服务、签名新版本和逐次管理员授权。",
            Self::Remove => "需已核验包身份、停止且未启用的服务和逐次管理员授权。",
        }
    }
}

#[derive(Debug)]
pub struct Workspace {
    page: Page,
    idle_interval: IdleInterval,
    server_draft: ServerDraft,
    notices: NoticeReview,
    package_review: PackageReview,
    host_identity: HostIdentity,
    runtime_metadata: RuntimeMetadata,
}

impl Default for Workspace {
    fn default() -> Self {
        Self { page: Page::Overview, idle_interval: IdleInterval::default(), server_draft: ServerDraft::default(), notices: NoticeReview::default(), package_review: PackageReview::default(), host_identity: HostIdentity::default(), runtime_metadata: RuntimeMetadata::default() }
    }
}

impl Workspace {
    pub fn page(&self) -> Page {
        self.page
    }

    pub fn navigate(&mut self, page: Page) {
        if self.page != page {
            self.idle_interval = IdleInterval::default();
            self.server_draft = ServerDraft::default();
            self.notices = NoticeReview::default();
            self.package_review = PackageReview::default();
        }
        self.page = page;
    }

    pub fn server_draft(&self) -> ServerDraft {
        self.server_draft
    }

    /// Page-local, retains no input string, CA, credential or path.
    pub fn validate_server_draft(&mut self, origin: &str) {
        if self.page == Page::Configuration {
            self.server_draft = ServerDraft::validate(origin);
        }
    }

    pub fn clear_server_draft(&mut self) {
        if self.page == Page::Configuration {
            self.server_draft = ServerDraft::Unconfigured;
        }
    }

    pub fn idle_interval(&self) -> IdleInterval {
        self.idle_interval
    }

    pub fn host_identity(&self) -> HostIdentity {
        self.host_identity
    }

    pub fn replace_host_identity(&mut self, identity: HostIdentity) {
        self.host_identity = identity;
        self.runtime_metadata = RuntimeMetadata::default();
        self.notices = NoticeReview::default();
    }

    pub fn runtime_metadata(&self) -> RuntimeMetadata { self.runtime_metadata }

    pub fn replace_runtime_metadata(&mut self, identity: HostIdentity, metadata: RuntimeMetadata) {
        self.replace_host_identity(identity);
        if matches!(identity, HostIdentity::PopOs24Amd64 | HostIdentity::Other) {
            self.runtime_metadata = metadata;
        }
    }

    pub fn package_review(&self) -> PackageReview {
        self.package_review
    }

    pub fn select_package_review(&mut self, action: PackageReview) {
        if self.page == Page::Setup {
            self.package_review = action;
            self.notices = NoticeReview::default();
        }
    }

    pub fn notices(&self) -> NoticeReview {
        self.notices
    }

    pub fn set_notice(&mut self, notice: Notice, checked: bool) {
        if self.page == Page::Setup {
            self.notices.set(notice, checked);
        }
    }

    pub fn select_idle_interval(&mut self, interval: IdleInterval) {
        if self.page == Page::Configuration {
            self.idle_interval = interval;
        }
    }
}

pub const LOCKED_ACTIONS: [&str; 10] = [
    "安装 Agent", "保存配置", "注册设备", "连接检测", "启动服务", "开机自启", "导入凭据", "升级 Agent", "卸载 Agent", "停止服务",
];

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn package_action_review_is_page_local_and_never_unlocks_actions() {
        let mut w = Workspace::default();
        w.select_package_review(PackageReview::Remove);
        assert_eq!(w.package_review(), PackageReview::Install);
        w.navigate(Page::Setup);
        for action in PackageReview::ALL {
            for notice in Notice::ALL { w.set_notice(notice, true); }
            assert!(w.notices().all_read());
            w.select_package_review(action);
            assert_eq!(w.package_review(), action);
            assert!(!w.notices().all_read());
            assert_eq!(w.page().locked_actions(), &["安装 Agent", "升级 Agent", "卸载 Agent"]);
        }
        w.navigate(Page::Overview);
        w.navigate(Page::Setup);
        assert_eq!(w.package_review(), PackageReview::Install);
        assert!(!w.notices().all_read());
    }

    #[test]
    fn all_destinations_are_distinct_and_navigable() {
        let mut workspace = Workspace::default();
        assert_eq!(workspace.page(), Page::Overview);
        assert_eq!(Page::ALL.iter().map(|p| p.id()).collect::<HashSet<_>>().len(), 7);
        for page in Page::ALL {
            workspace.navigate(page);
            assert_eq!(workspace.page(), page);
            assert!(!page.description().is_empty());
        }
    }

    #[test]
    fn local_workflow_reuses_destinations_without_installation() {
        assert_eq!(Page::LOCAL_WORKFLOW.map(|(page, _)| page),
            [Page::Configuration, Page::Enrollment, Page::Service, Page::Diagnostics]);
        let mut w = Workspace::default();
        let ids: HashSet<_> = Page::LOCAL_WORKFLOW.iter().map(|(_, id)| *id).collect();
        assert_eq!(ids.len(), Page::LOCAL_WORKFLOW.len());
        for (page, id) in Page::LOCAL_WORKFLOW {
            assert!(Page::ALL.contains(&page));
            assert!(id.starts_with("workflow-"));
            assert!(!Page::ALL.iter().any(|p| p.id() == id));
            w.navigate(page);
            assert_eq!(w.page(), page);
        }
        assert_eq!(LOCKED_ACTIONS.len(), 10);
    }

    #[test]
    fn navigation_labels_are_distinct_four_han_characters() {
        let labels = Page::ALL.map(Page::label);
        assert_eq!(labels, ["设备概览", "安装向导", "连接配置", "设备注册", "代理服务", "安全诊断", "关于软件"]);
        assert!(labels.iter().all(|label| label.chars().count() == 4 &&
            label.chars().all(|ch| ('\u{4e00}'..='\u{9fff}').contains(&ch))));
        assert_eq!(labels.into_iter().collect::<HashSet<_>>().len(), 7);
    }

    #[test]
    fn locked_actions_are_partitioned_without_omission_or_duplication() {
        let actions: Vec<_> = Page::ALL.into_iter().flat_map(Page::locked_actions).copied().collect();
        assert_eq!(actions.len(), LOCKED_ACTIONS.len());
        assert_eq!(actions.into_iter().collect::<HashSet<_>>(), LOCKED_ACTIONS.into_iter().collect());
        assert!(Page::Overview.locked_actions().is_empty());
        assert!(Page::Diagnostics.locked_actions().is_empty());
        assert!(Page::About.locked_actions().is_empty());
    }

    #[test]
    fn overview_does_not_claim_live_evidence() {
        assert!(Page::Overview.description().contains("未核验"));
        assert_eq!(LOCKED_ACTIONS.len(), 10);
    }

    #[test]
    fn navigation_compacts_at_logical_viewport_boundary() {
        assert!(compact_navigation(640.0));
        assert!(compact_navigation(759.99));
        assert!(!compact_navigation(760.0));
        assert!(!compact_navigation(900.0));
        assert!(!compact_navigation(1920.0));
    }

    #[test]
    fn theme_choices_follow_system_only_in_system_mode() {
        assert_eq!(ThemePreference::default(), ThemePreference::System);
        assert_eq!(ThemePreference::ALL.map(|p| p.is_dark(false)), [false, false, true]);
        assert_eq!(ThemePreference::ALL.map(|p| p.is_dark(true)), [true, false, true]);
        assert_eq!(ThemePreference::ALL.iter().map(|p| p.id()).collect::<HashSet<_>>().len(), 3);
        assert!(ThemePreference::ALL.iter().all(|p| !p.label().is_empty()));
    }

    #[test]
    fn offline_config_matches_reviewed_agent_v1_choices() {
        assert_eq!(IdleInterval::ALL.map(IdleInterval::seconds), [15, 30, 60, 120, 300]);
        assert_eq!(IdleInterval::default().preview(), "schema_version = 1\n\n[runtime]\ncycle_seconds = 30\n");
        assert_eq!(IdleInterval::ALL.iter().map(|i| i.id()).collect::<HashSet<_>>().len(), 5);
        for choice in IdleInterval::ALL {
            assert_eq!(choice.preview(), format!("schema_version = 1\n\n[runtime]\ncycle_seconds = {}\n", choice.seconds()));
            for forbidden in ["token", "password", "endpoint", "capture", "network", "remote", "key", "issuer"] {
                assert!(!choice.preview().contains(forbidden));
            }
        }
    }

    #[test]
    fn server_draft_accepts_only_exact_agent_origin() {
        assert_eq!(ServerDraft::validate(AGENT_DRAFT_ORIGIN), ServerDraft::ValidOffline);
        for invalid in [
            "", "http://agent.lanveriq.internal",
            "https://user:secret@agent.lanveriq.internal",
            "https://agent.lanveriq.internal@other.invalid",
            "https://other.invalid", "https://127.0.0.1",
            "https://agent.lanveriq.internal:443",
            "https://agent.lanveriq.internal/",
            "https://agent.lanveriq.internal?x=1",
            "https://agent.lanveriq.internal#x",
            " https://agent.lanveriq.internal", "https://agent.lanveriq.internal\n",
            "file:///etc/passwd", "/etc/lanveriq/agent.toml",
            "https://AGENT.lanveriq.internal",
        ] {
            assert_eq!(ServerDraft::validate(invalid), ServerDraft::Rejected);
        }
    }

    #[test]
    fn server_draft_resets_and_never_grants_an_action() {
        let mut w = Workspace::default();
        w.validate_server_draft(AGENT_DRAFT_ORIGIN);
        assert_eq!(w.server_draft(), ServerDraft::Unconfigured);
        w.navigate(Page::Configuration);
        w.validate_server_draft(AGENT_DRAFT_ORIGIN);
        assert_eq!(w.server_draft(), ServerDraft::ValidOffline);
        assert!(Page::Configuration.locked_actions().contains(&"连接检测"));
        assert!(Page::Configuration.locked_actions().contains(&"保存配置"));
        w.validate_server_draft("https://other.invalid");
        assert_eq!(w.server_draft(), ServerDraft::Rejected);
        w.validate_server_draft(AGENT_DRAFT_ORIGIN);
        w.clear_server_draft();
        assert_eq!(w.server_draft(), ServerDraft::Unconfigured);
        w.validate_server_draft(AGENT_DRAFT_ORIGIN);
        w.navigate(Page::Configuration);
        assert_eq!(w.server_draft(), ServerDraft::ValidOffline);
        w.navigate(Page::Overview);
        w.navigate(Page::Configuration);
        assert_eq!(w.server_draft(), ServerDraft::Unconfigured);
    }

    #[test]
    fn config_selection_is_page_local_and_never_persists() {
        let mut workspace = Workspace::default();
        workspace.select_idle_interval(IdleInterval::Seconds300);
        assert_eq!(workspace.idle_interval(), IdleInterval::Seconds30);
        workspace.navigate(Page::Configuration);
        workspace.select_idle_interval(IdleInterval::Seconds120);
        assert_eq!(workspace.idle_interval(), IdleInterval::Seconds120);
        workspace.navigate(Page::Configuration);
        assert_eq!(workspace.idle_interval(), IdleInterval::Seconds120);
        workspace.navigate(Page::Diagnostics);
        workspace.navigate(Page::Configuration);
        assert_eq!(workspace.idle_interval(), IdleInterval::Seconds30);
    }

    #[test]
    fn review_is_page_local_and_resets_without_authorizing_actions() {
        let mut workspace = Workspace::default();
        workspace.set_notice(Notice::PackageSource, true);
        assert!(!workspace.notices().checked(Notice::PackageSource));
        workspace.navigate(Page::Setup);
        for notice in Notice::ALL {
            workspace.set_notice(notice, true);
        }
        assert!(workspace.notices().all_read());
        workspace.navigate(Page::Setup);
        assert!(workspace.notices().all_read());
        workspace.navigate(Page::Diagnostics);
        workspace.navigate(Page::Setup);
        assert!(Notice::ALL.into_iter().all(|notice| !workspace.notices().checked(notice)));
        assert_eq!(LOCKED_ACTIONS.len(), 10);
    }

    #[test]
    fn replacing_identity_clears_review_and_old_metadata() {
        let mut w = Workspace::default();
        w.replace_host_identity(HostIdentity::PopOs24Amd64);
        w.navigate(Page::Setup);
        w.set_notice(Notice::PackageSource, true);
        w.replace_host_identity(HostIdentity::Blocked);
        assert_eq!(w.host_identity(), HostIdentity::Blocked);
        assert!(!w.notices().checked(Notice::PackageSource));
    }
}
