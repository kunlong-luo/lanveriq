import json
import subprocess
from pathlib import Path
from unittest.mock import Mock, patch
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


class PF01LocalReadinessTests(unittest.TestCase):
    def test_existing_identity_and_v34_are_metadata_not_authority(self):
        query = Mock(side_effect=[(0, ""), (0, "LISTEN 0 5 127.0.0.1:5432 *:*")])
        docker = Mock(side_effect=["a"*64 + "|/spark-postgres|true",
                                  "127.0.0.1:5432", "t|t|t|t|t", "t|t|t"])
        out = check.pf01_local_readiness("b"*40, uid=1000, euid=1000,
                    home="/home/fixture", env={"HOME":"/home/fixture"},
                    query=query, absent=lambda path: False, docker=docker)
        self.assertEqual(out["kind"], "PF01_LOCAL_READINESS_ONLY")
        self.assertEqual(out["status"], "NOT_RUN")
        self.assertEqual(out["checks"]["flyway_v34"]["status"], "PASS")
        self.assertEqual(out["checks"]["identity_metadata"]["observation"], "EXISTING_PATHS_REQUIRE_PROTECTION")
        self.assertFalse(out["execution_authorized"])
        self.assertFalse(out["registration_authorized"])
        self.assertNotIn("a"*64, json.dumps(out))
        self.assertNotIn("/home/fixture", json.dumps(out))
        for call in docker.call_args_list[2:]:
            command = call.args[0]
            self.assertEqual(command[0], "exec")
            self.assertIn("BEGIN READ ONLY;", command[-1])
            self.assertIn("default_transaction_read_only=on", command[2])
            self.assertIn("-w", command)
            self.assertIn("-X", command)

    def test_wrong_bind_never_queries_database(self):
        docker = Mock(side_effect=["a"*64 + "|/spark-postgres|true", "0.0.0.0:5432"])
        out = check.pf01_local_readiness("b"*40, uid=1000, euid=1000,
                    home="/home/fixture", env={"HOME":"/home/fixture"},
                    query=Mock(return_value=(0,"")), absent=lambda path: True, docker=docker)
        self.assertEqual(docker.call_count,2)
        self.assertEqual(out["checks"]["postgresql"]["status"], "NOT_RUN")
        self.assertFalse(out["execution_authorized"])

    def test_root_and_ci_refuse_before_queries(self):
        for uid, env in ((0,{}),(1000,{"CI":""}),(1000,{"GITHUB_ACTIONS":"false"})):
            query, docker = Mock(), Mock()
            out = check.pf01_local_readiness("b"*40, uid=uid, euid=uid,
                        home="/home/fixture", env=env, query=query, docker=docker)
            self.assertEqual(out["status"],"FAIL")
            query.assert_not_called()
            docker.assert_not_called()

    def test_missing_v34_remains_blocked(self):
        docker = Mock(side_effect=["a"*64 + "|/spark-postgres|true",
                                  "127.0.0.1:5432", "t|t|t|t|t", "f|t|f"])
        out = check.pf01_local_readiness("b"*40, uid=1000, euid=1000,
                    home="/home/fixture", env={"HOME":"/home/fixture"},
                    query=Mock(return_value=(0,"")), absent=lambda path: True, docker=docker)
        self.assertEqual(out["checks"]["flyway_v34"]["status"],"FAIL")
        self.assertFalse(out["environment_prepared"])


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


class PF01LifecycleTests(unittest.TestCase):
    def test_reverse_cleanup_and_immutable_result(self):
        cleanup = check.PF01Cleanup()
        calls = []
        for name in ("workspace", "postgresql", "spring", "desktop"):
            cleanup.register(name, lambda name=name: calls.append(("remove", name)),
                             lambda name=name: calls.append(("verify", name)) or True)
        result = cleanup.close()
        self.assertEqual(calls, [(action, name) for name in
                         ("desktop", "spring", "postgresql", "workspace")
                         for action in ("remove", "verify")])
        self.assertEqual(set(result.values()), {"PASS"})
        result["desktop"] = "FAIL"
        self.assertEqual(cleanup.close()["desktop"], "PASS")
        self.assertEqual(len(calls), 8)
        with self.assertRaises(ValueError):
            cleanup.register("next", Mock(), Mock())

    def test_duplicate_unknown_or_invalid_resource_denied(self):
        cleanup = check.PF01Cleanup()
        remove, verify = Mock(), Mock()
        cleanup.register("workspace", remove, verify)
        for name in ("workspace", "/etc/lanveriq", "unexpected"):
            with self.assertRaises(ValueError):
                cleanup.register(name, remove, verify)
        with self.assertRaises(ValueError):
            cleanup.register("spring", None, verify)
        remove.assert_not_called()
        verify.assert_not_called()

    def test_remove_and_verify_failure_do_not_skip_earlier_resources(self):
        cleanup = check.PF01Cleanup()
        earlier = Mock()
        cleanup.register("workspace", earlier, lambda: True)
        cleanup.register("spring", Mock(), lambda: False)
        cleanup.register("desktop", Mock(side_effect=RuntimeError("private path")), lambda: True)
        result = check.pf01_lifecycle_result("a"*40, lambda: True, cleanup)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["checks"]["cleanup_desktop"]["status"], "FAIL")
        self.assertEqual(result["checks"]["cleanup_spring"]["status"], "FAIL")
        self.assertEqual(result["checks"]["cleanup_workspace"]["status"], "PASS")
        earlier.assert_called_once()
        self.assertNotIn("private path", str(result))

    def test_verification_error_and_interrupt_still_cleanup(self):
        cleanup = check.PF01Cleanup()
        earlier = Mock()
        cleanup.register("workspace", earlier, lambda: True)
        cleanup.register("spring", Mock(side_effect=KeyboardInterrupt),
                         Mock(side_effect=PermissionError))
        self.assertEqual(cleanup.close(), {"spring": "FAIL", "workspace": "PASS"})
        earlier.assert_called_once()

    def test_work_failure_timeout_and_cancel_cleanup(self):
        for exception in (RuntimeError("private"), subprocess.TimeoutExpired("private", 5),
                          KeyboardInterrupt()):
            with self.subTest(exception=type(exception).__name__):
                cleanup = check.PF01Cleanup()
                remove = Mock()
                cleanup.register("workspace", remove, lambda: True)
                result = check.pf01_lifecycle_result("b"*40, Mock(side_effect=exception), cleanup)
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result["checks"]["fixture_work"]["status"], "FAIL")
                self.assertEqual(result["checks"]["cleanup"]["status"], "PASS")
                remove.assert_called_once()
                self.assertNotIn("private", str(result))

    def test_empty_and_unverified_cleanup_never_pass(self):
        for verify in (None, 1, "true"):
            cleanup = check.PF01Cleanup()
            cleanup.register("workspace", Mock(), lambda: verify)
            self.assertEqual(check.pf01_lifecycle_result("b"*40, lambda: True, cleanup)["status"], "FAIL")
        self.assertEqual(check.pf01_lifecycle_result("b"*40, lambda: True, check.PF01Cleanup())["status"], "FAIL")

    def test_owned_child_terminate_then_kill_on_timeout(self):
        child = Mock()
        child.poll.return_value = None
        child.wait.side_effect = [subprocess.TimeoutExpired("child", 5), 0]
        check.stop_owned_child(child)
        child.terminate.assert_called_once()
        child.kill.assert_called_once()
        self.assertEqual(child.wait.call_count, 2)

    def test_real_workspace_and_child_cleanup(self):
        result = check.pf01_lifecycle_rehearsal("c"*40)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["checks"]["cleanup_workspace"]["status"], "PASS")
        self.assertEqual(result["checks"]["cleanup_fixture_child"]["status"], "PASS")
        for key in ("execution_authorized", "registration_authorized", "environment_prepared", "production_approval"):
            self.assertFalse(result[key])
        self.assertEqual(result["vm_isolation"], "NOT_RUN")
        self.assertEqual(result["service_lifecycle"], "NOT_RUN")

    def test_rehearsal_scope_requires_hosted_ci(self):
        env = {"CI":"true", "GITHUB_ACTIONS":"true", "RUNNER_OS":"Linux",
               "RUNNER_ENVIRONMENT":"github-hosted"}
        self.assertTrue(check.pf01_rehearsal_allowed(env, 1000, 1000))
        for key in env:
            self.assertFalse(check.pf01_rehearsal_allowed({**env, key:"invalid"}, 1000, 1000))
        self.assertFalse(check.pf01_rehearsal_allowed(env, 0, 0))
        self.assertFalse(check.pf01_rehearsal_allowed(env, 1000, 0))


class PF01PostgresTests(unittest.TestCase):
    def setUp(self):
        self.session = "a"*32
        self.cid = "b"*64
        self.password = Path("/tmp/fixture/postgres-password")
        self.calls = []
        self.db = check.PF01Postgres(self.session, self.password, self.docker)
        self.exists = False
        self.info = {"Id": self.cid, "Name": "/" + self.db.name,
                     "Config": {"Labels": {check.PF01_SESSION_LABEL: self.session},
                                "Image": check.PF01_POSTGRES_IMAGE},
                     "HostConfig": {"NetworkMode": "none", "PortBindings": {},
                                    "Privileged": False, "Tmpfs": {check.PF01_PGDATA_ROOT:"rw"}},
                     "Mounts": [{"Type":"bind", "Source":str(self.password),
                                 "Destination":"/run/secrets/synthetic-password", "RW":False}]}

    def docker(self, args, *, timeout=15):
        self.calls.append(args)
        if args[:2] == ("container","ls"):
            return self.cid if self.exists else ""
        if args[:2] == ("container","inspect"):
            return json.dumps([self.info])
        if args[:2] == ("container","create"):
            self.exists = True
            return self.cid
        if args[:2] == ("container","rm"):
            self.exists = False
        if "psql" in args:
            return "lanveriq|180007"
        return ""

    def test_exact_create_start_ready_and_cleanup(self):
        cleanup = check.PF01Cleanup()
        self.db.create(cleanup)
        create = next(c for c in self.calls if c[:2] == ("container","create"))
        self.assertIn("--network", create)
        self.assertEqual(create[create.index("--network")+1], "none")
        self.assertNotIn("--publish", create)
        self.assertIn("--pull=never", create)
        self.assertEqual(create[-1], "postgres:18.7")
        self.assertTrue(self.db.ready())
        self.assertEqual(cleanup.close(), {"postgresql":"PASS"})
        self.assertIn(("container","rm","--force","--volumes",self.cid), self.calls)
        self.assertFalse(self.exists)

    def test_existing_name_never_removed(self):
        self.exists = True
        cleanup = check.PF01Cleanup()
        with self.assertRaises(ValueError):
            self.db.create(cleanup)
        self.assertEqual(cleanup.close(), {})
        self.assertFalse(any(c[:2] == ("container","rm") for c in self.calls))

    def test_wrong_owner_or_replacement_is_not_removed(self):
        cleanup = check.PF01Cleanup()
        self.db.create(cleanup)
        self.info["Config"]["Labels"][check.PF01_SESSION_LABEL] = "c"*32
        self.assertEqual(cleanup.close(), {"postgresql":"FAIL"})
        self.assertTrue(self.exists)
        self.assertFalse(any(c[:2] == ("container","rm") for c in self.calls))

    def test_wrong_isolation_stops_before_start(self):
        for host in ({"NetworkMode":"host"}, {"PortBindings":{"5432/tcp":[{}]}},
                     {"Tmpfs":{}}, {"Privileged":True}):
            with self.subTest(host=host):
                original = self.info["HostConfig"].copy()
                self.info["HostConfig"].update(host)
                cleanup = check.PF01Cleanup()
                self.db.created_id = None
                self.calls.clear()
                with self.assertRaises(ValueError):
                    self.db.create(cleanup)
                self.assertFalse(any(c[:2] == ("container","start") for c in self.calls))
                self.assertEqual(cleanup.close(), {"postgresql":"PASS"})
                self.info["HostConfig"] = original

    def test_persistent_volume_or_writable_mount_rejected(self):
        original = self.info["Mounts"]
        for mounts in (original + [{"Type":"volume","Destination":"/var/lib/postgresql"}],
                       [{**original[0],"RW":True}]):
            self.info["Mounts"] = mounts
            with self.assertRaises(ValueError):
                self.db.verify_configuration(self.info)

    def test_lost_create_response_still_cleans_owned_container(self):
        def lost(args, *, timeout=15):
            result = self.docker(args, timeout=timeout)
            if args[:2] == ("container","create"):
                raise subprocess.TimeoutExpired(args, timeout)
            return result
        self.db.docker = lost
        cleanup = check.PF01Cleanup()
        with self.assertRaises(subprocess.TimeoutExpired):
            self.db.create(cleanup)
        self.assertEqual(cleanup.close(), {"postgresql":"PASS"})
        self.assertFalse(self.exists)

    def test_failed_list_is_not_absence(self):
        self.db.docker = Mock(side_effect=subprocess.CalledProcessError(1, "docker"))
        with self.assertRaises(subprocess.CalledProcessError):
            self.db.absent()

    def test_fixed_socket_and_redacted_command_result(self):
        with patch("check.subprocess.run", return_value=SimpleNamespace(stdout="ok\n")) as run:
            self.assertEqual(check.pf01_docker(("container","ls")), "ok")
            args, kwargs = run.call_args
            self.assertEqual(args[0], ("/usr/bin/docker","--host","unix:///var/run/docker.sock","container","ls"))
            self.assertTrue(kwargs["check"])
            self.assertNotIn("DOCKER_HOST", kwargs["env"])


class PF01ExistingTlsCleanupTests(unittest.TestCase):
    def contract(self, body):
        source = (check.ROOT / "tools/verify-agent-upstream-tls.sh").read_text()
        block = source.split("# BEGIN PF01_CLEANUP_CONTRACT\n", 1)[1].split(
            "# END PF01_CLEANUP_CONTRACT", 1)[0]
        # Execute exact shell functions with fake Docker and fixed IDs only.
        # No real Docker, signals, filesystem removal or service startup.
        prefix = r'''
set -eu
id=$(printf 'a%.0s' {1..64})
other=$(printf 'b%.0s' {1..64})
timeout() { shift; "$@"; }
'''
        return subprocess.run(["bash", "-c", prefix + block + "\n" + body],
                              capture_output=True, text=True, timeout=10)

    def test_container_removal_requires_successful_exact_absence(self):
        result = self.contract(r'''
state=present
docker() {
    case "$1 $2" in
        "container ls") if [[ "$state" == present ]]; then echo "$id"; fi ;;
        "container rm") [[ "${*:3}" == "--force --volumes $id" ]] || return 1
                        state=absent; echo removed >&2 ;;
        *) return 1 ;;
    esac
}
# Command substitutions run in subshells; rm runs in the current shell.
pf01_remove_container "$id"
[[ "$state" == absent ]]
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_list_error_or_wrong_id_never_removes(self):
        for resource in ("container", "volume"):
            for response in ('return 9', 'echo "$other"; return 0'):
                with self.subTest(resource=resource, response=response):
                    result = self.contract(r'''
exec 3>&2
docker() {
    if [[ "$1 $2" == "''' + resource + r''' ls" ]]; then ''' + response + r'''; fi
    # Keep the forbidden-call sentinel visible even if the cleanup function
    # redirects the mocked remove command's stdout/stderr.
    echo forbidden >&3
    return 1
}
if pf01_remove_''' + resource + r''' "$id"; then exit 2; fi
''')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertNotIn("forbidden", result.stderr)

    def test_invalid_identity_or_already_absent_never_removes(self):
        result = self.contract(r'''
exec 3>&2
docker() {
    case "$1 $2" in
        "container ls"|"volume ls") return 0 ;;
        *) echo forbidden >&3; return 1 ;;
    esac
}
if pf01_remove_container 'partial'; then exit 2; fi
if pf01_remove_volume 'partial'; then exit 3; fi
pf01_remove_container "$id"
pf01_remove_volume "$id"
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("forbidden", result.stderr)

    def test_retained_container_or_volume_is_failure(self):
        result = self.contract(r'''
docker() {
    case "$1 $2" in
        "container ls") echo "$id" ;;
        "container rm") return 0 ;;
        "volume ls") echo "$id" ;;
        "volume rm") return 0 ;;
        *) return 1 ;;
    esac
}
if pf01_remove_container "$id"; then exit 2; fi
if pf01_remove_volume "$id"; then exit 3; fi
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_cleanup_continues_and_preserves_failure(self):
        result = self.contract(r'''
CADDY_CID="$id"; APP_PID=123; DB_CID="$other"
PF01_DB_VOLUME="$id"; CADDY_CONFIG_VOLUME="$id"; CADDY_DATA_VOLUME="$other"
RESTORE_CID=""; RESTORE_NET=""; TMP=/nonexistent-pf01-unit-fixture
pf01_remove_container() { echo "container"; [[ "$1" != "$id" ]]; }
pf01_stop_spring() { echo spring; return 0; }
pf01_volume_absent() { echo db-volume; return 0; }
pf01_remove_volume() { echo volume; return 0; }
rm() { echo workspace; return 0; }
if pf01_cleanup; then exit 2; fi
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         ["container", "spring", "container", "db-volume", "volume", "volume", "workspace"])
        self.assertIn("FAIL: PF-01 owned service cleanup not verified", result.stderr)


class PF01BrowserSessionTests(unittest.TestCase):
    def test_port_absence_requires_successful_empty_query(self):
        for reply, expected in (((0, ""), True), ((1, ""), False),
                                ((0, "LISTEN 0 5 127.0.0.1:3100 *:*"), False)):
            query = Mock(return_value=reply)
            self.assertEqual(check.pf01_next_port_absent(query), expected)
            query.assert_called_once_with(("/usr/bin/ss", "-H", "-ltn", "( sport = :3100 )"))

    def test_refuses_missing_scope_before_start(self):
        with patch.dict(check.os.environ, {}, clear=True), patch("check.subprocess.Popen") as start:
            result = check.pf01_browser_session("a"*40)
        start.assert_not_called()
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["execution_authorized"])

    def test_occupied_port_refuses_start(self):
        env = {key: "1" for key in ("LANVERIQ_SYNTHETIC_PF01_PAIRING",
                "LANVERIQ_SYNTHETIC_PF01_BROWSER", "LANVERIQ_SYNTHETIC_NEXTJS_PROBE")}
        with patch.dict(check.os.environ, env, clear=True), patch(
                "check.pf01_next_port_absent", return_value=False), patch("check.subprocess.Popen") as start:
            result = check.pf01_browser_session("a"*40)
        start.assert_not_called()
        self.assertEqual(result["status"], "FAIL")

    def test_direct_child_cleanup_and_business_failure(self):
        env = {key: "1" for key in ("LANVERIQ_SYNTHETIC_PF01_PAIRING",
                "LANVERIQ_SYNTHETIC_PF01_BROWSER", "LANVERIQ_SYNTHETIC_NEXTJS_PROBE")}
        for business_code, port_free, expected in ((0, True, "PASS"), (1, True, "FAIL"),
                                                    (0, False, "FAIL")):
            with self.subTest(code=business_code, port_free=port_free):
                child = Mock()
                child.poll.side_effect = [None, 0]
                with patch.dict(check.os.environ, env, clear=True), patch(
                        "check.pf01_next_port_absent", side_effect=[True, port_free]), patch(
                        "check.subprocess.Popen", return_value=child) as start, patch(
                        "check.stop_owned_child") as stop, patch("check.subprocess.run",
                        side_effect=[SimpleNamespace(returncode=0), SimpleNamespace(returncode=0),
                                     SimpleNamespace(returncode=business_code)]) as run:
                    result = check.pf01_browser_session("b"*40)
                self.assertEqual(result["status"], expected)
                stop.assert_called_once_with(child)
                self.assertEqual(start.call_args.args[0][:3],
                                 ("node", "node_modules/next/dist/bin/next", "start"))
                self.assertEqual(result["checks"]["cleanup_workspace"]["status"], "PASS")
                self.assertEqual(result["checks"]["cleanup_next"]["status"], "PASS" if port_free else "FAIL")
                self.assertEqual(run.call_args.args[0], ("bash", "tools/verify-agent-upstream-tls.sh"))
                self.assertFalse(result["environment_prepared"])


if __name__ == "__main__":
    unittest.main()
