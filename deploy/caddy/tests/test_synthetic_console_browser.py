"""Source-only browser security gate tests: no Docker, TLS, browser or data."""
from pathlib import Path
import ast
import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
HARNESS = ROOT / "tools/verify-agent-upstream-tls.sh"
WORKFLOW = ROOT / ".github/workflows/console-https-synthetic.yml"
BROWSER = ROOT / "tools/verify-synthetic-console-browser.py"
REFERENCE = ROOT / "deploy/caddy/Caddyfile.reference"


class SyntheticChromiumGateTest(unittest.TestCase):
    def test_browser_probe_is_milestone_or_manual_only_synthetic(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        script = HARNESS.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("browser_probe:", workflow)
        self.assertIn("default: false", workflow)
        # Tag pushes intentionally run all four isolated gates; manual
        # dispatch continues to default OFF to avoid accidental broad tests.
        # A routine main commit must never launch this expensive stack.
        self.assertIn("push:", workflow)
        self.assertIn("tags:", workflow)
        self.assertIn("'acceptance/v0.1-*'", workflow)
        self.assertNotIn("branches: [main]", workflow)
        self.assertNotIn("    paths:", workflow)
        self.assertIn("github.event_name == 'push' || inputs.browser_probe", workflow)
        self.assertIn("github.event_name == 'push' || inputs.nextjs_same_origin_probe", workflow)
        self.assertIn("github.event_name == 'push' || inputs.synthetic_auth_ui_probe", workflow)
        self.assertIn("github.event_name == 'push' || inputs.synthetic_multi_admin_probe", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertNotIn("pull_request:", workflow)
        self.assertIn("contents: read", workflow)
        self.assertNotIn("actions: write", workflow)
        self.assertNotIn("secrets.", workflow)
        self.assertIn('BROWSER_MODE="${LANVERIQ_SYNTHETIC_BROWSER_PROBE:-0}"', script)
        self.assertIn('[[ "$BROWSER_MODE" == 0 || "$CONSOLE_MODE" == 1 ]]', script)
        self.assertIn('if [[ "$BROWSER_MODE" == 1 ]]; then', script)
        self.assertIn('LANVERIQ_BROWSER_PYTHON', script)
        self.assertIn('verify-synthetic-console-session.sh', script)
        self.assertLess(script.index('verify-synthetic-console-session.sh'),
                        script.index('verify-synthetic-console-browser.py'))
        self.assertIn('playwright==1.64.1', workflow)
        self.assertIn('libnss3-tools', workflow)
        self.assertIn("if: ${{ github.event_name == 'push' || inputs.browser_probe }}", workflow)

    def test_ephemeral_only_caddy_probe_and_no_certificate_bypass(self):
        harness = HARNESS.read_text(encoding="utf-8")
        browser = BROWSER.read_text(encoding="utf-8")
        ref = REFERENCE.read_text(encoding="utf-8")
        self.assertIn('handle /__synthetic_browser_probe', harness)
        self.assertNotIn('__synthetic_browser_probe', ref)
        self.assertIn('certutil -d "sql:$BROWSER_HOME/.pki/nssdb" -A', harness)
        self.assertIn('ignore_https_errors=False', browser)
        self.assertIn('untrusted_browser_must_fail_ca_validation', browser)
        self.assertIn('untrusted_browser_accepted_private_ca', browser)
        self.assertIn('ERR_CERT_AUTHORITY_INVALID', browser)
        self.assertIn('env={**os.environ, "HOME": untrusted_home}', browser)
        self.assertIn('host_only_cookie_other_vhost', browser)
        self.assertIn('credentials: \'same-origin\'', browser)
        self.assertIn('session_fixation_rotation', browser)
        self.assertIn('prelogin_csrf_must_fail_after_fixation', browser)
        self.assertIn('authenticated_cookie_other_vhost', browser)
        self.assertIn('len(observed_posts) == 4', browser)
        self.assertIn('require_browser_post_metadata(observed_posts)', browser)
        self.assertIn('real_browser_origin_fetch_metadata_origin_post_', browser)
        self.assertIn('real_browser_origin_fetch_metadata_fetch_site_post_', browser)
        self.assertIn('csrf_must_rotate_after_login', browser)
        self.assertIn('real_browser_origin_fetch_metadata', browser)
        self.assertIn('strict_anonymous_401(fetch("/api/v1/devices")', browser)
        self.assertIn('strict_anonymous_401(fetch("/api/v1/monitoring/overview")', browser)
        self.assertIn('fresh_pg_scoped_overview_empty', browser)
        self.assertIn('logout_must_deny_overview', browser)
        self.assertIn('context.route(DISALLOWED_NETWORK_URL, restrict)', browser)
        self.assertNotIn('context.route("**/*", restrict)', browser)
        self.assertNotIn('route.continue_()', browser)
        self.assertIn('page.on("request", observe)', browser)
        self.assertNotIn('page.on("requestfinished", observe)', browser)
        self.assertIn('observed_posts.append(request)', browser)
        self.assertIn('browser_post_metadata(request)[0]', browser)
        self.assertIn('require_browser_post_metadata(wire_posts.checked_posts())', browser)
        self.assertIn('new_cdp_session(page)', browser)
        self.assertIn('Network.requestWillBeSentExtraInfo', browser)
        self.assertIn('Network.enable', browser)
        self.assertNotIn('Network.setExtraHTTPHeaders', browser)
        self.assertIn('page.on("websocket"', browser)
        self.assertIn('browser_must_not_contact_external_origin_or_websocket', browser)
        self.assertNotIn('--ignore-certificate-errors', harness + browser)
        self.assertNotIn('ignore_https_errors=True', browser)
        self.assertNotIn('context.tracing.start(', browser)
        self.assertNotIn('page.screenshot(', browser)

    def test_real_chromium_request_allowlist_never_reaches_agent_or_external_hosts(self):
        spec = importlib.util.spec_from_file_location("synthetic_browser_origin", BROWSER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        allowed = module.is_synthetic_console_url
        for url in (
            "https://console.lanveriq.internal/__synthetic_browser_probe",
            "https://console.lanveriq.internal/api/v1/auth/csrf",
            "https://console.lanveriq.internal/api/v1/auth/session",
            "https://console.lanveriq.internal/api/v1/devices?limit=50",
            "https://console.lanveriq.internal:443/api/v1/auth/login",
        ):
            with self.subTest(allowed=url):
                self.assertTrue(allowed(url))
        for url in (
            "http://console.lanveriq.internal/api/v1/auth/session",
            "https://agent.lanveriq.internal/api/v1/devices",
            "https://enroll.lanveriq.internal/",
            "https://console.lanveriq.internal:8443/api/v1/auth/login",
            "https://console.lanveriq.internal:444/",
            "https://127.0.0.1:443/",
            "https://console.lanveriq.internal.evil.test/",
            "https://console.lanveriq.internal@evil.test/",
            "https://user:password@console.lanveriq.internal/",
            "https://console.lanveriq.internal//other",
            "https://console.lanveriq.internal/path#fragment",
            "https://console.lanveriq.internal:invalid/",
            "wss://console.lanveriq.internal/api/v1/updates",
            "file:///etc/passwd",
            "data:text/html,hello",
        ):
            with self.subTest(rejected=url):
                self.assertFalse(allowed(url))

    def test_actual_browser_metadata_gate_never_accepts_missing_or_wrong_headers(self):
        spec = importlib.util.spec_from_file_location("synthetic_browser_metadata", BROWSER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        valid = [(True, True)] * 4
        module.require_browser_post_metadata(valid)
        for posts, expected in (
            (valid[:3], "real_browser_origin_fetch_metadata_post_count"),
            (valid + [(True, True)], "real_browser_origin_fetch_metadata_post_count"),
            ([(False, True)] + valid[1:],
             "real_browser_origin_fetch_metadata_origin_post_1"),
            (valid[:1] + [(True, False)] + valid[2:],
             "real_browser_origin_fetch_metadata_fetch_site_post_2"),
            (valid[:3] + [(False, False)],
             "real_browser_origin_fetch_metadata_origin_post_4"),
        ):
            with self.subTest(label=expected):
                with self.assertRaises(module.BrowserGateFailure) as failure:
                    module.require_browser_post_metadata(posts)
                self.assertEqual(str(failure.exception), expected)

    def test_cdp_final_headers_are_checked_without_storing_secrets(self):
        # CDP ExtraInfo is the source of network-stack Sec-Fetch-* values.
        # Events may arrive in any order; store only bools, not raw headers.
        spec = importlib.util.spec_from_file_location("synthetic_browser_wire", BROWSER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        login = module.CONSOLE + "/api/v1/auth/login"
        logout = module.CONSOLE + "/api/v1/auth/logout"

        recorder = module.ChromiumWirePostMetadata()
        def wire_event(request_id, origin=module.CONSOLE,
                       fetch_site="same-origin"):
            return {"requestId": request_id, "headers": {
                "Origin": origin, "Sec-Fetch-Site": fetch_site,
                "Cookie": "DO-NOT-STORE", "X-CSRF-TOKEN": "DO-NOT-STORE",
            }}
        recorder.on_extra_info(wire_event("p2"))  # Before request event.
        for i, url in enumerate((login, login, logout, logout), 1):
            recorder.on_request({"requestId": "p" + str(i), "request": {
                "method": "POST", "url": url, "postData": "DO-NOT-STORE",
            }})
        for i in (1, 3, 4):
            recorder.on_extra_info(wire_event("p" + str(i)))
        expected = [(True, True)] * 4
        self.assertEqual(recorder.checked_posts(), expected)
        self.assertEqual(set(recorder.metadata_by_id), {"p1", "p2", "p3", "p4"})
        self.assertNotIn("DO-NOT-STORE", str(recorder.__dict__))
        module.require_browser_post_metadata(recorder.checked_posts())

        wrong = module.ChromiumWirePostMetadata()
        for i, url in enumerate((login, login, logout, logout), 1):
            rid = "p" + str(i)
            wrong.on_request({"requestId": rid, "request": {
                "method": "POST", "url": url,
            }})
            hdr = wire_event(rid)
            if i == 1:
                del hdr["headers"]["Sec-Fetch-Site"]
            wrong.on_extra_info(hdr)
        with self.assertRaises(module.BrowserGateFailure) as failed:
            module.require_browser_post_metadata(wrong.checked_posts())
        self.assertEqual(str(failed.exception),
                         "real_browser_origin_fetch_metadata_fetch_site_post_1")

        absent = module.ChromiumWirePostMetadata()
        absent.on_request({"requestId": "missing", "request": {
            "method": "POST", "url": login,
        }})
        with self.assertRaises(module.BrowserGateFailure) as failed:
            absent.checked_posts()
        self.assertEqual(str(failed.exception),
                         "real_browser_origin_fetch_metadata_cdp_post_count")
        for i, url in enumerate((login, login, logout, logout), 1):
            absent.on_request({"requestId": str(i), "request": {
                "method": "POST", "url": url,
            }})
        with self.assertRaises(module.BrowserGateFailure) as failed:
            absent.checked_posts()
        self.assertEqual(str(failed.exception),
                         "real_browser_origin_fetch_metadata_cdp_post_count")

        missing_extra = module.ChromiumWirePostMetadata()
        for i, url in enumerate((login, login, logout, logout), 1):
            rid = str(i)
            missing_extra.on_request({"requestId": rid, "request": {
                "method": "POST", "url": url,
            }})
            if i != 3:
                missing_extra.on_extra_info(wire_event(rid))
        with self.assertRaises(module.BrowserGateFailure) as failed:
            missing_extra.checked_posts()
        self.assertEqual(str(failed.exception),
                         "real_browser_origin_fetch_metadata_wire_headers_post_3")

        blocked = module.ChromiumWirePostMetadata()
        blocked.on_request({"requestId": "outside", "request": {
            "method": "POST", "url": "https://outside.test/api/v1/auth/login",
        }})
        blocked.on_extra_info(wire_event("outside"))
        with self.assertRaises(module.BrowserGateFailure):
            blocked.checked_posts()

    def test_browser_post_headers_are_read_once_after_request_capture(self):
        # Preserve full-header checks (never infer Origin/Fetch-Site from URL).
        # The request event records actual POST references before any response
        # body drains, preventing requestfinished timing from reducing count.
        spec = importlib.util.spec_from_file_location("synthetic_browser_posts", BROWSER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        class FakeBrowserRequest:
            def __init__(self, headers):
                self._headers = headers
                self.calls = 0

            def all_headers(self):
                self.calls += 1
                return self._headers

        for headers, expected in (
            ({"origin": module.CONSOLE, "sec-fetch-site": "same-origin"}, (True, True)),
            ({"origin": module.CONSOLE}, (True, False)),
            ({"sec-fetch-site": "same-origin"}, (False, True)),
            ({"origin": "https://outside.invalid", "sec-fetch-site": "cross-site"},
             (False, False)),
        ):
            with self.subTest(fields=tuple(headers.keys())):
                req = FakeBrowserRequest(headers)
                self.assertEqual(module.browser_post_metadata(req), expected)
                self.assertEqual(req.calls, 1)

    def test_browser_header_observation_does_not_intercept_trusted_origin(self):
        # Playwright's route.continue_() can hide network-stack-owned
        # Sec-Fetch-* headers in request.all_headers(), even when the real
        # server actually receives them. Only non-Console URLs are routed.
        spec = importlib.util.spec_from_file_location("synthetic_browser_route", BROWSER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        untrusted_route = module.DISALLOWED_NETWORK_URL
        for url in (
            "https://console.lanveriq.internal",
            "https://console.lanveriq.internal/",
            "https://console.lanveriq.internal/__synthetic_browser_probe",
            "https://console.lanveriq.internal/api/v1/auth/login",
            "https://console.lanveriq.internal/api/v1/auth/logout",
            "https://console.lanveriq.internal:443/api/v1/auth/csrf",
            "https://console.lanveriq.internal/api/v1/devices?limit=50",
        ):
            with self.subTest(not_intercepted=url):
                self.assertTrue(module.is_synthetic_console_url(url))
                self.assertIsNone(untrusted_route.search(url))
        for url in (
            "http://console.lanveriq.internal/api/v1/auth/login",
            "https://agent.lanveriq.internal/api/v1/auth/login",
            "https://enroll.lanveriq.internal/",
            "https://console.lanveriq.internal:8443/api/v1/auth/login",
            "https://console.lanveriq.internal:444/api/v1/auth/login",
            "https://127.0.0.1:443/",
            "https://console.lanveriq.internal.evil.test/",
            "https://console.lanveriq.internal@evil.test/",
            "https://user:password@console.lanveriq.internal/",
            "https://console.lanveriq.internal//other",
            "https://console.lanveriq.internal/path#fragment",
            "wss://console.lanveriq.internal/api/v1/updates",
            "file:///etc/passwd",
        ):
            with self.subTest(abort=url):
                self.assertFalse(module.is_synthetic_console_url(url))
                self.assertIsNotNone(untrusted_route.search(url))

    def test_anonymous_browser_api_response_rejects_html_or_cacheable_401(self):
        spec = importlib.util.spec_from_file_location("synthetic_browser_401", BROWSER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        safe = {
            "status": 401,
            "contentType": "",
            "cacheControl": "private, no-store",
            "json": None,
        }
        module.strict_anonymous_401(safe, "synthetic")
        for mutated in (
            {"status": 403},
            {"contentType": "text/html; charset=utf-8"},
            {"cacheControl": "public, max-age=100"},
            {"cacheControl": "private, x-no-store"},
            {"json": {"login": "should-not-be-here"}},
        ):
            with self.subTest(rejected=tuple(mutated.keys())):
                response = {**safe, **mutated}
                with self.assertRaises(module.BrowserGateFailure):
                    module.strict_anonymous_401(response, "synthetic")

    def test_manual_nextjs_same_origin_bridge_is_explicit_opt_in_and_ui_stays_inert(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        harness = HARNESS.read_text(encoding="utf-8")
        browser = BROWSER.read_text(encoding="utf-8")
        reference = REFERENCE.read_text(encoding="utf-8")
        self.assertIn("nextjs_same_origin_probe:", workflow)
        self.assertIn("default: false", workflow)
        self.assertIn("inputs.nextjs_same_origin_probe", workflow)
        self.assertIn("inputs.browser_probe", workflow)
        self.assertIn("inputs.nextjs_same_origin_probe && !inputs.browser_probe", workflow)
        self.assertEqual(workflow.count("default: false"), 4)
        self.assertIn("synthetic_auth_ui_probe:", workflow)
        self.assertIn(
            "inputs.synthetic_auth_ui_probe && (!inputs.browser_probe || !inputs.nextjs_same_origin_probe)",
            workflow)
        self.assertIn('LANVERIQ_SYNTHETIC_AUTH_UI_PROBE', workflow)
        self.assertIn('node tools/install-synthetic-auth-fixture.mjs', workflow)
        self.assertIn('verify_nextjs_synthetic_auth_ui(context, password)', browser)
        self.assertIn('synthetic_nextjs_auth_wire_fetch_site_', browser)
        self.assertIn('AUTH_UI_MODE="${LANVERIQ_SYNTHETIC_AUTH_UI_PROBE:-0}"', harness)
        self.assertIn('"$AUTH_UI_MODE" == 0 || "$NEXTJS_MODE" == 1', harness)
        self.assertNotIn('synthetic-only-auth-probe', reference)
        self.assertIn("Declare exact synthetic acceptance scope (request, not pass)", workflow)
        self.assertIn("Verified result", workflow)
        self.assertIn('>> "$GITHUB_STEP_SUMMARY"', workflow)
        self.assertIn("SKIPPED (browser_probe=false)", workflow)
        self.assertIn("SKIPPED (nextjs_same_origin_probe=false)", workflow)
        self.assertIn("A green workflow only proves the requested gates", workflow)
        self.assertIn("pnpm install --frozen-lockfile", workflow)
        self.assertIn("pnpm run verify:routes", workflow)
        self.assertIn("next start --hostname 127.0.0.1 --port 3100", workflow)
        self.assertIn('LANVERIQ_SYNTHETIC_NEXTJS_PROBE', workflow)
        self.assertIn('NEXTJS_MODE="${LANVERIQ_SYNTHETIC_NEXTJS_PROBE:-0}"', harness)
        self.assertIn('"$NEXTJS_MODE" == 0 || "$BROWSER_MODE" == 1', harness)
        self.assertIn('handle /api/v1/*', harness)
        self.assertIn('reverse_proxy http://127.0.0.1:3100', harness)
        self.assertIn('header_up Host 127.0.0.1:3100', harness)
        self.assertIn('header_up Host console.lanveriq.internal:443', harness)
        self.assertNotIn("reverse_proxy http://127.0.0.1:3100", reference)
        self.assertNotIn("handle /api/v1/*", reference)
        self.assertIn("verify_nextjs_same_origin(context)", browser)
        self.assertIn("same_origin_nextjs_must_not_request_business_api", browser)
        self.assertIn('startswith(("/api/", "/actuator/"))', browser)
        self.assertIn("same_origin_nextjs_must_not_open_websocket", browser)
        self.assertIn("same_origin_nextjs_navigation_must_not_open_websocket", browser)
        self.assertIn("same_origin_nextjs_must_not_create_session", browser)
        self.assertIn("same_origin_login_submit_must_remain_disabled", browser)
        self.assertIn("same_origin_nextjs_client_navigation", browser)
        self.assertIn('page.wait_for_url(CONSOLE + "/devices"', browser)
        self.assertNotIn("LANVERIQ_CONSOLE_AUTH_ENABLED", workflow)
        self.assertNotIn("ignore_https_errors=True", browser)
        self.assertNotIn("--ignore-certificate-errors", workflow + harness + browser)

    def test_mounted_auth_fixture_is_solely_manual_and_keeps_independent_gates(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        browser = BROWSER.read_text(encoding="utf-8")
        harness = HARNESS.read_text(encoding="utf-8")
        installer = (ROOT / "apps/web/tools/install-synthetic-auth-fixture.mjs"
                     ).read_text(encoding="utf-8")
        route_guard = (ROOT / "apps/web/tools/verify-route-contract.mjs"
                       ).read_text(encoding="utf-8")
        source = (ROOT / "apps/web/src/synthetic-only-auth-probe.tsx"
                  ).read_text(encoding="utf-8")
        normal_page = (ROOT / "apps/web/src/app/(auth)/login/page.tsx"
                       ).read_text(encoding="utf-8")

        self.assertIn("src/app/synthetic-auth-probe", route_guard)
        self.assertIn("src/app/synthetic-multi-admin-probe", route_guard)
        self.assertIn("synthetic_multi_admin_probe:", workflow)
        self.assertIn("inputs.synthetic_multi_admin_probe && (!inputs.browser_probe || !inputs.nextjs_same_origin_probe || !inputs.synthetic_auth_ui_probe)", workflow)
        self.assertIn('MULTI_ADMIN_MODE="${LANVERIQ_SYNTHETIC_MULTI_ADMIN_PROBE:-0}"', harness)
        self.assertIn('verify_nextjs_synthetic_multi_admin(browser, password, db_container)', browser)
        self.assertIn("seed-synthetic-multi-admin.sql", browser)
        self.assertIn("multi_admin_isolated_session_cookies", browser)
        # The new product-shaped UI is unmounted in normal Next.js routes
        # and is exercised only after all four synthetic browser gates.
        self.assertIn("synthetic-console-candidate", browser)
        self.assertIn("candidate_console_exact_scoped_device_membership", browser)
        self.assertIn("candidate_console_authorized_tablist", browser)
        self.assertIn("candidate_console_devices_view_scoped_rows", browser)
        self.assertIn("candidate_console_devices_view_hides_monitoring", browser)
        self.assertIn("candidate_console_monitoring_view_hides_directory", browser)
        self.assertIn("candidate_console_monitoring_view_server_total", browser)
        self.assertIn("candidate_console_logout_removes_authorized_navigation", browser)
        self.assertIn("candidate_console_identity_change_resets_view", browser)
        self.assertIn("SYNTHETIC SCOPED CONSOLE VIEWS PASS", browser)
        self.assertIn("SYNTHETIC MULTI-ROUTE SESSION PASS", browser)
        self.assertIn("route_boundary_each_url_rechecks_server_session", browser)
        self.assertIn("route_boundary_anonymous_edge_http_401", browser)
        self.assertIn("route_boundary_anonymous_edge_no_nextjs_html", browser)
        self.assertIn("route_boundary_forged_session_edge_http_401", browser)
        self.assertIn("route_boundary_logout_edge_http_401", browser)
        self.assertIn("route_boundary_disabled_edge_http_401", browser)
        self.assertIn("route_boundary_authenticated_html_no_store", browser)
        self.assertIn("SYNTHETIC EDGE HTML AUTH PASS", browser)
        self.assertIn("SYNTHETIC EDGE RSC AUTH PASS", browser)
        self.assertIn("route_boundary_anonymous_rsc_prefetch_401", browser)
        self.assertIn("route_boundary_authorized_rsc_missing_no_store", browser)
        self.assertIn("route_boundary_authorized_rsc_redirected_outside_target", browser)
        self.assertIn("route_boundary_authorized_rsc_missing_component_mime", browser)
        self.assertIn("redirect:'follow'", browser)
        self.assertIn("text/x-component", browser)
        self.assertIn("route_boundary_forged_edge_header_still_spring_401", browser)
        # The next server refuses direct HTTP without a secret generated
        # specifically for one disposable run, not a client cookie.
        installer = (ROOT / "apps/web/tools/install-synthetic-auth-fixture.mjs"
                     ).read_text(encoding="utf-8")
        self.assertIn("timingSafeEqual", installer)
        self.assertIn("process.env.LANVERIQ_SYNTHETIC_EDGE_SECRET", installer)
        self.assertIn("x-lanveriq-synthetic-edge-token", installer)
        self.assertIn("notFound()", installer)
        self.assertIn("export function proxy(request: NextRequest)", installer)
        self.assertIn("matcher: ['/synthetic-console-route/:path*']", installer)
        self.assertIn("return new NextResponse('Not found', {status: 404", installer)
        self.assertIn("'Cache-Control': 'no-store'", installer)
        origin = (ROOT / "apps/web/tools/verify-synthetic-nextjs-origin.py"
                  ).read_text(encoding="utf-8")
        self.assertIn("direct_origin_rsc_prefetch_must_404", origin)
        self.assertIn("direct_origin_forged_cookie_must_404", origin)
        self.assertIn("nextjs_nonloopback_tcp_must_be_unreachable", origin)
        self.assertIn("SYNTHETIC NEXTJS ORIGIN ISOLATION PASS", origin)
        self.assertIn("route_boundary_revoked_group_no_rows", browser)
        # Fail closed: the native proxy's HTML forward-auth guard is installed
        # exclusively in this disposable runner, not a deployable Caddyfile.
        tls_harness = (ROOT / "tools/verify-agent-upstream-tls.sh"
                       ).read_text(encoding="utf-8")
        reference = (ROOT / "deploy/caddy/Caddyfile.reference"
                     ).read_text(encoding="utf-8")
        self.assertIn('handle /synthetic-console-route/*', tls_harness)
        self.assertIn('forward_auth https://127.0.0.1:8443', tls_harness)
        self.assertIn('request_header -X-Lanveriq-Synthetic-Edge-*', tls_harness)
        self.assertIn('header_up X-Lanveriq-Synthetic-Edge-Token', tls_harness)
        self.assertIn('LANVERIQ_SYNTHETIC_EDGE_SECRET', tls_harness)
        self.assertIn('uri /api/v1/auth/session', tls_harness)
        self.assertIn('tls_client_auth /etc/lanveriq/pki/caddy-upstream-client.crt', tls_harness)
        self.assertIn('header_up Host console.lanveriq.internal:443', tls_harness)
        self.assertNotIn('forward_auth', reference)
        self.assertNotIn('X-Lanveriq-Synthetic-Edge-Token', reference)
        self.assertNotIn('synthetic-console-route', reference)
        self.assertIn("route_boundary_real_browser_post_metadata", browser)
        staged_route = (ROOT / "apps/web/src/staged-console-route-boundary.tsx"
                        ).read_text(encoding="utf-8")
        self.assertIn("data-route-state={status}", staged_route)
        self.assertIn("auth.session()", staged_route)
        self.assertIn("isConsistentScopedDirectoryPage(page, metrics)", staged_route)
        # PF-07: the route owns a single operation scope. Cancellation must
        # invalidate the old epoch and ownership before abort callbacks run.
        self.assertIn("useState(createRouteOperationScope)", staged_route)
        self.assertIn("epoch += 1;\n    const previous = active;\n"
                      "    active = null;\n    focusPending = false;\n"
                      "    previous?.abort();", staged_route)
        self.assertIn("const pending = focusPending && active !== null && !active.signal.aborted;", staged_route)
        self.assertIn("return active === controller && !controller.signal.aborted;", staged_route)
        self.assertIn("return epoch === token && owns(controller);", staged_route)
        self.assertIn("return epoch === token && active !== null && !active.signal.aborted;", staged_route)
        self.assertIn("if (operation.owns(controller)) erase();", staged_route)
        self.assertIn("if (!operation.isCurrentEpoch(token)) return;\n"
                      "    operation.invalidate();\n    erase();", staged_route)
        self.assertIn("const lock = () => {\n      operation.invalidate();\n"
                      "      erase();", staged_route)
        self.assertIn("function cancelPending() {\n"
                      "    if (status !== 'checking' && status !== 'working') return;\n"
                      "    operation.invalidate();", staged_route)
        self.assertIn("if(operation.isCurrentEpoch(managementEpoch))void refresh();", staged_route)
        self.assertIn("lockCurrentOperation(feedEpoch)", staged_route)
        self.assertIn("lockCurrentOperation(managementEpoch)", staged_route)
        self.assertIn('href={ROOT + \'/\' + item.id}', staged_route)
        guard = (ROOT / "apps/web/tools/verify-route-contract.mjs"
                 ).read_text(encoding="utf-8")
        self.assertIn("src/app/synthetic-console-route", guard)
        self.assertFalse((ROOT / "apps/web/src/app/synthetic-console-route").exists())
        self.assertIn("candidate_console_revoked_scope_no_rows", browser)
        self.assertIn("candidate_console_disabled_metrics_cleared", browser)
        self.assertIn("candidate_console_hidden_tab_erases_rows", browser)
        self.assertIn("candidate_console_hidden_tab_erases_metrics", browser)
        self.assertIn("candidate_console_hidden_tab_erases_identity", browser)
        self.assertIn("candidate_console_hidden_tab_requires_logout", browser)
        self.assertIn("SYNTHETIC CONSOLE LIFECYCLE PASS", browser)
        candidate = (ROOT / "apps/web/src/staged-console-workspace.tsx"
                     ).read_text(encoding="utf-8")
        self.assertIn("operationEpoch.current += 1", candidate)
        self.assertIn('role="tablist"', candidate)
        self.assertIn('role="tabpanel"', candidate)
        self.assertIn('tabIndex={activeView === view.id ? 0 : -1}', candidate)
        self.assertIn('setActiveView(\'overview\')', candidate)
        self.assertIn("event.key === 'ArrowRight'", candidate)
        self.assertIn("event.key === 'Home'", candidate)
        self.assertIn("key={principal} state={directory}", candidate)
        self.assertIn("epoch !== operationEpoch.current", candidate)
        self.assertIn("isConsistentScopedDirectoryPage(page, parsed)", candidate)
        overview = (ROOT / "apps/web/src/lib/staged-console-overview.ts"
                    ).read_text(encoding="utf-8")
        self.assertIn("overview.total < visible", overview)
        # PF-05: the initial complete page must match the total, whereas a
        # later page is only a suffix of the already authorized directory.
        # Preserve the strict first-page and has-more checks.
        self.assertIn("afterCursor=false", overview)
        self.assertIn("if (directory.hasMore) return overview.total > visible", overview)
        self.assertIn("return afterCursor || overview.total === visible", overview)
        self.assertIn("row.groupId===b.rows[i].groupId", overview)
        self.assertIn("row.id===b.rows[i].id", overview)
        overview_tests = (ROOT / "apps/web/src/lib/staged-console-overview.test.ts"
                          ).read_text(encoding="utf-8")
        self.assertIn("expect(isConsistentScopedDirectoryPage(page,overview)).toBe(false)", overview_tests)
        self.assertIn("expect(isConsistentScopedDirectoryPage(page,overview,true)).toBe(true)", overview_tests)
        self.assertIn("document.addEventListener('visibilitychange'", candidate)
        self.assertIn("window.addEventListener('pagehide'", candidate)
        self.assertIn("client.clear();", candidate)
        self.assertIn("status === 'locked'", candidate)
        self.assertIn("response === 'signed_out' ? 'signed_out' : 'locked'", candidate)
        # The candidate is not activated by ordinary Next.js pages.
        self.assertFalse((ROOT / "apps/web/src/app/synthetic-console-candidate").exists())
        self.assertIn("SYNTHETIC STAGED CONSOLE UI PASS", browser)
        installer = (ROOT / "apps/web/tools/install-synthetic-auth-fixture.mjs"
                     ).read_text(encoding="utf-8")
        guard = (ROOT / "apps/web/tools/verify-route-contract.mjs"
                 ).read_text(encoding="utf-8")
        self.assertIn("src/app/synthetic-console-candidate", installer)
        self.assertIn("src/app/synthetic-console-candidate", guard)
        self.assertIn("staged-console-workspace", guard)
        self.assertFalse((ROOT / "apps/web/src/app/synthetic-console-candidate").exists())
        self.assertFalse((ROOT / "apps/web/src/app/synthetic-multi-admin-probe").exists())
        self.assertIn("GITHUB_ACTIONS", installer)
        self.assertIn("synthetic_auth_ui_probe:", workflow)
        self.assertIn("verify:routes", workflow)
        self.assertLess(workflow.index("pnpm run verify:routes"),
                        workflow.index("node tools/install-synthetic-auth-fixture.mjs"))
        self.assertIn("LANVERIQ_SYNTHETIC_AUTH_UI_PROBE", installer)
        self.assertIn('node tools/install-synthetic-auth-fixture.mjs', workflow)
        self.assertIn('verify_nextjs_synthetic_auth_ui(context, password)', browser)
        self.assertIn('wire.checked_posts(expected_count=2)', browser)
        self.assertIn('AUTH_UI_MODE="${LANVERIQ_SYNTHETIC_AUTH_UI_PROBE:-0}"', harness)
        self.assertIn("createStagedNextConsoleAuth", source)
        self.assertIn("createStagedConsoleReader", source)
        self.assertNotIn("synthetic-only-auth-probe", normal_page)
        self.assertFalse(
            (ROOT / "apps/web/src/app/synthetic-auth-probe").exists())
        self.assertIn("LANVERIQ_SYNTHETIC_AUTH_UI_PROBE", workflow)
        self.assertNotIn("LANVERIQ_CONSOLE_AUTH_ENABLED", workflow)
        self.assertNotIn("ignore_https_errors=True", browser)

    def test_nonempty_chromium_fixture_respects_real_login_rate_limit(self):
        browser = BROWSER.read_text(encoding="utf-8")
        sql = (ROOT / "apps/server/tools/seed-synthetic-multi-admin.sql"
               ).read_text(encoding="utf-8")
        ui = (ROOT / "apps/web/src/synthetic-only-multi-admin-probe.tsx"
              ).read_text(encoding="utf-8")
        limiter = (ROOT / "apps/server/src/main/java/com/lanveriq/server/security/ConsoleLoginRateLimiter.java"
                   ).read_text(encoding="utf-8")
        self.assertIn("limit.capacity(5)", limiter)
        # The baseline curl/Chromium/Next.js probes already use the owner
        # account. The multi-admin phase must never consume more of that
        # same owner's strict real password-check allowance.
        self.assertIn("'synthetic-browser-a'", sql)
        self.assertIn("'synthetic-browser-b'", sql)
        self.assertIn("'synthetic-browser-a': {", ui)
        self.assertNotIn("'synthetic-owner': {", ui)
        self.assertIn('login(page_a, "synthetic-browser-a",', browser)
        self.assertIn('login(page_b, "synthetic-browser-b",', browser)
        self.assertNotIn('login(page_a, "synthetic-owner",', browser)
        self.assertIn("multi_admin_synthetic_pg_mutation_failed", browser)
        self.assertIn("multi_admin_runtime_", browser)
        self.assertIn("sorted(actual_labels) == sorted(expected_labels)", browser)
        self.assertIn("len(set(actual_labels)) == len(actual_labels)", browser)
        self.assertIn("multi_admin_\" + label + \"_login_state_", browser)
        # Fixed diagnostic labels only: never emit raw headers/credentials.
        self.assertNotIn("print(completed.stderr)", browser)
        self.assertNotIn("print(password)", browser)

    def test_disposable_caddy_config_generation_keeps_api_and_nextjs_separate(self):
        # Execute only the embedded Python template renderer against a COPY
        # of the checked-in reference; no Caddy, Docker, browser or listener.
        source = HARNESS.read_text(encoding="utf-8")
        match = re.search(
            r'''python3 - "\$CADDY_REFERENCE" "\$BROWSER_MODE" "\$NEXTJS_MODE" "\$OWNER_WEB_MODE" "\$PF05_WSS_MODE" <<'PY'\n(.*?)\nPY''',
            source, re.DOTALL,
        )
        self.assertIsNotNone(match)
        renderer = match.group(1)
        ast.parse(renderer)
        original = REFERENCE.read_text(encoding="utf-8")
        marker = 'respond "Console not enabled in this reference configuration" 503'
        self.assertEqual(original.count(marker), 1)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "Caddyfile.synthetic"
            for browser_mode, nextjs_mode, owner_mode, wss_mode in (
                ("0", "0", "0", "0"), ("1", "0", "0", "0"),
                ("1", "1", "0", "0"), ("1", "1", "1", "0"),
                ("1", "1", "0", "1"),
            ):
                with self.subTest(browser=browser_mode, nextjs=nextjs_mode,
                                  owner=owner_mode, wss=wss_mode):
                    path.write_text(original, encoding="utf-8")
                    subprocess.run(
                        [sys.executable, "-c", renderer, str(path),
                         browser_mode, nextjs_mode, owner_mode, wss_mode],
                        check=True, capture_output=True, text=True,
                    )
                    result = path.read_text(encoding="utf-8")
                    self.assertNotIn(marker, result)
                    self.assertEqual(result.count(
                        "reverse_proxy https://127.0.0.1:8443"), 2 + int(wss_mode))
                    self.assertEqual(result.count("handle /ws {"), int(wss_mode))
                    self.assertNotIn("handle /ws/*", result)
                    if wss_mode == "1":
                        ws = result.split("handle /ws {", 1)[1].split("handle /api/v1/* {", 1)[0]
                        self.assertEqual(ws.count("reverse_proxy https://127.0.0.1:8443"), 1)
                        self.assertIn("versions 1.1\n", ws)
                        self.assertNotIn("versions 1.1 2", ws)
                        self.assertIn("tls_client_auth /etc/lanveriq/pki/caddy-upstream-client.crt /etc/lanveriq/pki/caddy-upstream-client.key", ws)
                        self.assertIn("tls_trust_pool file /etc/lanveriq/pki/backend-server-ca.pem", ws)
                        self.assertIn("tls_server_name spring-backend.lanveriq.internal", ws)
                        self.assertIn("header_up Host console.lanveriq.internal:443", ws)
                        self.assertIn("header_up -X-Lanveriq-Verified-Client-*", ws)
                        self.assertNotIn("reverse_proxy http://127.0.0.1:3100", ws)
                        self.assertNotIn("tls_insecure_skip_verify", ws)
                    self.assertEqual(
                        "handle /__synthetic_browser_probe" in result,
                        browser_mode == "1",
                    )
                    self.assertEqual(
                        "handle /api/v1/*" in result, nextjs_mode == "1")
                    self.assertEqual(
                        "reverse_proxy http://127.0.0.1:3100" in result,
                        nextjs_mode == "1")
                    self.assertEqual("handle /login {" in result, owner_mode == "1")
                    self.assertEqual("handle /devices {" in result, owner_mode == "1")
                    self.assertEqual("handle /_next/static/* {" in result, owner_mode == "1")
                    self.assertEqual("handle /synthetic-console-route/* {" in result,
                                     nextjs_mode == "1" and owner_mode == "0")
                    if owner_mode == "1":
                        self.assertNotIn("handle /devices/*", result)
                        device_page = result.split("handle /devices {", 1)[1].split("handle /_next/static/* {", 1)[0]
                        self.assertIn("request_header -X-Lanveriq-Local-Probe-Edge", device_page)
                        self.assertIn("uri /api/v1/auth/session", device_page)
                        self.assertLess(device_page.index("forward_auth "), device_page.index("reverse_proxy http://127.0.0.1:3100"))
                        self.assertIn("header_up X-Lanveriq-Local-Probe-Edge {$LANVERIQ_SYNTHETIC_EDGE_SECRET}", device_page)
                        self.assertIn('respond "Not found" 404', result)
                    self.assertIn(
                        "header_up Host console.lanveriq.internal:443", result)
                    self.assertIn(
                        "respond \"Pairing not enabled in this reference configuration\" 503",
                        result)
        self.assertEqual(REFERENCE.read_text(encoding="utf-8"), original)

    def test_pf07_web_observation_preserves_disposable_scope_and_exact_pages(self):
        browser = (ROOT / "tools/verify-synthetic-rust-chain-browser.py").read_text(encoding="utf-8")
        tree = ast.parse(browser)
        functions = {node.name: ast.get_source_segment(browser, node) for node in tree.body
                     if isinstance(node, ast.FunctionDef)}
        observer = functions["install_pf07_web_observer"]
        report = functions["report_pf07_web_observation"]
        scope = functions["verify_pf05_paginated_scope"]
        for token in ("largest-contentful-paint", "layout-shift", "hadRecentInput",
                      "durationThreshold: 16", "interactionId", "size >= 64",
                      "setResourceTimingBufferSize(512)", "resource_overflow",
                      "observer.takeRecords()", "max_observed_interaction_ms"):
            self.assertIn(token, observer)
        for token in ("api_kinds: apiKinds", "apiKinds[kind]++",
                      "'session'", "'csrf'", "'directory'", "'overview'", "'detail'", "'other'"):
            self.assertIn(token, observer)
        for token in ("fetch(", "new WebSocket(", "document.querySelector",
                      "console.log", "entry.element", "entry.target"):
            self.assertNotIn(token, observer)
        self.assertIn("setTimeout(resolve, 1000)", report)
        self.assertIn("allow_nan=False", report)
        self.assertIn("browser_interaction_count", observer)
        self.assertIn("first_authoritative_ms", report)
        self.assertIn("for round_no in range(1,4):", scope)
        self.assertIn("accepted.clear()", scope)
        self.assertIn("PF07_WEB_PAGE_TURNS=", scope)
        self.assertIn('control.press("Enter")', scope)
        self.assertIn("document.activeElement===heading", scope)
        self.assertIn('name="查看PF05Page10的详情").press("Enter")', scope)
        self.assertIn('name="返回监控列表").press("Enter")', scope)
        self.assertIn("PASS: PF-07 explicit pagination and detail result keyboard focus", scope)
        self.assertEqual(scope.count("measure_pf05_authorized_http(page"), 1)
        self.assertEqual(scope.count('changed=sql("WITH changed AS'), 1)
        self.assertLess(scope.index("navigation_start=time.monotonic_ns()"),
                        scope.index('page.goto(ORIGIN+"/synthetic-console-route/monitoring"'))
        self.assertLess(scope.index("verify(first_ids,first_labels,1)"),
                        scope.index("first_authoritative_ms=round("))
        self.assertLess(scope.index("pf05_page_disposable_scope"),
                        scope.index("install_pf07_web_observer(page)"))
        self.assertLess(scope.index("install_pf07_web_observer(page)"),
                        scope.index('page.goto(ORIGIN+"/synthetic-console-route/monitoring"'))
        self.assertLess(scope.index("verify(first_ids,first_labels,1)"),
                        scope.index('"initial_authorized_page"'))
        self.assertLess(scope.index('"after_five_page_turns"'),
                        scope.index("measure_pf05_authorized_http(page"))
        for token in ("pf05_page_exact_subscription_and_dom",
                      "pf05_page_same_count_revoked_subscription_erases",
                      "pf05_page_no_automatic_retry_after_replacement",
                      "pf05_page_exact_cleanup"):
            self.assertIn(token, scope)

    def test_pf05_early_commit_probe_precedes_credential_expiry(self):
        script = HARNESS.read_text(encoding="utf-8")
        browser = (ROOT / "tools/verify-synthetic-rust-chain-browser.py").read_text(encoding="utf-8")
        ast.parse(browser)
        early = script.index('--pf05-commit "$TMP"')
        self.assertLess(early, script.index("SET issued_at=clock_timestamp() - INTERVAL '2 hours'"))
        self.assertIn('DB_BEFORE="$(db_latest)"', script[early:early+240])
        trust = script.split("prepare_browser_trust() {", 1)[1].split("\n}\n", 1)[0]
        self.assertEqual(trust.count('certutil -d "sql:$BROWSER_HOME/.pki/nssdb" -N'), 1)
        self.assertIn('[[ -n "${BROWSER_HOME:-}" ]]', trust)
        self.assertIn('return', trust)
        self.assertIn('BROWSER_HOME="$TMP/chromium-private-home"', trust)
        # PF-01 intentionally owns a different private trust store; do not
        # count its initialization as a duplicate PF-05 initialization.
        self.assertEqual(script.count('certutil -d "sql:$BROWSER_HOME/.pki/nssdb" -N'), 2)
        self.assertIn('BROWSER_HOME="$TMP/pf01-browser-home"', script)
        self.assertIn('3<<< "$SYNTHETIC_PASSWORD"', script[early:early+120])
        for required in ("pf05_commit_exact_ack", "pf05_commit_exact_pg18_receipt",
                         "pf05_commit_hint_then_rest", "pf05_commit_new_authoritative_dom",
                         "pf05_replay_no_mutation", "pf05_replay_no_hint_or_external_origin"):
            self.assertIn(required, browser)
        self.assertNotIn("ignore_https_errors=True", browser)
        # The bounded benchmark stays inside the same guarded early-commit
        # function, after the original replay negative and browser shutdown.
        tree = ast.parse(browser)
        commit = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                      and node.name == "verify_pf05_committed_heartbeat")
        body = ast.get_source_segment(browser, commit)
        self.assertLess(body.index("pf05_commit_hosted_scope"), body.index("def measure_heartbeat_http"))
        self.assertLess(body.index("pf05_replay_no_hint_or_external_origin"),
                        body.index("    measure_heartbeat_http()"))
        for required in ("ThreadPoolExecutor(max_workers=callers)",
                         "for round_no in range(1,HEARTBEAT_HTTP_ROUNDS+1)",
                         "order = HEARTBEAT_HTTP_CALLERS if round_no%2 else HEARTBEAT_HTTP_CALLERS[::-1]",
                         "range(HEARTBEAT_HTTP_SAMPLES)", "range(HEARTBEAT_HTTP_WARMUPS)", "post_wire(encoded)",
                         "ack[\"request_id\"]==rid", "durable==len(ids)",
                         'after["count"]==start_receipt["count"]+len(ids)',
                         "pf07_heartbeat_http_exact_durable_receipts"):
            self.assertIn(required, body)
        self.assertNotIn("--retry", body)
        self.assertNotIn("--insecure", body)
        # Evaluate only the fixed integer workload declarations (no imports,
        # network or browser execution). The late verifier must include the
        # exact same count, not relax equality or count observed rows.
        names = {"HEARTBEAT_HTTP_ROUNDS", "HEARTBEAT_HTTP_CALLERS",
                 "HEARTBEAT_HTTP_WARMUPS", "HEARTBEAT_HTTP_SAMPLES",
                 "HEARTBEAT_HTTP_RECEIPTS"}
        declarations = [node for node in tree.body if isinstance(node, ast.Assign)
                        and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                        and node.targets[0].id in names]
        self.assertEqual(len(declarations), 5)
        values = {node.targets[0].id: ast.literal_eval(node.value)
                  for node in declarations if node.targets[0].id != "HEARTBEAT_HTTP_RECEIPTS"}
        self.assertEqual(values, {"HEARTBEAT_HTTP_ROUNDS":3,"HEARTBEAT_HTTP_CALLERS":(1,4),
                                  "HEARTBEAT_HTTP_WARMUPS":4,"HEARTBEAT_HTTP_SAMPLES":32})
        receipt_expression = next(node.value for node in declarations
                                  if node.targets[0].id == "HEARTBEAT_HTTP_RECEIPTS")
        self.assertEqual(ast.dump(receipt_expression), ast.dump(ast.parse(
            "HEARTBEAT_HTTP_ROUNDS * len(HEARTBEAT_HTTP_CALLERS) * "
            "(HEARTBEAT_HTTP_WARMUPS + HEARTBEAT_HTTP_SAMPLES)", mode="eval").body))
        self.assertIn("heartbeat_count += 1 + HEARTBEAT_HTTP_RECEIPTS", browser)
        self.assertIn("WHERE r.device_id=d.id)={heartbeat_count}", browser)
        self.assertIn("fields[2] == str(heartbeat_count)", browser)

    def test_browser_assertions_import_without_playwright_or_network(self):
        spec = importlib.util.spec_from_file_location("synthetic_browser_gate", BROWSER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(
            module.strict_json(
                {"status": 200, "cacheControl": "private, no-store",
                 "contentType": "application/json", "json": {"items": []}},
                200, "synthetic"),
            {"items": []},
        )
        with self.assertRaises(module.BrowserGateFailure):
            module.strict_json(
                {"status": 200, "cacheControl": "private, max-age=60",
                 "contentType": "application/json", "json": {}},
                200, "reject_cacheable",
            )
        with self.assertRaises(module.BrowserGateFailure):
            module.strict_json(
                {"status": 200, "cacheControl": "private, x-no-store",
                 "contentType": "application/json", "json": {}},
                200, "reject_fake_no_store",
            )


if __name__ == "__main__":
    unittest.main()
