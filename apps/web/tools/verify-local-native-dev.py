"""Synthetic Next dev smoke: exact route suffixes and in-place source reload."""
import os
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


def run(mode):
    env = dict(os.environ)
    env.pop("LANVERIQ_LOCAL_DEV", None)
    env.pop("LANVERIQ_LOCAL_DEV_PROOF", None)
    env.pop("LANVERIQ_LOCAL_DEV_ENROLLMENT", None)
    env.pop("LANVERIQ_PAGES_STATIC_EXPORT", None)
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    if mode:
        env.update(LANVERIQ_LOCAL_DEV="1", LANVERIQ_LOCAL_DEV_PROOF=PROOF)
    if mode=="enrollment":
        env["LANVERIQ_LOCAL_DEV_ENROLLMENT"]="1"
        env["LANVERIQ_LOCAL_DEV_ENROLLMENT_EXPIRES"]=str(int(time.time())+300)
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
    run("enrollment")
