"""Synthetic Next dev smoke: exact route suffixes and in-place source reload."""
import os
import hashlib
import tempfile
from pathlib import Path
import signal
import subprocess
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
PROOF = "a" * 64
PORT = 3100


def request(path, proof=None):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}" + path,
                                 headers={"X-Lanveriq-Local-Probe-Edge": proof} if proof else {})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def wait_for(check, proc):
    for _ in range(120):
        if proc.poll() is not None:
            raise RuntimeError("Next dev stopped")
        try:
            if check():
                return
        except OSError:
            pass
        time.sleep(.5)
    raise RuntimeError("Next dev condition not reached")


def run(mode, records=None):
    env = dict(os.environ)
    env.pop("LANVERIQ_LOCAL_DEV", None)
    env.pop("LANVERIQ_LOCAL_DEV_PROOF", None)
    env.pop("LANVERIQ_LOCAL_DEV_ENROLLMENT", None)
    for key in ("ENROLLMENT_EXPIRES", "WEB_UID", "WEB_GID", "EDGE_SHA256", "LAUNCH_SHA256", "CA_SHA256"):
        env.pop("LANVERIQ_LOCAL_DEV_" + key, None)
    env.pop("LANVERIQ_PAGES_STATIC_EXPORT", None)
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    if mode:
        env.update(LANVERIQ_LOCAL_DEV="1", LANVERIQ_LOCAL_DEV_PROOF=PROOF)
    if mode=="enrollment":
        env["LANVERIQ_LOCAL_DEV_ENROLLMENT"]="1"
        env["LANVERIQ_LOCAL_DEV_ENROLLMENT_EXPIRES"]=str(int(time.time())+300)
        assert records is not None
        env.update(records["env"])
    proc = subprocess.Popen(["pnpm", "exec", "next", "dev", "--hostname", "127.0.0.1",
                             "--port", str(PORT)], cwd=ROOT, env=env, start_new_session=True)
    source = ROOT / "src/components/login-preview.tsx"
    original = source.read_bytes()
    try:
        if not mode:
            wait_for(lambda: request("/login")[0] == 200, proc)
            status, body = request("/login", PROOF)
            assert status == 200 and "data-local-owner-view" not in body
            assert request("/api/v1/devices")[0] == 404
            print("PASS: ordinary preview remains disconnected")
            return
        wait_for(lambda: request("/login")[0] == 404, proc)
        if mode=="enrollment":
            # A valid environment alone never authorizes the real Next page.
            for path in ("/login", "/enrollment"):
                assert request(path, PROOF)[0] == 404
            records["publish"]()
        for path in ("/login", "/enrollment" if mode=="enrollment" else "/devices"):
            assert request(path)[0] == 404
            assert request(path, "b" * 64)[0] == 404
            status, body = request(path, PROOF)
            assert status == 200 and "data-local-owner-view" in body and "checking" in body
            assert 'id="local-owner-password"' not in body and "<tbody" not in body
        if mode!="enrollment":
            assert request("/enrollment", PROOF)[0] == 404
        else:
            assert request("/devices", PROOF)[0] == 404
            status, body=request("/enrollment", PROOF)
            assert status==200 and 'data-local-owner-view="enrollment"' in body
            assert "生成五分钟一次性注册凭据" not in body
            assert "当前测试账号" not in body
            print("PASS: independent enrollment route starts with session-only empty SSR")
            # Exercise actual requests while Next is still alive: altered
            # metadata/content and withdrawal deny immediately at the route.
            records["unsafe_mode"]()
            for path in ("/login", "/enrollment"):
                assert request(path, PROOF)[0] == 404
            records["publish"]()
            assert request("/enrollment", PROOF)[0] == 200
            records["withdraw"]()
            for path in ("/login", "/enrollment", "/devices"):
                assert request(path, PROOF)[0] == 404
            assert proc.poll() is None
            print("PASS: actual Next rejects withdrawn or unsafe launch record without downgrade")
            return
        for path in ("/overview", "/devices/unknown", "/api/v1/devices"):
            assert request(path, PROOF)[0] == 404
        marker = "LANVERIQ-DEV-SOURCE-RELOAD"
        original_label = b"LANVERIQ / WORKSPACE"
        assert original.count(original_label) == 1
        assert marker not in request("/login", PROOF)[1]
        modified = original.replace(original_label, marker.encode(), 1)
        assert modified != original
        source.write_bytes(modified)
        wait_for(lambda: marker in request("/login", PROOF)[1], proc)
        assert proc.poll() is None
        print("PASS: native Next dev route proof denial, exact scope, live source recompilation")
    finally:
        source.write_bytes(original)
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


if __name__ == "__main__":
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_OS") != "Linux":
        raise SystemExit("Disposable CI only")
    run(False)
    run(True)
    # Disposable hosted CI only. Exercise real root ownership and permissions;
    # no actual Caddy, CA, login or enrollment is authorized by this fixture.
    # Never overwrite an existing installation or run repository code as root.
    assert os.environ.get("CI") == "true" and os.getuid() != 0 and os.getgid() != 0
    authority = Path("/etc/lanveriq-web")
    assert not os.path.lexists(authority)
    def root_command(*args):
        subprocess.run(["sudo", "-n", *map(str, args)], check=True)
    names = {
        "EDGE": "enrollment-development-edge.properties",
        "LAUNCH": "enrollment-development-launch.properties",
        "CA": "enrollment-development-console-ca.crt",
    }
    with tempfile.TemporaryDirectory(prefix="lanveriq-next-root-record-") as directory:
        source = Path(directory)
        # These are synthetic opaque bytes for request-time digest/metadata
        # validation, not a TLS certificate or valid deployment approval.
        for name in names.values():
            (source / name).write_text("synthetic Next request guard fixture: " + name + "\n")
        env = {"LANVERIQ_LOCAL_DEV_WEB_UID": str(os.getuid()),
               "LANVERIQ_LOCAL_DEV_WEB_GID": str(os.getgid())}
        for key, name in names.items():
            env["LANVERIQ_LOCAL_DEV_" + key + "_SHA256"] = hashlib.sha256((source / name).read_bytes()).hexdigest()
        created = False
        def publish():
            root_command("install", "-o", "root", "-g", str(os.getgid()), "-m", "0640",
                         source / names["LAUNCH"], authority / names["LAUNCH"])
        def withdraw():
            root_command("rm", "-f", "--", authority / names["LAUNCH"])
        def unsafe_mode():
            root_command("chmod", "0660", authority / names["LAUNCH"])
        try:
            root_command("mkdir", "-m", "0755", "--", authority)
            created = True
            for key in ("EDGE", "CA"):
                name = names[key]
                root_command("install", "-o", "root", "-g", "root", "-m", "0644",
                             source / name, authority / name)
            run("enrollment", {"env": env, "publish": publish, "withdraw": withdraw, "unsafe_mode": unsafe_mode})
        finally:
            if created:
                root_command("rm", "-f", "--", *(authority / name for name in names.values()))
                root_command("rmdir", "--", authority)
