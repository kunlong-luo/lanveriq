"""Static fail-closed checks for explicit synthetic acceptance configuration.

No DB or Spring launch here. Real mTLS/PG18 and role separation remain L2.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = Path(__file__).resolve().parents[3]
RESOURCES = ROOT / "src/main/resources"
OVERLAY = RESOURCES / "application-mtls.yml"
ROLE_IT = ROOT / "src/integrationTest/java/com/lanveriq/server/security/PostgreSqlRoleSeparationIT.java"


class DbRoleSeparationProfileTest(unittest.TestCase):
    def test_three_ordinary_profiles_and_mtls_overlay_are_bundled(self):
        self.assertEqual(
            {"application.yml", "application-dev.yml", "application-test.yml", "application-prod.yml", "application-mtls.yml"},
            {p.name for p in RESOURCES.glob("application*.yml")},
        )

    def test_dev_profile_has_no_empty_conditional_document(self):
        text = (RESOURCES / "application-dev.yml").read_text(encoding="utf-8")
        self.assertNotIn("---", text)
        self.assertNotIn("on-profile:", text)

    def test_bundled_profile_yaml_contains_no_comment_lines(self):
        for path in RESOURCES.glob("application*.yml"):
            with self.subTest(file=path.name):
                self.assertFalse(any(line.lstrip().startswith("#")
                                     for line in path.read_text(encoding="utf-8").splitlines()))

    def test_role_acceptance_uses_explicit_runtime_only_arguments(self):
        text = ROLE_IT.read_text(encoding="utf-8")
        launch = text.split("runtimeSpring() {", 1)[1].split("assertEquals(postgres.getJdbcUrl()", 1)[0]
        for option in (
            ".web(WebApplicationType.NONE)",
            "--spring.main.web-application-type=none",
            "--spring.flyway.enabled=false",
            "--spring.sql.init.mode=never",
            "--spring.jpa.hibernate.ddl-auto=validate",
            "--spring.datasource.url=\"+postgres.getJdbcUrl()",
            "--spring.datasource.username=\"+RUNTIME",
            "--spring.datasource.password=\"+RUNTIME_PW",
        ):
            self.assertIn(option, launch)
        self.assertNotIn("MIGRATOR", launch)
        self.assertIn("--spring.profiles.active=default", launch)
        self.assertNotIn("--spring.profiles.active=dev", launch)
        self.assertNotIn("spring.flyway.password", launch)

    def test_mtls_overlay_is_profile_specific_and_explicit(self):
        text = OVERLAY.read_text(encoding="utf-8")
        base, local_web = text.split("\n---\n")
        self.assertNotIn("on-profile:", base)
        self.assertNotIn("console:", base)
        self.assertNotIn("device-directory:", base)
        self.assertIn('on-profile: "dev & mtls"', local_web)
        self.assertIn("${LANVERIQ_CONSOLE_AUTH_ENABLED:true}", local_web)
        self.assertIn("${LANVERIQ_CONSOLE_ORIGIN:https://console.lanveriq.internal}", local_web)
        self.assertIn("${LANVERIQ_DEVICE_DIRECTORY_ENABLED:true}", local_web)
        self.assertIn("${LANVERIQ_DEVICE_DIRECTORY_HTTP_ENABLED:true}", local_web)
        for setting in (
            "address: 127.0.0.1", "port: 8443", "client-auth: need",
            "enabled-protocols: TLSv1.3", "assertions-enabled: true",
            "expected-host: agent.lanveriq.internal",
            "${LANVERIQ_BACKEND_TLS_KEYSTORE_PASSWORD}",
            "${LANVERIQ_BACKEND_TLS_CADDY_CLIENT_TRUSTSTORE_PASSWORD}",
            "${LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256}",
        ):
            self.assertIn(setting, text)
        script = (REPOSITORY / "tools/verify-agent-upstream-tls.sh").read_text(encoding="utf-8")
        self.assertEqual(3, script.count("--spring.profiles.active=mtls"))
        self.assertNotIn("--spring.profiles.active=agent-upstream-mtls-acceptance", script)

    def test_default_boot_remains_default_off(self):
        text = (RESOURCES / "application.yml").read_text(encoding="utf-8")
        self.assertIn("remote:\n    enabled: false", text)
        self.assertIn("LANVERIQ_DB_USER:lanveriq", text)
        self.assertNotIn("application-mtls.yml", text)
        self.assertIn("profiles:\n    active: dev", text)
        self.assertNotIn("active: test", text)
        self.assertNotIn("active: prod", text)
        self.assertFalse((ROOT / "config/acceptance/upstream-mtls.yml").exists())
        self.assertNotIn("db-runtime-separation-acceptance", text)


if __name__ == "__main__":
    unittest.main()
