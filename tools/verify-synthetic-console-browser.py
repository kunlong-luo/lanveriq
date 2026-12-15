#!/usr/bin/env python3
"""MANUAL ONLY: actual Chromium network stack against disposable Caddy/Tomcat/PG18.

Invoked AFTER the curl-based Console acceptance, with a throwaway synthetic
administrator and independently trusted disposable Caddy root CA. No Next.js
runtime, device/Agent collection, screenshot, trace, password log or fake API.
The generated password arrives exclusively over inherited FD 3.
"""
import os
import re
import sys
import subprocess
from pathlib import Path
from urllib.parse import urlparse, urlsplit, parse_qs

CONSOLE = "https://console.lanveriq.internal"
PROBE = CONSOLE + "/__synthetic_browser_probe"
COOKIE = "__Host-lanveriq-session"
# Only intercept URLs OUTSIDE the exact disposable Console HTTPS origin.
# Routing even an allowed request can hide Chromium network-stack-owned
# Sec-Fetch-* headers from Playwright request.all_headers(). The allowed
# requests must reach the network stack without Playwright interception.
DISALLOWED_NETWORK_URL = re.compile(
    r"^(?!https://console\.lanveriq\.internal(?::443)?(?:/(?!/)|$)[^#]*$).+"
)
FETCH_SCRIPT = r"""async ({path, method, form, csrfToken}) => {
  const headers = {};
  if (form !== null) headers['Content-Type'] = 'application/x-www-form-urlencoded';
  if (csrfToken !== null) headers['X-CSRF-TOKEN'] = csrfToken;
  const response = await fetch(path, {
    method, headers, body: form === null ? undefined : new URLSearchParams(form),
    credentials: 'same-origin', mode: 'same-origin', cache: 'no-store',
    redirect: 'error', referrerPolicy: 'no-referrer'
  });
  const contentType = response.headers.get('content-type') || '';
  let json = null;
  if (contentType.toLowerCase().includes('application/json')) {
    try { json = await response.json(); } catch { /* malformed is rejection */ }
  }
  return { status: response.status,
           cacheControl: response.headers.get('cache-control') || '',
           contentType, json };
}"""


class BrowserGateFailure(Exception):
    pass


def require(condition, label):
    if not condition:
        raise BrowserGateFailure(label)


def strict_json(result, expected_status, label):
    require(result["status"] == expected_status, label + "_status")
    require("application/json" in result["contentType"].lower(), label + "_content_type")
    # Require an actual Cache-Control directive, not an arbitrary substring.
    require(any(directive.strip().lower() == "no-store"
                for directive in result["cacheControl"].split(",")),
            label + "_cache_control")
    require(isinstance(result["json"], dict), label + "_json")
    return result["json"]


def strict_anonymous_401(result, label):
    """Require a direct uncached anonymous 401, never an HTML redirect/error."""
    require(result["status"] == 401, label + "_status")
    directives = result["cacheControl"].lower().split(",")
    require(any(value.strip() == "no-store" for value in directives),
            label + "_cache_control")
    require("text/html" not in result["contentType"].lower(),
            label + "_no_html_error")
    require(result["json"] is None, label + "_no_identity_json")


def require_csrf(value, label):
    require(isinstance(value, str) and 8 <= len(value) <= 4096, label)


def is_synthetic_console_url(url):
    """Allow the isolated Console HTTPS origin only; never browse external apps.

    The test is deliberately more restrictive than the real Caddy config.
    It accepts only the fixed synthetic host and default HTTPS port,
    including the in-browser auth/CSRF requests and throwaway probe HTML.
    """
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https"
                and parts.hostname == "console.lanveriq.internal"
                and parts.port in (None, 443)
                and parts.username is None and parts.password is None
                and not parts.path.startswith("//")
                and not parts.fragment)
    except ValueError:
        return False


def require_browser_post_metadata(observed_posts):
    """Fail closed with a fixed non-secret diagnostic for each POST boundary.

    The observed booleans are computed from actual Chromium request headers.
    Do not print raw request headers, URLs, payloads or session identifiers.
    Differentiating count vs Origin vs Fetch-Site is crucial to fixing the
    real Chromium failure without weakening the server/browser policy.
    """
    require(len(observed_posts) == 4,
            "real_browser_origin_fetch_metadata_post_count")
    for index, (valid_origin, valid_fetch_site) in enumerate(observed_posts, 1):
        require(valid_origin is True,
                "real_browser_origin_fetch_metadata_origin_post_" + str(index))
        require(valid_fetch_site is True,
                "real_browser_origin_fetch_metadata_fetch_site_post_" + str(index))


def browser_post_metadata(request):
    """Inspect real Chromium-generated Origin/Fetch-Site without logging data."""
    headers = request.all_headers()
    return (headers.get("origin") == CONSOLE,
            headers.get("sec-fetch-site") == "same-origin")


class ChromiumWirePostMetadata:
    """Capture only fixed booleans from Chromium's final wire-header events.

    Playwright routes can hide network-stack Sec-Fetch-* in Request.all_headers().
    CDP Network.requestWillBeSentExtraInfo reports final outgoing headers.
    Request identifiers let us match these to actual login/logout POSTs even
    when ExtraInfo arrives before its corresponding request event. Never keep
    cookies, credentials, token values, raw headers, or request body data.
    """

    def __init__(self):
        self.post_ids = []
        self.metadata_by_id = {}

    def on_request(self, event):
        request = event.get("request") or {}
        if (request.get("method") == "POST"
                and request.get("url") in (
                    CONSOLE + "/api/v1/auth/login",
                    CONSOLE + "/api/v1/auth/logout",
                )):
            self.post_ids.append(event.get("requestId"))

    def on_extra_info(self, event):
        request_id = event.get("requestId")
        if not isinstance(request_id, str):
            return
        headers = event.get("headers") or {}
        origin_values = []
        fetch_site_values = []
        for key, value in headers.items():
            name = key.lower()
            if name == "origin":
                origin_values.append(value)
            elif name == "sec-fetch-site":
                fetch_site_values.append(value)
        self.metadata_by_id[request_id] = (
            origin_values == [CONSOLE],
            fetch_site_values == ["same-origin"],
        )

    def checked_posts(self, expected_count=4):
        require(len(self.post_ids) == expected_count,
                "real_browser_origin_fetch_metadata_cdp_post_count")
        checked = []
        for index, request_id in enumerate(self.post_ids, 1):
            require(request_id in self.metadata_by_id,
                    "real_browser_origin_fetch_metadata_wire_headers_post_" + str(index))
            checked.append(self.metadata_by_id[request_id])
        return checked


def verify_nextjs_same_origin(context):
    """Read-only genuine Chromium probe of Caddy-hosted, unconnected Next.js.

    No credentials are entered, and the Next.js app must issue zero API
    requests itself. The separate synthetic browser security probe owns all
    explicit authentication HTTP requests after these inert page checks.
    """
    page = context.new_page()
    attempted_api = []
    attempted_websocket = []
    def inspect(request):
        if urlsplit(request.url).path.startswith(("/api/", "/actuator/")):
            attempted_api.append("unapproved_frontend_api")
    page.on("request", inspect)
    page.on("websocket", lambda _: attempted_websocket.append("unexpected_nextjs_websocket"))
    try:
        for path, heading in (
            ("/overview", "设备运行概览"),
            ("/devices", "终端资产"),
            ("/monitoring", "监控中心"),
            ("/login", "管理员登录"),
        ):
            response = page.goto(CONSOLE + path, wait_until="networkidle",
                                 timeout=20000)
            require(response is not None and response.status == 200,
                    "same_origin_nextjs_status")
            require(page.get_by_role("heading", name=heading, level=1).count() == 1,
                    "same_origin_nextjs_heading")
        require(page.locator("#login-username").is_disabled(),
                "same_origin_login_username_must_remain_disabled")
        require(page.locator("#login-password").is_disabled(),
                "same_origin_login_password_must_remain_disabled")
        require(page.get_by_role("button", name="安全登录（未启用）").is_disabled(),
                "same_origin_login_submit_must_remain_disabled")
        require(page.locator("form").count() == 0,
                "same_origin_nextjs_must_not_submit_credentials")
        require(not attempted_api, "same_origin_nextjs_must_not_request_business_api")
        require(not attempted_websocket, "same_origin_nextjs_must_not_open_websocket")
        require(context.cookies([CONSOLE]) == [],
                "same_origin_nextjs_must_not_create_session")
        # Next App Router needs its client runtime hydrated before Link
        # interaction; SSR DOMContentLoaded by itself is not sufficient.
        page.goto(CONSOLE + "/overview", wait_until="networkidle", timeout=20000)
        page.get_by_role("navigation", name="主导航").get_by_role(
            "link", name="终端资产").click()
        page.wait_for_url(CONSOLE + "/devices", wait_until="domcontentloaded",
                          timeout=15000)
        require(page.url == CONSOLE + "/devices",
                "same_origin_nextjs_client_navigation")
        require(not attempted_api, "same_origin_nextjs_navigation_must_not_request_api")
        require(not attempted_websocket, "same_origin_nextjs_navigation_must_not_open_websocket")
    finally:
        page.close()


def verify_nextjs_synthetic_auth_ui(context, password):
    """Use a real Next.js CLIENT page to exercise staged login/empty reads.

    This page exists ONLY in a manually opted-in disposable Next.js build.
    It cannot appear in the ordinary login preview or production artifact.
    Credentials come only from the isolated runner's inherited FD3 and are
    never logged. This does NOT test a nonempty two-admin browser fixture.
    """
    page = context.new_page()
    wire = ChromiumWirePostMetadata()
    cdp = context.new_cdp_session(page)
    cdp.on("Network.requestWillBeSent", wire.on_request)
    cdp.on("Network.requestWillBeSentExtraInfo", wire.on_extra_info)
    cdp.send("Network.enable")
    websocket_attempts = []
    page.on("websocket", lambda _: websocket_attempts.append("unexpected_synthetic_websocket"))
    try:
        response = page.goto(CONSOLE + "/synthetic-auth-probe",
                             wait_until="networkidle", timeout=25000)
        require(response is not None and response.status == 200,
                "synthetic_nextjs_auth_page_status")
        require(page.get_by_role("heading", name="合成登录浏览器联调").count() == 1,
                "synthetic_nextjs_auth_page_heading")
        require(page.locator("#synthetic-auth-state").get_attribute("data-state") == "idle",
                "synthetic_nextjs_auth_initial_state")
        page.locator("#synthetic-auth-user").fill("synthetic-owner")
        page.locator("#synthetic-auth-password").fill(password)
        page.get_by_role("button", name="合成登录并读取").click()
        page.locator("#synthetic-auth-state[data-state='authenticated-empty']").wait_for(
            state="visible", timeout=25000)
        require(page.locator("#synthetic-auth-password").input_value() == "",
                "synthetic_nextjs_auth_password_not_cleared")
        require(page.locator("#synthetic-auth-user").input_value() == "",
                "synthetic_nextjs_auth_user_not_cleared")
        page.get_by_role("button", name="合成登出并复核").click()
        page.locator("#synthetic-auth-state[data-state='signed-out-confirmed']").wait_for(
            state="visible", timeout=25000)
        page.wait_for_load_state("networkidle")
        # Two additional form POSTs belong to the mounted synthetic client.
        # As with the baseline browser gate, use final CDP wire headers.
        for index, (origin_ok, fetch_site_ok) in enumerate(
                wire.checked_posts(expected_count=2), 1):
            require(origin_ok, "synthetic_nextjs_auth_wire_origin_" + str(index))
            require(fetch_site_ok, "synthetic_nextjs_auth_wire_fetch_site_" + str(index))
        require(not websocket_attempts, "synthetic_nextjs_auth_no_websocket")
    finally:
        page.close()


def private_synthetic_pg_sql(db_container, sql):
    """Execute fixed test SQL in the isolated PG18 container; NEVER log SQL,
    hashes, database output or process diagnostics. No external DB URI allowed.
    """
    require(re.fullmatch(r"[a-f0-9]{12,64}", db_container) is not None,
            "multi_admin_disposable_pg_container_required")
    completed = subprocess.run(
        ["docker", "exec", "-i", db_container, "psql",
         "-X", "-q", "-v", "ON_ERROR_STOP=1", "-U", "lanveriq", "-d", "lanveriq"],
        input=sql, text=True, capture_output=True, timeout=20, check=False,
    )
    require(completed.returncode == 0, "multi_admin_synthetic_pg_mutation_failed")


# NXT-11: public immutable Next.js assets must remain identity-neutral at the
# REAL Caddy HTTPS edge, not just at the private Next.js loopback listener.
# This executes inside Chromium after normal browser TLS and cookie policy.
PUBLIC_STATIC_FETCH_SCRIPT = r"""async (assetPath) => {
  const response = await fetch(assetPath, {
    method:'GET', credentials:'same-origin', mode:'same-origin',
    cache:'no-store', redirect:'error', referrerPolicy:'no-referrer'
  });
  const content = await response.arrayBuffer();
  const validSize = content.byteLength > 0 && content.byteLength <= 2 * 1024 * 1024;
  const digest = validSize
    ? Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', content)),
                 b => b.toString(16).padStart(2, '0')).join('')
    : '';
  return {
    status:response.status,
    mime:response.headers.get('content-type') || '',
    cache:response.headers.get('cache-control') || '',
    nosniff:response.headers.get('x-content-type-options') || '',
    digest,
    bytes:content.byteLength
  };
}"""


def canonical_public_static_path(source):
    """Reject cross-origin, query-bearing, traversal and non-JS asset selectors."""
    require(isinstance(source, str), "edge_static_script_source_missing")
    url = urlsplit(source)
    require(url.scheme in ("", "https") and
            url.netloc in ("", "console.lanveriq.internal",
                           "console.lanveriq.internal:443") and
            not url.username and not url.password and
            not url.query and not url.fragment,
            "edge_static_script_source_origin")
    require(bool(re.fullmatch(r"/_next/static/[a-zA-Z0-9_./-]+\.js", url.path)) and
            ".." not in url.path.split("/"),
            "edge_static_script_source_path")
    return url.path


def strict_public_static_asset(result, label):
    """Only SHA-256 and fixed response metadata cross the browser test boundary."""
    require(isinstance(result, dict), label + "_metadata")
    require(result.get("status") == 200, label + "_http_200")
    require("javascript" in str(result.get("mime", "")).lower(),
            label + "_javascript_mime")
    cache = {value.strip().lower() for value in
             str(result.get("cache", "")).split(",")}
    require("public" in cache and "immutable" in cache and
            "no-store" not in cache, label + "_immutable_cache")
    require(str(result.get("nosniff", "")).lower() == "nosniff",
            label + "_no_content_sniffing")
    require(isinstance(result.get("bytes"), int) and
            0 < result["bytes"] <= 2 * 1024 * 1024,
            label + "_bounded_content")
    require(isinstance(result.get("digest"), str) and
            re.fullmatch(r"[0-9a-f]{64}", result["digest"]) is not None,
            label + "_sha256_digest")
    return result


def verify_nextjs_synthetic_multi_admin(browser, password, db_container):
    """Independent real Chromium contexts + real disposable PG18/JPA/Servlet.

    First owner/empty-read browser gate must already have passed. All data
    seeded here belongs exclusively to the disposable Testcontainers-style
    manually launched PG18 database. No production account provisioning.
    """
    sql_path = Path(__file__).resolve().parents[1] / "apps/server/tools/seed-synthetic-multi-admin.sql"
    require(sql_path.is_file(), "multi_admin_fixture_sql_missing")
    private_synthetic_pg_sql(db_container, sql_path.read_text(encoding="utf-8"))
    contexts = []
    blocked = []
    stage = "context_setup"
    try:
        pages = []
        wires = []
        for _ in range(2):
            context = browser.new_context(
                ignore_https_errors=False,
                accept_downloads=False, service_workers="block",
            )
            contexts.append(context)
            def restrict(route):
                blocked.append("multi_admin_forbidden_external_origin")
                route.abort()
            context.route(DISALLOWED_NETWORK_URL, restrict)
            page = context.new_page()
            page.on("websocket", lambda _: blocked.append("multi_admin_forbidden_websocket"))
            wire = ChromiumWirePostMetadata()
            cdp = context.new_cdp_session(page)
            cdp.on("Network.requestWillBeSent", wire.on_request)
            cdp.on("Network.requestWillBeSentExtraInfo", wire.on_extra_info)
            cdp.send("Network.enable")
            response = page.goto(CONSOLE + "/synthetic-multi-admin-probe",
                                 wait_until="networkidle", timeout=25000)
            require(response is not None and response.status == 200,
                    "multi_admin_nextjs_page_status")
            require(page.get_by_role("heading", name="双管理员合成隔离测试").count() == 1,
                    "multi_admin_nextjs_heading")
            require(page.locator("#multi-admin-state").get_attribute("data-state") == "idle",
                    "multi_admin_no_implicit_auth")
            pages.append(page)
            wires.append(wire)

        page_a, page_b = pages

        # Select one actual Next.js browser chunk from the delivered page.
        # No arbitrary path from HTTP data is trusted; only a canonical
        # same-origin /_next/static/*.js URL may cross this boundary.
        stage = "nxt11_edge_static_anonymous"
        asset_src = page_a.locator(
            "script[src*='/_next/static/']").first.get_attribute("src")
        asset_path = canonical_public_static_path(asset_src)

        def edge_public_static(page, label):
            return strict_public_static_asset(
                page.evaluate(PUBLIC_STATIC_FETCH_SCRIPT, asset_path), label)

        anonymous_asset = edge_public_static(page_a, "edge_static_anonymous_a")
        require(edge_public_static(page_b, "edge_static_anonymous_b") ==
                anonymous_asset, "edge_static_anonymous_context_consistency")

        def login(page, name, expected_labels, total):
            page.locator("#multi-admin-user").fill(name)
            page.locator("#multi-admin-secret").fill(password)
            page.get_by_role("button", name="测试登录并读取").click()
            try:
                page.locator("#multi-admin-state[data-state='ready']").wait_for(
                    state="visible", timeout=25000)
            except Exception:
                # Only a small fixed UI-state enum is published; never
                # Playwright's exception (may contain request/password data).
                observed = "missing"
                try:
                    candidate = page.locator("#multi-admin-state").get_attribute(
                        "data-state", timeout=1000)
                    if candidate in ("idle", "working", "ready",
                                     "signed-out", "scope-empty", "revoked", "denied"):
                        observed = candidate
                except Exception:
                    pass
                label = "synthetic_a" if name == "synthetic-browser-a" else "synthetic_b"
                raise BrowserGateFailure(
                    "multi_admin_" + label + "_login_state_" + observed) from None
            require(page.locator("#multi-admin-state").get_attribute("data-principal") == name,
                    "multi_admin_principal")
            require(page.locator("#multi-admin-state").get_attribute("data-cache-count") == "1",
                    "multi_admin_exactly_one_scoped_cache")
            require(page.locator("#multi-admin-overview").get_attribute("data-total") == str(total),
                    "multi_admin_overview_total")
            actual_labels = page.locator("#multi-admin-device-list li").all_text_contents()
            # PostgreSQL orders by UUIDv7, not by display label. Verify exact
            # membership and uniqueness regardless of allocation order.
            require(len(actual_labels) == len(expected_labels) and
                    len(set(actual_labels)) == len(actual_labels) and
                    sorted(actual_labels) == sorted(expected_labels),
                    "multi_admin_scope_rows")
            require(page.locator("#multi-admin-secret").input_value() == "",
                    "multi_admin_password_field_cleared")

        stage = "login_a"
        login(page_a, "synthetic-browser-a",
              ["SyntheticBrowserA-1", "SyntheticBrowserA-2"], 2)
        stage = "login_b"
        login(page_b, "synthetic-browser-b", ["SyntheticBrowserB-1"], 1)
        first_cookie = session_cookie(contexts[0])
        second_cookie = session_cookie(contexts[1])
        require(first_cookie != second_cookie, "multi_admin_isolated_session_cookies")
        # The public Caddy asset must not be personalized, revalidated via
        # Spring, or change either administrator's HttpOnly session cookie.
        stage = "nxt11_edge_static_two_authenticated_admins"
        require(edge_public_static(page_a, "edge_static_logged_in_a") ==
                anonymous_asset, "edge_static_a_must_equal_anonymous")
        require(edge_public_static(page_b, "edge_static_logged_in_b") ==
                anonymous_asset, "edge_static_b_must_equal_anonymous")
        require(session_cookie(contexts[0]) == first_cookie and
                session_cookie(contexts[1]) == second_cookie,
                "edge_static_must_not_rotate_administrator_session")

        first_device = page_a.locator("#multi-admin-device-list li").first.get_attribute(
            "data-device-id")
        require(isinstance(first_device, str) and
                re.fullmatch(r"[0-9a-f-]{36}", first_device) is not None,
                "multi_admin_device_id")
        stage = "cross_group_404"
        page_b.locator("#multi-other-device").fill(first_device)
        page_b.get_by_role("button", name="检查跨组详情").click()
        page_b.locator("#multi-admin-detail[data-state='not_found']").wait_for(
            state="visible", timeout=12000)

        # Switching A -> B in the SAME browser context must erase A's TanStack
        # Query rows before B can see its own scope. Context B remains logged
        # in independently with a different session cookie.
        stage = "same_context_logout"
        page_a.get_by_role("button", name="测试登出").click()
        page_a.locator("#multi-admin-state[data-state='signed-out']").wait_for(
            state="visible", timeout=18000)
        require(page_a.locator("#multi-admin-device-list li").count() == 0,
                "multi_admin_logout_rows_not_cleared")
        require(page_a.locator("#multi-admin-state").get_attribute("data-cache-count") == "0",
                "multi_admin_logout_cache_not_cleared")
        stage = "nxt11_edge_static_after_logout"
        require(edge_public_static(page_a, "edge_static_logged_out") ==
                anonymous_asset, "edge_static_logout_must_equal_anonymous")
        require(session_cookie(contexts[1]) == second_cookie,
                "edge_static_logout_must_not_change_other_session")

        stage = "same_context_login_b"
        login(page_a, "synthetic-browser-b", ["SyntheticBrowserB-1"], 1)
        require(session_cookie(contexts[0]) != second_cookie,
                "multi_admin_new_cookie_must_not_equal_other_context")

        # NXT-06-A product-shaped Console candidate: this is the ACTUAL
        # read-only device/overview presentation proposed for future runtime,
        # not another bare diagnostic page. It is mounted only in the
        # ephemeral fourth-gated CI build; normal /login stays disabled.
        stage = "candidate_console_setup"
        candidate_context = browser.new_context(
            ignore_https_errors=False, accept_downloads=False,
            service_workers="block")
        contexts.append(candidate_context)
        candidate_context.route(DISALLOWED_NETWORK_URL, restrict)
        candidate_page = candidate_context.new_page()
        candidate_page.on("websocket", lambda _: blocked.append(
            "candidate_console_forbidden_websocket"))
        candidate_wire = ChromiumWirePostMetadata()
        candidate_cdp = candidate_context.new_cdp_session(candidate_page)
        candidate_cdp.on("Network.requestWillBeSent", candidate_wire.on_request)
        candidate_cdp.on("Network.requestWillBeSentExtraInfo", candidate_wire.on_extra_info)
        candidate_cdp.send("Network.enable")
        candidate_response = candidate_page.goto(
            CONSOLE + "/synthetic-console-candidate",
            wait_until="networkidle", timeout=25000)
        require(candidate_response is not None and candidate_response.status == 200,
                "candidate_console_https_status")
        require(candidate_page.get_by_role(
            "heading", name="只读管理控制台候选").count() == 1,
                "candidate_console_ui_title")
        require(candidate_page.locator("main[data-candidate-status='signed_out']").count() == 1,
                "candidate_console_no_implicit_session_or_api")
        require(candidate_page.locator(".device-table tbody tr").count() == 0,
                "candidate_console_no_automatic_device_rendering")

        def candidate_login(login_name, expected_labels, expected_total):
            candidate_page.locator("#candidate-username").fill(login_name)
            candidate_page.locator("#candidate-password").fill(password)
            candidate_page.get_by_role(
                "button", name="安全登录并获取授权设备").click()
            candidate_page.locator(
                "main[data-candidate-status='ready']").wait_for(
                state="visible", timeout=25000)
            require(candidate_page.locator("main").get_attribute(
                "data-candidate-principal") == login_name,
                "candidate_console_principal")
            # NXT-19: device identity is a semantic row header (th scope=row).
            # Keep the exact A/B membership comparison; do not loosen RBAC.
            labels = candidate_page.locator(
                ".device-table tbody th[scope='row'] strong").all_text_contents()
            require(len(labels) == len(expected_labels) and
                    len(set(labels)) == len(labels) and
                    sorted(labels) == sorted(expected_labels),
                    "candidate_console_exact_scoped_device_membership")
            require(candidate_page.get_by_test_id(
                "candidate-metric-已授权设备总数").text_content() == str(expected_total),
                "candidate_console_server_scoped_total")
            require(candidate_page.locator(".device-detail-link").count() == 0,
                "candidate_console_no_inert_detail_navigation")

        stage = "candidate_console_login_a"
        candidate_login("synthetic-browser-a",
                        ["SyntheticBrowserA-1", "SyntheticBrowserA-2"], 2)
        require(session_cookie(candidate_context) not in (
            first_cookie, second_cookie),
            "candidate_console_cookie_independent")
        # Real React ARIA tabs partition the candidate's single authorized
        # in-memory snapshot; switching views must not reveal a disabled
        # login or display another principal's rows/counters.
        stage = "candidate_console_scoped_view_navigation"
        require(candidate_page.get_by_role(
            "tablist", name="已授权只读视图").count() == 1,
            "candidate_console_authorized_tablist")
        candidate_page.get_by_role("tab", name="概览").focus()
        candidate_page.keyboard.press("ArrowRight")
        candidate_page.locator(
            '#candidate-tab-devices[aria-selected="true"]').wait_for(
            state="visible", timeout=8000)
        require(candidate_page.locator(
            '[role="tabpanel"][data-candidate-view="devices"]').count() == 1,
            "candidate_console_devices_view_boundary")
        require(candidate_page.locator(".device-table tbody tr").count() == 2,
                "candidate_console_devices_view_scoped_rows")
        require(candidate_page.get_by_test_id(
            "candidate-metric-已授权设备总数").count() == 0,
            "candidate_console_devices_view_hides_monitoring")
        candidate_page.keyboard.press("ArrowRight")
        candidate_page.locator(
            '#candidate-tab-monitoring[aria-selected="true"]').wait_for(
            state="visible", timeout=8000)
        require(candidate_page.locator(
            '[role="tabpanel"][data-candidate-view="monitoring"]').count() == 1,
            "candidate_console_monitoring_view_boundary")
        require(candidate_page.locator(".device-table tbody tr").count() == 0,
                "candidate_console_monitoring_view_hides_directory")
        require(candidate_page.get_by_test_id(
            "candidate-metric-已授权设备总数").text_content() == "2",
            "candidate_console_monitoring_view_server_total")
        candidate_page.keyboard.press("Home")
        candidate_page.locator(
            '#candidate-tab-overview[aria-selected="true"]').wait_for(
            state="visible", timeout=8000)
        require(candidate_page.locator(
            '[role="tabpanel"][data-candidate-view="overview"]').count() == 1,
            "candidate_console_overview_view_boundary")
        require(candidate_page.locator(".device-table tbody tr").count() == 2,
                "candidate_console_overview_restores_only_authorized_rows")
        candidate_page.get_by_role("button", name="登出并清除数据").click()
        candidate_page.locator(
            "main[data-candidate-status='signed_out']").wait_for(
            state="visible", timeout=20000)
        require(candidate_page.locator(".device-table tbody tr").count() == 0,
                "candidate_console_logout_clears_rows")
        require(candidate_page.get_by_role("tab").count() == 0,
                "candidate_console_logout_removes_authorized_navigation")

        stage = "candidate_console_switch_b"
        candidate_login("synthetic-browser-b", ["SyntheticBrowserB-1"], 1)
        require(candidate_page.locator(
            '#candidate-tab-overview[aria-selected="true"]').count() == 1,
            "candidate_console_identity_change_resets_view")
        require(candidate_page.get_by_text("SyntheticBrowserA-1").count() == 0,
                "candidate_console_no_previous_principal_rows")

        # NXT-08-A: ACTUAL, independently served Next.js URLs (not the
        # previous client-side ARIA tab panels). Each document navigation
        # starts with an empty server-rendered shell and a fresh Spring
        # GET /auth/session before reading scoped devices or monitoring.
        # NXT-09: the synthetic HTML route is now protected by Caddy's
        # native forward_auth -> real Spring Session over the established
        # mTLS upstream. Anonymous/forged sessions must be denied at the
        # public edge before Next.js receives any HTML request.
        stage = "route_boundary_edge_anonymous"
        route_context = browser.new_context(
            ignore_https_errors=False, accept_downloads=False,
            service_workers="block")
        contexts.append(route_context)
        route_context.route(DISALLOWED_NETWORK_URL, restrict)
        route_page = route_context.new_page()
        route_page.on("websocket", lambda _: blocked.append(
            "route_boundary_forbidden_websocket"))
        route_sessions = []
        route_page.on("response", lambda response:
            route_sessions.append(response.status)
            if response.url.endswith("/api/v1/auth/session") else None)
        route_wire = ChromiumWirePostMetadata()
        route_cdp = route_context.new_cdp_session(route_page)
        route_cdp.on("Network.requestWillBeSent", route_wire.on_request)
        route_cdp.on("Network.requestWillBeSentExtraInfo", route_wire.on_extra_info)
        route_cdp.send("Network.enable")
        route_url = CONSOLE + "/synthetic-console-route/"
        first_route = route_page.goto(route_url + "overview",
                                      wait_until="networkidle", timeout=25000)
        require(first_route is not None and first_route.status == 401,
                "route_boundary_anonymous_edge_http_401")
        require("no-store" in first_route.headers.get("cache-control", "").lower(),
                "route_boundary_anonymous_edge_no_store")
        require("text/html" not in first_route.headers.get("content-type", "").lower(),
                "route_boundary_anonymous_edge_no_nextjs_html")
        require(route_page.locator("main[data-route-state]").count() == 0,
                "route_boundary_edge_never_serves_react_to_anonymous")
        require(not route_sessions,
                "route_boundary_anonymous_denied_before_client_session_get")
        # Next.js RSC and prefetch requests use the same page URL with
        # special headers. They must never be an edge-auth bypass, even
        # when a non-HTML response would escape ordinary DOM assertions.
        for view in ("overview", "devices", "monitoring"):
            rsc = route_page.evaluate("""async (path) => {
                const response = await fetch(path + '?__rsc=synthetic-negative', {
                    headers: {'RSC':'1','Next-Router-Prefetch':'1'},
                    credentials:'same-origin', cache:'no-store',
                    redirect:'error'
                });
                return { status:response.status,
                         cache:response.headers.get('cache-control') || '',
                         body:(await response.text()).includes('data-route-state=') };
            }""", "/synthetic-console-route/" + view)
            require(rsc["status"] == 401 and "no-store" in rsc["cache"].lower() and
                    not rsc["body"], "route_boundary_anonymous_rsc_prefetch_401")

        # A forged client-controlled session cookie must not pass the edge.
        stage = "route_boundary_edge_forged_cookie"
        route_context.add_cookies([{
            "name": COOKIE, "value": "synthetic-invalid-session",
            "url": CONSOLE, "secure": True, "httpOnly": True,
            "sameSite": "Strict",
        }])
        forged_route = route_page.goto(route_url + "devices",
                                       wait_until="networkidle", timeout=25000)
        require(forged_route is not None and forged_route.status == 401,
                "route_boundary_forged_session_edge_http_401")
        require(route_page.locator("main[data-route-state]").count() == 0,
                "route_boundary_forged_cookie_never_serves_react")
        # Client-crafted edge headers must never authorize a public request.
        forged_header = route_page.evaluate("""async () => {
            const response = await fetch('/synthetic-console-route/overview', {
                headers: {'X-Lanveriq-Synthetic-Edge-Token':'0'.repeat(64)},
                credentials:'same-origin', cache:'no-store', redirect:'error'
            });
            return response.status;
        }""")
        require(forged_header == 401,
                "route_boundary_forged_edge_header_still_spring_401")
        route_context.clear_cookies()

        # Establish synthetic A/B identities on a SEPARATE, disposable
        # login-only candidate. Protected pages themselves are not login
        # endpoints and must not present a credential form to anonymous users.
        def route_login(name):
            nonlocal stage
            label = "a" if name == "synthetic-browser-a" else "b"
            stage = "route_login_" + label + "_open_disposable_candidate"
            login_response = route_page.goto(
                CONSOLE + "/synthetic-console-candidate",
                wait_until="networkidle", timeout=25000)
            require(login_response is not None and login_response.status == 200,
                    "route_boundary_disposable_login_entry")
            stage = "route_login_" + label + "_wait_signed_out"
            route_page.locator("main[data-candidate-status='signed_out']").wait_for(
                state="visible", timeout=12000)
            stage = "route_login_" + label + "_fill_synthetic_credentials"
            route_page.locator("#candidate-username").fill(name)
            route_page.locator("#candidate-password").fill(password)
            stage = "route_login_" + label + "_submit"
            route_page.get_by_role(
                "button", name="安全登录并获取授权设备").click()
            stage = "route_login_" + label + "_await_authorized_ui"
            try:
                route_page.locator(
                    "main[data-candidate-status='ready']").wait_for(
                    state="visible", timeout=25000)
            except Exception:
                observed = "missing"
                try:
                    candidate = route_page.locator(
                        "main[data-candidate-status]").get_attribute(
                        "data-candidate-status", timeout=1000)
                    if candidate in ("signed_out", "working", "ready",
                                     "invalid_credentials", "forbidden",
                                     "throttled", "unavailable", "locked"):
                        observed = candidate
                except Exception:
                    pass
                # Safe fixed UI-state enum only; no Playwright exception,
                # headers, request bodies, credentials or cookies.
                raise BrowserGateFailure(
                    "route_boundary_login_" + label + "_state_" + observed) from None
            stage = "route_login_" + label + "_principal_unique_root"
            # React can commit the status and principal DOM attributes in
            # separate render ticks. Wait for one exact identity-bearing root
            # instead of synchronously fetching an attribute from a node that
            # may be replaced while the browser hydrates.
            candidate_root = route_page.locator(
                "main[data-candidate-status='ready']")
            require(candidate_root.count() == 1,
                    "route_boundary_disposable_login_unique_root")
            stage = "route_login_" + label + "_principal_exact_wait"
            principal_root = route_page.locator(
                "main[data-candidate-status='ready'][data-candidate-principal='" +
                name + "']")
            try:
                principal_root.wait_for(state="visible", timeout=12000)
            except Exception:
                observed = "missing"
                try:
                    state = route_page.locator(
                        "main[data-candidate-status]").get_attribute(
                            "data-candidate-status", timeout=800)
                    if state in ("signed_out", "working", "ready",
                                 "invalid_credentials", "forbidden",
                                 "throttled", "unavailable", "locked"):
                        observed = state
                except Exception:
                    pass
                raise BrowserGateFailure(
                    "route_boundary_login_" + label +
                    "_principal_identity_unavailable_" + observed) from None
            # Playwright wait_for() is already strict: it succeeds only
            # with one matching identity-bearing root. A redundant second
            # CDP count() after hydration can race a document transition.
            stage = "route_login_" + label + "_principal_verified"

        def enter_route(view, expected_login, expected_total):
            nonlocal stage
            stage = "edge_enter_" + view + "_prepare"
            # Full-document GET proves edge 200 only after Spring verified
            # the browser's Secure host-only cookie; Next itself also
            # rechecks Spring before rendering any authorized rows.
            stage = "edge_enter_" + view + "_navigate"
            response = route_page.goto(
                route_url + view, wait_until="networkidle", timeout=25000)
            stage = "edge_enter_" + view + "_http_status"
            require(response is not None and response.status == 200,
                    "route_boundary_authenticated_edge_200")
            require("no-store" in response.headers.get("cache-control", "").lower(),
                    "route_boundary_authenticated_html_no_store")
            # One strict locator verifies status, principal and route at
            # the same time. Avoid separately reading transient attributes.
            stage = "edge_enter_" + view + "_wait_identity"
            authorized_root = route_page.locator(
                "main[data-route-state='ready']"
                "[data-route-principal='" + expected_login + "']"
                "[data-route-view='" + view + "']")
            try:
                authorized_root.wait_for(state="visible", timeout=22000)
            except Exception:
                raise BrowserGateFailure(
                    "route_boundary_principal_after_navigation") from None
            if view != "devices":
                stage = "edge_enter_" + view + "_metrics"
                require(route_page.get_by_test_id(
                    "route-metric-已授权设备总数").text_content() == str(expected_total),
                    "route_boundary_scoped_total")
            # Protected RSC/prefetch for a valid session traverses Caddy's
            # forward_auth and the origin's private edge-proof check.
            stage = "edge_enter_" + view + "_rsc_prefetch"
            try:
                rsc = route_page.evaluate("""async (path) => {
                    try {
                        const response = await fetch(path + '?__rsc=synthetic-authorized', {
                            headers: {'RSC':'1', 'Next-Router-Prefetch':'1'},
                            credentials:'same-origin', cache:'no-store',
                            // Next.js may issue an RSC normalization redirect.
                            // Following it keeps the real browser redirect
                            // policy; the final URL and RSC MIME are checked.
                            redirect:'follow'
                        });
                        const final = new URL(response.url);
                        return {status:response.status,
                                cache:response.headers.get('cache-control') || '',
                                sameTarget:final.origin === location.origin &&
                                    final.pathname === path,
                                rscMime:(response.headers.get('content-type') || '')
                                    .toLowerCase().includes('text/x-component')};
                    } catch {
                        // Browser errors may include private URLs and headers.
                        // Only return a fixed failure category to the runner.
                        return {status:-1,cache:'',sameTarget:false,rscMime:false};
                    }
                }""", "/synthetic-console-route/" + view)
            except Exception:
                raise BrowserGateFailure(
                    "route_boundary_rsc_browser_context_unavailable") from None
            status = rsc["status"]
            if status != 200:
                safe_codes = (0, -1, 301, 302, 303, 307, 308,
                              400, 401, 403, 404, 405, 429, 500, 502, 503)
                category = str(status) if status in safe_codes else "unexpected"
                raise BrowserGateFailure(
                    "route_boundary_authorized_rsc_http_" + category) from None
            require(rsc["sameTarget"] is True,
                    "route_boundary_authorized_rsc_redirected_outside_target")
            require(rsc["rscMime"] is True,
                    "route_boundary_authorized_rsc_missing_component_mime")
            require("no-store" in rsc["cache"].lower(),
                    "route_boundary_authorized_rsc_missing_no_store")
            stage = "edge_enter_" + view + "_verified"
            return response

        def visit_route(view, expected_login, expected_total):
            nonlocal stage
            stage = "edge_visit_" + view + "_click"
            route_page.get_by_role("link", name={
                "overview": "概览", "devices": "终端资产",
                "monitoring": "监控中心"}[view]).click()
            stage = "edge_visit_" + view + "_wait_url"
            route_page.wait_for_url(route_url + view, timeout=18000)
            # One strict locator verifies status, principal and route at
            # the same time. Avoid separately reading transient attributes.
            stage = "edge_visit_" + view + "_wait_identity"
            authorized_root = route_page.locator(
                "main[data-route-state='ready']"
                "[data-route-principal='" + expected_login + "']"
                "[data-route-view='" + view + "']")
            try:
                authorized_root.wait_for(state="visible", timeout=22000)
            except Exception:
                raise BrowserGateFailure(
                    "route_boundary_principal_after_navigation") from None
            if view != "devices":
                stage = "edge_visit_" + view + "_metrics"
                require(route_page.get_by_test_id(
                    "route-metric-已授权设备总数").text_content() == str(expected_total),
                    "route_boundary_scoped_total")

        stage = "route_boundary_edge_login_a"
        route_login("synthetic-browser-a")
        enter_route("overview", "synthetic-browser-a", 2)
        require(route_page.locator(".device-table tbody tr").count() == 2,
                "route_boundary_a_only_rows")
        stage = "route_boundary_edge_navigate_a"
        visit_route("devices", "synthetic-browser-a", 2)
        require(route_page.locator(".device-table tbody tr").count() == 2,
                "route_boundary_a_devices_page")
        require(route_page.get_by_test_id(
            "route-metric-已授权设备总数").count() == 0,
            "route_boundary_devices_hides_metrics")
        expected_health_labels = route_page.locator(
            ".device-table tbody th[scope='row'] strong").all_text_contents()
        visit_route("monitoring", "synthetic-browser-a", 2)
        health_labels = route_page.locator(
            ".device-table tbody th[scope='row'] strong").all_text_contents()
        require(len(health_labels) == 2 and sorted(health_labels) == sorted(expected_health_labels),
                "route_boundary_monitoring_exact_scoped_rows")
        route_page.locator(".device-detail-link").first.click()
        detail = route_page.get_by_role("region", name="当前已授权设备详情")
        detail.wait_for(state="visible", timeout=22000)
        require(detail.get_by_text(health_labels[0], exact=True).count() == 1,
                "route_boundary_monitoring_scoped_detail_label")
        require(detail.get_by_role("button", name="授权读取 IP/MAC（审计）").count() == 0,
                "route_boundary_monitoring_no_restricted_network_action")
        require(route_page.locator(".device-table tbody tr").count() == 0,
                "route_boundary_detail_replaces_list")
        detail.get_by_role("button", name="返回监控列表").click()
        route_page.locator(".device-table tbody tr").first.wait_for(state="visible", timeout=22000)
        require(sorted(route_page.locator(
            ".device-table tbody th[scope='row'] strong").all_text_contents()) == sorted(expected_health_labels),
                "route_boundary_monitoring_return_rechecks_scope")
        visit_route("overview", "synthetic-browser-a", 2)
        require(route_page.locator(".device-table tbody tr").count() == 2,
                "route_boundary_overview_a_rows")
        require(route_sessions.count(200) >= 4,
                "route_boundary_each_url_rechecks_server_session")
        stage = "route_boundary_edge_logout_a"
        route_page.get_by_role("button", name="安全登出").click()
        route_page.locator("main[data-route-state='signed_out']").wait_for(
            state="visible", timeout=16000)
        require(route_page.get_by_role(
            "navigation", name="受控多页面导航").count() == 0,
            "route_boundary_logout_clears_navigation")
        unauthenticated = route_page.goto(
            route_url + "devices", wait_until="networkidle", timeout=25000)
        require(unauthenticated is not None and unauthenticated.status == 401,
                "route_boundary_logout_edge_http_401")
        require(route_page.locator("main[data-route-state]").count() == 0,
                "route_boundary_logout_cannot_serve_nextjs_html")
        stage = "route_boundary_edge_login_b"
        route_login("synthetic-browser-b")
        enter_route("devices", "synthetic-browser-b", 1)
        require(route_page.locator(".device-table tbody tr").count() == 1,
                "route_boundary_b_single_group_device")
        visit_route("overview", "synthetic-browser-b", 1)
        require(route_page.get_by_text("SyntheticBrowserA-1").count() == 0,
                "route_boundary_no_a_leak_after_b_navigation")

        # Actual PG18 permission removal without changing either browser
        # cookie: the two live sessions must both stop receiving group B data
        # immediately on explicitly authorized refetch.
        stage = "revoke_group_scope"
        private_synthetic_pg_sql(db_container, """
            DO $fixture$
            DECLARE affected integer;
            BEGIN
              DELETE FROM user_role_scopes
               WHERE user_id=(SELECT id FROM users
                               WHERE normalized_login='synthetic-browser-b');
              GET DIAGNOSTICS affected = ROW_COUNT;
              IF affected <> 1 THEN
                RAISE EXCEPTION 'unexpected synthetic B grant count';
              END IF;
            END $fixture$;
        """)
        for page in pages:
            page.get_by_role("button", name="刷新已授权设备").click()
            page.locator("#multi-admin-state[data-state='scope-empty']").wait_for(
                state="visible", timeout=16000)
            require(page.locator("#multi-admin-device-list li").count() == 0,
                    "multi_admin_revoked_grant_rows_not_cleared")
            require(page.locator("#multi-admin-state").get_attribute("data-cache-count") == "0",
                    "multi_admin_revoked_grant_cache_not_cleared")

        # The product-shaped candidate must likewise clear nonempty B
        # rows and show a server-authorized ZERO, not reuse stale B metrics.
        stage = "candidate_console_scope_revoked"
        candidate_page.get_by_role("button", name="手动刷新").click()
        candidate_page.locator(
            "main[data-candidate-status='ready']").wait_for(
            state="visible", timeout=16000)
        require(candidate_page.get_by_test_id(
            "candidate-metric-已授权设备总数").text_content() == "0",
            "candidate_console_revoked_scope_total_zero")
        require(candidate_page.get_by_text(
            "当前授权范围没有设备").count() == 1,
            "candidate_console_revoked_scope_clears_device_rows")
        require(candidate_page.locator(".device-table tbody tr").count() == 0,
                "candidate_console_revoked_scope_no_rows")

        # Authenticated but revoked group scope: edge allows the identity,
        # while the Next client and Spring RBAC return zero authorized rows.
        stage = "route_boundary_edge_scope_revoked"
        enter_route("monitoring", "synthetic-browser-b", 0)
        require(route_page.locator(".device-table tbody tr").count() == 0,
                "route_boundary_revoked_group_no_rows")

        stage = "disable_browser_account"
        private_synthetic_pg_sql(db_container, """
            DO $fixture$
            DECLARE affected integer;
            BEGIN
              UPDATE users SET disabled_at=clock_timestamp()
               WHERE normalized_login='synthetic-browser-b'
                 AND disabled_at IS NULL;
              GET DIAGNOSTICS affected = ROW_COUNT;
              IF affected <> 1 THEN
                RAISE EXCEPTION 'unexpected synthetic B disabled count';
              END IF;
            END $fixture$;
        """)
        for page in pages:
            page.get_by_role("button", name="刷新已授权设备").click()
            page.locator("#multi-admin-state[data-state='revoked']").wait_for(
                state="visible", timeout=16000)
            require(page.locator("#multi-admin-state").get_attribute("data-cache-count") == "0",
                    "multi_admin_disabled_session_cache_not_cleared")
        # Disabled account must drop the UI's group counters, visible
        # table and current identity before another principal can log in.
        stage = "candidate_console_account_disabled"
        candidate_page.get_by_role("button", name="手动刷新").click()
        candidate_page.locator(
            "main[data-candidate-status='signed_out']").wait_for(
            state="visible", timeout=16000)
        require(candidate_page.locator("main").get_attribute(
            "data-candidate-principal") == "",
            "candidate_console_disabled_identity_cleared")
        require(candidate_page.locator(".device-table tbody tr").count() == 0,
                "candidate_console_disabled_rows_cleared")
        require(candidate_page.get_by_test_id(
            "candidate-metric-已授权设备总数").count() == 0,
            "candidate_console_disabled_metrics_cleared")
        for origin_ok, fetch_site_ok in candidate_wire.checked_posts(expected_count=3):
            require(origin_ok and fetch_site_ok,
                    "candidate_console_real_browser_post_metadata")
        # Disabling B: Caddy rejects GET /devices with a direct Spring 401
        # before Next.js can generate or stream its empty SSR shell.
        stage = "route_boundary_edge_account_disabled"
        disabled_route = route_page.goto(
            route_url + "devices", wait_until="networkidle", timeout=25000)
        require(disabled_route is not None and disabled_route.status == 401,
                "route_boundary_disabled_edge_http_401")
        require("no-store" in disabled_route.headers.get("cache-control", "").lower(),
                "route_boundary_disabled_edge_no_store")
        require(route_page.locator("main[data-route-state]").count() == 0,
                "route_boundary_disabled_edge_never_serves_html")
        require(route_page.get_by_role(
            "navigation", name="受控多页面导航").count() == 0,
            "route_boundary_disabled_navigation_erased")
        for origin_ok, fetch_site_ok in route_wire.checked_posts(expected_count=3):
            require(origin_ok and fetch_site_ok,
                    "route_boundary_real_browser_post_metadata")

        # NXT-06-B: a background tab must lose all locally displayed
        # authorized rows/counters, even while Spring's cookie is still valid.
        # Use a DOM lifecycle event rather than unreliable headless focus.
        stage = "candidate_console_background_lock"
        privacy_context = browser.new_context(
            ignore_https_errors=False, accept_downloads=False,
            service_workers="block")
        contexts.append(privacy_context)
        privacy_context.route(DISALLOWED_NETWORK_URL, restrict)
        privacy_page = privacy_context.new_page()
        privacy_page.on("websocket", lambda _: blocked.append(
            "candidate_console_lifecycle_forbidden_websocket"))
        privacy_wire = ChromiumWirePostMetadata()
        privacy_cdp = privacy_context.new_cdp_session(privacy_page)
        privacy_cdp.on("Network.requestWillBeSent", privacy_wire.on_request)
        privacy_cdp.on("Network.requestWillBeSentExtraInfo", privacy_wire.on_extra_info)
        privacy_cdp.send("Network.enable")
        privacy_response = privacy_page.goto(
            CONSOLE + "/synthetic-console-candidate",
            wait_until="networkidle", timeout=25000)
        require(privacy_response is not None and privacy_response.status == 200,
                "candidate_console_lifecycle_https_status")
        # Real keyboard tab order/accessible labels on the product-shaped
        # form; not only CSS or string-based markup assertions.
        require(privacy_page.get_by_role(
            "textbox", name="合成管理员账号").count() == 1,
            "candidate_console_username_accessible_name")
        require(privacy_page.get_by_label(
            "一次性合成密码").count() == 1,
            "candidate_console_password_accessible_name")
        privacy_page.get_by_role(
            "textbox", name="合成管理员账号").focus()
        privacy_page.keyboard.press("Tab")
        require(privacy_page.evaluate(
            "() => document.activeElement?.id") == "candidate-password",
            "candidate_console_keyboard_password_focus")
        privacy_page.keyboard.press("Tab")
        require(privacy_page.get_by_role(
            "button", name="安全登录并获取授权设备").evaluate(
                "(button) => document.activeElement === button"),
            "candidate_console_keyboard_submit_focus")
        privacy_page.locator("#candidate-username").fill("synthetic-browser-a")
        privacy_page.locator("#candidate-password").fill(password)
        privacy_page.get_by_role(
            "button", name="安全登录并获取授权设备").click()
        privacy_page.locator(
            "main[data-candidate-status='ready']").wait_for(
                state="visible", timeout=25000)
        require(privacy_page.locator(".device-table tbody tr").count() == 2,
                "candidate_console_lifecycle_initial_authorized_rows")
        # Only in this synthetic browser, dispatch the real installed
        # visibilitychange handler with hidden state; never fake HTTP.
        privacy_page.evaluate("""() => {
            Object.defineProperty(document, 'visibilityState', {
                configurable: true, get: () => 'hidden'
            });
            document.dispatchEvent(new Event('visibilitychange'));
        }""")
        privacy_page.locator(
            "main[data-candidate-status='locked']").wait_for(
                state="visible", timeout=12000)
        require(privacy_page.locator(".device-table tbody tr").count() == 0,
                "candidate_console_hidden_tab_erases_rows")
        require(privacy_page.get_by_test_id(
            "candidate-metric-已授权设备总数").count() == 0,
            "candidate_console_hidden_tab_erases_metrics")
        require(privacy_page.locator("main").get_attribute(
            "data-candidate-principal") == "",
            "candidate_console_hidden_tab_erases_identity")
        require(privacy_page.locator("#candidate-password").count() == 0,
                "candidate_console_hidden_tab_requires_logout")
        require(privacy_page.get_by_role(
            "status").filter(has_text="已离开当前页面或标签").count() == 1,
            "candidate_console_locked_screen_reader_status")
        require(privacy_page.get_by_role(
            "button", name="验证登出后重新登录").is_enabled(),
            "candidate_console_locked_logout_accessible")
        privacy_page.get_by_role(
            "button", name="验证登出后重新登录").click()
        privacy_page.locator(
            "main[data-candidate-status='signed_out']").wait_for(
                state="visible", timeout=16000)
        for origin_ok, fetch_site_ok in privacy_wire.checked_posts(expected_count=2):
            require(origin_ok and fetch_site_ok,
                    "candidate_console_lifecycle_real_browser_post_metadata")

        for expected_count, wire in zip((3, 1), wires):
            for origin_ok, fetch_site_ok in wire.checked_posts(expected_count=expected_count):
                require(origin_ok and fetch_site_ok, "multi_admin_browser_post_wire_metadata")
        require(not blocked, "multi_admin_browser_must_not_contact_external_origin")
        print("SYNTHETIC STAGED CONSOLE UI PASS: real React device table and "
              "server-scoped overview, A/B browser login/logout, no old rows, "
              "live grant removal, disabled-session denial; normal /login remains inert.")
        print("SYNTHETIC SCOPED CONSOLE VIEWS PASS: keyboard-accessible "
              "overview/devices/monitoring view isolation, server totals, "
              "and authorization reset across identity changes.")
        print("SYNTHETIC MULTI-ROUTE SESSION PASS: real overview/devices/"
              "monitoring Next.js URLs rechecked Spring Session on every "
              "document navigation; anonymous, revoked and disabled views "
              "never rendered stale authorized data.")
        print("SYNTHETIC EDGE HTML AUTH PASS: Caddy forward_auth over "
              "mutual TLS directly denies anonymous, forged-cookie, "
              "post-logout and disabled-account Next.js HTML with 401; "
              "verified sessions alone receive no-store scoped pages.")
        print("SYNTHETIC EDGE RSC AUTH PASS: protected Next.js RSC/prefetch "
              "requires Caddy/Spring session and no-store; forged "
              "public edge headers do not authorize requests.")
        print("SYNTHETIC EDGE STATIC IDENTITY PASS: public Next.js JS is "
              "immutable, nosniff and byte-identical for anonymous, two "
              "separate administrators and after logout; cookies unaffected.")

        print("SYNTHETIC CONSOLE LIFECYCLE PASS: background-tab lock erased "
              "authorized rows, identity and metrics; explicit Spring logout "
              "restored the signed-out view without background API polling.")
    except BrowserGateFailure:
        raise
    except Exception:
        # Never emit sensitive browser errors, SQL, headers or credentials.
        # This fixed phase label makes unexpected Playwright runtime failures
        # actionable without weakening TLS/CSRF/session verification.
        raise BrowserGateFailure("multi_admin_runtime_" + stage) from None
    finally:
        for context in contexts:
            context.close()


def verify_local_owner_web(browser, password, db_container):
    """MVP-13: exact generated /login and /devices, no fixture UI or mock API."""
    sql_path = Path(__file__).resolve().parents[1] / "apps/server/tools/seed-synthetic-multi-admin.sql"
    require(sql_path.is_file(), "owner_web_fixture_missing")
    private_synthetic_pg_sql(db_container, sql_path.read_text(encoding="utf-8"))
    contexts = []
    blocked = []
    stage = "setup"
    native = os.environ.get("LANVERIQ_SYNTHETIC_OWNER_NATIVE") == "1"
    management_mode = os.environ.get("LANVERIQ_SYNTHETIC_PF06_MANAGEMENT", "0")
    require(management_mode in ("0", "1") and (management_mode == "0" or (native and
            os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and
            os.environ.get("GITHUB_ACTIONS") == "true")), "pf06_hosted_native_gate")

    admission_mode = os.environ.get("LANVERIQ_SYNTHETIC_EQ04_ADMISSION", "0")
    require(admission_mode in ("0", "1") and (admission_mode == "0" or (
            management_mode == "1" and native and os.environ.get("RUNNER_OS") == "Linux"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("GITHUB_ACTIONS") == "true" and os.getuid() != 0)),
            "eq04_hosted_native_gate")

    def allowed_hmr(url):
        parts = urlsplit(url)
        return native and parts.scheme == "wss" and parts.netloc == "console.lanveriq.internal" and parts.path == "/_next/hmr"

    try:
        # Deliberately hold the session response in an isolated browser, not
        # a real backend or user session. No response must imply no credential form.
        stage = "session_timeout"
        delayed = browser.new_context(ignore_https_errors=False,
                                      accept_downloads=False, service_workers="block")
        contexts.append(delayed)
        delayed.route(DISALLOWED_NETWORK_URL, lambda route: route.abort())
        pending = delayed.new_page()
        held = []
        pending.route(CONSOLE + "/api/v1/auth/session", lambda route: held.append(route))
        pending.goto(CONSOLE + "/login", wait_until="domcontentloaded")
        pending.locator('[data-local-owner-state="unavailable"]').wait_for(timeout=20000)
        require(bool(held) and pending.locator("#local-owner-password").count() == 0
                and pending.get_by_role("button", name="安全登录", exact=True).count() == 0
                and pending.get_by_role("button", name="安全登出并清除数据", exact=True).count() == 0,
                "owner_web_timeout_fail_closed")
        pending.unroute(CONSOLE + "/api/v1/auth/session")
        pending.get_by_role("link", name="重新检测连接", exact=True).click()
        pending.locator('[data-local-owner-state="signed_out"]').wait_for(timeout=20000)
        require(pending.locator("#local-owner-password").count() == 1,
                "owner_web_timeout_explicit_recovery")
        # Cancel a held session check through the actual owner UI. The
        # anonymous context contains no authorized rows or real credentials.
        stage = "session_cancel"
        cancelled = []
        pending.route(CONSOLE + "/api/v1/auth/session", lambda route: cancelled.append(route))
        pending.goto(CONSOLE + "/login", wait_until="domcontentloaded")
        for _ in range(80):
            if cancelled:
                break
            pending.wait_for_timeout(50)
        require(bool(cancelled), "owner_web_cancel_pending_request_observed")
        pending.get_by_role("button", name="取消等待", exact=True).click()
        pending.locator('[data-local-owner-state="locked"]').wait_for(timeout=5000)
        require(pending.locator("#local-owner-password").count() == 0 and
                pending.locator(".device-table").count() == 0 and
                pending.get_by_role("button", name="安全登出并清除数据", exact=True).count() == 1,
                "owner_web_cancel_locked_no_authorized_data")
        pending.unroute(CONSOLE + "/api/v1/auth/session")
        require(pending.locator('[data-local-owner-state="locked"]').count() == 1,
                "owner_web_cancel_no_automatic_recovery")
        print("PASS: PF-07 explicit pending session cancellation locks and clears owner UI", flush=True)
        delayed.close()
        contexts.remove(delayed)
        pages = []
        wires = []
        for name in ("a", "b"):
            context = browser.new_context(ignore_https_errors=False,
                                          accept_downloads=False, service_workers="block")
            contexts.append(context)

            def restrict(route):
                blocked.append("owner_web_external_origin")
                route.abort()

            context.route(DISALLOWED_NETWORK_URL, restrict)
            page = context.new_page()
            page.set_default_timeout(20000)
            page.on("websocket", lambda ws: None if allowed_hmr(ws.url) else
                    blocked.append("owner_web_websocket"))
            wire = ChromiumWirePostMetadata()
            cdp = context.new_cdp_session(page)
            socket_ids, socket_ready = set(), set()
            def socket_created(event):
                if allowed_hmr(event["url"]):
                    socket_ids.add(event["requestId"])
            def socket_response(event):
                if event["requestId"] in socket_ids and event["response"]["status"] == 101:
                    socket_ready.add(event["requestId"])
            cdp.on("Network.webSocketCreated", socket_created)
            cdp.on("Network.webSocketHandshakeResponseReceived", socket_response)
            cdp.on("Network.requestWillBeSent", wire.on_request)
            cdp.on("Network.requestWillBeSentExtraInfo", wire.on_extra_info)
            cdp.send("Network.enable")
            pages.append(page)
            wires.append(wire)
            stage = name + "_anonymous"
            response = page.goto(CONSOLE + "/devices", wait_until="domcontentloaded")
            require(response is not None and response.status == 200 and
                    page.url == CONSOLE + "/login" and response.request.redirected_from is not None and
                    response.request.redirected_from.response().status == 303,
                    "owner_web_anonymous_devices_redirect")
            require(page.locator('[data-local-owner-view="devices"]').count() == 0,
                    "owner_web_anonymous_devices_no_ssr")
            require(page.locator(".bc-login-frame").count() == 1 and
                    page.locator(".bc-login-intro").count() == 1,
                    "owner_web_shared_login_frame")
            raw = page.evaluate("""async () => (await fetch('/devices', {
                headers: {'RSC':'1'}, redirect:'manual', cache:'no-store'})).status""")
            require(raw == 401, "owner_web_anonymous_rsc_401")
            response = page.goto(CONSOLE + "/login", wait_until="domcontentloaded")
            require(response is not None and response.status == 200,
                    "owner_web_login_route")
            page.locator('[data-local-owner-state="signed_out"]').wait_for()
            require(page.get_by_role("heading", name="管理员登录").count() == 1,
                    "owner_web_login_heading")
            if native:
                for _ in range(80):
                    if socket_ready:
                        break
                    page.wait_for_timeout(250)
                require(bool(socket_ready), "owner_web_native_hmr_handshake")
            require(page.get_by_text("SyntheticBrowserA-1", exact=True).count() == 0,
                    "owner_web_no_anonymous_device")
            stage = name + "_login"
            page.locator("#local-owner-user").fill("synthetic-browser-" + name)
            page.locator("#local-owner-password").fill(password)
            page.get_by_role("button", name="安全登录", exact=True).click()
            page.wait_for_url(CONSOLE + "/devices", wait_until="domcontentloaded")
            page.locator('[data-local-owner-state="ready"]').wait_for()
            require(page.locator("#local-owner-password").count() == 0,
                    "owner_web_password_not_in_directory")
            require(page.locator(".bc-console .sidebar").count() == 1 and
                    page.locator(".bc-assets-workspace-head").count() == 1 and
                    page.locator('.sidebar a[href="/overview"]').count() == 0,
                    "owner_web_shared_console_shell")
        a, b = pages
        require(session_cookie(contexts[0]) != session_cookie(contexts[1]),
                "owner_web_distinct_host_cookies")

        def fetch(page, path):
            return page.evaluate(FETCH_SCRIPT, {"path": path, "method": "GET",
                                               "form": None, "csrfToken": None})

        expected = [{"SyntheticBrowserA-1", "SyntheticBrowserA-2"}, {"SyntheticBrowserB-1"}]
        stage = "scope"
        device_ids = []
        group_ids = []
        for i, page in enumerate(pages):
            directory = strict_json(fetch(page, "/api/v1/devices?limit=50"), 200,
                                    "owner_web_scoped_list")
            items = directory.get("items")
            require(isinstance(items, list), "owner_web_directory_shape")
            require({item["label"] for item in items} == expected[i] and
                    len(items) == len(expected[i]), "owner_web_scoped_rows")
            require(directory.get("next_cursor") is None, "owner_web_fixture_single_page")
            for label in expected[i]:
                require(page.get_by_text(label, exact=True).count() == 1,
                        "owner_web_authorized_dom")
            for label in expected[1-i]:
                require(page.get_by_text(label, exact=True).count() == 0,
                        "owner_web_cross_group_dom")
            device_id = items[0]["device_id"]
            require(re.fullmatch(r"[0-9a-f-]{36}", device_id) is not None,
                    "owner_web_device_id")
            device_ids.append(device_id)
            group_ids.append(items[0]["group_id"])
        for i, page in enumerate(pages):
            denied = fetch(page, "/api/v1/devices/" + device_ids[1-i])
            require(denied["status"] == 404, "owner_web_cross_group_http_404")
        stage = "mvp14_scoped_read"
        def apply_query(page, **parameters):
            with page.expect_response(lambda response:
                    urlsplit(response.url).path == "/api/v1/devices" and
                    all(parse_qs(urlsplit(response.url).query).get(key) == [str(value)]
                        for key, value in parameters.items()) and response.status == 200):
                page.get_by_role("button", name="应用筛选", exact=True).click()
            page.locator('[data-local-owner-state="ready"]').wait_for()

        for i, page in enumerate(pages):
            # Cross-group filter must remain an intersection, not a grant.
            foreign = strict_json(fetch(page, "/api/v1/devices?group_id=" + group_ids[1-i]),
                                  200, "mvp14_cross_group_filter")
            require(foreign.get("items") == [] and foreign.get("next_cursor") is None,
                    "mvp14_cross_group_empty")
            unknown_id = "00000000-0000-7000-8000-000000000000"
            denied = fetch(page, "/api/v1/devices/" + device_ids[1-i])
            absent = fetch(page, "/api/v1/devices/" + unknown_id)
            require(denied["status"] == absent["status"] == 404 and
                    denied["json"] == absent["json"] == None,
                    "mvp14_indistinguishable_detail_denial")
            require(fetch(page, "/api/v1/devices?limit=101")["status"] == 400,
                    "mvp14_invalid_limit_denied")

        a.get_by_role("textbox", name="设备名称前缀").fill("SyntheticBrowserA-2")
        apply_query(a, label_prefix="SyntheticBrowserA-2")
        require(a.get_by_text("SyntheticBrowserA-2", exact=True).count() == 1 and
                a.get_by_text("SyntheticBrowserA-1", exact=True).count() == 0,
                "mvp14_prefix_dom")
        a.get_by_role("textbox", name="设备名称前缀").fill("SyntheticBrowserB")
        apply_query(a, label_prefix="SyntheticBrowserB")
        require(a.get_by_text("当前查询没有匹配设备", exact=True).count() == 1 and
                a.get_by_text("SyntheticBrowserA-2", exact=True).count() == 0,
                "mvp14_empty_clears_rows")
        a.get_by_role("button", name="重置查询", exact=True).click()
        a.locator('[data-local-owner-state="ready"]').wait_for()
        a.get_by_role("combobox", name="服务端设备组筛选").click()
        # The option label comes from the current authorized server page.
        a.get_by_role("option").filter(has_not_text="全部授权设备组").click()
        a.get_by_role("combobox", name="每页条数").click()
        a.get_by_role("option", name="1 条/页", exact=True).click()
        apply_query(a, group_id=group_ids[0], limit=1)
        first = a.locator(".device-row-heading strong").inner_text()
        require(first in expected[0] and a.locator(".device-row-heading").count() == 1,
                "mvp14_first_page")
        # EQ-05: editing a draft must not page the previous authorized query.
        prefix = a.get_by_role("textbox", name="设备名称前缀")
        next_page = a.get_by_role("button", name="下一页", exact=True)
        previous_page = a.get_by_role("button", name="上一页", exact=True)
        apply_button = a.get_by_role("button", name="应用筛选", exact=True)
        pending_filters = a.get_by_text("当前筛选尚未应用；先应用有效筛选或重置查询，再翻页。", exact=True)
        require(next_page.is_enabled(), "eq05_applied_query_can_page")
        prefix.fill("SyntheticBrowserA-2")
        pending_filters.wait_for()
        require(next_page.is_disabled() and previous_page.is_disabled() and
                apply_button.is_enabled() and
                a.locator(".device-row-heading strong").inner_text() == first,
                "eq05_dirty_draft_preserves_applied_page")
        prefix.fill("字" * 65)
        error = a.get_by_text("名称前缀最多 64 个字符，不能包含控制字符或无效字符。", exact=True)
        error.wait_for()
        require(apply_button.is_disabled() and next_page.is_disabled() and
                prefix.get_attribute("aria-invalid") == "true" and
                error.get_attribute("id") in (prefix.get_attribute("aria-describedby") or "").split(),
                "eq05_invalid_prefix_linked_and_blocks_actions")
        prefix.press("Enter")
        require(a.locator('[data-local-owner-state="ready"]').count() == 1 and
                a.locator(".device-row-heading strong").inner_text() == first,
                "eq05_invalid_submit_preserves_page")
        prefix.fill("")
        pending_filters.wait_for(state="hidden")
        require(next_page.is_enabled() and prefix.get_attribute("aria-invalid") == "false",
                "eq05_reverted_draft_restores_paging")
        a.get_by_role("button", name="下一页", exact=True).click()
        a.locator('[data-local-owner-state="ready"]').wait_for()
        second = a.locator(".device-row-heading strong").inner_text()
        require(second in expected[0] and second != first and
                a.get_by_role("button", name="下一页", exact=True).is_disabled(),
                "mvp14_next_page")
        prefix.fill("SyntheticBrowserA-1")
        pending_filters.wait_for()
        require(previous_page.is_disabled() and next_page.is_disabled() and
                a.locator(".device-row-heading strong").inner_text() == second,
                "eq05_dirty_draft_blocks_previous_page")
        prefix.fill("")
        pending_filters.wait_for(state="hidden")
        require(previous_page.is_enabled(), "eq05_applied_previous_cursor_restored")
        print("PASS: EQ-05 applied-query pagination, draft and accessible validation", flush=True)
        a.get_by_role("button", name="上一页", exact=True).click()
        a.locator('[data-local-owner-state="ready"]').wait_for()
        require(a.locator(".device-row-heading strong").inner_text() == first,
                "mvp14_previous_page")
        with a.expect_response(lambda response:
                re.fullmatch(r"/api/v1/devices/[0-9a-f-]{36}", urlsplit(response.url).path) and
                response.status == 200) as detail_response:
            a.get_by_role("button", name="查看" + first + "的详情", exact=True).click()
        a.locator('[data-local-owner-state="ready"]').wait_for()
        body = detail_response.value.json()
        labels = {"online": "在线", "stale": "延迟", "offline": "离线",
                  "unknown": "待确认", "revoked": "已撤销"}
        state = body.get("connectivity_status")
        require(state in labels, "mvp15_authoritative_connectivity_contract")
        require(a.get_by_role("heading", name="设备详情", exact=True).count() == 1 and
                a.get_by_text(first, exact=True).count() == 1 and
                a.get_by_text("连接状态：" + labels[state], exact=False).count() == 1 and
                a.locator(".device-table").count() == 0,
                "mvp14_authorized_detail_dom")
        a.get_by_role("tab", name="健康", exact=True).focus()
        a.get_by_role("tab", name="健康", exact=True).press("Enter")
        # The original seed has no inventory. Scope the assertion to each
        # semantic field, not the count of identical unknown labels in the DOM.
        # PF-03 adds independent capability states, none inferred from heartbeat.
        health = a.get_by_role("tabpanel")
        def health_value(label):
            field = health.locator("dt").filter(has_text=re.compile("^" + re.escape(label) + "$"))
            require(field.count() == 1, "pf03_unique_health_field")
            return field.locator("xpath=following-sibling::dd").inner_text()
        require(body.get("inventory") is None and
                health_value("连接状态（查询时）") == labels[state] and
                health_value("采集覆盖") == "未验证" and
                health_value("制造商型号采集") == "未验证" and
                health_value("桌面会话采集") == "未验证" and
                health_value("资产修订") == "尚未核验",
                "mvp15_health_is_not_collection_coverage")
        a.get_by_role("tab", name="网络", exact=True).focus()
        a.get_by_role("tab", name="网络", exact=True).press("Enter")
        require(a.get_by_text("网络信息受限", exact=True).count() == 1,
                "mvp14_network_restricted")
        a.set_viewport_size({"width": 390, "height": 720})
        require(a.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
                "mvp14_detail_narrow_no_document_overflow")
        a.get_by_role("button", name="返回设备清单", exact=True).click()
        a.locator('[data-local-owner-state="ready"]').wait_for()
        require(a.locator(".device-row-heading strong").inner_text() == first,
                "mvp14_return_original_page")
        require(a.get_by_text("第 1 页", exact=True).count() == 1 and
                a.get_by_role("button", name="上一页", exact=True).is_disabled(),
                "mvp14_return_original_cursor")
        narrow = a.evaluate("""() => {
            const table = document.querySelector('[data-slot="table-container"]');
            const workspace = document.querySelector('.owner-authorized-workspace');
            return {
                viewport: window.innerWidth,
                document: document.documentElement.scrollWidth,
                workspace: Math.round(workspace.getBoundingClientRect().width),
                tableClient: table.clientWidth,
                tableScroll: table.scrollWidth,
                overflow: [...document.querySelectorAll('.owner-authorized-workspace, .directory-panel, .directory-toolbar, .scoped-directory-controls, .directory-controls, .directory-table-wrap')].map(node => ({
                    className: node.className,
                    width: Math.round(node.getBoundingClientRect().width),
                    scroll: node.scrollWidth
                }))
            };
        }""")
        if narrow["document"] > narrow["viewport"]:
            # Geometry only: no response bodies, IDs, credentials or text.
            print("MVP-14 narrow geometry:", narrow)
        require(narrow["document"] <= narrow["viewport"], "mvp14_return_page_no_document_overflow")
        require(narrow["tableScroll"] > narrow["tableClient"], "mvp14_return_table_scrollable")
        table_region = a.get_by_role("region", name="设备目录表格（可横向滚动）")
        table_region.focus()
        require(table_region.evaluate("(node) => document.activeElement === node"),
                "mvp14_return_table_focus")
        a.keyboard.press("ArrowRight")
        a.wait_for_function(
            "() => document.querySelector('[data-slot=table-container]').scrollLeft > 0",
            timeout=5000)
        a.set_viewport_size({"width": 1280, "height": 900})
        a.get_by_role("button", name="重置查询", exact=True).click()
        a.locator('[data-local-owner-state="ready"]').wait_for()
        print("MVP-14 OWNER WEB: real prefix/group/cursor reads, detail and cross-group/invalid rejection, narrow layout PASS")
        stage = "refresh"
        with a.expect_response(lambda response: response.url ==
                               CONSOLE + "/api/v1/devices?limit=50" and response.status == 200):
            a.get_by_role("button", name="手动刷新", exact=True).click()
        a.locator('[data-local-owner-state="ready"]').wait_for()
        require(a.get_by_text("SyntheticBrowserA-1", exact=True).count() == 1,
                "owner_web_refresh_real_data")
        stage = "pf03_asset_detail"
        # The old blank-device coverage test above remains unchanged. Now
        # seed one fixed invented snapshot on the existing active A-1 device
        # in this isolated database, not a real Agent or host acquisition.
        private_synthetic_pg_sql(db_container, """
DO $pf03_owner_asset$
DECLARE
    target uuid;
    actor uuid;
    target_group uuid;
BEGIN
    SELECT d.id,d.group_id,u.id INTO STRICT target,target_group,actor
    FROM devices d JOIN user_role_scopes s ON s.device_group_id=d.group_id
    JOIN users u ON u.id=s.user_id JOIN roles r ON r.id=s.role_id
    WHERE d.device_label='SyntheticBrowserA-1' AND d.enrollment_state='active'
      AND u.normalized_login='synthetic-browser-a' AND r.code='it_operator';
    INSERT INTO device_inventory_current(
      device_id,schema_version,snapshot_id,inventory_revision,content_digest,
      observed_at,cpu_model,cpu_arch,cpu_physical_cores,cpu_logical_cores,
      memory_total_bytes,os_family,os_name,os_version,os_arch,capabilities_json)
    VALUES(target,1,uuidv7(),7,repeat('a',64),clock_timestamp(),
      'Synthetic PF03 CPU','x86_64',4,8,16000000000,
      'linux','Synthetic PF03 Linux','24.04','x86_64',
      '{"hardware_inventory":"available","manufacturer_model":"unsupported",
        "desktop_session":"permission_denied","mounted_volumes":"available",
        "network_interfaces":"available"}');
    INSERT INTO device_inventory_volumes(
      device_id,volume_key,mount_point,filesystem,total_bytes,free_bytes,is_system)
    VALUES(target,'pf03-root','/','ext4',500000000000,0,true);
    INSERT INTO device_inventory_interfaces(
      device_id,interface_key,interface_name,kind,mac_address,link_state,is_virtual)
    VALUES(target,'pf03-eth','SyntheticPF03Ethernet','ethernet','02:00:00:00:00:07','up',false);
    INSERT INTO device_inventory_addresses(device_id,interface_key,ip,prefix_length,family,scope)
    VALUES(target,'pf03-eth','192.0.2.71',24,'ipv4','global'),
          (target,'pf03-eth','2001:db8::71',64,'ipv6','global');
END
$pf03_owner_asset$;
""")
        target_detail = a.get_by_role("button", name="查看SyntheticBrowserA-1的详情", exact=True)
        def read_asset_action(action):
            with a.expect_response(lambda response:
                    re.fullmatch(r"/api/v1/devices/[0-9a-f-]{36}", urlsplit(response.url).path)
                    and response.status == 200) as received:
                action()
            a.locator('[data-local-owner-state="ready"]').wait_for()
            return received.value.json()

        restricted = read_asset_action(target_detail.click)
        asset = restricted.get("inventory")
        require(isinstance(asset, dict) and asset.get("revision") == "7" and
                asset.get("operational") is None, "pf03_formal_default_denied")
        target_id = restricted["device_id"]
        require(re.fullmatch(r"[0-9a-f-]{36}", target_id) is not None,
                "pf03_formal_device_binding")
        require(fetch(b, "/api/v1/devices/" + target_id)["status"] == 404,
                "pf03_formal_other_group_denied")
        raw_path = "/api/v1/devices/" + target_id + "/network"
        def restricted_fetch(page):
            return page.evaluate("""async path => {
                const r = await fetch(path,{method:'GET',credentials:'same-origin',
                  cache:'no-store',redirect:'error',mode:'same-origin',
                  headers:{Accept:'application/json','X-Lanveriq-Asset-Read':'network'}});
                return {status:r.status,cache:r.headers.get('cache-control')||''};
            }""", raw_path)
        require(restricted_fetch(a)["status"] == 404 and restricted_fetch(b)["status"] == 404,
                "pf03_raw_default_and_cross_group_denied")
        require(fetch(a,raw_path)["status"] == 400,"pf03_raw_missing_explicit_header_denied")
        a.get_by_role("tab", name="硬件", exact=True).click()
        require(a.get_by_text("Synthetic PF03 CPU", exact=True).count() == 1 and
                a.get_by_text("Synthetic PF03 Linux", exact=True).count() == 1 and
                a.get_by_text("磁盘信息受限", exact=True).count() == 1,
                "pf03_formal_hardware_without_category_grant")
        a.get_by_role("tab", name="健康", exact=True).click()
        require(health_value("资产修订") == "7" and
                health_value("资产数据来源") == "Agent 报告（非独立硬件核验）" and
                health_value("采集覆盖") == "已报告可用" and
                health_value("制造商型号采集") == "不支持" and
                health_value("桌面会话采集") == "采集权限被拒绝",
                "pf03_formal_source_revision_and_coverage")

        private_synthetic_pg_sql(db_container, """
DO $pf03_owner_grant$
DECLARE affected integer;
BEGIN
    INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by)
    SELECT u.id,d.group_id,'internal_operational',u.id FROM users u
    JOIN user_role_scopes s ON s.user_id=u.id JOIN roles r ON r.id=s.role_id
    JOIN devices d ON d.group_id=s.device_group_id
    WHERE u.normalized_login='synthetic-browser-a' AND r.code='it_operator'
      AND d.device_label='SyntheticBrowserA-1';
    GET DIAGNOSTICS affected = ROW_COUNT;
    IF affected <> 1 THEN RAISE EXCEPTION 'unexpected synthetic asset grant'; END IF;
END
$pf03_owner_grant$;
""")
        try:
            authorized = read_asset_action(
                a.get_by_role("button", name="重新读取详情", exact=True).click)
            require(authorized["device_id"] == target_id and
                    authorized["inventory"]["revision"] == "7" and
                    authorized["inventory"]["observed_at"] == asset["observed_at"] and
                    authorized["inventory"]["received_at"] == asset["received_at"] and
                    authorized["inventory"]["operational"]["volumes"][0]["free_bytes"] == "0",
                    "pf03_formal_same_snapshot_after_category_grant")
            a.get_by_role("tab", name="硬件", exact=True).click()
            volume = a.get_by_role("region", name="/", exact=True)
            require(volume.get_by_text("500,000,000,000 B", exact=True).count() == 1 and
                    volume.get_by_text("0 B", exact=True).count() == 1 and
                    volume.get_by_text("ext4", exact=True).count() == 1,
                    "pf03_formal_disk_capacity_zero_is_known")
            a.get_by_role("tab", name="网络", exact=True).click()
            nic = a.get_by_role("region", name="SyntheticPF03Ethernet", exact=True)
            require(nic.get_by_text("SyntheticPF03Ethernet", exact=True).count() == 1 and
                    nic.get_by_text("2", exact=True).count() == 1 and
                    not any(value in a.locator("main").inner_text()
                            for value in ("02:00:00:00:00:07","192.0.2.71","2001:db8::71")),
                    "pf03_formal_network_summary_no_raw_addresses")
            with a.expect_response(lambda response: urlsplit(response.url).path == raw_path
                                   and response.status == 200) as raw_response:
                a.get_by_role("button",name="授权读取 IP/MAC（审计）",exact=True).click()
            a.locator('[data-local-owner-state="ready"]').wait_for()
            raw = raw_response.value.json()
            require(raw["device_id"] == target_id and raw["revision"] == "7" and
                    raw["interfaces"][0]["mac_address"] == "02:00:00:00:00:07" and
                    {item["ip"] for item in raw["interfaces"][0]["addresses"]} ==
                    {"192.0.2.71","2001:db8::71"} and
                    "no-store" in raw_response.value.headers.get("cache-control","").lower(),
                    "pf03_raw_exact_scoped_audited_http")
            a.get_by_role("tab",name="网络",exact=True).click()
            region = a.get_by_role("region",name="本次授权网络地址",exact=True)
            require(region.get_by_text("02:00:00:00:00:07",exact=True).count()==1 and
                    region.get_by_text("192.0.2.71/24",exact=True).count()==1 and
                    region.get_by_text("2001:db8::71/64",exact=True).count()==1,
                    "pf03_raw_explicit_dom")
            a.get_by_role("button",name="隐藏 IP/MAC",exact=True).click()
            require(a.get_by_role("region",name="本次授权网络地址",exact=True).count()==0,
                    "pf03_raw_hide_clears_dom")
            require(restricted_fetch(b)["status"] == 404,
                    "pf03_raw_other_group_denied_after_grant")
            private_synthetic_pg_sql(db_container, """
DO $pf03_raw_audit$
BEGIN
    IF (SELECT count(*) FROM admin_access_log al
        JOIN users u ON u.id=al.principal_id JOIN devices d ON d.id=al.resource_id
        WHERE u.normalized_login='synthetic-browser-a'
          AND d.device_label='SyntheticBrowserA-1' AND al.device_group_id=d.group_id
          AND al.action='device.inventory.network.read' AND al.outcome='allowed') <> 1
    THEN RAISE EXCEPTION 'expected exact metadata-only network audit'; END IF;
END
$pf03_raw_audit$;
""")
            require(fetch(b, "/api/v1/devices/" + target_id)["status"] == 404,
                    "pf03_formal_grant_does_not_expand_other_group")
            private_synthetic_pg_sql(db_container, """
DO $pf03_owner_revoke$
DECLARE affected integer;
BEGIN
    UPDATE user_data_grants SET revoked_at=clock_timestamp()
    WHERE user_id=(SELECT id FROM users WHERE normalized_login='synthetic-browser-a')
      AND classification='internal_operational' AND revoked_at IS NULL;
    GET DIAGNOSTICS affected = ROW_COUNT;
    IF affected <> 1 THEN RAISE EXCEPTION 'unexpected synthetic asset revoke'; END IF;
END
$pf03_owner_revoke$;
""")
            require(restricted_fetch(a)["status"] == 404,
                    "pf03_raw_same_session_revoked_404")
            revoked = read_asset_action(
                a.get_by_role("button", name="重新读取详情", exact=True).click)
            require(revoked["inventory"]["operational"] is None and
                    revoked["inventory"]["revision"] == "7",
                    "pf03_formal_same_session_revocation")
            a.get_by_role("tab", name="网络", exact=True).click()
            require(a.get_by_text("网络信息受限", exact=True).count() == 1 and
                    a.get_by_text("SyntheticPF03Ethernet", exact=True).count() == 0,
                    "pf03_formal_reread_clears_revoked_network_summary")
            a.get_by_role("tab", name="硬件", exact=True).click()
            require(a.get_by_text("磁盘信息受限", exact=True).count() == 1 and
                    a.get_by_text("500,000,000,000 B", exact=True).count() == 0,
                    "pf03_formal_reread_clears_revoked_volume_summary")
        finally:
            private_synthetic_pg_sql(db_container, """
DELETE FROM user_data_grants
WHERE user_id=(SELECT id FROM users WHERE normalized_login='synthetic-browser-a')
  AND classification='internal_operational';
DELETE FROM device_inventory_current
WHERE device_id=(SELECT id FROM devices WHERE device_label='SyntheticBrowserA-1');
""")
        a.get_by_role("button", name="返回设备清单", exact=True).click()
        a.locator('[data-local-owner-state="ready"]').wait_for()
        print("PASS: PF-03 formal owner Web synthetic detail, provenance, known zero disk, "
              "scoped network summary and same-session explicit reread after revocation.")

        if management_mode == "1":
            stage = "pf06_management"
            # Only this disposable DB fixture receives new ordinary owner
            # scope and target. Existing read-only tests have already run.
            private_synthetic_pg_sql(db_container, """
DO $pf06_management$
DECLARE actor uuid; grp uuid; original_group uuid; target uuid; hash text;
BEGIN
    SELECT id,password_hash INTO STRICT actor,hash FROM users
      WHERE normalized_login='synthetic-browser-a';
    SELECT group_id INTO STRICT original_group FROM devices
      WHERE device_label='SyntheticBrowserA-2';
    INSERT INTO device_groups(name) VALUES ('SyntheticPF06Group') RETURNING id INTO grp;
    INSERT INTO users(normalized_login,password_hash) VALUES ('synthetic-pf06-member',hash)
      RETURNING id INTO target;
    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
      SELECT actor,id,grp FROM roles WHERE code='owner_security_admin';
    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
      SELECT actor,id,original_group FROM roles WHERE code='owner_security_admin';
    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
      SELECT target,id,grp FROM roles WHERE code='security_auditor';
END
$pf06_management$;
""")
            def load_groups():
                a.get_by_role("button", name="读取授权设备组", exact=True).click()
                a.get_by_role("region", name="授权设备组", exact=True).wait_for()
            def open_group(name):
                load_groups()
                a.get_by_role("row").filter(has=a.get_by_text(name, exact=True)).get_by_role(
                    "button", name="管理成员", exact=True).click()
                a.get_by_role("region", name="授权组成员", exact=True).wait_for()
            def confirm_write(path_suffix):
                with a.expect_response(lambda r: r.request.method == "POST" and
                                       urlsplit(r.url).path.endswith(path_suffix)) as observed:
                    a.get_by_role("button", name="确认执行", exact=True).click()
                require(observed.value.status == 204 and "no-store" in
                        observed.value.headers.get("cache-control", ""), "pf06_write_204")
                a.locator('[data-local-owner-state="ready"]').wait_for()
                a.get_by_role("button", name="读取授权设备组", exact=True).wait_for()

            open_group("SyntheticPF06Group")
            groups = strict_json(fetch(a, "/api/v1/admin/groups?limit=50"), 200, "pf06_groups")
            group = next(g for g in groups["items"] if g["name"] == "SyntheticPF06Group")
            gid = group["id"]
            require(re.fullmatch(r"[0-9a-f-]{36}", gid) is not None, "pf06_group_id")
            require(fetch(b, "/api/v1/admin/groups/" + gid + "/members")["status"] == 403,
                    "pf06_cross_group_members")
            require(fetch(a, "/api/v1/admin/groups/" + gid + "/audit")["status"] == 400,
                    "pf06_explicit_audit_header_required")
            missing_csrf = a.evaluate("""async group => (await fetch(
                '/api/v1/admin/groups/' + group + '/rename', {
                    method:'POST', credentials:'same-origin', cache:'no-store',
                    redirect:'error', headers:{'Content-Type':'text/plain',
                    'X-Lanveriq-Confirm-Group':group,
                    'X-Lanveriq-Expected-Name-Sha256':'0'.repeat(64)},
                    body:'SyntheticPF06Forbidden'
                })).status""", gid)
            require(missing_csrf == 403, "pf06_missing_csrf_denied")
            a.get_by_role("textbox", name="新设备组名称").fill("SyntheticPF06Renamed")
            a.get_by_role("button", name="准备改名", exact=True).click()
            a.get_by_role("button", name="取消", exact=True).click()
            a.get_by_role("button", name="准备改名", exact=True).click()
            confirm_write("/rename")
            open_group("SyntheticPF06Renamed")
            member = a.get_by_role("row").filter(has=a.get_by_text("synthetic-pf06-member", exact=True))
            member.get_by_role("button", name="授予IT 运维", exact=True).click()
            confirm_write("/roles/it_operator/grant")
            open_group("SyntheticPF06Renamed")
            member = a.get_by_role("row").filter(has=a.get_by_text("synthetic-pf06-member", exact=True))
            member.get_by_role("button", name="撤销IT 运维", exact=True).click()
            confirm_write("/roles/it_operator/revoke")
            open_group("SyntheticPF06Renamed")
            member = a.get_by_role("row").filter(has=a.get_by_text("synthetic-pf06-member", exact=True))
            member.get_by_role("button", name="准备撤销会话", exact=True).click()
            confirm_write("/revoke-sessions")
            open_group("SyntheticPF06Renamed")
            a.get_by_role("button", name="明确读取管理审计", exact=True).click()
            a.get_by_role("region", name="组内管理审计", exact=True).wait_for()
            for action in ("admin.group.rename", "admin.role.it_operator.grant",
                           "admin.role.it_operator.revoke", "admin.sessions.revoke"):
                require(a.get_by_text(action, exact=True).count() == 1, "pf06_ui_audit_action")
            # Measure warm, sequential authenticated HTTP in the same trusted
            # Chromium/PG18 environment, not intercepted network or mock data.
            # Audit is a write-bearing read: retain every committed audit row.
            stage = "pf06_performance"
            benchmark = a.evaluate("""async group => {
                const endpoints = [
                  ['groups','/api/v1/admin/groups?limit=50',{}],
                  ['members','/api/v1/admin/groups/'+group+'/members?limit=50',{}],
                  ['audit','/api/v1/admin/groups/'+group+'/audit?limit=50',
                    {'X-Lanveriq-Audit-Read':'management'}]
                ];
                const results=[];
                const measure=async (path,headers)=>{
                  const started=performance.now();
                  const r=await fetch(path,{headers,credentials:'same-origin',
                    mode:'same-origin',cache:'no-store',redirect:'error',
                    referrerPolicy:'no-referrer',signal:AbortSignal.timeout(10000)});
                  if(r.status!==200 || !r.headers.get('cache-control')?.split(',')
                    .some(v=>v.trim().toLowerCase()==='no-store'))throw new Error('PF06 read failed');
                  const data=await r.json();
                  if(!Array.isArray(data.items)||data.items.length>50 ||
                    !Object.hasOwn(data,'nextCursor'))throw new Error('PF06 invalid page');
                  return performance.now()-started;
                };
                for(let round=1;round<=3;round++){
                  for(const [endpoint,path,headers] of endpoints){
                    for(let warm=0;warm<5;warm++)await measure(path,headers);
                    const samples=[];
                    for(let i=0;i<30;i++)samples.push(await measure(path,headers));
                    samples.sort((x,y)=>x-y);
                    const q=p=>Number(samples[Math.ceil(p*samples.length)-1].toFixed(3));
                    results.push({endpoint,round,n:samples.length,p50:q(.5),p95:q(.95),p99:q(.99)});
                  }
                }
                return results;
            }""", gid)
            require(len(benchmark) == 9, "pf06_performance_rounds")
            for item in benchmark:
                require(item["endpoint"] in ("groups", "members", "audit") and
                        item["round"] in (1, 2, 3) and item["n"] == 30 and
                        0 <= item["p50"] <= item["p95"] <= item["p99"] < 10000,
                        "pf06_performance_sample")
                print("PF06_HTTP_BASELINE endpoint=%s round=%d n=%d p50_ms=%.3f p95_ms=%.3f p99_ms=%.3f errors=0" %
                      (item["endpoint"], item["round"], item["n"], item["p50"], item["p95"], item["p99"]))
            stage = "pf06_management"
            # A separate real detail read precedes the actual UI revoke.
            a.get_by_role("button", name="查看SyntheticBrowserA-2的详情", exact=True).click()
            a.get_by_role("button", name="准备撤销设备证书", exact=True).click()
            with a.expect_response(lambda r: r.request.method == "POST" and
                                   urlsplit(r.url).path.endswith("/revoke")) as revoked:
                a.get_by_role("button", name="确认执行", exact=True).click()
            require(revoked.value.status == 204, "pf06_device_revoke_204")
            a.locator('[data-local-owner-state="ready"]').wait_for()
            private_synthetic_pg_sql(db_container, """
DO $pf06_assert$
DECLARE grp uuid; target uuid; dev uuid;
BEGIN
    SELECT id INTO STRICT grp FROM device_groups WHERE name='SyntheticPF06Renamed';
    SELECT id INTO STRICT target FROM users WHERE normalized_login='synthetic-pf06-member'
      AND session_version=1;
    SELECT id INTO STRICT dev FROM devices WHERE device_label='SyntheticBrowserA-2'
      AND enrollment_state='revoked' AND revoked_at IS NOT NULL;
    IF (SELECT count(*) FROM admin_access_log WHERE device_group_id=grp
         AND action IN ('admin.group.rename','admin.role.it_operator.grant',
         'admin.role.it_operator.revoke','admin.sessions.revoke') AND outcome='allowed') <> 4
       OR NOT EXISTS (SELECT 1 FROM admin_access_log WHERE device_group_id=grp
           AND action='admin.audit.read' AND outcome='allowed')
       OR (SELECT count(*) FROM admin_access_log WHERE resource_id=dev
         AND action='device.revoke' AND outcome='allowed') <> 1
       OR (SELECT count(*) FROM user_role_scopes WHERE user_id=target AND device_group_id=grp) <> 1
       OR NOT EXISTS (SELECT 1 FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
          WHERE s.user_id=target AND s.device_group_id=grp AND r.code='security_auditor')
    THEN RAISE EXCEPTION 'PF06 synthetic committed state mismatch'; END IF;
END
$pf06_assert$;
""")
            print("PF-06 SYNTHETIC MANAGEMENT PASS: real UI rename, role grant/revoke, "
                  "session rotation, audited read, device revoke and exact committed PG18 state.")
            stage = "pf06_member_offboarding"
            # A new group-local removal is separate from the previous role
            # change and account-wide rotation. Reload through the actual edge.
            a.goto(CONSOLE + "/devices", wait_until="domcontentloaded")
            a.locator('[data-local-owner-state="ready"]').wait_for()
            open_group("SyntheticPF06Renamed")
            member = a.get_by_role("row").filter(has=a.get_by_text("synthetic-pf06-member", exact=True))
            member.get_by_role("button", name="准备移除成员", exact=True).click()
            confirm_write("/remove")
            open_group("SyntheticPF06Renamed")
            require(a.get_by_text("synthetic-pf06-member", exact=True).count() == 0,
                    "pf06_removed_member_absent")
            private_synthetic_pg_sql(db_container, """
DO $pf06_offboard$
DECLARE grp uuid; target uuid;
BEGIN
    SELECT id INTO STRICT grp FROM device_groups WHERE name='SyntheticPF06Renamed';
    SELECT id INTO STRICT target FROM users WHERE normalized_login='synthetic-pf06-member'
      AND session_version=1;
    IF EXISTS (SELECT 1 FROM user_role_scopes WHERE user_id=target AND device_group_id=grp)
       OR (SELECT count(*) FROM admin_access_log WHERE device_group_id=grp AND resource_id=target
            AND action='admin.member.remove' AND outcome='allowed') <> 1
    THEN RAISE EXCEPTION 'PF06 offboarding committed state mismatch'; END IF;
END
$pf06_offboard$;
""")
            print("PF-06 MEMBER OFFBOARDING PASS: group-local membership removed, account/epoch retained, exact audit.")

            if admission_mode == "1":
                stage = "eq04_admission"
                verify_eq04_admission(browser, a, b, password, db_container, contexts, blocked, allowed_hmr)

        stage = "offline"
        contexts[0].set_offline(True)
        a.locator('[data-local-owner-state="locked"]').wait_for()
        require(a.get_by_text("SyntheticBrowserA-1", exact=True).count() == 0 and
                a.get_by_text("SyntheticBrowserA-2", exact=True).count() == 0,
                "owner_web_offline_clears_dom")
        contexts[0].set_offline(False)
        require(a.locator('[data-local-owner-state="locked"]').count() == 1,
                "owner_web_reconnect_does_not_restore")
        stage = "logout"
        for i, page in enumerate(pages):
            page.get_by_role("button", name="安全登出并清除数据", exact=True).click()
            page.wait_for_url(CONSOLE + "/login", wait_until="domcontentloaded")
            page.locator('[data-local-owner-state="signed_out"]').wait_for()
            for label in expected[i]:
                require(page.get_by_text(label, exact=True).count() == 0,
                        "owner_web_logout_clears_dom")
            strict_anonymous_401(fetch(page, "/api/v1/auth/session"),
                                 "owner_web_logout_session")
            strict_anonymous_401(fetch(page, "/api/v1/devices"),
                                 "owner_web_logout_devices")
            strict_anonymous_401(fetch(page, "/api/v1/devices/" + device_ids[i]),
                                 "mvp14_logout_detail")
            response = page.goto(CONSOLE + "/devices", wait_until="domcontentloaded")
            require(response is not None and response.status == 200 and
                    page.url == CONSOLE + "/login" and response.request.redirected_from is not None and
                    response.request.redirected_from.response().status == 303,
                    "owner_web_logout_edge_redirect")
            for valid_origin, valid_fetch_site in wires[i].checked_posts(expected_count=2):
                require(valid_origin and valid_fetch_site, "owner_web_browser_post_metadata")
        require(not blocked, "owner_web_no_external_network")
        if native:
            print("PASS: actual native Next dev Chromium hydration, same-origin HMR 101 and real session lifecycle")
        print("MVP-13 SYNTHETIC OWNER WEB PASS: exact login/devices, two real PG18 groups, "
              "scope denial, refresh, offline clearing, verified logout, document redirect and RSC 401.")
    except BrowserGateFailure:
        raise
    except Exception:
        raise BrowserGateFailure("owner_web_runtime_" + stage) from None
    finally:
        for context in contexts:
            context.close()


def verify_eq04_admission(browser, requester, outsider, password, db_container,
                          contexts, blocked, allowed_hmr):
    """A2: real three-party UI on disposable Caddy/Next/Spring/PG18 only.
    Fixed synthetic provisioning is setup, never an account creation feature.
    No credential/UUID/screenshot/trace is printed; no API interception.
    """
    private_synthetic_pg_sql(db_container, """
DO $eq04_seed$
DECLARE actor uuid; grp uuid; second_owner uuid; subject uuid; hash text;
BEGIN
    IF to_regclass('public.admin_member_admission') IS NULL
       OR EXISTS (SELECT 1 FROM device_groups WHERE name='SyntheticEQ04Admission') THEN
        RAISE EXCEPTION 'EQ04 requires fresh isolated V37 fixture';
    END IF;
    SELECT id,password_hash INTO STRICT actor,hash FROM users
        WHERE normalized_login='synthetic-browser-a';
    INSERT INTO device_groups(name) VALUES ('SyntheticEQ04Admission') RETURNING id INTO grp;
    INSERT INTO users(normalized_login,password_hash) VALUES ('synthetic-eq04-approver',hash)
        RETURNING id INTO second_owner;
    INSERT INTO users(normalized_login,password_hash) VALUES ('synthetic-eq04-target',hash)
        RETURNING id INTO subject;
    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
        SELECT actor,id,grp FROM roles WHERE code='owner_security_admin';
    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
        SELECT second_owner,id,grp FROM roles WHERE code='owner_security_admin';
    INSERT INTO devices(group_id,device_label,enrollment_state)
        VALUES (grp,'SyntheticEQ04ScopedDevice','active');
    IF EXISTS (SELECT 1 FROM user_role_scopes WHERE user_id=subject) THEN
        RAISE EXCEPTION 'EQ04 target must begin without scope';
    END IF;
END
$eq04_seed$;
""")
    extra = []
    checkpoint = "setup"
    def command(page, action, payload, csrf=True):
        # Negative cases deliberately use real browser fetch, not intercepted routes.
        return page.evaluate("""async ({action,payload,csrf}) => {
            const headers={'X-Lanveriq-Confirm-Member-Admission':action,
                'Content-Type':'application/json'};
            if(csrf){
                const c=await fetch('/api/v1/auth/csrf',{credentials:'same-origin',cache:'no-store',redirect:'error'});
                if(c.status!==200)throw new Error('CSRF bootstrap failed');
                headers['X-CSRF-TOKEN']=(await c.json()).csrfToken;
            }
            const r=await fetch('/api/v1/admin/member-admissions/'+action,{method:'POST',
                credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',
                referrerPolicy:'no-referrer',headers,body:JSON.stringify(payload)});
            return {status:r.status,empty:(await r.text()).length===0,
                noStore:r.headers.get('cache-control')?.split(',').some(v=>v.trim().toLowerCase()==='no-store')};
        }""", {"action":action,"payload":payload,"csrf":csrf})
    def observe(page, action, status, click):
        nonlocal checkpoint
        checkpoint = action+"_network"
        with page.expect_response(lambda r: r.request.method == "POST"
                and urlsplit(r.url).path == "/api/v1/admin/member-admissions/"+action) as observed:
            click()
        response=observed.value
        require(response.status == status and any(v.strip().lower()=="no-store"
                for v in response.headers.get("cache-control","").split(",")),
                "eq04_expected_http_"+action)
        checkpoint = action+"_response"
        require(response.finished() is None,"eq04_response_finished_"+action)
        if status == 200:
            data=response.json()
            require(isinstance(data,dict),"eq04_json_"+action)
            return data
        # 204 has no response content by HTTP semantics. Chromium DevTools
        # may not retain a body resource for it; the actual Fetch client
        # checks empty text, and the UI success state plus exact PG18 rows
        # prove the command finished. Never issue a second POST for evidence.
        require(response.headers.get("content-length","0") == "0",
                "eq04_empty_length_"+action)
    def enter(page):
        page.get_by_role("button",name="成员邀请（隔离候选）",exact=True).click()
        page.get_by_role("heading",name="成员邀请",exact=True).wait_for()
        value=observe(page,"self",200,lambda: page.get_by_role("button",
                     name="明确读取本人账号 ID",exact=True).click())
        require(set(value)=={"id"} and re.fullmatch(r"[0-9a-f-]{36}",value["id"]),
                "eq04_own_id_only")
        page.get_by_label("本人账号 ID",exact=True).wait_for()
        require(page.get_by_label("本人账号 ID",exact=True).input_value()==value["id"],
                "eq04_own_identity_ui")
        return value["id"]
    def inspect(page, receipt_id, expected):
        nonlocal checkpoint
        checkpoint = "inspect_"+expected+"_input"
        page.get_by_role("textbox",name="精确邀请 ID",exact=True).fill(receipt_id)
        value=observe(page,"inspect",200,lambda: page.get_by_role("button",name="读取邀请",exact=True).click())
        require(set(value)=={"binding","approver","state"} and value.get("state")==expected
                and value.get("binding",{}).get("id")==receipt_id
                and (expected!="pending" or value["approver"] is None),
                "eq04_inspect_exact")
        checkpoint = "inspect_"+expected+"_render"
        page.get_by_role("region",name="精确邀请详情").wait_for()
        return value
    def confirm(page, label, action, status=204):
        nonlocal checkpoint
        checkpoint = action+"_prepare"
        page.get_by_role("button",name=label,exact=True).click()
        checkpoint = action+"_confirmation"
        region=page.get_by_role("region",name="确认成员邀请操作")
        region.wait_for()
        result=observe(page,action,status,lambda: region.get_by_role("button",name="确认执行",exact=True).click())
        checkpoint = action+"_client_commit"
        if action=="approve":
            page.get_by_text("操作已确认，请明确重新读取邀请状态。",exact=True).wait_for()
        return result
    try:
        checkpoint = "additional_login"
        for login in ("synthetic-eq04-approver","synthetic-eq04-target"):
            context=browser.new_context(ignore_https_errors=False,accept_downloads=False,service_workers="block")
            contexts.append(context)
            extra.append(context)
            def restrict(route):
                blocked.append("eq04_external_origin")
                route.abort()
            context.route(DISALLOWED_NETWORK_URL,restrict)
            page=context.new_page()
            page.set_default_timeout(20000)
            page.on("websocket",lambda ws: None if allowed_hmr(ws.url) else blocked.append("eq04_websocket"))
            page.goto(CONSOLE+"/login",wait_until="domcontentloaded")
            page.locator('[data-local-owner-state="signed_out"]').wait_for()
            page.locator("#local-owner-user").fill(login)
            page.locator("#local-owner-password").fill(password)
            page.get_by_role("button",name="安全登录",exact=True).click()
            page.wait_for_url(CONSOLE+"/devices",wait_until="domcontentloaded")
            page.locator('[data-local-owner-state="ready"]').wait_for()
        approver,target=[c.pages[0] for c in extra]
        require(len({session_cookie(requester.context),session_cookie(outsider.context),
                     session_cookie(approver.context),session_cookie(target.context)})==4,
                "eq04_distinct_browser_sessions")
        requester.goto(CONSOLE+"/devices",wait_until="domcontentloaded")
        requester.locator('[data-local-owner-state="ready"]').wait_for()
        groups=strict_json(requester.evaluate(FETCH_SCRIPT,{"path":"/api/v1/admin/groups?limit=50",
                            "method":"GET","form":None,"csrfToken":None}),200,"eq04_groups")
        group=next(g["id"] for g in groups["items"] if g["name"]=="SyntheticEQ04Admission")
        require(target.get_by_text("SyntheticEQ04ScopedDevice",exact=True).count()==0,
                "eq04_target_before_admission")
        checkpoint = "own_identity_ui"
        subject=enter(target)
        second_owner=enter(approver)
        owner=enter(requester)
        require(len({subject,second_owner,owner})==3,"eq04_distinct_actor_ids")
        checkpoint = "request_group"
        requester.get_by_label("来源设备组 ID",exact=True).fill(group)
        checkpoint = "request_target"
        requester.get_by_label("目标本人账号 ID",exact=True).fill(subject)
        checkpoint = "request_role"
        requester.get_by_role("combobox",name="邀请角色",exact=True).select_option("it_operator")
        checkpoint = "request_cancel"
        requester.get_by_role("button",name="准备发起邀请",exact=True).click()
        requester.get_by_role("region",name="确认成员邀请操作").wait_for()
        requester.get_by_role("region",name="确认成员邀请操作").get_by_role("button",name="取消",exact=True).click()
        checkpoint = "request_cancel_db"
        private_synthetic_pg_sql(db_container,"""
DO $eq04_cancel$
BEGIN
    IF EXISTS (SELECT 1 FROM admin_member_admission) THEN
        RAISE EXCEPTION 'EQ04 cancelled command wrote ledger';
    END IF;
END
$eq04_cancel$;
""")
        checkpoint = "request_confirm"
        binding=confirm(requester,"准备发起邀请","request",200)
        require(set(binding)=={"id","group","requester","target","role"} and
                binding["group"]==group and binding["target"]==subject and
                binding["requester"]==owner and binding["role"]=="it_operator",
                "eq04_exact_request_binding")
        receipt_id=binding["id"]
        checkpoint = "request_receipt"
        requester.get_by_role("region",name="精确邀请详情").wait_for()
        require(requester.get_by_role("button",name="准备独立审批",exact=True).is_disabled(),
                "eq04_self_approve_ui_denied")
        checkpoint = "negative_http"
        require(command(requester,"approve",binding)["status"]==403,"eq04_self_approve_denied")
        require(command(outsider,"inspect",{"id":receipt_id})=={"status":403,"empty":True,"noStore":True},
                "eq04_unrelated_inspect_denied")
        require(command(outsider,"inspect",{"id":receipt_id},csrf=False)["status"]==403,
                "eq04_csrf_denied")
        checkpoint = "approve_ui"
        inspect(approver,receipt_id,"pending")
        confirm(approver,"准备独立审批","approve")
        checkpoint = "accept_ui"
        value=inspect(target,receipt_id,"approved")
        require(value["binding"]==binding and value["approver"]==second_owner,"eq04_exact_approval")
        confirm(target,"准备本人确认","accept")
        checkpoint = "accept_scope_refresh"
        target.locator('[data-local-owner-state="ready"]').wait_for()
        target.get_by_text("SyntheticEQ04ScopedDevice",exact=True).wait_for()
        require(target.get_by_text("SyntheticBrowserA-1",exact=True).count()==0 and
                target.get_by_text("SyntheticBrowserB-1",exact=True).count()==0,
                "eq04_target_scope_only")
        checkpoint = "post_commit"
        inspect(requester,receipt_id,"consumed")
        require(command(target,"accept",{"binding":binding,"approver":second_owner})["status"]==403,
                "eq04_accept_replay_denied")
        private_synthetic_pg_sql(db_container, """
DO $eq04_assert$
DECLARE grp uuid; subject uuid; requester uuid; approver uuid; receipt uuid;
BEGIN
    SELECT id INTO STRICT grp FROM device_groups WHERE name='SyntheticEQ04Admission';
    SELECT id INTO STRICT subject FROM users WHERE normalized_login='synthetic-eq04-target';
    SELECT id INTO STRICT requester FROM users WHERE normalized_login='synthetic-browser-a';
    SELECT id INTO STRICT approver FROM users WHERE normalized_login='synthetic-eq04-approver';
    SELECT id INTO STRICT receipt FROM admin_member_admission WHERE device_group_id=grp
        AND requested_by=requester AND approved_by=approver AND target_id=subject
        AND state='consumed' AND role_code='it_operator';
    IF (SELECT count(*) FROM user_role_scopes WHERE user_id=subject)<>1
       OR NOT EXISTS (SELECT 1 FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
            WHERE s.user_id=subject AND s.device_group_id=grp AND r.code='it_operator')
       OR (SELECT count(*) FROM admin_access_log WHERE resource_id=receipt AND device_group_id=grp
            AND action IN ('admin.member.admission.request','admin.member.admission.approve',
                           'admin.member.admission.accept') AND outcome='allowed')<>3
       OR (SELECT count(*) FROM admin_access_log WHERE device_group_id=grp
            AND action='admin.member.admission.inspect' AND outcome='allowed')<>3
       OR (SELECT count(*) FROM admin_access_log WHERE action IN (
            'admin.member.admission.denied.inspect','admin.member.admission.denied.approve',
            'admin.member.admission.denied.accept') AND outcome='denied'
            AND device_group_id IS NULL AND resource_id IS NULL)<>3
    THEN RAISE EXCEPTION 'EQ04 exact committed role/audit mismatch'; END IF;
END
$eq04_assert$;
""")
        checkpoint = "logout"
        for page in (approver,target):
            page.get_by_role("button",name="安全登出并清除数据",exact=True).click()
            page.wait_for_url(CONSOLE+"/login",wait_until="domcontentloaded")
            page.locator('[data-local-owner-state="signed_out"]').wait_for()
            require(page.get_by_text("SyntheticEQ04ScopedDevice",exact=True).count()==0,
                    "eq04_logout_clears_scope")
        print("EQ-04 A2 SYNTHETIC BROWSER PASS: real HTTPS three-party UI, explicit cancellation, "
              "cross-scope/CSRF/replay denial, exact PG18 role and minimum audit, logout.",flush=True)
    except BrowserGateFailure:
        raise
    except Exception:
        raise BrowserGateFailure("eq04_runtime_"+checkpoint) from None
    finally:
        for context in extra:
            context.close()
            contexts.remove(context)


def session_cookie(context):
    matching = [c for c in context.cookies([CONSOLE]) if c["name"] == COOKIE]
    require(len(matching) == 1, "host_cookie_count")
    cookie = matching[0]
    require(cookie["domain"] == "console.lanveriq.internal", "host_cookie_domain")
    require(cookie["path"] == "/", "host_cookie_path")
    require(cookie["secure"] and cookie["httpOnly"], "host_cookie_flags")
    require(cookie["sameSite"] == "Strict", "host_cookie_same_site")
    return cookie["value"]


def main():
    require(len(sys.argv) == 1, "unexpected_cli_arguments")
    require(os.environ.get("LANVERIQ_SYNTHETIC_BROWSER_PROBE") == "1", "browser_opt_in_required")
    require(os.environ.get("LANVERIQ_SYNTHETIC_CONSOLE_SESSION") == "1", "console_opt_in_required")
    require(os.environ.get("LANVERIQ_SYNTHETIC_CADDY_BRIDGE") == "1", "bridge_opt_in_required")
    require(os.environ.get("LANVERIQ_SYNTHETIC_NEXTJS_PROBE", "0") in ("0", "1"),
            "invalid_nextjs_probe_mode")
    nextjs_mode = os.environ.get("LANVERIQ_SYNTHETIC_NEXTJS_PROBE", "0") == "1"
    require(os.environ.get("LANVERIQ_SYNTHETIC_AUTH_UI_PROBE", "0") in ("0", "1"),
            "invalid_synthetic_auth_ui_mode")
    auth_ui_mode = os.environ.get("LANVERIQ_SYNTHETIC_AUTH_UI_PROBE", "0") == "1"
    require(not auth_ui_mode or nextjs_mode, "synthetic_auth_ui_requires_nextjs")
    require(os.environ.get("LANVERIQ_SYNTHETIC_MULTI_ADMIN_PROBE", "0") in ("0", "1"),
            "invalid_synthetic_multi_admin_mode")
    multi_admin_mode = os.environ.get("LANVERIQ_SYNTHETIC_MULTI_ADMIN_PROBE", "0") == "1"
    require(not multi_admin_mode or (auth_ui_mode and nextjs_mode),
            "multi_admin_requires_three_explicit_browser_gates")
    owner_web = os.environ.get("LANVERIQ_SYNTHETIC_LOCAL_OWNER_WEB", "0")
    require(owner_web in ("0", "1"), "invalid_local_owner_web_mode")
    owner_web = owner_web == "1"
    require(not owner_web or (nextjs_mode and not auth_ui_mode and not multi_admin_mode and
                              os.environ.get("GITHUB_ACTIONS") == "true" and
                              os.environ.get("RUNNER_OS") == "Linux"),
            "local_owner_web_requires_explicit_isolated_ci")
    db_container = os.environ.get("LANVERIQ_SYNTHETIC_MULTI_ADMIN_DB_CID", "")
    require(not (multi_admin_mode or owner_web) or re.fullmatch(r"[0-9a-f]{12,64}", db_container) is not None,
            "multi_admin_disposable_pg_container_required")
    home = os.environ.get("HOME", "")
    require(home and os.path.isdir(os.path.join(home, ".pki/nssdb")), "private_browser_trust_missing")
    with os.fdopen(3, "r", encoding="ascii") as private_input:
        password = private_input.readline().rstrip("\r\n")
    require(re.fullmatch(r"[0-9a-f]{48}", password) is not None,
            "synthetic_password_format_required")

    from playwright.sync_api import Error as PlaywrightError, sync_playwright

    chromium_args = [
        "--host-resolver-rules=MAP console.lanveriq.internal 127.0.0.1",
        "--no-proxy-server",
    ]
    with sync_playwright() as playwright:
        # Genuine negative control: same disposable Caddy, without importing
        # its private test CA. A generic network failure is NOT a valid TLS
        # rejection. Never allow ignore_https_errors or Chromium bypass flags.
        untrusted_home = os.path.join(home, "untrusted-browser-home")
        os.mkdir(untrusted_home, 0o700)
        untrusted = playwright.chromium.launch(
            headless=True, args=chromium_args,
            env={**os.environ, "HOME": untrusted_home},
        )
        try:
            negative_context = untrusted.new_context(ignore_https_errors=False)
            try:
                negative_page = negative_context.new_page()
                try:
                    negative_page.goto(PROBE, wait_until="domcontentloaded", timeout=20000)
                except PlaywrightError as error:
                    require("ERR_CERT_AUTHORITY_INVALID" in str(error),
                            "untrusted_browser_must_fail_ca_validation")
                else:
                    raise BrowserGateFailure("untrusted_browser_accepted_private_ca")
            finally:
                negative_context.close()
        finally:
            untrusted.close()

        browser = playwright.chromium.launch(headless=True, args=chromium_args)
        try:
            context = browser.new_context(
                ignore_https_errors=False,
                accept_downloads=False,
                service_workers="block",
            )
            blocked_network = []
            def restrict(route):
                # This route matches only URLs outside the exact trusted
                # synthetic HTTPS origin. Never forward or log those requests.
                blocked_network.append("unexpected_browser_origin")
                route.abort()
            context.route(DISALLOWED_NETWORK_URL, restrict)
            page = context.new_page()
            # CDP observes browser network-stack headers after interception.
            # This does not add or override any browser request header.
            wire_posts = ChromiumWirePostMetadata()
            cdp = context.new_cdp_session(page)
            cdp.on("Network.requestWillBeSent", wire_posts.on_request)
            cdp.on("Network.requestWillBeSentExtraInfo", wire_posts.on_extra_info)
            cdp.send("Network.enable")
            page.on("websocket", lambda _: blocked_network.append("unexpected_browser_websocket"))
            page.set_default_timeout(15000)
            # Unlike a Node API client, the page must complete full Chromium TLS
            # validation with only the disposable CA imported into private NSS.
            response = page.goto(PROBE, wait_until="domcontentloaded", timeout=20000)
            require(response is not None and response.status == 200, "probe_html_status")
            require(page.title() == "Lanveriq synthetic browser gate", "probe_html_origin")
            require(page.evaluate("window.isSecureContext") is True, "browser_not_secure")
            require(page.url == PROBE, "unexpected_browser_url")
            if nextjs_mode and not owner_web:
                # The same disposable Caddy HTTPS origin serves Next.js
                # pages and Spring API without any Next.js business proxy.
                verify_nextjs_same_origin(context)

            observed_posts = []
            def observe(request):
                # Capture Request references at issuance. requestfinished can
                # arrive after fetch() resolves with HTTP 403/204 headers, and
                # counting only completed responses races the final assertion.
                # Neither the callback nor the result prints request secrets.
                if request.method == "POST" and urlparse(request.url).path in (
                        "/api/v1/auth/login", "/api/v1/auth/logout"):
                    observed_posts.append(request)
            page.on("request", observe)

            def fetch(path, method="GET", form=None, csrf=None):
                return page.evaluate(
                    FETCH_SCRIPT,
                    {"path": path, "method": method, "form": form, "csrfToken": csrf},
                )

            strict_anonymous_401(fetch("/api/v1/auth/session"),
                                 "anonymous_session")
            strict_anonymous_401(fetch("/api/v1/devices"),
                                 "anonymous_devices")
            strict_anonymous_401(fetch("/api/v1/monitoring/overview"),
                                 "anonymous_overview")
            csrf = strict_json(fetch("/api/v1/auth/csrf"), 200, "csrf_prelogin").get("csrfToken")
            require_csrf(csrf, "csrf_prelogin_value")
            before = session_cookie(context)
            require(COOKIE not in page.evaluate("document.cookie"),
                    "httponly_visible_to_javascript")
            # A __Host- cookie must never be shared with purpose-separated
            # Agent or enrollment virtual hosts, including same-site subdomains.
            for other in ("agent.lanveriq.internal", "enroll.lanveriq.internal"):
                require(not any(c["name"] == COOKIE for c in
                                context.cookies(["https://" + other])),
                        "host_only_cookie_other_vhost")
            # A real browser form POST automatically sets Origin and Fetch Metadata;
            # never synthesize or override either header in page Javascript.
            denied = fetch("/api/v1/auth/login", "POST",
                           {"username": "synthetic-owner", "password": "wrong"}, None)
            require(denied["status"] == 403, "missing_csrf_must_be_403")
            strict_anonymous_401(fetch("/api/v1/auth/session"),
                                 "missing_csrf_must_remain_anonymous")
            login = fetch("/api/v1/auth/login", "POST",
                          {"username": "synthetic-owner", "password": password}, csrf)
            require(login["status"] == 204, "synthetic_browser_login")
            after = session_cookie(context)
            require(before != after, "session_fixation_rotation")
            for other in ("agent.lanveriq.internal", "enroll.lanveriq.internal"):
                require(not any(c["name"] == COOKIE for c in
                                context.cookies(["https://" + other])),
                        "authenticated_cookie_other_vhost")
            # The anonymous token must lose its authority after successful
            # session fixation and may never authorize authenticated logout.
            stale_logout = fetch("/api/v1/auth/logout", "POST", None, csrf)
            require(stale_logout["status"] == 403,
                    "prelogin_csrf_must_fail_after_fixation")
            csrf_after = strict_json(
                fetch("/api/v1/auth/csrf"), 200, "csrf_postlogin").get("csrfToken")
            require_csrf(csrf_after, "csrf_postlogin_value")
            require(csrf_after != csrf, "csrf_must_rotate_after_login")
            session = strict_json(fetch("/api/v1/auth/session"), 200, "session_authenticated")
            require(session == {"login": "synthetic-owner"}, "session_minimal_identity")
            devices = strict_json(fetch("/api/v1/devices?limit=50"), 200, "devices_scoped")
            require(devices.get("items") == [], "fresh_pg_must_have_no_devices")
            overview = strict_json(
                fetch("/api/v1/monitoring/overview"), 200, "overview_scoped")
            counters = ("total", "online", "stale", "offline",
                        "revoked", "pending", "retired")
            require(all(type(overview.get(key)) is int and overview[key] == 0
                        for key in counters), "fresh_pg_scoped_overview_empty")
            logout = fetch("/api/v1/auth/logout", "POST", None, csrf_after)
            require(logout["status"] == 204, "synthetic_browser_logout")
            strict_anonymous_401(fetch("/api/v1/auth/session"),
                                 "logout_must_invalidate_session")
            strict_anonymous_401(fetch("/api/v1/devices"),
                                 "logout_must_deny_devices")
            strict_anonymous_401(fetch("/api/v1/monitoring/overview"),
                                 "logout_must_deny_overview")
            # Read complete on-wire headers after all four browser fetches
            # have returned. Strictly require Origin and Fetch-Site on every
            # observed POST; never synthesize those headers in JavaScript.
            # Page request events independently prove four actual POSTs. CDP
            # verifies their browser-produced wire headers, not the provisional
            # headers visible to an intercepting Playwright route.
            require(len(observed_posts) == 4,
                    "real_browser_origin_fetch_metadata_post_count")
            for index, request in enumerate(observed_posts, 1):
                require(browser_post_metadata(request)[0],
                        "real_browser_origin_playwright_post_" + str(index))
            require_browser_post_metadata(wire_posts.checked_posts())
            if auth_ui_mode:
                # Only after the independent 4-POST security gate has passed.
                # The normal /login page remains disabled and unmodified.
                verify_nextjs_synthetic_auth_ui(context, password)
            require(not blocked_network, "browser_must_not_contact_external_origin_or_websocket")
            context.close()
            if multi_admin_mode:
                verify_nextjs_synthetic_multi_admin(browser, password, db_container)
            if owner_web:
                verify_local_owner_web(browser, password, db_container)
        finally:
            browser.close()
    print("MANUAL SYNTHETIC CHROMIUM PASS: trusted TLS with negative CA control, browser Origin/Fetch-Site, "
          "host-only HttpOnly Strict cookie, CSRF, rotation, login, scoped empty device/overview reads, anonymous denials and logout.")
    if owner_web:
        print("NOT PROVEN: real owner host, production login, external deployment.")
    elif nextjs_mode:
        print("MANUAL SYNTHETIC SAME-ORIGIN NEXT.JS PASS: real Caddy HTTPS Next.js "
              "preview pages and client navigation; disabled login; no automatic "
              "API or session cookie. Spring login remains isolated fixture-only.")
        if auth_ui_mode:
            print("MANUAL SYNTHETIC NEXT.JS AUTH UI PASS: disposable browser-mounted "
                  "Next.js client used Spring CSRF/login/session, authorized empty "
                  "device/overview reads, logout and post-logout 401; real CDP POST headers.")
            if multi_admin_mode:
                print("MANUAL SYNTHETIC NEXT.JS MULTI-ADMIN RBAC PASS: separate Chromium "
                      "cookies, real PG18 nonempty A/B scopes, 404, cache purge on "
                      "identity switch, live grant removal and account disable.")
                print("NOT PROVEN: production /login, real managed devices, "
                      "human UI review or authorized deployment.")
            else:
                print("NOT PROVEN: production /login wiring, nonempty two-admin browser RBAC, "
                      "real people, devices, Agent or production deployment.")
        else:
            print("NOT PROVEN: mounted Next.js browser credential UI, "
                  "multi-principal browser RBAC, real people/devices/Agent or deployment.")
    else:
        print("NOT PROVEN: actual Next.js runtime, multi-group RBAC, "
              "real people, devices or Agent.")


if __name__ == "__main__":
    try:
        main()
    except BrowserGateFailure as exc:
        print("FAIL: synthetic Chromium security gate: " + str(exc), file=sys.stderr)
        raise SystemExit(1) from None
    except Exception:
        # Never print Playwright traces/headers/credentials/session IDs on CI.
        print("FAIL: synthetic Chromium runtime or certificate trust failed",
              file=sys.stderr)
        raise SystemExit(1) from None
