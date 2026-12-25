import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("owner", Path(__file__).with_name("local-owner-web.py"))
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)

BASE = b'''{
    admin off
}
console.lanveriq.internal {
    bind 127.0.0.1
    tls /etc/caddy/tls/lanveriq/console.crt /etc/caddy/tls/lanveriq/console.key {
        protocols tls1.3
    }
    respond "Console not enabled" 503
}
agent.lanveriq.internal {
    respond "Agent not enabled" 503
}
'''
FORMATTED = BASE.replace(b"    bind 127.0.0.1", b"\t# Existing loopback\n\n\tbind\t127.0.0.1 # local only").replace(
    b"        protocols tls1.3", b"\t\tprotocols  tls1.3").replace(
    b'    respond "Console not enabled" 503', b'\n\trespond  "Console not enabled"\t503 # closed').replace(
    b"console.lanveriq.internal {", b"https://console.lanveriq.internal  {").replace(b"\n", b"\r\n")
HARDENED = b'''{
    admin off
    auto_https disable_redirects
    servers {
        protocols h1 h2
        strict_sni_host on
    }
}
# Closed owner Console
console.lanveriq.internal {
    bind 127.0.0.1

    tls /etc/caddy/tls/lanveriq/console.crt /etc/caddy/tls/lanveriq/console.key {
        protocols tls1.3
    }

    header {
        Cache-Control "no-store"
        X-Content-Type-Options "nosniff"
        Referrer-Policy "no-referrer"
    }

    respond "Console not enabled" 503
}
agent.lanveriq.internal {
    bind 127.0.0.1
    tls /etc/caddy/tls/lanveriq/edge.crt /etc/caddy/tls/lanveriq/edge.key {
        protocols tls1.3
        client_auth {
            mode require_and_verify
            trust_pool file /etc/caddy/tls/lanveriq/agent-ca.crt
        }
    }
    header {
        Cache-Control "no-store"
        X-Content-Type-Options "nosniff"
    }
    respond "Agent not enabled" 503
}
enroll.lanveriq.internal {
    bind 127.0.0.1
    tls internal {
        protocols tls1.3
    }
    header {
        Cache-Control "no-store"
        X-Content-Type-Options "nosniff"
    }
    respond "Enrollment not enabled" 503
}
'''
SNIPPET = "/tmp/lanveriq-owner-web-" + "a" * 32 + ".caddy"


class OwnerTests(unittest.TestCase):
    def test_heartbeat_exact_device_and_methods(self):
        device = "00000000-0000-7000-8000-000000000001"
        out = owner.render_heartbeat(HARDENED, device).decode()
        self.assertIn(f"method GET\n        path /api/v1/devices/{device}/heartbeats/credential-epoch", out)
        self.assertIn(f"method POST\n        path /api/v1/devices/{device}/heartbeats\n", out)
        self.assertEqual(out.count("request_header -X-Lanveriq-Verified-Client-*"), 2)
        self.assertEqual(out.count("header_up X-Lanveriq-Verified-Client-Fingerprint"), 2)
        self.assertNotIn("/api/v1/devices/*", out)
        self.assertNotIn("tls_insecure_skip_verify", out)
        self.assertEqual(out.split("agent.lanveriq.internal {")[0],
                         HARDENED.decode().split("agent.lanveriq.internal {")[0])
        self.assertEqual(out.split("enroll.lanveriq.internal {")[1],
                         HARDENED.decode().split("enroll.lanveriq.internal {")[1])
        for bad in (
            BASE,
            HARDENED.replace(b"mode require_and_verify", b"mode request"),
            HARDENED.replace(b"strict_sni_host on", b"strict_sni_host off"),
            HARDENED.replace(b'    respond "Agent not enabled" 503',
                             b'    reverse_proxy localhost:8443'),
            HARDENED.replace(b"agent-ca.crt", b"unknown-ca.crt"),
        ):
            with self.assertRaises(RuntimeError):
                owner.render_heartbeat(bad, device)
        with self.assertRaises(RuntimeError):
            owner.render_heartbeat(HARDENED, "*")
        with self.assertRaises(RuntimeError):
            owner.render_heartbeat(out.encode(), device)

    def test_private_profile_roundtrip_and_no_overwrite(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "private" / "connection.json"
            old = os.umask(0o077)
            try:
                owner.save_profile(path, Path("/test/Caddyfile"), "caddy", None, True)
                self.assertEqual(owner.read_profile(path), {
                    "caddyfile": "/test/Caddyfile", "container": "caddy",
                    "ca": None, "allow_online_install": True})
                with self.assertRaises(RuntimeError):
                    owner.save_profile(path, Path("/other"), "caddy", None, False)
                path.chmod(0o644)
                with self.assertRaises(RuntimeError):
                    owner.read_profile(path)
            finally:
                os.umask(old)

    def test_daily_only_exact_hmr_and_persistent_private_snippet(self):
        path = "/data/lanveriq-owner-dev-" + "a" * 32 + ".caddy"
        out = owner.render(BASE, path, daily=True).decode()
        self.assertIn("path /_next/hmr\n", out)
        self.assertIn("header Upgrade websocket", out)
        self.assertNotIn("webpack-hmr", out)
        self.assertIn("header Origin https://console.lanveriq.internal", out)
        self.assertNotIn("handle /_next/*", out)
        self.assertEqual(out.count("import " + path), 2)
        self.assertNotIn("/_next/hmr", owner.render(BASE, SNIPPET).decode())
        with self.assertRaises(RuntimeError):
            owner.render(BASE, path)
        with self.assertRaises(RuntimeError):
            owner.render(BASE, SNIPPET, daily=True)

    def test_independent_edge_record_is_exact_and_time_bounded(self):
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        record = ("schema_version=2\npurpose=development-web-edge\noperator_uid=1000\nweb_uid=1001\nweb_gid=1001\n"
                  +"container_id="+"a"*64+"\nbaseline_sha256="+"b"*64
                  +"\nconsole_ca_sha256="+"c"*64+"\nmaterials_sha256="+"d"*64
                  +"\nnot_before_unix=100\nexpires_unix=220\n").encode("ascii")
        expected=("a"*64,"b"*64,"c"*64,"d"*64,220,1001,1001)
        self.assertEqual(dev.parse_edge_approval(record,1001,100),expected)
        self.assertEqual(dev.parse_edge_approval(record,1000,100,operator=True),expected)
        for bad, uid, now in ((record,1000,100),(record,0,100),(record,1001,220),
                              (record,1001,99),(record.replace(b"220",b"1001"),1001,100),
                              (record+b"web_uid=1001\n",1001,100),
                              (record.replace(b"operator_uid=1000",b"operator_uid=1001"),1001,100),
                              (record.replace(b"schema_version=2",b"schema_version=1"),1001,100),
                              (record.replace(b"development-web-edge",b"development-transport"),1001,100)):
            with self.assertRaises(RuntimeError):
                dev.parse_edge_approval(bad,uid,now)
        with self.assertRaises(RuntimeError):
            dev.parse_edge_approval(record,1001,100,operator=True)
        snippet="/data/lanveriq-owner-dev-"+"e"*32+".caddy"
        active=owner.digest(owner.render_development_enrollment(owner.development_baseline(),snippet))
        invocation=("1"*32,"2"*32,1234)
        launch=("schema_version=2\npurpose=development-web-launch\nedge_sha256="+owner.digest(record)
                +"\nboot_id="+invocation[0]+"\ninvocation_id="+invocation[1]+"\nmain_pid=1234"
                +"\nsnippet="+snippet+"\nactive_sha256="+active+"\nproof="+"f"*64+
                "\nnot_before_unix=110\nexpires_unix=200\n").encode("ascii")
        self.assertEqual(dev.parse_launch_approval(launch,record,220,110,invocation),("f"*64,200))
        for bad,edge,now in ((launch,record,200),(launch,record,109),
                             (launch,record+b"\n",110),
                             (launch.replace(active.encode(),b"0"*64),record,110),
                             (launch.replace(b"expires_unix=200",b"expires_unix=221"),record,110),
                             (launch.replace(b"schema_version=2",b"schema_version=1"),record,110),
                             (launch+b"proof="+b"0"*64+b"\n",record,110)):
            with self.assertRaises(RuntimeError):
                dev.parse_launch_approval(bad,edge,220,now,invocation)
        for foreign in (("3"*32,invocation[1],1234),(invocation[0],"4"*32,1234),
                        (invocation[0],invocation[1],1235)):
            with self.assertRaises(RuntimeError):
                dev.parse_launch_approval(launch,record,220,110,foreign)

    def test_system_launch_rejects_foreign_cgroup_and_unsafe_manager_properties(self):
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        props = dict(dev.SYSTEM_LAUNCH_PROPERTIES, InvocationID="2"*32, MainPID="1234")
        def read(path):
            if str(path)=="/proc/self/cgroup":
                return "0::"+dev.WEB_CGROUP+"\n"
            if str(path)=="/proc/sys/kernel/random/boot_id":
                return "11111111-1111-1111-1111-111111111111\n"
            raise AssertionError(str(path))
        def response(values):
            return Mock(stdout=("".join(k+"="+v+"\n" for k,v in values.items())).encode("ascii"))
        with patch.object(dev.Path,"read_text",autospec=True,side_effect=read), \
             patch.object(dev.os,"getpid",return_value=1234), \
             patch.object(dev.subprocess,"run",return_value=response(props)) as run:
            self.assertEqual(dev.observe_system_launch(),("1"*32,"2"*32,1234))
            self.assertEqual(run.call_args.args[0][:4],["/usr/bin/systemctl","--system","--no-pager","show"])
            self.assertEqual(run.call_args.kwargs["timeout"],3)
            for key,value in (("MainPID","1235"),("InvocationID","0"*32),
                              ("Restart","always"),("KillMode","process"),
                              ("Delegate","yes"),("Transient","no"),("NoNewPrivileges","no"),
                              ("RuntimeMaxUSec","infinity"),("TimeoutStopUSec","infinity")):
                run.return_value=response(dict(props,**{key:value}))
                with self.subTest(key=key), self.assertRaises(RuntimeError):
                    dev.observe_system_launch()
        with patch.object(dev.Path,"read_text",return_value="0::/user.slice/foreign\n"), \
             patch.object(dev.subprocess,"run") as run:
            with self.assertRaises(RuntimeError):
                dev.observe_system_launch()
            run.assert_not_called()

    def test_independent_handoff_is_private_exact_and_never_publishes(self):
        import json
        import os
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        uid = os.getuid()
        web_uid = 1001 if uid != 1001 else 1002
        gid = web_uid
        cid = "a"*64
        original = owner.development_baseline()
        ca = b"synthetic public CA"
        snippet = "/data/lanveriq-owner-dev-" + "e"*32 + ".caddy"
        active = owner.render_development_enrollment(original, snippet)
        proof = ("header_up X-Lanveriq-Local-Probe-Edge " + "f"*64 + "\n").encode()
        invocation = ("1"*32, "2"*32, 1234)
        edge = ("schema_version=2\npurpose=development-web-edge\noperator_uid="+str(uid)
                +"\nweb_uid="+str(web_uid)+"\nweb_gid="+str(gid)+"\ncontainer_id="+cid
                +"\nbaseline_sha256="+owner.digest(original)+"\nconsole_ca_sha256="+owner.digest(ca)
                +"\nmaterials_sha256="+"d"*64+"\nnot_before_unix=100\nexpires_unix=220\n").encode()
        # Test filesystem state and exact bytes, not actual operator or Docker trust.
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            config = state / "Caddyfile"
            config.write_bytes(active)
            (state / "Caddyfile.original").write_bytes(original)
            proof_file = state / "proof.caddy"
            proof_file.write_bytes(proof)
            proof_file.chmod(0o600)
            (state / "record.json").write_text(json.dumps({"config":str(config),"container":cid,
                "original":owner.digest(original),"active":owner.digest(active),"snippet":snippet,
                "independent_enrollment":True}))
            with patch.object(dev.time,"time",return_value=110), \
                 patch.object(dev,"protected_public",side_effect=lambda p,n:edge if p==dev.EDGE_APPROVAL else ca), \
                 patch.object(dev,"observe_handoff_runtime",return_value=invocation), \
                 patch.object(dev,"require_independent_edge"), \
                 patch.object(dev.owner,"mounted",return_value=cid), \
                 patch.object(dev.owner,"docker",side_effect=lambda c,*a: active if a==("cat","/etc/caddy/Caddyfile") else proof) as docker, \
                 patch.object(dev.owner,"ports",return_value=True), \
                 patch.object(dev.owner,"development_negative",return_value=True), \
                 patch("builtins.print") as output:
                dev.prepare_launch_handoff(config,"synthetic",state,None,ca)
                candidate=state / ("launch-"+invocation[1]+".candidate")
                self.assertEqual(candidate.stat().st_mode & 0o777,0o600)
                self.assertEqual(dev.parse_launch_approval(candidate.read_bytes(),edge,220,110,invocation),
                                 ("f"*64,220))
                self.assertNotIn("f"*64,str(output.call_args_list))
                self.assertTrue(all(c.args[1]=="cat" for c in docker.call_args_list))
                first=candidate.read_bytes()
                with self.assertRaises(FileExistsError):
                    dev.prepare_launch_handoff(config,"synthetic",state,None,ca)
                self.assertEqual(candidate.read_bytes(),first)
                proof_file.chmod(0o644)
                with self.assertRaises(RuntimeError):
                    dev.prepare_launch_handoff(config,"synthetic",state,None,ca)

    def test_independent_operator_cannot_exec_next_or_touch_docker_from_serve(self):
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        with patch.object(dev.owner, "mounted") as mounted, \
             patch.object(dev.owner, "docker") as docker, \
             patch.object(dev.os, "execvpe") as execute:
            with self.assertRaisesRegex(RuntimeError,"separately approved runtime"):
                dev.serve(None,None,None,None,independent=True)
            mounted.assert_not_called()
            docker.assert_not_called()
            execute.assert_not_called()

    def test_independent_runtime_refuses_missing_record_without_operator_access(self):
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        with patch.object(dev, "protected_public", side_effect=FileNotFoundError), \
             patch.object(dev.owner, "read_profile") as profile, \
             patch.object(dev.owner, "mounted") as mounted, \
             patch.object(dev.owner, "docker") as docker, \
             patch.object(dev.os, "execve") as execute:
            with self.assertRaises(FileNotFoundError):
                dev.serve_independent()
            profile.assert_not_called()
            mounted.assert_not_called()
            docker.assert_not_called()
            execute.assert_not_called()

    def test_independent_supervisor_refuses_revoked_launch_before_spawn(self):
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        with patch.object(dev.subprocess, "Popen") as spawn:
            with self.assertRaises(FileNotFoundError):
                dev.run_independent_web("/usr/bin/pnpm", {}, Mock(side_effect=FileNotFoundError))
            spawn.assert_not_called()

    def test_independent_supervisor_stops_process_group_after_withdrawal(self):
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        for withdrawn in (FileNotFoundError(), RuntimeError("expired"), PermissionError()):
            with self.subTest(withdrawn=type(withdrawn).__name__):
                child = Mock(pid=12345, returncode=None)
                child.wait.side_effect = [dev.subprocess.TimeoutExpired("next", 0.5), -9]
                validate = Mock(side_effect=[None, None, withdrawn])
                with patch.object(dev.subprocess, "Popen", return_value=child) as spawn, \
                     patch.object(dev.os, "killpg") as kill:
                    with self.assertRaises(type(withdrawn)):
                        dev.run_independent_web("/usr/bin/pnpm", {}, validate)
                    self.assertEqual(validate.call_count, 3)
                    self.assertTrue(spawn.call_args.kwargs["start_new_session"])
                    self.assertTrue(spawn.call_args.kwargs["close_fds"])
                    kill.assert_called_once_with(child.pid, dev.signal.SIGKILL)
                    self.assertEqual(child.wait.call_count, 2)

    def test_independent_supervisor_normal_exit(self):
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        child = Mock(returncode=0)
        child.wait.return_value = 0
        with patch.object(dev.subprocess, "Popen", return_value=child), \
             patch.object(dev.os, "killpg") as kill:
            dev.run_independent_web("/usr/bin/pnpm", {}, Mock())
            kill.assert_not_called()

    def test_independent_enrollment_exact_tls_and_methods(self):
        baseline=owner.development_baseline()
        snippet="/data/lanveriq-owner-dev-"+"a"*32+".caddy"
        out=owner.render_development_enrollment(baseline,snippet).decode()
        self.assertEqual(out.count("bind 127.0.0.1"),3)
        self.assertEqual(out.count("protocols tls1.3"),3)
        self.assertEqual(out.count("import "+snippet),2)
        self.assertEqual(out.count("mode require_and_verify"),1)
        for role in ("console","enroll","agent"):
            self.assertIn(owner.DEVELOPMENT_TLS+"/"+role+"-proxy.crt",out)
        self.assertIn("path /api/v1/devices/enroll",out)
        pair=out.split("enroll.lanveriq.internal {",1)[1].split("agent.lanveriq.internal {",1)[0]
        self.assertIn("header_up -X-Forwarded-*",pair)
        self.assertIn("header_up -Forwarded",pair)
        self.assertIn("method POST\n        path_regexp developmentActivation",out)
        self.assertIn("method POST\n        path_regexp developmentDevice",out)
        for forbidden in ("tls internal","tls_insecure_skip_verify","/api/v1/*",
                          "/heartbeats","/inventory","/event-batches","handle /devices {"):
            self.assertNotIn(forbidden,out)
        self.assertEqual(out.count("header_up X-Lanveriq-Verified-Client-Fingerprint"),1)
        for changed in (BASE,baseline.replace(b"127.0.0.1",b"0.0.0.0"),
                        baseline.replace(b"agent-client-ca.crt",b"old-ca.crt")):
            with self.assertRaises(RuntimeError):
                owner.render_development_enrollment(changed,snippet)

    def test_single_owner_edge_only_adds_four_explicit_method_routes(self):
        ordinary = owner.render(HARDENED, SNIPPET)
        active = owner.render(HARDENED, SNIPPET, single_owner=True)
        self.assertNotIn(b"/api/v1/enrollments", ordinary)
        for method, pattern in [
            ("GET", "path /api/v1/enrollments/selection"),
            ("POST", "path /api/v1/enrollments"),
            ("GET", "/enrollment-csr$"),
            ("POST", "/client-certificates$"),
        ]:
            blocks = active.decode().split("@ownerEnrollment")[1:]
            self.assertTrue(any(f"method {method}\n" in block and pattern in block
                                for block in blocks))
        self.assertEqual(active.count(b"header_up -X-Lanveriq-Verified-Client-*"),
                         ordinary.count(b"header_up -X-Lanveriq-Verified-Client-*") + 4)
        self.assertNotIn(b"/api/v1/devices/enroll", active)
        self.assertNotIn(b"/activate", active)
        self.assertNotIn(b"/heartbeats", active)
        with self.assertRaises(RuntimeError):
            owner.render(HARDENED, SNIPPET, daily=True, single_owner=True)

    def test_exact_routes(self):
        out = owner.render(BASE, SNIPPET).decode()
        self.assertEqual(out.split("agent.lanveriq.internal")[1],
                         BASE.decode().split("agent.lanveriq.internal")[1])
        self.assertEqual(out.count("import " + SNIPPET), 2)
        self.assertIn("method GET\n        path /api/v1/auth/csrf /api/v1/auth/session /api/v1/devices", out)
        self.assertIn("method POST\n        path /api/v1/auth/login /api/v1/auth/logout", out)
        self.assertNotIn("/api/v1/*", out)
        self.assertIn("method GET\n        path_regexp ownerDeviceDetail ^/api/v1/devices/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", out)
        self.assertIn("method GET\n        path_regexp ownerDeviceNetwork ^/api/v1/devices/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}/network$", out)
        self.assertIn("handle @ownerDetail {", out)
        protected = out.split("handle /devices {")[1]
        self.assertLess(protected.index("forward_auth"), protected.index("import " + SNIPPET))
        self.assertIn("@ownerSignedOut status 401", protected)
        self.assertIn("redir @ownerDocument /login 303", protected)
        self.assertIn("not header RSC *", protected)
        self.assertNotIn("tls_insecure_skip_verify", out)
        self.assertIn('respond "Not found" 404', out)

    def test_formatting_only_and_preserve_unrelated_bytes(self):
        start, end = owner.response_span(FORMATTED.decode())
        out = owner.render(FORMATTED, SNIPPET)
        self.assertTrue(out.startswith(FORMATTED[:start]))
        self.assertTrue(out.endswith(FORMATTED[end:]))
        self.assertEqual(out.count(b"import " + SNIPPET.encode()), 2)
        self.assertIn(b"protocols  tls1.3", out)
        self.assertIn(b"agent.lanveriq.internal", out)

    def test_preserve_hardened_owner_configuration(self):
        start, end = owner.response_span(HARDENED.decode())
        out = owner.render(HARDENED, SNIPPET)
        self.assertTrue(out.startswith(HARDENED[:start]))
        self.assertTrue(out.endswith(HARDENED[end:]))
        self.assertIn(b'Referrer-Policy "no-referrer"', out)
        self.assertEqual(out.count(b"import " + SNIPPET.encode()), 2)
        for bad in (
            HARDENED.replace(b'Referrer-Policy "no-referrer"', b'Referrer-Policy "unsafe-url"'),
            HARDENED.replace(b'X-Content-Type-Options "nosniff"', b'Access-Control-Allow-Origin "*"', 1),
            HARDENED.replace(b'Cache-Control "no-store"', b'Cache-Control "public"', 1),
            HARDENED.replace(b'Referrer-Policy "no-referrer"', b'Referrer-Policy "no-referrer"\n        Location https://example.com'),
        ):
            with self.assertRaises(RuntimeError):
                owner.render(bad, SNIPPET)

    def test_internal_console_keeps_other_sites_and_tls_policy(self):
        internal = HARDENED.replace(
            b"tls /etc/caddy/tls/lanveriq/console.crt /etc/caddy/tls/lanveriq/console.key {",
            b"tls internal {", 1)
        start, end = owner.response_span(internal.decode())
        out = owner.render(internal, SNIPPET)
        self.assertTrue(out.startswith(internal[:start]))
        self.assertTrue(out.endswith(internal[end:]))
        with self.assertRaises(RuntimeError):
            owner.render(internal.replace(b"protocols tls1.3", b"protocols tls1.2", 1), SNIPPET)
        with self.assertRaises(RuntimeError):
            owner.render(internal.replace(b"tls internal {", b"tls internal { \n        issuer acme", 1), SNIPPET)

    def test_explicit_trust_refuses_failed_https_and_preserves_profile(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            config = root / "Caddyfile"
            config.write_bytes(HARDENED.replace(
                b"tls /etc/caddy/tls/lanveriq/console.crt /etc/caddy/tls/lanveriq/console.key {",
                b"tls internal {", 1))
            profile = root / "private" / "connection.json"
            old = os.umask(0o077)
            try:
                owner.save_profile(profile, config, "caddy", None, True)
                original = profile.read_bytes()
                def docker(_, *args):
                    if args[-1] == "/etc/caddy/Caddyfile":
                        return config.read_bytes()
                    return b"-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n"
                with patch.object(owner, "mounted", return_value="id"), \
                     patch.object(owner, "docker", side_effect=docker), \
                     patch.object(owner, "validate"), patch.object(owner, "ports", return_value=True), \
                     patch.object(owner.ssl, "SSLContext"), patch.object(owner, "baseline", return_value=False):
                    with self.assertRaises(RuntimeError):
                        owner.trust_local(profile, config, "caddy")
                self.assertEqual(profile.read_bytes(), original)
                self.assertEqual(list(profile.parent.iterdir()), [profile])
            finally:
                os.umask(old)

    def test_refuse_changed_baseline(self):
        for bad in (BASE.replace(b"127.0.0.1", b"0.0.0.0"),
                    BASE.replace(b"admin off", b"admin localhost:2019"),
                    BASE.replace(b'503', b'200', 1),
                    BASE.replace(b"    bind", b"    respond /extra 200\n    bind"),
                    BASE.replace(b"protocols tls1.3", b"protocols tls1.2"),
                    BASE.replace(b"protocols tls1.3", b"protocols tls1.3\n        client_auth {}"),
                    BASE.replace(b'    respond "Console not enabled" 503', b'    import unrelated\n    respond "Console not enabled" 503'),
                    BASE.replace(b'    respond "Console not enabled" 503', b'    respond "Console not enabled" 503\n    reverse_proxy localhost:3100'),
                    BASE + BASE):
            with self.assertRaises(RuntimeError):
                owner.render(bad, SNIPPET)
        with self.assertRaises(RuntimeError):
            owner.render(BASE, "/etc/caddy/tls/lanveriq/edge.caddy")

    def test_preserve_inode_and_concurrent_edit(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "Caddyfile"
            p.write_bytes(BASE)
            inode = p.stat().st_ino
            changed = owner.render(BASE, SNIPPET)
            owner.replace_checked(p, BASE, changed)
            self.assertEqual(p.stat().st_ino, inode)
            self.assertEqual(p.read_bytes(), changed)
            with self.assertRaises(RuntimeError):
                owner.replace_checked(p, BASE, b"wrong")
            self.assertEqual(p.read_bytes(), changed)
            owner.replace_checked(p, changed, BASE)

    def test_daily_preflight_without_backend_keeps_fail_closed_routes(self):
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        unavailable = {"/login", "/devices", "/api/v1/auth/session",
                       "/api/v1/auth/csrf", "/api/v1/devices",
                       owner.DETAIL_PROBE, owner.DETAIL_PROBE + "/network"}
        overrides = {}
        def response(_, path, method="GET", headers=None):
            key = (method, path, tuple(sorted((headers or {}).items())))
            return overrides.get(key, 502 if method == "GET" and path in unavailable else 404)
        with patch.object(dev.owner, "ports", side_effect=lambda p, expected: expected == (p == 443)), \
             patch.object(dev.owner, "validate") as validate, \
             patch.object(dev.owner, "https_status", side_effect=response), \
             patch.object(dev.owner, "negative") as online, \
             patch("builtins.print"):
            dev.daily_preflight("synthetic", None)
            validate.assert_called_once_with("synthetic")
            online.assert_not_called()
            for key, bad in (
                (("GET", "/login", ()), 200),
                (("GET", "/api/v1/auth/session", ()), 200),
                (("GET", owner.DETAIL_PROBE, ()), 200),
                (("GET", owner.DETAIL_PROBE + "/inventory", ()), 502),
                (("POST", "/api/v1/devices", ()), 200),
                (("GET", "/devices", ((owner.HEADER, "0" * 64),)), 200),
            ):
                with self.subTest(key=key):
                    overrides[key] = bad
                    with self.assertRaises(RuntimeError):
                        dev.daily_preflight("synthetic", None)
                    overrides.clear()

    def test_daily_preflight_online_and_non_loopback_backend(self):
        spec = importlib.util.spec_from_file_location("dev", Path(__file__).with_name("local-dev.py"))
        dev = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dev)
        with patch.object(dev.owner, "ports", side_effect=lambda p, expected: expected == (p != 3100)), \
             patch.object(dev.owner, "validate"), \
             patch.object(dev.owner, "https_status", return_value=502), \
             patch.object(dev.owner, "negative", return_value=True) as online, \
             patch.object(dev, "offline_negative") as offline, \
             patch("builtins.print"):
            dev.daily_preflight("synthetic", None)
            online.assert_called_once_with(None, next_ready=False)
            offline.assert_not_called()
            online.return_value = False
            with self.assertRaises(RuntimeError):
                dev.daily_preflight("synthetic", None)
        with patch.object(dev.owner, "ports", side_effect=lambda p, expected: p != 8443 and expected == (p == 443)), \
             patch.object(dev.owner, "validate") as validate:
            with self.assertRaisesRegex(RuntimeError, "absent or loopback"):
                dev.daily_preflight("synthetic", None)
            validate.assert_not_called()

    def test_anonymous_fail_closed(self):
        expected = {"/login": 200, "/devices": 401, "/api/v1/auth/session": 401,
                    "/api/v1/devices": 401, "/api/v1/auth/csrf": 200, owner.DETAIL_PROBE: 401}
        def response(_, path, method="GET", headers=None):
            if path == "/devices" and headers and headers.get("Sec-Fetch-Mode") == "navigate" and not headers.get("RSC"):
                return 303
            return expected.get(path, 404) if method == "GET" else 404
        with patch.object(owner, "https_status", side_effect=response):
            self.assertTrue(owner.negative(None))
            expected["/login"] = 502
            self.assertTrue(owner.negative(None, next_ready=False))
            self.assertFalse(owner.negative(None))
            expected[owner.DETAIL_PROBE] = 200
            self.assertFalse(owner.negative(None, next_ready=False))
            expected[owner.DETAIL_PROBE] = 401
            expected[owner.DETAIL_PROBE + "/inventory"] = 200
            self.assertFalse(owner.negative(None, next_ready=False))
            expected[owner.DETAIL_PROBE + "/inventory"] = 404
            expected["/login"] = 200
            expected["/devices"] = 200
            self.assertFalse(owner.negative(None))

    def test_recovery_restores_before_removing_proof(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / "state"
            state.mkdir(mode=0o700)
            config = Path(d) / "Caddyfile"
            changed = owner.render(BASE, SNIPPET)
            config.write_bytes(changed)
            (state / "Caddyfile.original").write_bytes(BASE)
            (state / "record.json").write_text(json.dumps({
                "config": str(config), "container": "id", "snippet": SNIPPET,
                "original": owner.digest(BASE), "active": owner.digest(changed)}))
            def docker(_, *args):
                if args[0] == "cat":
                    return config.read_bytes()
                self.assertEqual(args, ("rm", "-f", "--", SNIPPET))
                self.assertEqual(config.read_bytes(), BASE)
            with patch.object(owner, "mounted", return_value="id"), \
                 patch.object(owner, "docker", side_effect=docker), \
                 patch.object(owner, "validate"), patch.object(owner, "reload"), \
                 patch.object(owner, "baseline", return_value=True):
                owner.recover(config, "caddy", state, None)
            self.assertFalse(state.exists())
            self.assertEqual(config.read_bytes(), BASE)
            self.assertEqual(len(list(Path(d).glob("state.closed-*"))), 1)

    def test_recovery_refuses_unrelated_edit(self):
        import json
        import os
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / "state"
            state.mkdir(mode=0o700)
            config = Path(d) / "Caddyfile"
            config.write_bytes(b"concurrent edit")
            (state / "Caddyfile.original").write_bytes(BASE)
            (state / "record.json").write_text(json.dumps({
                "config": str(config), "container": "id", "snippet": SNIPPET,
                "original": owner.digest(BASE),
                "active": owner.digest(owner.render(BASE, SNIPPET))}))
            with patch.object(owner, "mounted", return_value="id"), \
                 patch.object(owner, "reload") as reload:
                with self.assertRaises(RuntimeError):
                    owner.recover(config, "caddy", state, None)
                reload.assert_not_called()
            self.assertEqual(config.read_bytes(), b"concurrent edit")


if __name__ == "__main__":
    unittest.main()
