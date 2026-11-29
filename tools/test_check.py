import subprocess
from types import SimpleNamespace
import unittest

import check


class CheckTests(unittest.TestCase):
    def test_fixed_commands_and_failed_suffix(self):
        calls = []
        def execute(argv, *, cwd, check):
            calls.append((argv, cwd, check))
            return SimpleNamespace(returncode=2 if len(calls) == 2 else 0)
        out = globals()["check"].run_unit("web", "a" * 40, execute)
        self.assertEqual(out["status"], "FAIL")
        self.assertEqual(out["checks"]["unit"]["status"], "PASS")
        self.assertEqual(out["checks"]["typecheck"]["exit_code"], 2)
        self.assertEqual(out["checks"]["build"]["status"], "NOT_RUN")
        self.assertEqual([c[0] for c in calls], [("pnpm", "test"), ("pnpm", "typecheck")])
        self.assertTrue(all(c[1] == globals()["check"].ROOT / "apps/web" for c in calls))
        self.assertFalse(out["production_approval"])

    def test_missing_tool_is_failure(self):
        def execute(*args, **kwargs):
            raise FileNotFoundError()
        out = check.run_unit("server", "b" * 40, execute)
        self.assertEqual(out["status"], "FAIL")
        self.assertEqual(out["checks"]["unit"]["exit_code"], 127)

    def test_ci_boundary(self):
        env = {"CI": "true", "GITHUB_ACTIONS": "true"}
        self.assertTrue(check.ci_allowed(env, 1000))
        self.assertFalse(check.ci_allowed(env, 0))
        self.assertFalse(check.ci_allowed({"CI": "true"}, 1000))
        self.assertFalse(check.ci_allowed({}, 1000))

    def test_local_status_is_not_acceptance(self):
        rows = ("LISTEN 0 100 127.0.0.1:443 0.0.0.0:*\n"
                "LISTEN 0 100 [::ffff:127.0.0.1]:8443 *:*\n"
                "LISTEN 0 100 127.0.0.1:3100 0.0.0.0:*\n")
        def execute(*args, **kwargs):
            return SimpleNamespace(returncode=0, stdout=rows)
        out = check.local_status("c" * 40, execute)
        self.assertEqual(out["kind"], "LOCAL_READINESS_ONLY")
        self.assertEqual(out["status"], "NOT_RUN")
        self.assertEqual(out["checks"]["desktop"]["status"], "NOT_RUN")
        self.assertEqual(out["checks"]["server"]["status"], "PASS")
        self.assertFalse(out["production_approval"])

    def test_wildcard_and_missing(self):
        self.assertEqual(check.listener_state("LISTEN 0 5 0.0.0.0:3100 *:*\n", 3100)[0], "FAIL")
        self.assertEqual(check.listener_state("LISTEN 0 5 [::]:3100 *:*\n", 3100)[0], "FAIL")
        self.assertEqual(check.listener_state("", 3100)[0], "NOT_RUN")
        self.assertEqual(check.listener_state("malformed", 3100)[0], "FAIL")
        self.assertEqual(check.listener_state("LISTEN 0 5 [::1]:3100 *:*\n", 3100)[0], "PASS")

    def test_status_timeout(self):
        def execute(*args, **kwargs):
            raise subprocess.TimeoutExpired("ss", 5)
        out = check.local_status("d" * 40, execute)
        self.assertEqual(out["status"], "NOT_RUN")
        self.assertTrue(all(v["status"] == "NOT_RUN" for v in out["checks"].values()))


if __name__ == "__main__":
    unittest.main()
