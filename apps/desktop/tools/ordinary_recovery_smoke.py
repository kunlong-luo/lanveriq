"""Hosted-only ordinary GPUI recovery, with actual Agent in networkless OCI."""
import ctypes
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

from ui_interaction_smoke import stable_pixels, read_pixels, distance
from window_smoke import main as smoke, command, wait_for, stop

REPO = Path(__file__).resolve().parents[3]
POLICY = "/etc/lanveriq-agent/enrollment-review.json"
PIN = "/etc/lanveriq-agent/enrollment-reviewed-status.sha256"
DATA = "/mnt/data"
MARKER = "PASS: ordinary GPUI explicit recovery used actual fixed Agent command"
IMPORT_MARKER = "PASS: ordinary GPUI explicit offline import checked independent pin"
CANCEL_MARKER = "PASS: ordinary GPUI explicit offline import cancelled before execution with pin"
IMPORT_COMPLETE = "PASS: ordinary no-argument GPUI offline import denied without pin, cancelled with pin, accepted with pin; original pending bundle unchanged"


def stage(name):
    print("PF01_RESTART_STAGE=" + name, flush=True)


def relay_stages(raw):
    # Do not relay arbitrary child output, traces, paths or exception text.
    for line in raw.splitlines():
        if re.fullmatch(rb"PF01_RESTART_STAGE=(?:oci_setup|oci_account|oci_denied|oci_cancel|oci_approved|cli_preflight|window_start|navigation|consent|agent_exec|window_done|import_focus|import_consent|import_clipboard_ready|import_paste_sent|import_copy_sent|import_cancel_start|import_cancel_verified|import_input_verified|import_submit|import_exec|import_leaf|import_verified)", line):
            print(line.decode("ascii"), flush=True)
        elif re.fullmatch(rb"PF01_RESTART_FAILURE=(?:ordinary_recovery_smoke|window_smoke|ui_interaction_smoke):[0-9]{1,5}", line):
            print(line.decode("ascii"), flush=True)


def run_container(parent, fingerprint, import_source=None):
    stage("host_preflight")
    assert __debug__ and os.getuid() != 0
    assert tuple(os.environ.get(k) for k in (
        "GITHUB_ACTIONS", "RUNNER_ENVIRONMENT", "RUNNER_OS",
        "LANVERIQ_SYNTHETIC_PF01_PAIRING", "LANVERIQ_SYNTHETIC_PF01_NATIVE"
    )) == ("true", "github-hosted", "Linux", "1", "1")
    assert parent.name == "lanveriq-pf01-pairing"
    assert parent.resolve(strict=True) == parent and parent.stat().st_uid == os.getuid()
    assert stat.S_IMODE(parent.stat().st_mode) == 0o700
    bundle = parent / "agent"
    importing = import_source is not None
    if importing:
        assert import_source == parent.parent / "offline-reviewed-leaf.crt"
        assert not (bundle / "client-leaf.pem").exists()
        assert not (bundle / "activation-intent.json").exists()
        assert not (bundle / "activation-accepted.json").exists()
    leaf = import_source if importing else bundle / "client-leaf.pem"
    issuer = parent.parent / "pki/approved-client-ca.crt"
    binary = REPO / "apps/agent/target/debug/lanveriq-agent"
    desktop = REPO / "apps/desktop"
    for path in (leaf, issuer, binary, desktop / "target/debug/lanveriq-desktop-gpui-candidate"):
        assert path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
    assert re.fullmatch(r"[0-9a-f]{64}", fingerprint)
    # The independently supplied server-registered fingerprint authenticates
    # this public leaf; its canonical URI SAN supplies the device binding.
    der = subprocess.check_output(["/usr/bin/openssl", "x509", "-in", str(leaf),
                                   "-outform", "DER"], timeout=10)
    assert hashlib.sha256(der).hexdigest() == fingerprint
    san = subprocess.check_output(["/usr/bin/openssl", "x509", "-in", str(leaf),
                                   "-noout", "-ext", "subjectAltName"], timeout=10).decode("ascii")
    matches = re.findall(r"URI:urn:uuid:([0-9a-f-]{36})", san)
    assert len(matches) == 1
    copied_issuer = parent / "reviewed-client-ca.pem"
    approval = parent.parent / "ordinary-recovery-approval.json"
    assert not copied_issuer.exists() and not approval.exists()
    run_id, attempt = (os.environ[k] for k in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"))
    assert run_id.isdecimal() and attempt.isdecimal()
    image = f"lanveriq-pf01-ordinary-ci:{run_id}-{attempt}"
    name = f"lanveriq-pf01-ordinary-{run_id}-{attempt}" + ("-import" if importing else "")
    before = {p.name: p.read_bytes() for p in bundle.iterdir()}
    try:
        stage("host_material")
        with copied_issuer.open("xb") as out:
            out.write(issuer.read_bytes())
        copied_issuer.chmod(0o600)
        with approval.open("x") as out:
            json.dump({"schema_version": 1, "uid": os.getuid(), "device_id": matches[0],
                       "leaf_sha256": fingerprint,
                       "issuer_pem_sha256": hashlib.sha256(issuer.read_bytes()).hexdigest(),
                       "expires_unix": int(time.time()) + 300}, out)
        approval.chmod(0o600)
        driver = r"""
set -eu
printf '%s\n' PF01_RESTART_STAGE=oci_setup
test "$(id -u)" = 0
test ! -e /etc/lanveriq-agent/enrollment-review.json
install -m 0755 /mnt/agent /usr/bin/lanveriq-agent
install -d -m 0755 /etc/lanveriq-agent
install -m 0644 /mnt/approval /etc/lanveriq-agent/enrollment-review.json
sha256sum /usr/bin/lanveriq-agent | cut -d ' ' -f1 > /etc/lanveriq-agent/enrollment-status.sha256
chmod 0644 /etc/lanveriq-agent/enrollment-status.sha256
# X11/DBus may need a passwd entry for the actual non-root runner UID.
# Only this disposable OCI account database is changed.
case "$1:$2" in *[!0-9:]*|:*|*:) exit 1 ;; esac
test "$1" -gt 0 && test "$2" -gt 0
if ! getent group "$2" >/dev/null; then
    ! getent group pf01-fixture >/dev/null
    printf 'pf01-fixture:x:%s:\n' "$2" >> /etc/group
fi
if ! getent passwd "$1" >/dev/null; then
    ! getent passwd pf01-fixture >/dev/null
    printf 'pf01-fixture:x:%s:%s:PF01 synthetic fixture:/tmp:/usr/sbin/nologin\n' "$1" "$2" >> /etc/passwd
fi
getent passwd "$1" >/dev/null
printf '%s\n' PF01_RESTART_STAGE=oci_account
run_window() {
    screen='-screen 0 1280x800x24 -nolisten tcp'
    case "$3" in import-*) screen='-screen 0 1280x1400x24 -nolisten tcp' ;; esac
    /usr/bin/setpriv --reuid="$1" --regid="$2" --clear-groups --no-new-privs \
        /usr/bin/env -i HOME=/tmp PATH=/usr/bin:/bin LANG=C.UTF-8 \
        LANVERIQ_SYNTHETIC_PF01_ORDINARY_OCI=1 PYTHONDONTWRITEBYTECODE=1 \
        /usr/bin/xvfb-run -a -s "$screen" \
        /usr/bin/dbus-run-session -- /usr/bin/python3 /mnt/desktop/tools/ordinary_recovery_smoke.py "$3"
}
printf '%s\n' PF01_RESTART_STAGE=oci_denied
if [ "$3" = import ]; then
    # Private pending snapshot lives ONLY in a disposable noexec tmpfs.
    # The original is mounted read-only; copy under the original ordinary UID.
    /usr/bin/setpriv --reuid="$1" --regid="$2" --clear-groups --no-new-privs \
        /bin/sh -c 'umask 077; mkdir -p /mnt/data/lanveriq/enrollment; cp -R /mnt/source/agent /mnt/data/lanveriq/enrollment/; cp /mnt/source/reviewed-client-ca.pem /mnt/data/lanveriq/enrollment/'
    test ! -e /etc/lanveriq-agent/enrollment-import.sha256
    run_window "$1" "$2" import-denied
    install -m 0644 /etc/lanveriq-agent/enrollment-status.sha256 /etc/lanveriq-agent/enrollment-import.sha256
    install -m 0644 /etc/lanveriq-agent/enrollment-status.sha256 /etc/lanveriq-agent/enrollment-reviewed-status.sha256
    printf '%s\n' PF01_RESTART_STAGE=oci_cancel
    run_window "$1" "$2" import-cancel
    test ! -e /mnt/data/lanveriq/enrollment/agent/client-leaf.pem
    printf '%s\n' PF01_RESTART_STAGE=oci_approved
    run_window "$1" "$2" import-approved
else
    test "$3" = recovery
    run_window "$1" "$2" denied
    test ! -e /etc/lanveriq-agent/enrollment-reviewed-status.sha256
    install -m 0644 /etc/lanveriq-agent/enrollment-status.sha256 /etc/lanveriq-agent/enrollment-reviewed-status.sha256
    printf '%s\n' PF01_RESTART_STAGE=oci_approved
    run_window "$1" "$2" approved
fi
"""
        mounts = (["--mount", f"type=bind,src={parent},dst=/mnt/source,readonly",
                   "--mount", f"type=bind,src={leaf},dst=/mnt/public-leaf,readonly",
                   "--tmpfs", f"/mnt/data:rw,nosuid,nodev,noexec,size=8m,mode=0700,uid={os.getuid()},gid={os.getgid()}"]
                  if importing else ["--mount", f"type=bind,src={parent},dst=/mnt/data/lanveriq/enrollment,readonly"])
        stage("host_container")
        result = subprocess.run([
            "docker", "run", "--rm", "--name", name, "--network", "none",
            "--cap-drop", "ALL", "--cap-add", "SETUID", "--cap-add", "SETGID",
            "--cap-add", "DAC_OVERRIDE", "--cap-add", "SYS_PTRACE",
            "--security-opt", "no-new-privileges", "--pids-limit", "512",
            "--memory", "2g", "--shm-size", "256m",
            "--mount", f"type=bind,src={binary},dst=/mnt/agent,readonly",
            "--mount", f"type=bind,src={desktop},dst=/mnt/desktop,readonly",
            "--mount", f"type=bind,src={approval},dst=/mnt/approval,readonly",
            *mounts,
            image, "/bin/bash", "-c", driver, "--", str(os.getuid()), str(os.getgid()),
            "import" if importing else "recovery",
        ], capture_output=True, check=False, timeout=210 if importing else 150)
        relay_stages(result.stdout)
        relay_stages(result.stderr)
        marker = IMPORT_MARKER if importing else MARKER
        lines = result.stdout.splitlines()
        cancel_count = lines.count(CANCEL_MARKER.encode())
        if result.returncode or lines.count(marker.encode()) != 2 or cancel_count != int(importing):
            print(f"PF01_RESTART_OCI_EXIT={result.returncode}", flush=True)
            raise RuntimeError("ordinary isolated window recovery failed")
        assert {p.name: p.read_bytes() for p in bundle.iterdir()} == before
        print(IMPORT_COMPLETE if importing else "PASS: ordinary no-argument GPUI restart; missing pin denied, approved actual Agent recovery observed; original bundle unchanged", flush=True)
    finally:
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False, timeout=15)
        copied_issuer.unlink(missing_ok=True)
        approval.unlink(missing_ok=True)


def clipboard_read(env):
    return subprocess.check_output(
        ["/usr/bin/xclip", "-selection", "clipboard", "-out", "-target", "UTF8_STRING"],
        env=env, stderr=subprocess.DEVNULL, timeout=3)


def clipboard_selection_owner(env):
    # Hosted fixture only. Query the real CLIPBOARD XID on the same private
    # display as the ordinary child; no desktop screenshot or content read.
    assert env["DISPLAY"] == os.environ["DISPLAY"]
    assert env["XAUTHORITY"] == os.environ["XAUTHORITY"]
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XGetSelectionOwner.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XGetSelectionOwner.restype = ctypes.c_ulong
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.restype = ctypes.c_int
    display = x11.XOpenDisplay(env["DISPLAY"].encode("ascii"))
    if not display:
        raise RuntimeError("private X11 display unavailable")
    try:
        atom = x11.XInternAtom(display, b"CLIPBOARD", 1)
        return x11.XGetSelectionOwner(display, atom) if atom else 0
    finally:
        x11.XCloseDisplay(display)


def clipboard_owner(env, payload):
    # Foreground selection owner, scoped to the private Xvfb display only.
    # The input is public JSON, never a key or token.
    previous = clipboard_selection_owner(env)
    owner = subprocess.Popen(
        ["/usr/bin/xclip", "-selection", "clipboard", "-in", "-target", "UTF8_STRING", "-quiet"],
        env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        owner.stdin.write(payload)
        owner.stdin.close()
        def acquired():
            current = clipboard_selection_owner(env)
            return (owner.poll() is None and current != 0 and current != previous
                    and clipboard_read(env) == payload
                    and clipboard_selection_owner(env) == current)
        wait_for(acquired, seconds=5)
        return owner
    except BaseException:
        stop(owner)
        raise


def consent_ordinary_import(key, view, read_consented_view, unchanged):
    # GPUI Kit 0.11.0 Base Button retains the disabled recovery-submit
    # focus binding, but disabled controls are no longer Tab stops.
    # AWAITING_REVIEW: recovery-submit -> recovery-clear -> import consent.
    # Prepare and pairing controls (including their clear buttons) are
    # disabled. A third Tab leaves the consent control.
    key("Tab", "Tab")
    before = view()
    unchanged()
    stage("import_focus")
    key("space")
    time.sleep(0.35)
    after = read_consented_view()
    unchanged()
    assert distance(before, after) > 0.1
    stage("import_consent")
    return after


def paste_verified_public_handoff(env, key, unchanged, payload):
    # Keep the source owner available until explicit editor copy. Replacing
    # it immediately after key delivery can race the native clipboard read.
    # A no-op copy must fail even if the original bytes are still available:
    # require a new nonzero X11 selection owner AND exact bytes from that
    # same owner, in the private display with only the app and fixture.
    assert 0 < len(payload) <= 32768 and b"PRIVATE KEY" not in payload
    source = clipboard_owner(env, payload)
    try:
        original = clipboard_selection_owner(env)
        assert original != 0 and source.poll() is None
        stage("import_clipboard_ready")
        key("ctrl+v")
        unchanged()
        stage("import_paste_sent")
        assert clipboard_selection_owner(env) == original and source.poll() is None
        key("ctrl+a", "ctrl+c")
        stage("import_copy_sent")

        def copied():
            current = clipboard_selection_owner(env)
            return (current != 0 and current != original
                    and clipboard_read(env) == payload
                    and clipboard_selection_owner(env) == current)

        wait_for(copied, seconds=8)
        key("End")
        unchanged()
    finally:
        stop(source)


def cancel_verified_import(key, view, unchanged, snapshot, before):
    # Editor focus is already proven by exact clipboard copy-back. Source
    # order: editor -> import submit -> cancel/clear. Never activate submit.
    initial = view()
    key("Tab")
    unchanged()
    key("Tab")
    unchanged()
    key("Return")
    after = view()
    unchanged()
    assert distance(initial, after) > 0.1
    assert snapshot() == before
    # The cancelled page cannot execute by pressing the focused button again.
    key("Return")
    unchanged()
    assert snapshot() == before


def exercise(app, wid, env, geometry, approved, importing=False, cancelling=False):
    trace = Path(env["HOME"]) / "ordinary-exec.trace"

    def commands():
        if not trace.exists():
            return []
        raw = trace.read_text()
        assert len(raw) < 65536
        # All Agent execs must match; include the exact third argument if present.
        return re.findall(r'execve\("/usr/bin/lanveriq-agent", \[([^\]]*)\]', raw)

    def key(*keys):
        assert app.poll() is None
        command(["/usr/bin/xdotool", "key", "--clearmodifiers", "--delay", "160", *keys], env)

    tall = False

    def view():
        return stable_pixels(wid, env, "620x1080+260+20" if tall else "620x580+260+20")

    def unchanged(expected):
        assert commands() == expected, "unexpected Agent execution"

    command(["/usr/bin/xdotool", "windowsize", wid, "900", "620"], env)
    wait_for(lambda: geometry() == (900, 620))
    command(["/usr/bin/xdotool", "windowactivate", "--sync", wid], env)
    command(["/usr/bin/xdotool", "mousemove", "5", "5"], env)
    key("Tab", "Return", "Tab", "Return", "Tab", "Return", "Tab", "Return")
    before = view()
    assert not commands()
    stage("navigation")
    key("Tab", "Tab", "Tab", "Tab", "space")
    consented = view()
    assert distance(before, consented) > 0.1 and not commands()
    key("space")
    assert not commands()
    stage("consent")
    key("space", "Tab", "Return")
    status_command = '"/usr/bin/lanveriq-agent", "enrollment-status"'
    review_command = '"/usr/bin/lanveriq-agent", "enrollment-reviewed-status"'
    import_command = '"/usr/bin/lanveriq-agent", "enrollment-import-reviewed-leaf", "--confirm"'
    expected = [status_command, review_command] if approved and not importing else [status_command]
    wait_for(lambda: commands() == expected, seconds=15)
    stage("agent_exec")
    # The fixed query is bounded by timeout; observe settled pixels only.
    time.sleep(5)
    after = view()
    assert commands() == expected and distance(consented, after) > 0.1
    if importing:
        bundle = Path(DATA) / "lanveriq/enrollment/agent"
        before_import = {p.name: p.read_bytes() for p in bundle.iterdir()}
        assert "client-leaf.pem" not in before_import
        # Keep the actual recovery path unchanged. Enlarge only the import
        # fixture so the consent control and new editor remain in view.
        command(["/usr/bin/xdotool", "windowsize", wid, "900", "1120"], env)
        wait_for(lambda: geometry() == (900, 1120))
        tall = True
        view()
        # Follow the enabled-control order of the ordinary AwaitingReview
        # panel. Exact editor copy-back below remains mandatory.
        consented_import = consent_ordinary_import(
            key, view, lambda: read_pixels(wid, env, "620x1080+260+20"),
            lambda: unchanged(expected))
        # Explicit consent now focuses the actual editor. Do not advance
        # focus again or require stable pixels from a blinking caret.
        public_leaf = Path("/mnt/public-leaf").read_text()
        der = subprocess.check_output(["/usr/bin/openssl", "x509", "-in", "/mnt/public-leaf",
                                       "-outform", "DER"], timeout=10)
        handoff = json.dumps({"fingerprint": hashlib.sha256(der).hexdigest(),
                              "pem": public_leaf}, separators=(",", ":")).encode("ascii")
        assert len(handoff) <= 32768
        paste_verified_public_handoff(env, key, lambda: unchanged(expected), handoff)
        assert commands() == expected
        stage("import_input_verified")
        if cancelling:
            assert approved
            stage("import_cancel_start")
            cancel_verified_import(
                key, view, lambda: unchanged(expected),
                lambda: {p.name: p.read_bytes() for p in bundle.iterdir()}, before_import)
            # Independent CLI confirms the exact unchanged pending status.
            result = subprocess.run(["/usr/bin/lanveriq-agent", "enrollment-status"],
                                    env={"XDG_DATA_HOME": DATA}, stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=10, check=False)
            assert result.returncode == 0 and result.stdout == b"AWAITING_REVIEW\n"
            stage("import_cancel_verified")
            print(CANCEL_MARKER, flush=True)
            return
        key("Tab", "Return")
        stage("import_submit")
        if approved:
            expected.append(import_command)
            wait_for(lambda: commands() == expected, seconds=15)
            stage("import_exec")
            wait_for(lambda: (bundle / "client-leaf.pem").is_file(), seconds=15)
            stage("import_leaf")
        else:
            time.sleep(5)
        imported = view()
        assert distance(consented_import, imported) > 0.1
        assert commands() == expected
        after_import = {p.name: p.read_bytes() for p in bundle.iterdir()}
        assert after_import == (dict(before_import, **{"client-leaf.pem": public_leaf.encode()})
                                if approved else before_import)
        if approved:
            result = subprocess.run(["/usr/bin/lanveriq-agent", "enrollment-reviewed-status"],
                                    env={"XDG_DATA_HOME": DATA}, stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=10, check=False)
            assert result.returncode == 0 and result.stdout == b"REVIEWED_LEAF\n"
            assert stat.S_IMODE((bundle / "client-leaf.pem").stat().st_mode) == 0o600
        # No additional pairing, activation, or import process is allowed.
        key("Return")
        time.sleep(0.5)
        assert commands() == expected
        stage("import_verified")
        print(IMPORT_MARKER, flush=True)
    else:
        # No semantic/accessibility attestation is inferred from pixel deltas.
        print(MARKER, flush=True)


def main():
    assert __debug__ and os.getuid() != 0 and Path("/.dockerenv").is_file()
    assert os.environ.get("LANVERIQ_SYNTHETIC_PF01_ORDINARY_OCI") == "1"
    assert sys.argv[1:] in (["denied"], ["approved"], ["import-denied"], ["import-approved"], ["import-cancel"])
    importing = sys.argv[1].startswith("import-")
    cancelling = sys.argv[1] == "import-cancel"
    approved = sys.argv[1] in ("approved", "import-approved", "import-cancel")
    assert Path(POLICY).is_file() and Path(PIN).exists() == approved
    assert Path("/etc/lanveriq-agent/enrollment-import.sha256").exists() == (importing and approved)
    # CLI independently confirms exact historical projection for this
    # original identity; the subsequent no-argument GPUI must invoke it.
    stage("cli_preflight")
    if importing:
        result = subprocess.run(["/usr/bin/lanveriq-agent", "enrollment-status"],
                                env={"XDG_DATA_HOME": DATA}, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=10, check=False)
        assert result.returncode == 0 and result.stdout == b"AWAITING_REVIEW\n"
    elif approved:
        result = subprocess.run(["/usr/bin/lanveriq-agent", "enrollment-reviewed-status"],
                                env={"XDG_DATA_HOME": DATA}, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=10, check=False)
        assert result.returncode == 0 and result.stdout == b"HISTORICAL_ACCEPTANCE\n"
    stage("window_start")
    smoke(evidence=False, ordinary_recovery_fixture=True,
          interaction=lambda *args: exercise(*args, approved, importing, cancelling))
    stage("window_done")


if __name__ == "__main__":
    try:
        if len(sys.argv) == 4 and sys.argv[1] == "--import":
            fingerprint = sys.stdin.buffer.read(65).decode("ascii")
            run_container(Path(sys.argv[2]), fingerprint, Path(sys.argv[3]))
        else:
            main()
    except Exception:
        # Last known fixture frame only; never serialize exception or log data.
        tb = sys.exc_info()[2]
        location = ("ordinary_recovery_smoke", 0)
        while tb is not None:
            name = Path(tb.tb_frame.f_code.co_filename).stem
            if name in {"ordinary_recovery_smoke", "window_smoke", "ui_interaction_smoke"}:
                location = (name, tb.tb_lineno)
            tb = tb.tb_next
        print(f"PF01_RESTART_FAILURE={location[0]}:{location[1]}", flush=True)
        raise SystemExit(1) from None
