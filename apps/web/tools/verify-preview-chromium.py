#!/usr/bin/env python3
"""NXT-14 automatic Chromium acceptance of the isolated Next.js B+C preview.

Runs against a production Next.js process on loopback with NO backend.
Does not accept credentials, load external websites, collect screenshots,
store browser traces or enable staged authentication/device APIs.
"""
import sys
import traceback
from urllib.parse import urlsplit

BASE = "http://127.0.0.1:3100"
DETAIL = "/devices/00000000-0000-7000-8000-000000000001"
ROUTES = {
    "/overview": "设备运行概览",
    "/monitoring": "监控中心",
    "/devices": "终端资产",
    DETAIL: "设备详情（未连接）",
    "/enrollment": "设备注册",
    "/alerts": "告警中心",
    "/policies": "策略管理",
    "/reports": "报表分析",
    "/settings": "系统设置",
    "/design-system": "设计系统",
    "/login": "管理员登录",
}
WIDTHS = (320, 390, 768, 1024, 1440)


class PreviewGateFailure(Exception):
    pass


def require(ok, label):
    if not ok:
        raise PreviewGateFailure(label)


def allows_preview_request(url):
    """Strict origin and path, no localhost API, WSS or arbitrary network."""
    try:
        url_parts = urlsplit(url)
        return (url_parts.scheme == "http"
                and url_parts.hostname == "127.0.0.1"
                and url_parts.port == 3100
                and url_parts.username is None and url_parts.password is None
                and not url_parts.path.startswith(("/api/", "/actuator/"))
                and not url_parts.path.startswith("//"))
    except ValueError:
        return False


def gate(context):
    blocked = []

    def restrict(route):
        if allows_preview_request(route.request.url):
            route.continue_()
        else:
            # No user-entered data; don't copy full URLs/headers into logs.
            blocked.append("unexpected_browser_request")
            route.abort()

    context.route("**/*", restrict)
    return blocked


def check_browser(page, blocked):
    page.on("websocket", lambda _: blocked.append("unexpected_websocket"))
    for route, heading in ROUTES.items():
        response = page.goto(BASE + route, wait_until="networkidle", timeout=25000)
        require(response is not None and response.status == 200,
                "route_status_" + route.replace("/", "_"))
        require(page.get_by_role("heading", name=heading, level=1).count() == 1,
                "missing_page_heading_" + route.replace("/", "_"))
        if route == "/login":
            require(page.get_by_role("status").filter(
                has_text="禁止输入真实账号或密码").count() == 1,
                "missing_login_synthetic_warning")
            for selector in ("#login-username", "#login-password"):
                require(page.locator(selector).is_disabled(),
                        "credentials_must_remain_disabled")
            require(page.get_by_role("button", name="安全登录（未启用）").is_disabled(),
                    "login_must_remain_disabled")
            require(page.locator("form").count() == 0, "login_form_must_not_submit")
        else:
            require(page.get_by_role("status").filter(
                has_text="独立预览 · 不含真实数据").count() >= 1,
                "missing_unconnected_notice")
        if route in ("/alerts", "/policies", "/reports"):
            require(page.get_by_text("未连接 · 不展示假数据").count() == 1,
                    "planned_module_must_stay_disconnected")
            require(page.locator("main input:not([disabled])").count() == 0,
                    "planned_module_must_not_enable_business_inputs")
        if route == "/design-system":
            require(page.get_by_text("#4D5FC9").count() == 1,
                    "design_token_palette_missing")
        require(not blocked, "blocked_network_request")
    require(page.context.cookies() == [], "preview_must_not_set_session_cookie")

    page.goto(BASE + "/overview", wait_until="networkidle")
    # NXT-13: check actual rendered editorial overview, not just source CSS.
    # Decorative artwork must never masquerade as network/device data.
    require(page.locator(".overview-hero").count() == 1,
            "designed_overview_hero_missing")
    require(page.locator(".overview-hero h1").inner_text() == "设备运行概览",
            "designed_hero_must_keep_accessible_page_heading")
    require(page.locator(".overview-hero .hero-artwork").count() == 0,
            "operational_overview_must_not_include_old_cartoon_illustration")
    require(page.locator(".lv-hero-guardrails").count() == 1,
            "operational_overview_must_show_real_preview_boundaries")
    require(page.locator(".bc-insight-grid > [data-slot='card']").count() == 3,
            "bc_dashboard_three_distinct_insight_panels")
    require(page.locator(".bc-empty-chart").get_attribute("aria-label") ==
            "暂无经过授权的设备活动趋势数据",
            "bc_activity_chart_must_not_invent_time_series")
    require(page.evaluate(
        "getComputedStyle(document.querySelector('.overview-hero')).color") ==
            "rgb(23, 34, 53)",
            "nxt21_editorial_light_hero_stylesheet_not_loaded")
    require(page.locator(".metric-card").count() == 4,
            "designed_overview_four_unknown_metrics")
    for metric in page.locator(".metric-card").all():
        require(metric.locator(".metric-placeholder").inner_text() == "—" and
                metric.locator(".metric-card-unconnected").inner_text() == "未连接",
                "visual_redesign_must_not_invent_device_metrics")
    require(page.locator(".skip-to-content[href='#main']").count() == 1,
            "missing_skip_to_main")
    page.keyboard.press("Tab")
    require(page.evaluate("document.activeElement?.classList.contains('skip-to-content')"),
            "keyboard_skip_link_not_first")
    page.keyboard.press("Enter")
    require(page.evaluate("document.activeElement?.id === 'main'"),
            "nxt19_skip_link_must_focus_main_landmark")
    # NXT-22: keyboard and pointer search over allowlisted pages only.
    search = page.get_by_role("button", name="打开工作空间搜索")
    require(search.is_enabled(), "workspace_navigation_search_disabled")
    page.keyboard.press("Control+k")
    palette = page.get_by_role("dialog", name="快速导航")
    require(palette.is_visible(), "keyboard_shortcut_did_not_open_palette")
    field = palette.get_by_role("searchbox", name="搜索工作空间页面")
    require(field.evaluate("(el) => document.activeElement === el"),
            "palette_search_field_not_focused")
    field.fill("/api/v1/devices")
    require(palette.locator('a[href^="/api/"]').count() == 0 and
            palette.get_by_text("没有匹配的页面。", exact=False).count() == 1,
            "palette_exposes_nonpreview_or_business_route")
    field.fill("策略")
    require(palette.locator('a[href="/policies"]').count() == 1 and
            palette.locator('a[href="/overview"]').count() == 0,
            "palette_local_filter_failed")
    page.keyboard.press("Escape")
    palette.wait_for(state="hidden", timeout=5000)
    search.click()
    palette = page.get_by_role("dialog", name="快速导航")
    require(palette.is_visible(), "header_search_did_not_open_palette")
    palette.get_by_role("searchbox", name="搜索工作空间页面").fill("告警")
    palette.locator('a[href="/alerts"]').click()
    page.wait_for_url(BASE + "/alerts", wait_until="domcontentloaded", timeout=15000)
    require(page.get_by_role("heading", name="告警中心", level=1).count() == 1,
            "palette_navigation_did_not_reach_allowlisted_page")
    palette.wait_for(state="hidden", timeout=5000)
    require(not blocked, "palette_must_not_contact_external_or_business_api")
    page.goto(BASE + "/overview", wait_until="networkidle")
    page.get_by_role("navigation", name="主导航").get_by_role(
        "link", name="终端资产").click()
    # Next.js App Router changes location asynchronously after a client-side
    # Link click. Chromium may return from click before navigation commits;
    # use Playwright's built-in navigation wait, never a fixed sleep.
    try:
        page.wait_for_url(BASE + "/devices", wait_until="domcontentloaded",
                          timeout=15000)
    except Exception:
        raise PreviewGateFailure("client_navigation_failed") from None
    require(page.url == BASE + "/devices", "client_navigation_failed")
    require(page.get_by_role("navigation", name="主导航").get_by_role(
        "link", name="终端资产").get_attribute("aria-current") == "page",
        "navigation_aria_current_missing")
    require(page.get_by_text("设备数据尚未连接").count() >= 1,
            "device_preview_must_be_unconnected")
    require(page.locator(".bc-assets-workspace-head").count() == 1,
            "nxt16_compact_assets_workspace_header_missing")
    require(page.locator(".bc-assets-art").count() == 0,
            "nxt16_routine_assets_must_not_have_promotional_art")
    require(page.get_by_role("textbox", name="搜索终端名称、系统或设备组").is_disabled(),
            "search_must_be_disabled_without_authorized_rows")
    require(page.get_by_role("combobox", name="筛选设备组").is_disabled(),
            "group_filter_must_be_disabled_without_authorized_rows")
    require(page.get_by_role("combobox", name="排序当前授权页").is_disabled(),
            "nxt19_sort_must_be_disabled_without_authorized_rows")
    require(page.locator(".directory-panel select").count() == 0,
            "nxt26_native_directory_select_must_be_removed")
    require(page.locator(".directory-panel .lv-select-trigger").count() == 2,
            "nxt26_base_ui_directory_select_triggers_missing")
    require(page.get_by_role("button", name="添加设备（未开放）").is_disabled(),
            "real_device_add_must_remain_disabled")

    # NXT-27: the same evidence vocabulary is rendered in monitoring and
    # device detail, without fabricating counts or polling protected APIs.
    page.goto(BASE + "/monitoring", wait_until="networkidle")
    require(page.locator(
        '.bc-activity-card .lv-evidence-notice[data-evidence-status="unconnected"]'
    ).count() == 1, "nxt27_monitoring_evidence_missing")
    require(page.locator(".placeholder-stack .lv-evidence-value").count() == 3,
            "nxt27_monitoring_inventory_values_not_shared")
    require(page.get_by_text("未连接数据源").count() == 1,
            "nxt27_monitoring_must_not_fabricate_trend")
    require(not blocked, "nxt27_monitoring_unexpected_network")

    page.goto(BASE + DETAIL, wait_until="networkidle")
    require(page.locator(
        '.detail-summary-item .lv-evidence-value[data-evidence-status="unconnected"]'
    ).count() == 3, "nxt27_detail_summary_values_not_shared")
    require(page.locator(
        '.detail-tab-content .lv-evidence-notice[data-evidence-status="unconnected"]'
    ).count() == 1, "nxt27_hardware_evidence_missing")
    hardware = page.get_by_role("tab", name="硬件")
    require(hardware.get_attribute("aria-selected") == "true",
            "initial_hardware_tab")
    hardware.focus()
    page.keyboard.press("ArrowRight")
    network = page.get_by_role("tab", name="网络")
    require(network.get_attribute("aria-selected") == "true",
            "keyboard_tab_navigation")
    require(network.evaluate("(el) => document.activeElement === el"),
            "keyboard_tab_focus")
    require(page.get_by_role("tabpanel").get_by_text("网络信息受限").count() == 1,
            "network_tab_confidentiality_message")
    require(page.get_by_role("tabpanel").locator(
        '.lv-evidence-notice[data-evidence-status="restricted"]'
    ).count() == 1, "nxt27_network_must_be_marked_restricted")
    page.get_by_role("tab", name="健康").click()
    require(page.get_by_role("tabpanel").locator(
        '.lv-evidence-notice[data-evidence-status="unverified"]'
    ).count() == 1, "nxt27_health_must_not_infer_online_or_offline")
    require(page.get_by_role("button", name="撤销证书").is_disabled(),
            "revoke_action_must_be_disabled")
    require(page.get_by_role("button", name="申请刷新资产").is_disabled(),
            "refresh_action_must_be_disabled")
    require(not blocked, "blocked_network_request")
    require(page.context.cookies() == [], "unexpected_browser_cookie")


def check_viewports(browser):
    for width in WIDTHS:
        context = browser.new_context(
            viewport={"width": width, "height": 840},
            reduced_motion="reduce", service_workers="block",
            accept_downloads=False,
        )
        try:
            blocked = gate(context)
            page = context.new_page()
            page.on("websocket", lambda _: blocked.append("unexpected_websocket"))
            for route in ("/overview", "/devices", "/login"):
                response = page.goto(BASE + route, wait_until="networkidle", timeout=25000)
                require(response is not None and response.status == 200,
                        "viewport_route_http_failure")
                require(page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth + 2"),
                    "horizontal_page_overflow_at_" + str(width))
                if route == "/login":
                    require(page.locator(".bc-login-screen").evaluate(
                        "(el) => getComputedStyle(el).backgroundColor") == "rgb(245, 247, 250)",
                        "web_ui_01_login_canvas_mismatch")
                    require(page.locator(".bc-login-frame").evaluate(
                        "(el) => getComputedStyle(el).borderTopLeftRadius") == "12px",
                        "web_ui_01_login_panel_radius_mismatch")
                    require(page.locator("#login-username").is_disabled()
                            and page.locator("#login-password").is_disabled(),
                            "web_ui_01_preview_login_must_remain_disabled")
                    require(page.locator("#login-username").bounding_box()["height"] >= 44,
                            "web_ui_01_login_input_too_small")
                if route == "/overview":
                    # Browser-native scrollbar is visually absent, but the
                    # viewport must remain scrollable by wheel and keyboard.
                    require(page.evaluate(
                        "getComputedStyle(document.documentElement).scrollbarWidth") ==
                            "none", "native_viewport_scrollbar_visible_at_" + str(width))
                    if width == 1440:
                        require(page.evaluate(
                            "document.documentElement.scrollHeight > window.innerHeight + 100"),
                            "overview_no_vertical_content_for_scroll_regression")
                        page.evaluate("window.scrollTo(0, 0)")
                        # NXT-28: the sidebar now owns its own wheel scroll.
                        # Put the pointer over content before asserting page scroll.
                        page.mouse.move(900, 250)
                        page.mouse.wheel(0, 650)
                        page.wait_for_function("window.scrollY > 0", timeout=4000)
                        page.evaluate("window.scrollTo(0, 0)")
                    hero = page.locator(".overview-hero")
                    require(hero.is_visible() and
                            hero.bounding_box()["width"] <= width + 1,
                            "designed_hero_exceeds_viewport_at_" + str(width))
                    require(page.locator(".overview-hero h1").is_visible(),
                            "designed_heading_hidden_at_" + str(width))
                    require(page.evaluate(
                        "getComputedStyle(document.documentElement).getPropertyValue('--background').trim()") ==
                            "#f5f7fa", "nxt20_canonical_operations_theme_token_missing")
                    if width in (320, 390):
                        columns = page.locator(".bc-overview .metric-grid").evaluate(
                            "(el) => getComputedStyle(el).gridTemplateColumns.trim().split(/\\s+/).length")
                        require(columns == (1 if width == 320 else 2),
                                "nxt18_mobile_metric_density_at_" + str(width))
                if route == "/devices":
                    header = page.locator(".bc-assets-workspace-head")
                    require(header.is_visible() and header.bounding_box()["width"] <= width + 1,
                            "nxt16_assets_header_overflows_" + str(width))
                    if width <= 390:
                        search_width = page.locator(".directory-search").bounding_box()["width"]
                        group_width = page.locator(".directory-select .lv-select-trigger").bounding_box()["width"]
                        require(group_width + 14 >= search_width,
                                "nxt18_mobile_group_selector_not_full_width")
                    if width >= 1024:
                        directory = page.locator(".directory-panel")
                        require(directory.bounding_box()["y"] < 750,
                                "nxt16_device_table_must_be_visible_above_fold")
                require(page.evaluate(
                    "matchMedia('(prefers-reduced-motion: reduce)').matches"),
                    "reduced_motion_not_applied")
            if width <= 750:
                page.goto(BASE + "/overview", wait_until="networkidle")
                # The search trigger must also be reachable on narrow screens.
                command_button = page.get_by_role("button", name="打开工作空间搜索")
                require(command_button.is_visible() and
                        command_button.bounding_box()["width"] >= 44,
                        "mobile_palette_trigger_hidden_or_too_small")
                command_button.click()
                command = page.get_by_role("dialog", name="快速导航")
                require(command.is_visible(), "mobile_palette_failed_to_open")
                command.get_by_role("searchbox", name="搜索工作空间页面").fill("监控")
                require(command.locator('a[href="/monitoring"]').count() == 1,
                        "mobile_palette_filter_failed")
                page.keyboard.press("Escape")
                command.wait_for(state="hidden", timeout=5000)
                menu = page.get_by_role("button", name="打开导航")
                require(menu.is_visible(), "base_ui_mobile_trigger_missing")
                require(menu.bounding_box()["width"] >= 44 and
                        menu.bounding_box()["height"] >= 44,
                        "nxt18_mobile_menu_touch_target_below_44px")
                require(page.locator(".bc-mobile-sheet").count() == 0,
                        "mobile_dialog_must_start_unmounted")
                menu.click()
                drawer = page.get_by_role("dialog", name="Lanveriq 移动端主导航")
                require(drawer.is_visible() and
                        drawer.locator(".navigation").count() == 1,
                        "base_ui_dialog_did_not_open")
                close = drawer.get_by_role("button", name="关闭导航")
                require(close.bounding_box()["width"] >= 44 and
                        close.bounding_box()["height"] >= 44,
                        "nxt19_mobile_dialog_close_touch_target_too_small")
                require(drawer.evaluate("(el) => el.contains(document.activeElement)"),
                        "base_ui_dialog_must_capture_keyboard_focus")
                page.keyboard.press("Escape")
                drawer.wait_for(state="hidden", timeout=5000)
                require(menu.evaluate("(el) => document.activeElement === el"),
                        "base_ui_dialog_escape_must_restore_trigger_focus")
                menu.click()
                drawer = page.get_by_role("dialog", name="Lanveriq 移动端主导航")
                require(drawer.is_visible(), "base_ui_dialog_failed_to_reopen")
                alert_link = drawer.get_by_role("navigation", name="主导航").locator(
                    'a[href="/alerts"]')
                require(alert_link.is_visible(), "base_ui_mobile_planned_navigation_missing")
                alert_link.click()
                page.wait_for_url(BASE + "/alerts", wait_until="domcontentloaded",
                                  timeout=15000)
                require(page.get_by_role("heading", name="告警中心", level=1).count() == 1,
                        "base_ui_mobile_client_navigation_failed")
                drawer.wait_for(state="hidden", timeout=5000)
                require(page.evaluate(
                    "document.documentElement.scrollWidth <= window.innerWidth + 2"),
                    "base_ui_mobile_drawer_causes_horizontal_overflow")
            require(not blocked, "viewport_unexpected_network")
            require(context.cookies() == [], "viewport_unexpected_cookie")
        finally:
            context.close()


def check_compact_navigation(browser):
    """NXT-28: low-height desktop and mobile navigation must remain reachable."""
    for width in (1024, 390):
        height = 520
        context = browser.new_context(
            viewport={"width": width, "height": height},
            reduced_motion="reduce", service_workers="block",
            accept_downloads=False,
        )
        try:
            blocked = gate(context)
            page = context.new_page()
            page.on("websocket", lambda _: blocked.append("unexpected_websocket"))
            response = page.goto(BASE + "/overview", wait_until="networkidle", timeout=25000)
            require(response is not None and response.status == 200,
                    "nxt28_compact_route_http_failure")
            if width == 1024:
                scroller = page.locator(".bc-console .sidebar")
                require(scroller.is_visible(), "nxt28_desktop_sidebar_missing")
                require(scroller.evaluate(
                    "(el) => getComputedStyle(el).overflowY === 'auto' "
                    "&& el.scrollHeight > el.clientHeight"),
                    "nxt28_short_desktop_sidebar_must_scroll")
                scroller.evaluate("(el) => { el.scrollTop = el.scrollHeight; }")
                require(scroller.evaluate("(el) => el.scrollTop > 0"),
                        "nxt28_short_desktop_last_link_unreachable")
                require(scroller.locator('a[href="/design-system"]').bounding_box()["y"]
                        < height, "nxt28_short_desktop_last_link_clipped")
                require(scroller.evaluate(
                    "(el) => getComputedStyle(el).scrollbarWidth === 'none'"),
                    "nxt28_desktop_native_scrollbar_visible")
            else:
                menu = page.get_by_role("button", name="打开导航")
                menu.click()
                drawer = page.get_by_role("dialog", name="Lanveriq 移动端主导航")
                require(drawer.is_visible(), "nxt28_short_mobile_drawer_missing")
                require(drawer.evaluate(
                    "(el) => getComputedStyle(el).overflowY === 'auto' "
                    "&& el.scrollHeight > el.clientHeight"),
                    "nxt28_short_mobile_drawer_must_scroll")
                require(drawer.evaluate(
                    "(el) => getComputedStyle(el).scrollbarWidth === 'none'"),
                    "nxt28_mobile_native_scrollbar_visible")
                require(drawer.locator(".nav-item.selected").evaluate(
                    "(el) => getComputedStyle(el).backgroundColor") ==
                        "rgb(23, 34, 53)", "nxt28_mobile_theme_mismatch")
                drawer.evaluate("(el) => { el.scrollTop = el.scrollHeight; }")
                require(drawer.evaluate("(el) => el.scrollTop > 0"),
                        "nxt28_short_mobile_last_link_unreachable")
                require(drawer.locator('a[href="/design-system"]').bounding_box()["y"]
                        < height, "nxt28_short_mobile_last_link_clipped")
                page.keyboard.press("Escape")
                drawer.wait_for(state="hidden", timeout=5000)
                require(menu.evaluate("(el) => document.activeElement === el"),
                        "nxt28_short_mobile_escape_focus_not_restored")
            require(not blocked, "nxt28_compact_unexpected_network")
            require(context.cookies() == [], "nxt28_compact_unexpected_cookie")
        finally:
            context.close()


def main():
    require(len(sys.argv) == 1, "unexpected_args")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, args=["--no-proxy-server"])
        try:
            context = browser.new_context(service_workers="block", accept_downloads=False)
            try:
                blocked = gate(context)
                check_browser(context.new_page(), blocked)
            finally:
                context.close()
            check_viewports(browser)
            check_compact_navigation(browser)
            print("NXT-14 CHROMIUM PASS: 11 real Next.js routes, no API/WSS/external "
                  "network or cookie, disabled login/operations, keyboard tabs/mobile drawer/focus, "
                  "320-1440px, 520px-high navigation and reduced motion.")
            print("NOT PROVEN: screen reader/manual visual parity, Caddy HTTPS, Spring "
                  "login/CSRF/RBAC, PostgreSQL browser sessions or real device operations.")
        finally:
            browser.close()


if __name__ == "__main__":
    try:
        main()
    except PreviewGateFailure as exc:
        print("FAIL: NXT-02 isolated Chromium gate: " + str(exc), file=sys.stderr)
        raise SystemExit(1) from None
    except Exception as exc:
        # Only a local function/line and error class: do not emit URLs,
        # browser headers, cookies, credentials or potentially private values.
        frames = [frame for frame in traceback.extract_tb(exc.__traceback__)
                  if frame.filename.endswith("verify-preview-chromium.py")]
        origin = (f"{frames[-1].name}:{frames[-1].lineno}"
                  if frames else "outside_browser_script")
        print("FAIL: NXT-02 isolated Chromium browser exception "
              f"({type(exc).__name__} at {origin})", file=sys.stderr)
        raise SystemExit(1) from None
