//! Disposable offline GPUI compatibility candidate. No privileged or runtime interfaces.
use gpui_kit::component::{
    ActiveTheme, Collapsible, Disableable, Selectable, Theme, ThemeMode,
    button::{Button, ButtonVariants},
    sidebar::{Sidebar, SidebarItem},
    IconName,
    checkbox::Checkbox,
    label::Label,
    input::{Input, InputState, InputContentType},
};
use gpui_kit::base::{SelectableText, StyledExt};
use gpui_kit::*;
use gpui_kit::prelude::FluentBuilder;
use lanveriq_desktop_gpui_candidate::{IdleInterval, Page, PackageReview, ThemePreference, Workspace, compact_navigation, AGENT_DRAFT_ORIGIN, ServerDraft};

use lanveriq_desktop_gpui_candidate::review::{runtime_review_gates, Notice, runtime_diagnostic};
use lanveriq_desktop_gpui_candidate::host_identity::HostIdentity;
use lanveriq_desktop_gpui_candidate::runtime_metadata::{inspect_local_enrollment_recovery_detailed, inspect_runtime, import_local_reviewed_leaf, valid_public_handoff_input, prepare_local_enrollment, pair_local_enrollment, activate_local_enrollment, observe_prepared_handoff};
use lanveriq_desktop_gpui_candidate::probe_channel::{ProbeState, SessionMode, session_mode, request_once, request_rehearsal_once, request_pairing_once, request_credential_once, request_lifecycle_once, request_recovery_once, request_input_pairing_once, valid_pairing_input};
use lanveriq_desktop_gpui_candidate::probe_channel::{HeartbeatEvent, HeartbeatPhase, HeartbeatView, read_heartbeat_event, request_heartbeat_start, request_heartbeat_stop};
use lanveriq_desktop_gpui_candidate::enrollment_recovery::{RecoveryStatus, RecoveryView};
use lanveriq_desktop_gpui_candidate::enrollment_rehearsal::Rehearsal;
use lanveriq_desktop_gpui_candidate::pairing_session::{CredentialAction, PairingState};
mod broker_client;
use broker_client::{CapabilityStatus, ReviewAction, ReviewStatus, inspect_bounded, review_bounded};

mod candidate_assets;
mod system_summary;
use system_summary::SystemSummary;

actions!(lanveriq_desktop, [Quit]);

struct Desktop {
    workspace: Workspace,
    inspecting: bool,
    broker_generation: u64,
    broker_checking: bool,
    broker_status: Option<CapabilityStatus>,
    plan_checking: bool,
    plan_status: Option<ReviewStatus>,
    plan_unresolved: bool,
    local_probe: ProbeState,
    heartbeat: HeartbeatView,
    enrollment_rehearsal: Rehearsal,
    pairing: PairingState,
    credential_action: CredentialAction,
    credential_lifecycle: bool,
    input_lifecycle: bool,
    pairing_input: Option<Entity<InputState>>,
    pairing_input_invalid: bool,
    pairing_input_deadline: Option<std::time::Instant>,
    recovery: RecoveryView,
    ordinary_recovery: bool,
    ordinary_prepare: PairingState,
    prepared_handoff: Option<String>,
    handoff_checking: bool,
    handoff_unconfirmed: bool,
    handoff_generation: u64,
    ordinary_import: PairingState,
    ordinary_activation: PairingState,
    import_input: Option<Entity<InputState>>,
    import_deadline: Option<std::time::Instant>,
    system_summary: SystemSummary,
    ime_probe: Option<Entity<InputState>>,
    appearance: ThemePreference,
    _appearance_subscription: Subscription,
}

fn apply_appearance(preference: ThemePreference, window: &Window, cx: &mut App) {
    let system_dark = ThemeMode::from(window.appearance()).is_dark();
    let dark = preference.is_dark(system_dark);
    if cx.theme().is_dark() != dark {
        Theme::change(if dark { ThemeMode::Dark } else { ThemeMode::Light }, None, cx);
    }
}

impl Desktop {
    fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        let appearance = ThemePreference::default();
        apply_appearance(appearance, window, cx);
        let subscription = cx.observe_window_appearance(window, |this, window, cx| {
            if this.appearance == ThemePreference::System {
                apply_appearance(this.appearance, window, cx);
                cx.notify();
            }
        });
        let session = session_mode();
        Self {
            workspace: Workspace::default(),
            inspecting: false,
            broker_generation: 0,
            broker_checking: false,
            broker_status: None,
            plan_checking: false,
            plan_status: None,
            plan_unresolved: false,
            local_probe: ProbeState::new(session == SessionMode::Probe),
            heartbeat: HeartbeatView::new(session == SessionMode::Heartbeat),
            enrollment_rehearsal: Rehearsal::new(session == SessionMode::Rehearsal),
            pairing: PairingState::new(matches!(session, SessionMode::Offline | SessionMode::Pairing | SessionMode::Import | SessionMode::Activate | SessionMode::Lifecycle | SessionMode::InputLifecycle)),
            credential_lifecycle: matches!(session, SessionMode::Lifecycle | SessionMode::InputLifecycle),
            input_lifecycle: session == SessionMode::InputLifecycle,
            pairing_input: None,
            pairing_input_invalid: false,
            pairing_input_deadline: None,
            recovery: RecoveryView::new(matches!(session, SessionMode::Recovery | SessionMode::Offline)),
            ordinary_recovery: session == SessionMode::Offline,
            ordinary_prepare: PairingState::new(session == SessionMode::Offline),
            prepared_handoff: None,
            handoff_checking: false,
            handoff_unconfirmed: false,
            handoff_generation: 0,
            ordinary_import: PairingState::new(session == SessionMode::Offline),
            ordinary_activation: PairingState::new(session == SessionMode::Offline),
            import_input: None,
            import_deadline: None,
            credential_action: match session {
                SessionMode::Import => CredentialAction::Import,
                SessionMode::Activate => CredentialAction::Activate,
                _ => CredentialAction::Pair,
            },
            system_summary: SystemSummary::default(),
            ime_probe: None,
            appearance,
            _appearance_subscription: subscription,
        }
    }

    // All navigation uses the same cleanup and authorization-preserving transition.
    fn navigate_to(&mut self, destination: Page, window: &mut Window, cx: &mut Context<Self>) {
        let this = self;
        if this.workspace.page() != destination {
            // Drop connection evidence when leaving the page; no new request.
            this.broker_generation = this.broker_generation.wrapping_add(1);
            this.broker_checking = false;
            this.broker_status = None;
            this.plan_status = None;
            this.local_probe.invalidate();
            if this.workspace.page() == Page::Service {
                this.heartbeat.consent(false);
                if this.heartbeat.stop() && !request_heartbeat_stop() {
                    this.heartbeat.apply(HeartbeatEvent::Refused);
                }
            }
            this.enrollment_rehearsal.cancel();
            if this.workspace.page() == Page::Enrollment {
                this.clear_prepared_handoff();
                this.recovery.invalidate();
                if this.ordinary_prepare != PairingState::Unavailable {
                    this.ordinary_prepare = PairingState::Consumed;
                }
                if this.ordinary_import != PairingState::Unavailable {
                    this.ordinary_import = PairingState::Consumed;
                }
                if this.ordinary_activation != PairingState::Unavailable {
                    this.ordinary_activation = PairingState::Consumed;
                }
            }
            if let Some(input) = this.import_input.take() {
                input.update(cx, |state, cx| state.set_value("", window, cx));
            }
            this.import_deadline = None;
            if (this.credential_lifecycle || this.ordinary_recovery) && this.workspace.page() == Page::Enrollment {
                this.pairing = PairingState::Consumed;
            } else {
                this.pairing.cancel();
            }
            if let Some(input) = this.pairing_input.take() {
                input.update(cx, |state, cx| state.set_value("", window, cx));
            }
            this.pairing_input_deadline = None;
            // Only the explicitly isolated input lifecycle starts its
            // test timer on entry. Ordinary pairing waits for consent
            // and an observed PreparedCsr identity.
            this.pairing_input_invalid = false;
            if this.input_lifecycle && destination == Page::Enrollment
                && this.credential_action == CredentialAction::Pair && this.pairing == PairingState::Ready {
                this.start_pairing_input(window, cx);
            }
            // Drop the entire editing entity on leaving About.
            this.ime_probe = if destination == Page::About {
                Some(cx.new(|cx| InputState::new(window, cx)
                    .placeholder("仅输入示例：中文输入测试")
                    .context_menu(false)))
            } else { None };
        }
        // Re-selecting the current page has no state transition to render.
        if this.workspace.page() == destination { return; }
        this.workspace.navigate(destination);
        if destination == Page::Setup { this.refresh_broker(cx); }
        cx.notify();
    }

    fn clear_prepared_handoff(&mut self) {
        self.handoff_generation = self.handoff_generation.wrapping_add(1);
        self.handoff_checking = false;
        self.handoff_unconfirmed = false;
        self.prepared_handoff = None;
    }

    // Clear the entire ordinary UI workflow, not the Agent's durable state.
    // A worker already dispatched may still finish; its consumed state rejects
    // the late reply. A new observation requires a fresh desktop session.
    fn clear_ordinary_enrollment(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.clear_prepared_handoff();
        self.recovery.invalidate();
        self.ordinary_prepare.invalidate();
        self.pairing.invalidate();
        self.ordinary_import.invalidate();
        self.ordinary_activation.invalidate();
        if let Some(input) = self.pairing_input.take() {
            input.update(cx, |state, cx| state.set_value("", window, cx));
        }
        if let Some(input) = self.import_input.take() {
            input.update(cx, |state, cx| state.set_value("", window, cx));
        }
        self.pairing_input_deadline = None;
        self.import_deadline = None;
        self.pairing_input_invalid = false;
    }

    // Start the bounded masked editor only when its session is eligible.
    // Ordinary pairing calls this after explicit consent; the isolated
    // input lifecycle retains its original page-entry test behavior.
    fn start_pairing_input(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.pairing_input = Some(cx.new(|cx| InputState::new(window, cx)
            .placeholder("输入一次性配对凭据（43 字符）")
            .masked(true).context_menu(false).clean_on_escape()
            .validate(|value, _| value.len() <= 43 && value.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'-' || c == b'_'))));
        self.pairing_input_invalid = false;
        let duration = std::time::Duration::from_secs(120);
        let deadline = std::time::Instant::now() + duration;
        self.pairing_input_deadline = Some(deadline);
        let timer = cx.background_executor().timer(duration);
        cx.spawn(async move |this, cx| {
            timer.await;
            this.update(cx, |this, cx| {
                if this.pairing_input_deadline == Some(deadline) {
                    this.pairing_input = None;
                    this.pairing_input_deadline = None;
                    this.pairing_input_invalid = false;
                    this.pairing = PairingState::Consumed;
                    cx.notify();
                }
            }).ok();
        }).detach();
    }

    fn refresh_broker(&mut self, cx: &mut Context<Self>) {
        if self.workspace.page() != Page::Setup || self.broker_checking { return; }
        self.broker_generation = self.broker_generation.wrapping_add(1);
        let generation = self.broker_generation;
        self.broker_checking = true;
        self.broker_status = None;
        cx.spawn(async move |this, cx| {
            let status = cx.background_spawn(async { inspect_bounded() }).await;
            this.update(cx, |this, cx| {
                if this.workspace.page() == Page::Setup && this.broker_generation == generation {
                    this.broker_status = Some(status);
                    this.broker_checking = false;
                    cx.notify();
                }
            }).ok();
        }).detach();
    }

    fn review_package_plan(&mut self, cx: &mut Context<Self>) {
        if self.workspace.page() != Page::Setup || self.broker_checking
            || self.plan_checking || self.plan_unresolved || !self.workspace.notices().all_read()
        {
            return;
        }
        let action = match self.workspace.package_review() {
            PackageReview::Install => ReviewAction::Install,
            PackageReview::Upgrade => ReviewAction::Upgrade,
            PackageReview::Remove => ReviewAction::Remove,
        };
        let generation = self.broker_generation;
        self.plan_checking = true;
        self.plan_status = None;
        cx.spawn(async move |this, cx| {
            let status = cx.background_spawn(async move { review_bounded(action) }).await;
            this.update(cx, |this, cx| {
                this.plan_checking = false;
                if status == ReviewStatus::Unresolved {
                    this.plan_unresolved = true;
                }
                if this.workspace.page() == Page::Setup && this.broker_generation == generation {
                    this.plan_status = Some(status);
                }
                cx.notify();
            }).ok();
        }).detach();
    }
}

// SidebarMenuItem in the pinned component release has a click handler but
// does not register a tab stop. Reuse native Button focus/activation instead.
#[derive(Clone)]
struct DestinationItem {
    page: Page,
    active: bool,
    collapsed: bool,
    handler: std::rc::Rc<dyn Fn(&ClickEvent, &mut Window, &mut App)>,
}

impl Collapsible for DestinationItem {
    fn is_collapsed(&self) -> bool { self.collapsed }
    fn collapsed(mut self, collapsed: bool) -> Self {
        self.collapsed = collapsed;
        self
    }
}

impl SidebarItem for DestinationItem {
    fn render(self, id: impl Into<ElementId>, _: &mut Window, _: &mut App) -> impl IntoElement {
        let handler = self.handler;
        let button = Button::new(id)
            .ghost()
            .accessibility_label(self.page.label())
            .selected(self.active).toggled(self.active)
            .tab_stop(true).w_full().h(px(40.))
            .on_click(move |event, window, cx| handler(event, window, cx));
        if self.collapsed {
            button.icon(page_icon(self.page)).tooltip(self.page.label())
        } else {
            // Button's inner label container is centered independently of its
            // outer style. A full-width child owns actual icon/text alignment.
            button.child(div().w_full().h_full().flex().items_center().justify_start()
                .gap_2()
                .child(div().size(px(18.)).flex_shrink_0().flex().items_center().justify_center()
                    .child(page_icon(self.page)))
                .child(div().flex_1().min_w_0().flex().items_center().justify_start()
                    .child(self.page.label())))
        }
    }
}

fn page_icon(page: Page) -> IconName {
    match page {
        Page::Overview => IconName::LayoutDashboard,
        Page::Setup => IconName::HardDrive,
        Page::Configuration => IconName::Settings,
        Page::Enrollment => IconName::CircleUser,
        Page::Service => IconName::Cpu,
        Page::Diagnostics => IconName::FileText,
        Page::About => IconName::Info,
    }
}

fn panel(cx: &App) -> Div {
    div().flex().flex_col().gap_3().p_4()
        .rounded(cx.theme().radius).border_1().border_color(cx.theme().border)
        .bg(cx.theme().background)
}

// GPUI Kit 0.11 derives Label IDs from the caller. Preserve each render call
// site instead of assigning all helper-created labels the same global ID.
#[track_caller]
fn section_title(title: &'static str) -> Label {
    Label::new(title).text_size(px(16.)).font_bold()
}

#[track_caller]
fn hint(text: &'static str, cx: &App) -> Label {
    Label::new(text).text_size(px(13.)).text_color(cx.theme().muted_foreground)
}

fn state_label(value: &str) -> &'static str {
    match value {
        "inactive" => "未运行（元数据）",
        "active" => "运行中（未批准）",
        "failed" => "服务失败",
        "enabled" => "已启用（未批准）",
        "disabled" => "未启用（元数据）",
        "masked" => "已屏蔽",
        "not_installed" => "未安装（元数据）",
        "preview_candidate" => "候选包（未批准）",
        "unrecognized_version" => "未知版本",
        "none_reported" => "未报告覆盖（未独立验证）",
        "present_unreviewed" => "存在，待审核",
        "reload_required" => "需要重新加载",
        "not_required" => "未报告需要重新加载",
        "not_detected" => "未检出（非证明）",
        _ => "未核验",
    }
}

fn row_title(key: &str) -> &'static str {
    match key {
        "agent_package" => "Agent 软件包",
        "systemd_service" => "后台服务",
        "systemd_unit" => "开机自启",
        "systemd_dropins" => "服务覆盖配置",
        "systemd_reload" => "服务重载",
        "legacy_binary" => "旧版可执行文件",
        _ => "未知字段",
    }
}

// Page-local presentation only: no new entity, state, async task or wrapper.
// Keep the common render method responsible for sibling order and navigation.
impl Desktop {
    fn render_appearance_panels(&self, cx: &mut Context<Self>) -> [Div; 2] {
        let appearance = self.appearance;
        let choices = ThemePreference::ALL.into_iter().fold(
            div().flex().flex_wrap().gap_2(),
            |group, choice| group.child(Button::new(choice.id())
                .icon(match choice {
                    ThemePreference::System => IconName::LayoutDashboard,
                    ThemePreference::Light => IconName::Sun,
                    ThemePreference::Dark => IconName::Moon,
                })
                .label(choice.label())
                .selected(appearance == choice).toggled(appearance == choice)
                .on_click(cx.listener(move |this, _, window, cx| {
                    this.appearance = choice;
                    apply_appearance(choice, window, cx);
                    cx.notify();
                }))),
        );
        [panel(cx)
            .child(section_title("外观"))
            .child(choices)
            .child(Label::new(if cx.theme().is_dark() { "当前界面：深色" } else { "当前界面：浅色" }))
            .child(hint("仅本次运行有效；退出后恢复跟随系统，不修改系统设置或写入配置。", cx)),
         panel(cx)
            .child(section_title("Lanveriq Desktop"))
            .child(Label::new("0.1.0 · 原生 GPUI 候选"))
            .child(hint("Rust / GPUI Kit 0.11.0 · 离线 · 非发行版", cx))
            .child(hint("发行许可及实机兼容性仍待审核。", cx))]
    }

    fn render_graphics_preflight(&self, cx: &App) -> Div {
        panel(cx)
            .child(section_title("图形环境预检"))
            .child(Label::new(self.workspace.host_identity().label()))
            .child(self.workspace.runtime_metadata().graphics().rows().into_iter().enumerate().fold(
                div().flex().flex_col().gap_2(), |group, (i, (key, value))| {
                    group.child(div().id(format!("graphics-{i}")).flex().flex_wrap().items_center().justify_between().gap_3()
                        .py_2().border_b_1().border_color(cx.theme().border)
                        .child(Label::new(key))
                        .child(Label::new(value).text_color(cx.theme().muted_foreground)))
                }))
            .child(hint("仅会话声明及软件包元数据；KDE 不要求 COSMIC 组件。未验证 GPU、实际 ABI、显示连接或窗口启动。", cx))
    }

    fn render_idle_preview(&self, cx: &mut Context<Self>) -> Div {
        let current = self.workspace.idle_interval();
        let choices = IdleInterval::ALL.into_iter().fold(
            div().flex().flex_wrap().gap_2(),
            |group, interval| group.child(
                Button::new(interval.id())
                    .label(interval.label())
                    .selected(current == interval).toggled(current == interval)
                    .on_click(cx.listener(move |this, _, _, cx| {
                        this.workspace.select_idle_interval(interval);
                        cx.notify();
                    })),
            ),
        );
        panel(cx)
                .child(section_title("Agent 空闲运行周期（不授权启动）"))
                .child(choices)
                .child(Label::new("只读 TOML 草稿 · 可选择文本"))
                .child(div().p_3().border_1().border_color(cx.theme().border)
                    .child(SelectableText::new("idle-config-preview", current.preview())))
                .child(Label::new("仅内存预览，不写入文件，不修改服务，离开此页即重置。"))
    }

    fn render_diagnostics(&self, cx: &App) -> Div {
        panel(cx).child(section_title("本机脱敏诊断 · 部分只读元数据"))
            .child(Label::new("只读文本，未签名，非安装授权；不保存、不联网、不上传。"))
            .child(div().p_3().border_1().border_color(cx.theme().border)
                .child(SelectableText::new("offline-diagnostic", runtime_diagnostic(self.workspace.host_identity(), self.workspace.runtime_metadata()))))
            .child(hint("向第三方分享前请自行确认内容。", cx))
    }

    fn render_locked_actions(page: Page, cx: &App) -> Div {
        let actions = page.locked_actions().iter().copied().fold(
            div().flex().flex_wrap().gap_2(),
            |group, action| group.child(Button::new(action).label(action)
                .disabled(true).tooltip("未获独立授权，当前不可操作")),
        );
        panel(cx)
            .child(section_title("受限操作"))
            .child(hint("发行、权限或业务门禁未完成；当前操作全部禁用。", cx))
            .child(actions)
    }
}

impl Render for Desktop {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let page = self.workspace.page();
        let compact = compact_navigation(window.viewport_size().width.as_f32());
        let destinations = Page::ALL.into_iter().map(|destination| DestinationItem {
            page: destination,
            active: page == destination,
            collapsed: compact,
            handler: std::rc::Rc::new(cx.listener(move |this, _, window, cx| {
                this.navigate_to(destination, window, cx);
            })),
        });
        let nav = Sidebar::<DestinationItem>::new("workspace-nav")
            .w(px(200.)).collapsible(true).collapsed(compact)
            .children(destinations);
        let nav = if compact {
            nav
        } else {
            nav.header(div().flex().flex_col().gap_1().px_3().py_3()
                .child(Label::new("Lanveriq").text_size(px(20.)).font_bold())
                .child(hint("设备管理 · 本机客户端", cx)))
            .footer(div().flex().flex_col().gap_1().p_3()
                .child(Label::new("离线候选").font_bold())
                .child(hint("仅本机只读 · 非发行版", cx)))
        };
        let mut content = div().id(page.id()).w_full().min_w_0().max_w(px(1120.))
            .flex().flex_col().gap_4()
            .child(div().flex().flex_wrap().items_center().justify_between().gap_3()
                .child(div().flex().flex_col().gap_1()
                    .child(Label::new(page.label()).text_size(px(24.)).font_bold())
                    .child(hint(page.description(), cx)))
                .when(matches!(page, Page::Overview | Page::Setup | Page::Service | Page::Diagnostics), |header| {
                    header.child(Button::new("inspect-host-identity")
                    .primary().icon(IconName::RefreshCw).tooltip("手动读取本机系统、Agent 与服务；不上传")
                    .label(if self.inspecting { "正在检测…" } else { "刷新信息" })
                    .disabled(self.inspecting)
                    .on_click(cx.listener(|this, _, _, cx| {
                        if this.inspecting { return; }
                        this.inspecting = true;
                        this.refresh_broker(cx);
                        this.workspace.replace_host_identity(HostIdentity::NotChecked);
                        this.system_summary = SystemSummary::default();
                        cx.notify();
                        cx.spawn(async move |this, cx| {
                            let (identity, metadata, summary) = cx.background_spawn(async {
                                let (identity, metadata) = inspect_runtime();
                                (identity, metadata, SystemSummary::inspect(identity))
                            }).await;
                            this.update(cx, |this, cx| {
                                this.workspace.replace_runtime_metadata(identity, metadata);
                                this.system_summary = summary;
                                this.inspecting = false;
                                cx.notify();
                            }).ok();
                        }).detach();
                    })))
                }))
            .when(self.inspecting, |content| content.child(hint("正在读取本机数据，旧结果已清空。", cx)));
        if page == Page::Enrollment && self.recovery != RecoveryView::Unavailable {
            let recovery = self.recovery;
            content = content.child(panel(cx)
                .child(section_title(if self.ordinary_recovery { "本地身份核验" } else { "重启身份核验 · 隔离候选" }))
                .child(hint(if self.ordinary_recovery {
                    "先只读核验原身份；需要核对时，须有独立程序摘要及有效审核或历史核验材料。历史材料仅核验已接受回执，不授予导入或激活。不生成密钥、不联网、不注册。"
                } else { "仅读取原有本地身份与历史回执，不联网、不生成密钥、不重新注册或激活。" }, cx))
                .child(Checkbox::new("recovery-consent")
                    .label("同意一次本地只读身份核验")
                    .checked(recovery == RecoveryView::Consented)
                    .disabled(!matches!(recovery, RecoveryView::Ready | RecoveryView::Consented))
                    .on_change(cx.listener(|this, checked: &bool, _, cx| {
                        this.recovery.consent(*checked);
                        cx.notify();
                    })))
                .child(Label::new(recovery.label()))
                .child(div().flex().flex_wrap().gap_2()
                    .child(Button::new("recovery-inspect").primary().label("核验原有身份")
                        .disabled(recovery != RecoveryView::Consented)
                        .on_click(cx.listener(|this, _, _, cx| {
                            if !this.recovery.begin() { return; }
                            let ordinary = this.ordinary_recovery;
                            cx.notify();
                            cx.spawn(async move |this, cx| {
                                let (status, blocker) = cx.background_spawn(async move {
                                    if ordinary { inspect_local_enrollment_recovery_detailed() } else { (request_recovery_once(), None) }
                                }).await;
                                this.update(cx, |this, cx| {
                                    this.recovery.finish_detailed(status, blocker);
                                    cx.notify();
                                }).ok();
                            }).detach();
                        })))
                    .child(Button::new("recovery-clear").label("取消或清除结果")
                        .disabled(!recovery.can_cancel())
                        .on_click(cx.listener(|this, _, window, cx| {
                            if this.ordinary_recovery && matches!(this.recovery, RecoveryView::Observed(_)) {
                                this.clear_ordinary_enrollment(window, cx);
                            } else {
                                this.clear_prepared_handoff();
                                this.recovery.cancel();
                            }
                            cx.notify();
                        }))))
                .when(self.ordinary_recovery && matches!(recovery, RecoveryView::Blocked(_)), |panel| {
                    let RecoveryView::Blocked(reason) = recovery else { return panel; };
                    let idle = self.pairing == PairingState::Ready
                        && self.ordinary_prepare == PairingState::Ready
                        && self.ordinary_import == PairingState::Ready
                        && self.ordinary_activation == PairingState::Ready
                        && self.pairing_input.is_none() && self.import_input.is_none();
                    panel.child(hint(reason.guidance(), cx))
                        .child(Button::new("recovery-prepare-recheck").label("重新准备只读核验")
                            .disabled(!idle)
                            .on_click(cx.listener(|this, _, _, cx| {
                                if !this.ordinary_recovery || this.pairing != PairingState::Ready
                                    || this.ordinary_prepare != PairingState::Ready
                                    || this.ordinary_import != PairingState::Ready
                                    || this.ordinary_activation != PairingState::Ready
                                    || this.pairing_input.is_some() || this.import_input.is_some() { return; }
                                if this.recovery.prepare_blocked_recheck() { cx.notify(); }
                            })))
                        .child(hint("处理阻塞后可重新准备；必须再次勾选同意并点击核验，不会自动执行。", cx))
                })
                .child(hint("历史激活成功不是当前在线证明；未确认时保留原身份并请管理员核对。", cx))
                .when(self.ordinary_recovery && recovery == RecoveryView::Consumed
                    && self.ordinary_prepare == PairingState::Consumed
                    && self.pairing == PairingState::Consumed
                    && self.ordinary_import == PairingState::Consumed
                    && self.ordinary_activation == PairingState::Consumed, |panel| {
                        panel.child(hint("本次注册界面会话已结束。已提交的事务可能仍完成；请核对服务器与原身份，再重新打开客户端进行只读核验。不自动重试。", cx))
                    })
                .when(self.ordinary_recovery, |panel| panel.child(hint("仅独立批准回环开发配对；正式联网注册与激活仍未开放，不自动安装 Agent 或信任材料。", cx))));
        }
        if page == Page::Enrollment && self.ordinary_recovery {
            let prepare = self.ordinary_prepare;
            let allowed = self.recovery == RecoveryView::Observed(RecoveryStatus::NotPrepared);
            content = content.child(panel(cx)
                .child(section_title("离线身份准备"))
                .child(hint("先核验本地状态，再取得独立批准的专用普通用户和私有目录。此操作只生成新的 P-256 密钥及公有 CSR，不联网、不读取配对凭据、不覆盖原身份。准备成功后管理员须独立核对 CSR 与公钥摘要，再批准一次配对。", cx))
                .child(Checkbox::new("prepare-consent").label("同意一次离线身份准备")
                    .checked(prepare == PairingState::Consented)
                    .disabled(!allowed || !matches!(prepare, PairingState::Ready | PairingState::Consented))
                    .on_change(cx.listener(|this, checked: &bool, _, cx| {
                        if this.recovery != RecoveryView::Observed(RecoveryStatus::NotPrepared) { return; }
                        this.ordinary_prepare.consent(*checked);
                        cx.notify();
                    })))
                .child(Label::new(match prepare {
                    PairingState::Confirmed => "离线身份已准备 · 尚未配对",
                    PairingState::Running => "离线准备中 · 尚未确认",
                    PairingState::Unconfirmed => "准备未确认 · 保留原身份并核对",
                    PairingState::Consumed => "本次准备结束 · 不自动重试",
                    PairingState::Consented => "已同意一次准备 · 尚未执行",
                    _ => "等待明确同意 · 尚未准备",
                }))
                .child(div().flex().flex_wrap().gap_2()
                    .child(Button::new("prepare-submit").primary().label("准备离线身份")
                        .disabled(!allowed || prepare != PairingState::Consented)
                        .on_click(cx.listener(|this, _, _, cx| {
                            if this.recovery != RecoveryView::Observed(RecoveryStatus::NotPrepared)
                                || !this.ordinary_prepare.begin() { return; }
                            this.recovery.invalidate();
                            cx.notify();
                            cx.spawn(async move |this, cx| {
                                let result = cx.background_spawn(async { prepare_local_enrollment(true) }).await;
                                this.update(cx, |this, cx| {
                                    if this.workspace.page() != Page::Enrollment
                                        || this.ordinary_prepare != PairingState::Running { return; }
                                    this.ordinary_prepare.finish(result);
                                    if this.ordinary_prepare == PairingState::Confirmed {
                                        this.recovery = RecoveryView::Observed(RecoveryStatus::PreparedCsr);
                                    }
                                    cx.notify();
                                }).ok();
                            }).detach();
                        })))
                    .child(Button::new("prepare-cancel").label("取消或清除结果")
                        .disabled(!prepare.can_cancel())
                        .on_click(cx.listener(|this, _, window, cx| {
                            this.clear_prepared_handoff();
                            this.ordinary_prepare.cancel();
                            if this.ordinary_prepare == PairingState::Consumed {
                                this.clear_ordinary_enrollment(window, cx);
                            }
                            cx.notify();
                        })))));
        }
        if page == Page::Enrollment && self.ordinary_recovery
            && self.recovery == RecoveryView::Observed(RecoveryStatus::PreparedCsr)
            && self.pairing == PairingState::Ready {
            content = content.child(panel(cx)
                .child(section_title("独立配对审批交接"))
                .child(hint("只读核对已准备的原身份，并向独立批准者交付公开摘要。摘要不是批准，不包含私钥、CSR 原文、令牌或本地路径。", cx))
                .child(div().flex().flex_wrap().gap_2()
                    .child(Button::new("prepared-handoff-observe").label("核验并显示准备摘要")
                        .disabled(self.handoff_checking || self.prepared_handoff.is_some())
                        .on_click(cx.listener(|this, _, _, cx| {
                            if !this.ordinary_recovery || this.workspace.page() != Page::Enrollment
                                || this.recovery != RecoveryView::Observed(RecoveryStatus::PreparedCsr)
                                || this.pairing != PairingState::Ready || this.handoff_checking
                                || this.prepared_handoff.is_some() { return; }
                            this.clear_prepared_handoff();
                            this.handoff_checking = true;
                            let generation = this.handoff_generation;
                            cx.notify();
                            cx.spawn(async move |this, cx| {
                                let result = cx.background_spawn(async { observe_prepared_handoff() }).await;
                                this.update(cx, |this, cx| {
                                    if this.handoff_generation != generation || !this.handoff_checking
                                        || this.workspace.page() != Page::Enrollment
                                        || this.recovery != RecoveryView::Observed(RecoveryStatus::PreparedCsr)
                                        || this.pairing != PairingState::Ready { return; }
                                    this.handoff_checking = false;
                                    this.handoff_unconfirmed = result.is_none();
                                    this.prepared_handoff = result;
                                    cx.notify();
                                }).ok();
                            }).detach();
                        })))
                    .child(Button::new("prepared-handoff-clear").label("清除摘要")
                        .disabled(!self.handoff_checking && !self.handoff_unconfirmed && self.prepared_handoff.is_none())
                        .on_click(cx.listener(|this, _, _, cx| {
                            this.clear_prepared_handoff();
                            cx.notify();
                        }))))
                .when(self.handoff_checking, |panel| panel.child(hint("正在进行一次本地只读核验…", cx)))
                .when(self.handoff_unconfirmed, |panel| panel.child(hint("未取得有效摘要；请核对已批准 Agent 程序及原身份，不重新生成密钥。", cx)))
                .when_some(self.prepared_handoff.clone(), |panel, value| panel.child(
                    SelectableText::new("prepared-handoff-public-digests", value))));
        }
        if page == Page::Enrollment && self.pairing != PairingState::Unavailable {
            let pairing = self.pairing;
            let action = self.credential_action;
            let ordinary = self.ordinary_recovery;
            let allowed = !ordinary || self.recovery == RecoveryView::Observed(RecoveryStatus::PreparedCsr);
            content = content.child(panel(cx)
                .child(section_title(if ordinary { "设备配对 · 回环开发" } else { action.title() }))
                .when(self.credential_lifecycle, |panel| panel.child(Label::new(action.lifecycle_step())))
                .child(hint(if ordinary {
                    "仅限独立批准的回环 TLS 开发配对。先完成离线身份准备，取得绑定精确 CSR/SPKI 的独立批准和一次性凭据，再明确同意；同意后 120 秒内输入并提交，撤回即清除。只提交公有 CSR，不上传私钥或资产，不启动 Agent。"
                } else if self.input_lifecycle && action == CredentialAction::Pair {
                    "仅限显式隔离测试。120 秒内输入并提交一次性凭据；仅提交公有 CSR，不上传私钥或资产，不启动 Agent。"
                } else { action.notice() }, cx))
                .child(Checkbox::new("pairing-consent")
                    .label(action.consent_label())
                    .checked(pairing == PairingState::Consented)
                    .disabled(!allowed || !matches!(pairing, PairingState::Ready | PairingState::Consented))
                    .on_change(cx.listener(|this, checked: &bool, window, cx| {
                        if this.ordinary_recovery && this.recovery != RecoveryView::Observed(RecoveryStatus::PreparedCsr) { return; }
                        if this.ordinary_recovery { this.clear_prepared_handoff(); }
                        this.pairing.consent(*checked);
                        if this.ordinary_recovery && *checked && this.pairing == PairingState::Consented
                            && this.pairing_input.is_none() {
                            this.start_pairing_input(window, cx);
                        } else if !*checked {
                            if let Some(input) = &this.pairing_input {
                                input.update(cx, |state, cx| state.set_value("", window, cx));
                            }
                            if this.ordinary_recovery {
                                this.pairing_input = None;
                                this.pairing_input_deadline = None;
                            }
                            this.pairing_input_invalid = false;
                        }
                        cx.notify();
                    })))
                .when_some(self.pairing_input.as_ref(), |panel, input| panel.child(
                    Input::new(input).id("pairing-secret-input").aria_label("一次性配对凭据")
                        .content_type(InputContentType::Password).disabled(!allowed || pairing != PairingState::Consented)))
                .when(self.pairing_input_invalid, |panel| panel.child(Label::new("请输入完整的 43 字符配对凭据。")))
                .child(Label::new(action.label(pairing)))
                .child(div().flex().flex_wrap().gap_2()
                    .child(Button::new("pairing-submit").primary().label(action.button())
                        .disabled(!allowed || pairing != PairingState::Consented || (ordinary && self.pairing_input.is_none()))
                        .on_click(cx.listener(|this, _, window, cx| {
                            if this.pairing != PairingState::Consented { return; }
                            let ordinary = this.ordinary_recovery;
                            if ordinary && this.recovery != RecoveryView::Observed(RecoveryStatus::PreparedCsr) { return; }
                            let token = if (this.input_lifecycle || ordinary) && this.credential_action == CredentialAction::Pair {
                                let Some(input) = this.pairing_input.as_ref() else { return; };
                                if !this.pairing_input_deadline.is_some_and(|deadline| std::time::Instant::now() < deadline) {
                                    input.update(cx, |state, cx| state.set_value("", window, cx));
                                    this.pairing_input = None;
                                    this.pairing_input_deadline = None;
                                    this.pairing_input_invalid = false;
                                    this.pairing = PairingState::Consumed;
                                    cx.notify();
                                    return;
                                }
                                let value = input.read(cx).unmask_value().to_string();
                                if !valid_pairing_input(&value) {
                                    this.pairing_input_invalid = true;
                                    input.update(cx, |state, cx| state.set_value("", window, cx));
                                    cx.notify();
                                    return;
                                }
                                input.update(cx, |state, cx| state.set_value("", window, cx));
                                this.pairing_input = None;
                                this.pairing_input_deadline = None;
                                this.pairing_input_invalid = false;
                                Some(value)
                            } else { None };
                            if !this.pairing.begin() { return; }
                            if ordinary { this.recovery.invalidate(); }
                            let action = this.credential_action;
                            let lifecycle = this.credential_lifecycle;
                            if this.input_lifecycle || ordinary {
                                let timer = cx.background_executor().timer(std::time::Duration::from_secs(45));
                                cx.spawn(async move |this, cx| {
                                    timer.await;
                                    this.update(cx, |this, cx| {
                                        if this.credential_action == action && this.pairing == PairingState::Running {
                                            this.pairing.finish(PairingState::Unconfirmed);
                                            cx.notify();
                                        }
                                    }).ok();
                                }).detach();
                            }
                            cx.notify();
                            cx.spawn(async move |this, cx| {
                                let outcome = cx.background_spawn(async move {
                                    if ordinary {
                                        token.map(|token| pair_local_enrollment(true, token)).unwrap_or(PairingState::Unconfirmed)
                                    } else if let Some(token) = token { request_input_pairing_once(token) }
                                    else if lifecycle { request_lifecycle_once(action) }
                                    else if action == CredentialAction::Pair { request_pairing_once() }
                                    else { request_credential_once(action) }
                                }).await;
                                this.update(cx, |this, cx| {
                                    let running = this.pairing == PairingState::Running;
                                    this.pairing.finish(outcome);
                                    if ordinary && running && this.pairing == PairingState::Pending {
                                        // Only the exact confirmed Agent receipt may advance the local display.
                                        this.recovery = RecoveryView::Observed(RecoveryStatus::AwaitingReview);
                                    }
                                    if lifecycle && this.credential_action == action {
                                        if let Some(next) = action.next_after(this.pairing) {
                                            this.credential_action = next;
                                            this.pairing = PairingState::Ready;
                                        }
                                    }
                                    cx.notify();
                                }).ok();
                            }).detach();
                        })))
                    .child(Button::new("pairing-cancel").label("取消或清除结果")
                        .disabled(!pairing.can_cancel() && self.pairing_input.is_none())
                        .on_click(cx.listener(|this, _, window, cx| {
                            if let Some(input) = this.pairing_input.take() {
                                input.update(cx, |state, cx| state.set_value("", window, cx));
                                this.pairing = PairingState::Consumed;
                            } else { this.pairing.cancel(); }
                            this.pairing_input_deadline = None;
                            this.pairing_input_invalid = false;
                            if this.ordinary_recovery && this.pairing == PairingState::Consumed {
                                this.clear_ordinary_enrollment(window, cx);
                            }
                            cx.notify();
                        }))))
                .child(hint("提交后取消只清除界面结果，不撤销服务器事务。未确认时保留原密钥并请管理员核对，不自动重试。待审不代表激活。", cx)));
        } else if page == Page::Enrollment && self.recovery == RecoveryView::Unavailable {
            let rehearsal = self.enrollment_rehearsal;
            content = content.child(panel(cx)
                .child(section_title("设备身份与凭据"))
                .child(Label::new("注册状态：未核验"))
                .child(Label::new("设备凭据：未核验"))
                .child(hint("不读取或改变现有身份；真实注册和导入尚未开放。", cx)))
                .child(panel(cx)
                    .child(section_title("离线注册准备 · 合成演练"))
                    .child(hint("复用 Agent 的 P-256 与 PKCS#10；仅生成并清理临时合成材料，不签发证书。", cx))
                    .child(Checkbox::new("enrollment-rehearsal-consent")
                        .label("同意仅使用临时合成材料")
                        .checked(rehearsal == Rehearsal::Consented)
                        .disabled(!matches!(rehearsal, Rehearsal::Ready | Rehearsal::Consented))
                        .on_change(cx.listener(|this, checked: &bool, _, cx| {
                            this.enrollment_rehearsal.consent(*checked);
                            cx.notify();
                        })))
                    .child(Label::new(rehearsal.label()))
                    .child(div().flex().flex_wrap().gap_2()
                        .child(Button::new("enrollment-rehearse").primary()
                            .label("演练准备")
                            .disabled(rehearsal != Rehearsal::Consented)
                            .on_click(cx.listener(|this, _, _, cx| {
                                if !this.enrollment_rehearsal.begin() { return; }
                                cx.notify();
                                cx.spawn(async move |this, cx| {
                                    let outcome = cx.background_spawn(async { request_rehearsal_once() }).await;
                                    this.update(cx, |this, cx| {
                                        this.enrollment_rehearsal.finish(outcome);
                                        cx.notify();
                                    }).ok();
                                }).detach();
                            })))
                        .child(Button::new("enrollment-rehearsal-cancel").label("取消演练")
                            .disabled(!matches!(rehearsal, Rehearsal::Consented | Rehearsal::Running | Rehearsal::Prepared | Rehearsal::Rejected))
                            .on_click(cx.listener(|this, _, _, cx| {
                                this.enrollment_rehearsal.cancel();
                                cx.notify();
                            }))))
                    .child(hint("取消或离页清除本次结果；已开始的临时演练仍会完成清理。普通启动不可用。", cx)));
        }
        if page == Page::Enrollment && self.ordinary_recovery {
            let state = self.ordinary_import;
            let ready = self.recovery == RecoveryView::Observed(RecoveryStatus::AwaitingReview);
            content = content.child(panel(cx)
                .child(section_title("审核证书导入"))
                .child(hint("离线开发候选。先核验原待审身份，再粘贴 Web 公有交付 JSON。必须由系统管理员独立批准导入程序、用户、设备、证书与发行者；缺失则停止。不接收私钥或信任路径。", cx))
                .child(Checkbox::new("ordinary-import-consent")
                    .label("同意一次离线公有证书导入")
                    .checked(state == PairingState::Consented)
                    .disabled(!ready || !matches!(state, PairingState::Ready | PairingState::Consented))
                    .on_change(cx.listener(|this, checked: &bool, window, cx| {
                        if this.recovery != RecoveryView::Observed(RecoveryStatus::AwaitingReview) { return; }
                        this.ordinary_import.consent(*checked);
                        if *checked && this.ordinary_import == PairingState::Consented && this.import_input.is_none() {
                            let input = cx.new(|cx| InputState::new(window, cx)
                                .placeholder("粘贴单行公有证书交付 JSON")
                                .context_menu(false).clean_on_escape()
                                .validate(|value, _| value.len() <= 32768 && value.bytes().all(|b| (b' '..=b'~').contains(&b))));
                            // The newly created editor is the next user task.
                            // Focus is presentation only; never paste or submit automatically.
                            input.update(cx, |state, cx| state.focus(window, cx));
                            this.import_input = Some(input);
                            let duration = std::time::Duration::from_secs(120);
                            let deadline = std::time::Instant::now() + duration;
                            this.import_deadline = Some(deadline);
                            let timer = cx.background_executor().timer(duration);
                            cx.spawn(async move |this, cx| {
                                timer.await;
                                this.update(cx, |this, cx| {
                                    if this.import_deadline == Some(deadline) {
                                        this.import_input = None;
                                        this.import_deadline = None;
                                        this.ordinary_import = PairingState::Consumed;
                                        cx.notify();
                                    }
                                }).ok();
                            }).detach();
                        } else if !*checked {
                            if let Some(input) = this.import_input.take() {
                                input.update(cx, |state, cx| state.set_value("", window, cx));
                            }
                            this.import_deadline = None;
                        }
                        cx.notify();
                    })))
                .when_some(self.import_input.as_ref(), |panel, input| panel.child(
                    Input::new(input).id("ordinary-public-handoff").aria_label("公有证书交付 JSON")
                        .disabled(!ready || state != PairingState::Consented)))
                .child(Label::new(CredentialAction::Import.label(state)))
                .child(div().flex().flex_wrap().gap_2()
                    .child(Button::new("ordinary-import-submit").primary().label("核验并离线导入")
                        .disabled(!ready || state != PairingState::Consented || self.import_input.is_none())
                        .on_click(cx.listener(|this, _, window, cx| {
                            if this.recovery != RecoveryView::Observed(RecoveryStatus::AwaitingReview)
                                || this.ordinary_import != PairingState::Consented { return; }
                            let Some(input) = this.import_input.as_ref() else { return; };
                            if !this.import_deadline.is_some_and(|deadline| std::time::Instant::now() < deadline) {
                                input.update(cx, |state, cx| state.set_value("", window, cx));
                                this.import_input = None;
                                this.import_deadline = None;
                                this.ordinary_import = PairingState::Consumed;
                                cx.notify();
                                return;
                            }
                            let payload = input.read(cx).unmask_value().to_string();
                            if !valid_public_handoff_input(&payload) { return; }
                            input.update(cx, |state, cx| state.set_value("", window, cx));
                            this.import_input = None;
                            this.import_deadline = None;
                            if !this.ordinary_import.begin() { return; }
                            this.recovery.invalidate();
                            cx.notify();
                            cx.spawn(async move |this, cx| {
                                let outcome = cx.background_spawn(async move { import_local_reviewed_leaf(true, payload) }).await;
                                this.update(cx, |this, cx| {
                                    let running = this.ordinary_import == PairingState::Running;
                                    this.ordinary_import.finish(outcome);
                                    if running && this.ordinary_import == PairingState::Confirmed {
                                        this.recovery = RecoveryView::Observed(RecoveryStatus::ReviewedLeaf);
                                    }
                                    cx.notify();
                                }).ok();
                            }).detach();
                        })))
                    .child(Button::new("ordinary-import-clear").label("取消或清除")
                        .disabled(self.import_input.is_none() && !state.can_cancel())
                        .on_click(cx.listener(|this, _, window, cx| {
                            this.clear_ordinary_enrollment(window, cx);
                            cx.notify();
                        }))))
                .child(hint("同意导入后 120 秒内提交一次。提交后取消仅清除界面结果，执行端可能已导入；保留原身份并核对，不自动重试、不激活。", cx)));
        }
        if page == Page::Enrollment && self.ordinary_recovery {
            let state = self.ordinary_activation;
            let ready = self.recovery == RecoveryView::Observed(RecoveryStatus::ReviewedLeaf);
            content = content.child(panel(cx)
                .child(section_title("设备激活 · 回环开发候选"))
                .child(hint("须已核验原公有证书（本次导入或可信恢复），再由系统管理员独立批准激活程序和本设备。只提交一次固定回环 mTLS 激活，不启动 Agent、不联网采集、不自启。", cx))
                .child(Checkbox::new("ordinary-activate-consent")
                    .label("同意一次隔离设备激活")
                    .checked(state == PairingState::Consented)
                    .disabled(!ready || !matches!(state, PairingState::Ready | PairingState::Consented))
                    .on_change(cx.listener(|this, checked: &bool, _, cx| {
                        if this.recovery != RecoveryView::Observed(RecoveryStatus::ReviewedLeaf) { return; }
                        this.ordinary_activation.consent(*checked);
                        cx.notify();
                    })))
                .child(Label::new(CredentialAction::Activate.label(state)))
                .child(div().flex().flex_wrap().gap_2()
                    .child(Button::new("ordinary-activate-submit").primary().label("提交一次激活")
                        .disabled(!ready || state != PairingState::Consented)
                        .on_click(cx.listener(|this, _, _, cx| {
                            if this.recovery != RecoveryView::Observed(RecoveryStatus::ReviewedLeaf)
                                || !this.ordinary_activation.begin() { return; }
                            this.recovery.invalidate();
                            cx.notify();
                            cx.spawn(async move |this, cx| {
                                let outcome = cx.background_spawn(async { activate_local_enrollment(true) }).await;
                                this.update(cx, |this, cx| {
                                    let running = this.ordinary_activation == PairingState::Running;
                                    this.ordinary_activation.finish(outcome);
                                    if running && this.ordinary_activation == PairingState::Confirmed {
                                        this.recovery = RecoveryView::Observed(RecoveryStatus::HistoricalAcceptance);
                                    }
                                    cx.notify();
                                }).ok();
                            }).detach();
                        })))
                    .child(Button::new("ordinary-activate-clear").label("取消或清除结果")
                        .disabled(!state.can_cancel())
                        .on_click(cx.listener(|this, _, window, cx| {
                            this.ordinary_activation.cancel();
                            if this.ordinary_activation == PairingState::Consumed {
                                this.clear_ordinary_enrollment(window, cx);
                            }
                            cx.notify();
                        }))))
                .child(hint("取消不会撤销已提交事务；未确认时保留原身份并由管理员核对，不自动重试。历史激活回执不是当前在线证明。", cx)));
        }
        if page == Page::Configuration {
            let draft = self.workspace.server_draft();
            content = content.child(panel(cx)
                .child(section_title("服务器配置 · 离线草稿"))
                .child(hint("仅允许现有 Agent 的固定 HTTPS 地址；不接收自定义地址、凭据或文件路径。", cx))
                .child(div().p_3().border_1().border_color(cx.theme().border)
                    .child(SelectableText::new("server-origin-preview", AGENT_DRAFT_ORIGIN)))
                .child(div().flex().flex_wrap().gap_2()
                    .child(Button::new("validate-server-draft").primary().label("校验草稿")
                        .on_click(cx.listener(|this, _, _, cx| {
                            this.local_probe.invalidate();
                            this.workspace.validate_server_draft(AGENT_DRAFT_ORIGIN);
                            cx.notify();
                        })))
                    .child(Button::new("clear-server-draft").label("清空草稿")
                        .disabled(draft == ServerDraft::Unconfigured)
                        .on_click(cx.listener(|this, _, _, cx| {
                            this.local_probe.invalidate();
                            this.workspace.clear_server_draft();
                            cx.notify();
                        }))))
                .child(Label::new(draft.label()))
                .child(hint("离线通过不代表服务器在线、证书可信或设备注册。", cx))
                .child(hint("不写配置、不读取密钥，离开本页重置。", cx)))
                .child(panel(cx)
                    .child(section_title("本机连接检测 · 单次授权"))
                    .child(hint("仅维护者专用会话可发起一次检测；固定 HTTPS、本机 loopback、既有测试身份。", cx))
                    .child(Label::new(self.local_probe.label()))
                    .child(Button::new("local-mtls-probe").primary()
                        .label(if self.local_probe == ProbeState::Running { "正在检测…" } else { "本机检测" })
                        .disabled(!self.local_probe.can_begin(draft))
                        .on_click(cx.listener(|this, _, _, cx| {
                            if !this.local_probe.begin(this.workspace.server_draft()) { return; }
                            cx.notify();
                            cx.spawn(async move |this, cx| {
                                let outcome = cx.background_spawn(async { request_once() }).await;
                                this.update(cx, |this, cx| {
                                    this.local_probe.finish(outcome);
                                    cx.notify();
                                }).ok();
                            }).detach();
                        })))
                    .child(hint("普通启动不可用；清空或离页后不显示旧结果，重新检测须重新启动专用会话。", cx)));
        }
        if page == Page::About {
            content = content.children(self.render_appearance_panels(cx));
        }
        if page == Page::Overview {
            let metrics = self.system_summary.metrics().into_iter().fold(
                div().flex().flex_wrap().gap_3(), |group, (key, value)| {
                    group.child(panel(cx).id(format!("overview-metric-{key}"))
                        .flex_1().min_w(px(150.))
                        .child(hint(key, cx))
                        .child(Label::new(value).text_size(px(20.)).font_bold()))
                });
            let summary = self.system_summary.rows().into_iter().enumerate().fold(
                div().flex().flex_col().gap_1(), |group, (i, (key, value))| {
                    group.child(div().id(format!("system-summary-{i}")).flex().flex_wrap()
                        .items_center().justify_between().gap_3().py_2().border_b_1()
                        .border_color(cx.theme().border)
                        .child(Label::new(key))
                        .child(Label::new(value).text_color(cx.theme().muted_foreground)))
                });
            let service_rows = self.workspace.runtime_metadata().rows();
            content = content
                .child(panel(cx)
                    .child(section_title("本机操作指引"))
                    .child(hint("按需进入各页面。打开页面不代表已连接、已注册或已获授权。", cx))
                    .child(Page::LOCAL_WORKFLOW.into_iter().fold(
                        div().flex().flex_wrap().gap_2(), |group, (destination, id)| {
                            group.child(Button::new(id).label(destination.label()).tab_stop(true)
                                .on_click(cx.listener(move |this, _, window, cx| {
                                    this.navigate_to(destination, window, cx);
                                })))
                        }))
                    .child(hint("设备管理使用已授权 Web 控制台；本机诊断不上传。安装及默认自动恢复仍关闭。", cx)))
                .child(metrics)
                .child(panel(cx)
                    .child(section_title("本机系统信息"))
                    .child(Label::new(self.workspace.host_identity().label()))
                    .child(hint("手动检测时更新的只读快照；不保存、不上传。", cx))
                    .child(summary))
                .child(panel(cx)
                    .child(section_title("运行状态"))
                    .child(Label::new(format!("Agent 软件包：{}", state_label(service_rows[0].1))))
                    .child(Label::new(format!("后台服务：{}", state_label(service_rows[1].1))))
                    .child(Label::new("服务器：未核验 · 设备注册：未核验"))
                    .child(hint("未核验不代表离线、未安装或已停止。", cx)));

        }
        if page == Page::Service {
            let rows = self.workspace.runtime_metadata().rows().into_iter().fold(
                div().flex().flex_col().gap_1(), |group, (key, value)| {
                    group.child(div().id(key).flex().flex_wrap().items_center().justify_between().gap_3()
                        .py_2().border_b_1().border_color(cx.theme().border)
                        .child(Label::new(row_title(key)))
                        .child(Label::new(state_label(value)).text_color(cx.theme().muted_foreground)))
                });
            content = content.child(panel(cx)
                .child(section_title("代理服务状态"))
                .child(hint("仅本机只读检查；未核验项不代表未安装或已停止。", cx))
                .child(rows))
                .child(panel(cx)
                    .child(section_title("受控健康心跳"))
                    .child(hint("仅维护者明确授权的回环前台会话；固定 30 秒，最多 12 次。不会安装、启动系统服务或自启。", cx))
                    .child(Checkbox::new("heartbeat-consent").label("同意本次心跳，其他写入者已停止")
                        .checked(self.heartbeat.phase == HeartbeatPhase::Consented)
                        .disabled(!matches!(self.heartbeat.phase, HeartbeatPhase::Ready | HeartbeatPhase::Consented))
                        .on_change(cx.listener(|this, checked: &bool, _, cx| {
                            this.heartbeat.consent(*checked);
                            cx.notify();
                        })))
                    .child(Label::new(self.heartbeat.label()))
                    .child(Label::new(format!("本次已持久确认 ACK：{}", self.heartbeat.accepted)))
                    .child(Label::new(self.heartbeat.queue_label()).text_size(px(13.)).text_color(cx.theme().muted_foreground))
                    .child(div().flex().flex_wrap().gap_2()
                        .child(Button::new("heartbeat-start").primary().label("开始心跳")
                            .disabled(self.heartbeat.phase != HeartbeatPhase::Consented)
                            .on_click(cx.listener(|this, _, _, cx| {
                                if !this.heartbeat.begin() { return; }
                                if !request_heartbeat_start() {
                                    this.heartbeat.apply(HeartbeatEvent::Refused);
                                    cx.notify();
                                    return;
                                }
                                cx.notify();
                                cx.spawn(async move |this, cx| {
                                    loop {
                                        let event = cx.background_spawn(async { read_heartbeat_event() }).await;
                                        let next = this.update(cx, |this, cx| {
                                            let next = this.heartbeat.apply(event);
                                            cx.notify();
                                            next
                                        }).unwrap_or(false);
                                        if !next {
                                            if matches!(event, HeartbeatEvent::Refused | HeartbeatEvent::Ack | HeartbeatEvent::Queue(_)) {
                                                let _ = request_heartbeat_stop();
                                            }
                                            break;
                                        }
                                    }
                                }).detach();
                            })))
                        .child(Button::new("heartbeat-stop").label("停止心跳")
                            .disabled(self.heartbeat.phase != HeartbeatPhase::Running)
                            .on_click(cx.listener(|this, _, _, cx| {
                                if this.heartbeat.stop() && !request_heartbeat_stop() {
                                    this.heartbeat.apply(HeartbeatEvent::Refused);
                                }
                                cx.notify();
                            }))))
                    .child(hint("离页或退出停止本次会话；等待最终回执。不将历史 ACK 或已激活身份显示为当前在线；再次开始需新的终端批准。", cx)));
        }
        if matches!(page, Page::Setup | Page::Diagnostics) {
            content = content.child(self.render_graphics_preflight(cx));
        }
        if page == Page::Configuration {
            content = content.child(self.render_idle_preview(cx));
        }
        if page == Page::Setup {
            let selected = self.workspace.package_review();
            let operation_review = PackageReview::ALL.into_iter().fold(
                div().flex().flex_wrap().gap_2(),
                |group, action| group.child(Button::new(action.id())
                    .label(action.label()).selected(selected == action).toggled(selected == action)
                    .disabled(self.plan_checking)
                    .on_click(cx.listener(move |this, _, _, cx| {
                        this.workspace.select_package_review(action);
                        this.plan_status = None;
                        cx.notify();
                    }))),
            );
            let gates = runtime_review_gates(self.workspace.host_identity(), self.workspace.runtime_metadata()).iter().fold(div().flex().flex_col().gap_3(), |group, gate| {
                group.child(div().id(gate.id).flex().flex_col().gap_1().p_3()
                    .rounded(cx.theme().radius).border_1().border_color(cx.theme().border)
                    .child(Label::new(gate.title))
                    .child(Label::new(gate.status.label()))
                    .child(Label::new(gate.detail)))
            });
            let review = self.workspace.notices();
            let notices = Notice::ALL.into_iter().fold(div().flex().flex_col().gap_3(), |group, notice| {
                group.child(Checkbox::new(notice.id())
                    .label(notice.label())
                    .checked(review.checked(notice))
                    .on_change(cx.listener(move |this, checked: &bool, _, cx| {
                        this.workspace.set_notice(notice, *checked);
                        this.plan_status = None;
                        cx.notify();
                    })))
            });
            content = content
                 .child(panel(cx)
                    .child(section_title("安装服务"))
                    .child(Label::new(if self.broker_checking { "正在检测安装服务…" }
                        else { self.broker_status.map_or("尚未核验", CapabilityStatus::label) }))
                    .child(hint("只读本机系统总线；不启动服务、不请求管理员权限。安装、升级和卸载仍未授权。", cx))
                    .child(Button::new("refresh-broker-capabilities").label("重新检测")
                        .disabled(self.broker_checking)
                        .on_click(cx.listener(|this, _, _, cx| { this.refresh_broker(cx); cx.notify(); }))))
                 .child(panel(cx).child(section_title("操作范围"))
                    .child(operation_review)
                    .child(Label::new(selected.impact()))
                    .child(hint(selected.requirement(), cx))
                    .child(hint("可检查真实安装服务是否允许准备；非执行计划立即取消，不请求管理员权限。", cx))
                    .child(Button::new("review-package-plan").label("检查安装计划")
                        .disabled(!review.all_read() || self.broker_checking || self.plan_checking || self.plan_unresolved)
                        .on_click(cx.listener(|this, _, _, cx| {
                            this.review_package_plan(cx);
                            cx.notify();
                        })))
                    .child(Label::new(if self.plan_unresolved { "上次计划结果不确定；本次客户端不再重复请求。" }
                        else if self.plan_checking { "正在检查安装计划…" }
                        else { self.plan_status.map_or("尚未检查安装计划", ReviewStatus::label) })))
                 .child(panel(cx).child(section_title("安装前置条件 · 独立安全审核")).child(gates))
                .child(panel(cx).child(section_title("权限与安装限制（非授权）"))
                .child(notices)
                .child(Label::new(if review.all_read() {
                    "全部说明已阅；发行、Polkit、L3 门禁仍未批准，无法安装或启动 Agent。"
                } else {
                    "阅读说明不会启动 Agent，也不会向系统索取管理员权限。"
                })));
        }
        if page == Page::Diagnostics {
            content = content.child(self.render_diagnostics(cx));
        }
        if page == Page::About {
            if let Some(input) = self.ime_probe.as_ref() {
                content = content.child(panel(cx)
                    .child(section_title("中文输入法兼容性测试（仅合成文本）"))
                    .child(Label::new("请使用本机输入法组合并确认：中文输入测试。不要输入密码、地址或个人信息。"))
                    .child(Input::new(input).id("synthetic-ime-probe").aria_label("中文输入法合成测试").cleanable(true))
                    .child(Label::new("仅临时编辑状态；离开本页后重新进入为空，不写配置、不记录、不上传。")));
            }
        }
        if !page.locked_actions().is_empty() {
            content = content.child(Self::render_locked_actions(page, cx));
        }
        div().size_full().flex().text_size(px(14.))
            .bg(cx.theme().background).text_color(cx.theme().foreground)
            .child(nav)
            .child(div().flex_1().min_w_0().h_full().flex().flex_col()
                .child(div().id("workspace-content").flex_1().min_h_0().min_w_0()
                    .overflow_y_scroll().bg(cx.theme().muted.opacity(0.3))
                    .child(div().w_full().min_w_0().flex().justify_center()
                        .p(if compact { px(12.) } else { px(24.) }).child(content)))
                .child(div().flex_shrink_0().flex().flex_wrap().items_center().justify_between()
                    .gap_2().px_3().py_2().border_t_1().border_color(cx.theme().border)
                    .child(hint("非发行候选 · 安装与生产联网未授权", cx))
                    .child(hint("v0.1.0", cx))))
    }
}

fn main() {
    gpui_kit::application()
        .with_assets(candidate_assets::CandidateAssets)
        .run(|cx| {
            gpui_kit::init(cx);
            cx.bind_keys([KeyBinding::new("ctrl-q", Quit, None)]);
            cx.on_action(|_: &Quit, cx: &mut App| cx.quit());
            let options = WindowOptions {
                window_bounds: Some(WindowBounds::centered(None, size(px(1200.), px(800.)), cx)),
                icon: Some(candidate_assets::window_icon()),
                ..Default::default()
            };
            gpui_kit::open_window(options, cx, |window, cx| {
                window.set_window_title("Lanveriq Desktop - Offline Candidate");
                cx.new(|cx| Desktop::new(window, cx))
            })
            .expect("Failed to open offline candidate window");
        });
}
