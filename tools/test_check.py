import subprocess
from pathlib import Path
from unittest.mock import patch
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


class PF01CandidateReadinessTests(unittest.TestCase):
    def setUp(self):
        self.home = "/home/pf01-fixture"
        self.env = {"HOME": self.home}
        self.calls = []
        self.paths = []
        self.replies = [(0, "kvm"), (1, "none"), (0, "")]

    def query(self, argv):
        self.calls.append(argv)
        return self.replies.pop(0)

    def absent(self, path):
        self.paths.append(path)
        return True

    def readiness(self, **overrides):
        options = dict(uid=1000, euid=1000, home=self.home, env=self.env,
                       query=self.query, absent=self.absent)
        return check.pf01_candidate_readiness("a"*40, **{**options, **overrides})

    def test_metadata_only_never_grants_execution(self):
        out = self.readiness()
        self.assertEqual(out["status"], "NOT_RUN")
        self.assertEqual(out["kind"], "PF01_VM_CANDIDATE_READINESS_ONLY")
        for name in ("ordinary_user", "virtualization", "identity_paths", "reserved_ports"):
            self.assertEqual(out["checks"][name]["status"], "PASS")
        for name in ("independent_scope_approval", "isolation_and_cleanup"):
            self.assertEqual(out["checks"][name]["status"], "NOT_RUN")
        for key in ("execution_authorized", "registration_authorized", "environment_prepared", "production_approval"):
            self.assertFalse(out[key])
        self.assertEqual(self.calls[:2], [("/usr/bin/systemd-detect-virt", "--vm"),
                                         ("/usr/bin/systemd-detect-virt", "--container")])
        self.assertEqual(self.calls[2], ("/usr/bin/ss", "-H", "-ltn",
                         "( sport = :443 or sport = :5432 or sport = :6379 or sport = :8443 or sport = :3100 )"))
        self.assertIn(Path("/etc/lanveriq-agent"), self.paths)
        self.assertIn(Path(self.home)/".local/share/lanveriq", self.paths)

    def test_root_or_ci_stops_before_queries(self):
        for values in ({"uid":0}, {"euid":0}, {"env":{**self.env,"CI":"true"}},
                       {"env":{**self.env,"GITHUB_ACTIONS":"true"}}):
            with self.subTest(values=values):
                self.assertEqual(self.readiness(**values)["status"], "FAIL")
                self.assertFalse(self.calls)
                self.assertFalse(self.paths)

    def test_non_vm_or_nested_container_stops(self):
        for responses in ([(1,"none"),(1,"none")], [(0,"kvm"),(0,"docker")],
                          [(0,"unknown"),(1,"none")], [(0,"kvm"),(2,"")]):
            with self.subTest(responses=responses):
                self.replies = list(responses)
                self.calls.clear()
                self.assertEqual(self.readiness()["checks"]["virtualization"]["status"], "FAIL")
                self.assertEqual(len(self.calls), 2)
                self.assertFalse(self.paths)

    def test_existing_identity_or_metadata_error_stops_before_ports(self):
        def present(path):
            return path != Path("/etc/lanveriq-agent")
        self.assertEqual(self.readiness(absent=present)["checks"]["identity_paths"]["status"], "FAIL")
        self.assertEqual(len(self.calls), 2)
        self.replies = [(0,"kvm"),(1,"none"),(0,"")]
        self.calls.clear()
        def unreadable(path):
            raise PermissionError("private detail")
        out = self.readiness(absent=unreadable)
        self.assertEqual(out["status"], "FAIL")
        self.assertNotIn("private detail", str(out))
        self.assertEqual(len(self.calls), 2)

    def test_redirected_xdg_or_home_refused(self):
        for additions in ({"XDG_DATA_HOME":"/mnt/host"}, {"XDG_STATE_HOME":"relative"},
                          {"XDG_RUNTIME_DIR":"/tmp"}, {"HOME":"/tmp"}):
            with self.subTest(additions=additions):
                self.replies = [(0,"kvm"),(1,"none"),(0,"")]
                self.calls.clear()
                self.assertEqual(self.readiness(env={**self.env,**additions})["checks"]["identity_paths"]["status"], "FAIL")
                self.assertEqual(len(self.calls), 2)

    def test_listener_conflict_and_query_failure(self):
        for reply in ((0,"LISTEN 0 5 127.0.0.1:5432 *:*"), (1,"")):
            with self.subTest(reply=reply):
                self.replies = [(0,"kvm"),(1,"none"),reply]
                self.assertEqual(self.readiness()["checks"]["reserved_ports"]["status"], "FAIL")
        def unavailable(argv):
            raise subprocess.TimeoutExpired(argv,5)
        self.assertEqual(self.readiness(query=unavailable)["status"], "FAIL")

    def test_absent_path_does_not_follow_symlink_or_mask_permission_error(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"state"
            self.assertTrue(check.absent_path(path))
            path.symlink_to(Path(directory)/"missing")
            self.assertFalse(check.absent_path(path))
        with patch("check.Path.lstat", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                check.absent_path(Path("/nonexistent"))


if __name__ == "__main__":
    unittest.main()
