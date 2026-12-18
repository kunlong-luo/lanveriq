"""Source-only regression guard for opt-in synthetic Spring Console flags.

The manual Caddy/Tomcat/PostgreSQL test harness uses a 0/1 shell switch.
Spring @ConditionalOnProperty(havingValue="true") requires literal "true".
This test never runs a server, container, agent, or network request.
"""

from pathlib import Path
import ast
import re
import unittest

ROOT = Path(__file__).resolve().parents[3]
HARNESS = ROOT / "tools/verify-agent-upstream-tls.sh"
SPRING_SECURITY = ROOT / "apps/server/src/main/java/com/lanveriq/server/security"
FLAGS = (
    "lanveriq.console.auth.enabled",
    "lanveriq.device-directory.enabled",
    "lanveriq.device-directory.http-enabled",
    "lanveriq.monitoring.overview-http-enabled",
)


class SyntheticConsoleBooleanFlagsTest(unittest.TestCase):
    def test_default_off_and_boolean_literal_conversion(self):
        script = HARNESS.read_text(encoding="utf-8")
        self.assertIn('CONSOLE_MODE="${LANVERIQ_SYNTHETIC_CONSOLE_SESSION:-0}"', script)
        self.assertRegex(
            script,
            re.compile(
                r"CONSOLE_ENABLED=false\s+"
                r'if \[\[ "\$CONSOLE_MODE" == 1 \]\]; then\s+'
                r"CONSOLE_ENABLED=true\s+fi"
            ),
        )
        self.assertIn('[[ "$CONSOLE_MODE" == 0 || "$CONSOLE_MODE" == 1 ]]', script)
        self.assertIn('[[ "$CONSOLE_MODE" == 0 || "$BRIDGE_MODE" == 1 ]]', script)

    def test_spring_flags_never_receive_raw_numeric_switch(self):
        script = HARNESS.read_text(encoding="utf-8")
        for name in FLAGS:
            with self.subTest(property=name):
                # The disposable harness starts Spring once for default-OFF
                # denials and again on the SAME PG18 DB for explicitly
                # enabled Rust business + scoped Console reads. The third
                # Console auth occurrence belongs only to PF-01 pairing.
                expected = 3 if name == "lanveriq.console.auth.enabled" else 2
                self.assertEqual(script.count(f'--{name}="$CONSOLE_ENABLED"'), expected)
                self.assertNotIn(f'--{name}="$CONSOLE_MODE"', script)
                self.assertNotIn(f'--{name}=true', script)

    def test_pf01_third_console_start_requires_disposable_hosted_runner(self):
        script = HARNESS.read_text(encoding="utf-8")
        self.assertIn('PAIRING_MODE="${LANVERIQ_SYNTHETIC_PF01_PAIRING:-0}"', script)
        gate = script.split('PAIRING_MODE="', 1)[1].split('[[ "$OWNER_WEB_MODE"', 1)[0]
        for required in ('"$PAIRING_MODE" == 0 ||', '"$PAIRING_MODE" == 1',
                         '"$BRIDGE_MODE" == 1', '"$CONSOLE_MODE" == 1',
                         '"$BUSINESS_MODE" == 0', '"$LINUX_CSR_MODE" == 0',
                         '"${GITHUB_ACTIONS:-}" == true', '"${RUNNER_OS:-}" == Linux',
                         '"${RUNNER_ENVIRONMENT:-}" == github-hosted'):
            self.assertIn(required, gate)
        branch = script.split('    # A separate opt-in run,', 1)[1].split(
            'echo "PASS: disposable PF-01 HTTP pairing', 1)[0]
        self.assertEqual(branch.count('--lanveriq.console.auth.enabled="$CONSOLE_ENABLED"'), 1)
        self.assertIn('PAIRING_BROWSER_MODE="${LANVERIQ_SYNTHETIC_PF01_BROWSER:-0}"', script)
        self.assertIn('PAIRING_READ_ENABLED=false', script)
        self.assertIn('if [[ "$PAIRING_BROWSER_MODE" == 1 ]]; then PAIRING_READ_ENABLED=true; fi', script)
        for name in FLAGS[1:]:
            self.assertEqual(branch.count(f'--{name}="$PAIRING_READ_ENABLED"'), 1)
            self.assertEqual(script.count(f'--{name}="$PAIRING_READ_ENABLED"'), 1)
        self.assertIn('--lanveriq.enrollment.pairing-http-enabled=true', branch)
        self.assertIn('--lanveriq.enrollment.console-http-enabled=true', branch)
        self.assertEqual(script.count('--lanveriq.enrollment.pairing-http-enabled=true'), 1)
        self.assertEqual(script.count('--lanveriq.enrollment.console-http-enabled=true'), 1)
        production = (ROOT / "apps/server/src/main/resources/application.yml").read_text()
        self.assertIn("pairing-http-enabled: false", production)
        self.assertIn("console-http-enabled: false", production)
        reference = (ROOT / "deploy/caddy/Caddyfile.reference").read_text()
        self.assertIn('respond "Pairing not enabled in this reference configuration" 503', reference)

    def test_same_device_read_is_ci_only_and_disabled_by_default(self):
        script = HARNESS.read_text(encoding="utf-8")
        self.assertIn('CHAIN_READ_MODE="${LANVERIQ_SYNTHETIC_CHAIN_READ:-0}"', script)
        self.assertIn('"$CHAIN_READ_MODE" == 0 || "$CHAIN_READ_MODE" == 1', script)
        self.assertIn('"$BUSINESS_MODE" == 1 && "$CONSOLE_MODE" == 1', script)
        self.assertIn('"$BROWSER_MODE" == 0 && "$NEXTJS_MODE" == 0', script)
        self.assertIn('"${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux', script)
        self.assertIn('[[ "$BUSINESS_MODE" == 0 ||', script)
        self.assertIn('if [[ "$CHAIN_READ_MODE" == 1 ]]; then', script)
        self.assertIn('verify-synthetic-console-session.sh', script)
        self.assertIn('"$DEVICE_ID"', script)
        self.assertNotIn("LANVERIQ_SYNTHETIC_CHAIN_READ", (ROOT / "apps/server/src/main/resources/application.yml").read_text())

    def test_pf05_websocket_is_hosted_only_and_default_off(self):
        script = HARNESS.read_text(encoding="utf-8")
        gate = script.split('PF05_WSS_MODE="', 1)[1].split(
            'if [[ "$PF05_WSS_MODE" == 1 ]]; then PF05_WSS_ENABLED=true; fi', 1)[0]
        for required in ('LANVERIQ_SYNTHETIC_PF05_WSS:-0', 'PF05_WSS_ENABLED=false',
                         '"$PF05_WSS_MODE" == 0 ||', '"$PF05_WSS_MODE" == 1',
                         '"$CHAIN_UI_MODE" == 1', '"$CHAIN_READ_MODE" == 1',
                         '"$BUSINESS_MODE" == 1', '"$BRIDGE_MODE" == 1',
                         '"$CONSOLE_MODE" == 1', '"$BROWSER_MODE" == 1',
                         '"$NEXTJS_MODE" == 1', '"$PAIRING_MODE" == 0',
                         '"$OWNER_WEB_MODE" == 0', '"${GITHUB_ACTIONS:-}" == true',
                         '"${RUNNER_OS:-}" == Linux', '"${RUNNER_ENVIRONMENT:-}" == github-hosted',
                         '"$(id -u)" != 0'):
            self.assertIn(required, gate)
        self.assertEqual(script.count('--lanveriq.monitoring.websocket-enabled="$PF05_WSS_ENABLED"'), 1)
        self.assertNotIn('--lanveriq.monitoring.websocket-enabled=true', script)
        self.assertNotIn('--lanveriq.monitoring.websocket-enabled="$PF05_WSS_MODE"', script)
        self.assertNotIn('handle /ws {', (ROOT / "deploy/caddy/Caddyfile.reference").read_text())
        self.assertNotIn('websocket-enabled: true',
                         (ROOT / "apps/server/src/main/resources/application.yml").read_text())

    def test_live_console_direct_tls_diagnostics_fail_closed(self):
        script = HARNESS.read_text(encoding="utf-8")
        self.assertIn('direct_console_status() {', script)
        self.assertIn('direct_h1="$(direct_console_status --http1.1)"', script)
        self.assertIn('direct_h2="$(direct_console_status --http2)"', script)
        self.assertIn('direct_console_status() {', script)
        self.assertIn('edge_console_status() {', script)
        self.assertIn('edge_h1="$(edge_console_status --http1.1)"', script)
        self.assertIn('edge_h2="$(edge_console_status --http2)"', script)
        self.assertIn('[[ "$direct_h1" != 401 || "$direct_h2" != 401 || "$edge_h1" != 401 || "$edge_h2" != 401 ]]', script)
        self.assertLess(script.index('direct_h1="$(direct_console_status --http1.1)"'),
                        script.index('edge_h1="$(edge_console_status --http1.1)"'))
        self.assertLess(script.index('edge_h2="$(edge_console_status --http2)"'),
                        script.index('verify-synthetic-console-session.sh'))
        self.assertIn('H \'Host: console.lanveriq.internal:443\'', script)
        self.assertIn('header_up Host console.lanveriq.internal:443', script)
        self.assertEqual(script.count("-w '%{http_code} %{http_version}'"), 2)
        self.assertIn('"$direct_h2_protocol" == 2', script)
        self.assertIn('"$edge_h2_protocol" == 2', script)
        self.assertIn('"$direct_h1_protocol" == 1.1', script)
        self.assertIn('"$edge_h1_protocol" == 1.1', script)

        self.assertIn('TMP/pki/proxy.crt', script)
        self.assertIn('TMP/pki/backend-ca.crt', script)
        self.assertLess(script.index('direct_h1="$(direct_console_status --http1.1)"'),
                        script.index('verify-synthetic-console-session.sh'))
        self.assertNotIn('curl -k', script)
        self.assertNotIn('curl --insecure', script)

    def test_http2_requires_explicit_tls_only_loopback_acceptance_overlay(self):
        fixture = (ROOT / "apps/server/src/main/resources/application-mtls.yml").read_text(encoding="utf-8")
        production = (ROOT / "apps/server/src/main/resources/"
                      "application.yml").read_text(encoding="utf-8")
        self.assertIn("  address: 127.0.0.1", fixture)
        self.assertIn("  port: 8443", fixture)
        self.assertIn("  http2:\n    enabled: true", fixture)
        self.assertIn("  ssl:\n    enabled: true", fixture)
        self.assertIn("    client-auth: need", fixture)
        self.assertIn("    enabled-protocols: TLSv1.3", fixture)
        self.assertNotIn("  http2:\n    enabled: true", production)
        script = HARNESS.read_text(encoding="utf-8")
        self.assertEqual(2, script.count("--spring.profiles.active=mtls"))
        self.assertEqual(1, script.count("--spring.profiles.active=singleowner,mtls"))
        self.assertEqual(1, script.count("--lanveriq.enrollment.registration-http-enabled=true"))
        self.assertRegex(script, r"--spring.profiles.active=singleowner,mtls[\s\S]*?--lanveriq.enrollment.registration-http-enabled=true")
        self.assertNotIn("--spring.profiles.active=agent-upstream-mtls-acceptance", script)
        self.assertIn("== 1.1", script)
        self.assertIn("== 2", script)

    def test_manual_runtime_chain_diagnostics_are_private_and_fixed_boolean_only(self):
        script = HARNESS.read_text(encoding="utf-8")
        guard = (SPRING_SECURITY / "ConsoleRequestGuardFilter.java").read_text(
            encoding="utf-8")
        self.assertIn("LANVERIQ_CONSOLE_GUARD_RESULT", guard)
        self.assertIn("LOG.isDebugEnabled()", guard)
        self.assertIn("hostOk, originOk, fetchOk, allowed", guard)
        self.assertNotIn('LOG.debug("Host:', guard)
        self.assertNotIn('LOG.debug("Origin:', guard)
        self.assertIn("DefaultSecurityFilterChain=DEBUG", script)
        self.assertIn("ConsoleRequestGuardFilter=DEBUG", script)
        self.assertIn('python3 - "$TMP/spring.log"', script)
        self.assertIn('guard_seen=', script)
        self.assertIn('console_matcher_seen=', script)
        self.assertLess(script.index('guard_seen='),
                        script.index('verify-synthetic-console-session.sh'))
        self.assertNotIn('cat "$TMP/spring.log"', script)

    def test_private_diagnostic_python_is_syntactically_valid_and_bounded(self):
        script = HARNESS.read_text(encoding="utf-8")
        match = re.search(
            r"""python3 - "\$TMP/spring\.log" <<'PY'\n(.*?)\nPY""",
            script, re.DOTALL)
        self.assertIsNotNone(match)
        code = match.group(1)
        ast.parse(code)
        self.assertIn("LANVERIQ_CONSOLE_HOST_DETAIL", code)
        self.assertIn("SYNTHETIC CONSOLE FILTER DIAGNOSTIC:", code)
        self.assertIn("SYNTHETIC CONSOLE HOST DIAGNOSTIC:", code)
        # Valid HTTP/2 :authority need not carry an ordinary Host header.
        # The summary must not mistake that legal case for H1 Host loss.
        self.assertIn("http1_missing_or_multiple_host=", code)
        self.assertIn("http2_no_ordinary_host=", code)
        self.assertIn("http2_explicit_host_mismatch=", code)
        self.assertIn("http2_authority_mismatch=", code)
        self.assertIn("SYNTHETIC CONSOLE CHAIN DIAGNOSTIC:", code)
        self.assertNotIn("print(log)", code)
        self.assertNotIn("print(line)", code)

    def test_console_session_only_begins_at_explicit_csrf_bootstrap(self):
        # Spring Security's default HttpSessionRequestCache saves anonymous
        # denied requests in a session. A subsequent /csrf then does not
        # repeat Set-Cookie, misleading the real browser acceptance.
        for name in (
            "ConsoleSessionSecurityConfiguration.java",
            "DeviceDirectoryHttpSecurityConfiguration.java",
            "MonitoringOverviewHttpSecurityConfiguration.java",
        ):
            with self.subTest(source=name):
                source = (SPRING_SECURITY / name).read_text(encoding="utf-8")
                self.assertIn("new NullRequestCache()", source)
                self.assertIn(".requestCache(", source)
                self.assertIn("SessionCreationPolicy.IF_REQUIRED", source)
        flow = (ROOT / "tools/verify-synthetic-console-session.sh").read_text(encoding="utf-8")
        self.assertIn("anonymous status unexpectedly created session before CSRF", flow)
        self.assertLess(flow.index("anonymous status unexpectedly created session"),
                        flow.index('CSRF="$(read_csrf)"'))
        self.assertIn("set_cookie_seen=", flow)
        self.assertIn("default_jsessionid_seen=", flow)
        self.assertIn("target_cookie_seen=", flow)
        self.assertNotIn("print(headers)", flow)

    def test_console_api_error_statuses_never_trigger_servlet_error_redispatch(self):
        # Tomcat can dispatch response.sendError(401) to /error; the
        # immutable deny-all chain then replaces 401 with a misleading 403.
        # Keep /error denied. Return intentional API status directly.
        for name in (
            "ConsoleSessionSecurityConfiguration.java",
            "DeviceDirectoryHttpSecurityConfiguration.java",
            "MonitoringOverviewHttpSecurityConfiguration.java",
            "ConsoleSessionRevalidationFilter.java",
            "ConsoleSessionEventHandlers.java",
            "ConsoleLoginRateLimitFilter.java",
        ):
            with self.subTest(source=name):
                source = (SPRING_SECURITY / name).read_text(encoding="utf-8")
                self.assertIn("response.setStatus(", source)
                self.assertNotIn("response.sendError(", source)
        manual = (ROOT / "tools/verify-synthetic-console-session.sh").read_text(encoding="utf-8")
        self.assertIn("assert_direct_401() {", manual)
        self.assertEqual(manual.count("assert_direct_401"), 7)
        self.assertIn("cache-control:", manual)
        self.assertIn('if body:', manual)
        self.assertNotIn("curl --insecure", manual)

    def test_scoped_security_chains_remain_explicit_opt_in(self):
        for name in (
            "ConsoleSessionSecurityConfiguration.java",
            "DeviceDirectoryHttpSecurityConfiguration.java",
            "MonitoringOverviewHttpSecurityConfiguration.java",
        ):
            with self.subTest(class_name=name):
                source = (SPRING_SECURITY / name).read_text(encoding="utf-8")
                self.assertIn('havingValue = "true"', source)


if __name__ == "__main__":
    unittest.main()
