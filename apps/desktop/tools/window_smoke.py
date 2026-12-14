#!/usr/bin/env python3
"""Disposable CI only: launch the exact compiled GPUI candidate on private X11.
No Agent, install, network endpoint, real user data or product evidence.
"""
import os
import json
import pathlib
import pty
import signal
import subprocess
import tempfile
import time

from runtime_evidence import capture_child, SNAPSHOT

TITLE = "^Lanveriq Desktop - Offline Candidate$"
ROOT = pathlib.Path(__file__).resolve().parent.parent
BINARY = ROOT / "target/debug/lanveriq-desktop-gpui-candidate"

def command(args, env, timeout=5):
    return subprocess.run(args, env=env, check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=timeout).stdout.strip()

def wait_for(fn, seconds=20):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = fn()
            if result:
                return result
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            pass
        time.sleep(0.2)
    raise RuntimeError("timed out waiting for native X11 evidence")

def stop(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

def main(binary=BINARY, evidence=True, measure=None, interaction=None, probe_fixture=False,
         rehearsal_fixture=False, pairing_fixture=False, credential_fixture=None,
         ordinary_recovery_fixture=False, heartbeat_profile=None, heartbeat_refused=False,
         startup=None):
    assert os.getuid() != 0 and os.geteuid() != 0
    assert binary.is_file() and not binary.is_symlink()
    if startup is not None:
        assert os.environ.get("GITHUB_ACTIONS") == "true"
        assert os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        assert not evidence and measure is None and interaction is not None
        assert binary in (ROOT / "target/release/lanveriq-desktop-gpui-candidate",
                          ROOT / "target/eq03-thin/release/lanveriq-desktop-gpui-candidate")
        assert not any((probe_fixture, rehearsal_fixture, pairing_fixture, credential_fixture,
                        ordinary_recovery_fixture, heartbeat_profile, heartbeat_refused))
    with tempfile.TemporaryDirectory(prefix="lanveriq-window-smoke-") as temp:
        home = pathlib.Path(temp)
        runtime = home / "runtime"
        runtime.mkdir(mode=0o700)
        env = {
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
            "HOME": str(home), "XDG_RUNTIME_DIR": str(runtime),
            "XDG_SESSION_TYPE": "x11", "XDG_CURRENT_DESKTOP": "OPENBOX",
            "DISPLAY": os.environ["DISPLAY"],
            "XAUTHORITY": os.environ["XAUTHORITY"],
            "DBUS_SESSION_BUS_ADDRESS": os.environ["DBUS_SESSION_BUS_ADDRESS"],
            "LIBGL_ALWAYS_SOFTWARE": "1", "RUST_BACKTRACE": "1",
        }
        if ordinary_recovery_fixture:
            assert not evidence and measure is None and interaction is not None
            assert not any((probe_fixture, rehearsal_fixture, pairing_fixture, credential_fixture))
            assert os.environ.get("LANVERIQ_SYNTHETIC_PF01_ORDINARY_OCI") == "1"
            assert pathlib.Path("/.dockerenv").is_file()
            assert pathlib.Path("/mnt/data/lanveriq/enrollment/agent").is_dir()
            env["XDG_DATA_HOME"] = "/mnt/data"
        app = wm = None
        terminal_master = None
        if heartbeat_profile is not None:
            assert os.environ.get("GITHUB_ACTIONS") == "true"
            assert os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            assert os.environ.get("LANVERIQ_SYNTHETIC_PF02_RUNTIME") == "1"
            assert not evidence and measure is None and interaction is not None
            assert not any((probe_fixture, rehearsal_fixture, pairing_fixture, credential_fixture, ordinary_recovery_fixture))
            assert heartbeat_profile == heartbeat_profile.resolve(strict=True)
            assert heartbeat_profile.parent.parent == pathlib.Path("/tmp")
            assert heartbeat_profile.name == ("pf04-heartbeat.toml" if heartbeat_refused else "pf02-heartbeat.toml")
        with (home / "candidate.log").open("w+b") as log:
            try:
                wm = subprocess.Popen(["/usr/bin/openbox"], env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                wait_for(lambda: "window id #" in command(
                    ["/usr/bin/xprop", "-root", "_NET_SUPPORTING_WM_CHECK"], env))
                started = time.monotonic_ns()
                # Only one fixed synthetic fixture gets private anonymous stdio.
                # No executable arguments or credentials from users.
                assert credential_fixture in (None, "import", "activate", "lifecycle", "input-lifecycle", "status")
                assert sum((probe_fixture, rehearsal_fixture, pairing_fixture, credential_fixture is not None)) <= 1
                if heartbeat_profile is not None:
                    agent = ROOT.parent / "agent/target/debug/lanveriq-agent"
                    assert agent.is_file() and not agent.is_symlink()
                    terminal_master, slave = pty.openpty()
                    try:
                        app = subprocess.Popen(
                            [str(agent), "heartbeat-session", "--approve-local-session",
                             "--desktop-session", "--profile", str(heartbeat_profile)],
                            cwd=home, env=env, stdin=slave, stdout=subprocess.PIPE,
                            stderr=log, start_new_session=True)
                    finally:
                        os.close(slave)
                elif probe_fixture or rehearsal_fixture or pairing_fixture or credential_fixture is not None:
                    assert not evidence and measure is None and interaction is not None
                    if credential_fixture == "input-lifecycle":
                        assert os.environ.get("GITHUB_ACTIONS") == "true" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
                        env["LANVERIQ_SYNTHETIC_PF01_UI_INPUT"] = "1"
                    flag = ("--local-synthetic-input-lifecycle" if credential_fixture == "input-lifecycle" else
                            "--local-synthetic-status" if credential_fixture == "status" else
                            "--local-synthetic-lifecycle" if credential_fixture == "lifecycle" else
                            "--local-synthetic-import" if credential_fixture == "import" else
                            "--local-synthetic-activate" if credential_fixture == "activate" else
                            "--local-synthetic-pairing" if pairing_fixture else
                            "--local-enrollment-rehearsal" if rehearsal_fixture else "--local-probe-session")
                    app = subprocess.Popen([str(binary), flag],
                                           cwd=home, env=env, stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE, stderr=log)
                else:
                    argv = [str(binary)]
                    if ordinary_recovery_fixture:
                        # Trace fixed executable invocations only; no data/pipe
                        # reads, secret arguments or synthetic GPUI session flag.
                        argv = ["/usr/bin/strace", "-f", "-qq", "-e", "trace=execve",
                                "-o", str(home / "ordinary-exec.trace"), "--", *argv]
                    app = subprocess.Popen(argv, cwd=home, env=env, stdin=subprocess.DEVNULL,
                                           stdout=log, stderr=subprocess.STDOUT)
                def mapped():
                    if app.poll() is not None:
                        raise RuntimeError(f"candidate exited before window: {app.returncode}")
                    ids = command(["/usr/bin/xdotool", "search", "--onlyvisible", "--name", TITLE], env).splitlines()
                    if len(ids) != 1:
                        return None
                    wid = ids[0]
                    info = command(["/usr/bin/xwininfo", "-id", wid], env)
                    return wid if "Map State: IsViewable" in info else None
                wid = wait_for(mapped)
                print("PASS: exact-title native X11 window mapped", flush=True)
                # Read the real X11 window property, not a sidebar screenshot.
                icon_property = command(["/usr/bin/xprop", "-notype", "-id", wid,
                                         "-f", "_NET_WM_ICON", "32c", "_NET_WM_ICON"], env)
                dimensions = icon_property.partition("=")[2].split(",")[:2]
                assert [part.strip() for part in dimensions] == ["128", "128"], "native window icon missing or wrong dimensions"
                print("PASS: native X11 _NET_WM_ICON has 128x128 dimensions", flush=True)
                def colors():
                    # Read only synthetic candidate-window pixels, not the desktop.
                    count = command(["/usr/bin/import", "-window", wid, "-resize", "64x64!", "-format", "%k", "info:"], env)
                    return int(count) > 8
                wait_for(colors)
                print("PASS: nonuniform native window pixels observed", flush=True)
                first_pixels = time.monotonic_ns()
                metrics = measure(app, binary, first_pixels - started) if measure else None
                def geometry():
                    data = command(["/usr/bin/xdotool", "getwindowgeometry", "--shell", wid], env)
                    fields = dict(line.split("=", 1) for line in data.splitlines() if "=" in line)
                    return int(fields["WIDTH"]), int(fields["HEIGHT"])
                initial = geometry()
                if startup is not None:
                    startup(app, wid, env, geometry, started, first_pixels)
                command(["/usr/bin/xdotool", "windowsize", wid, "760", "540"], env)
                wait_for(lambda: geometry() == (760, 540) and geometry() != initial)
                wait_for(colors)
                assert app.poll() is None
                print("PASS: native window resized and nonuniform pixels observed", flush=True)
                if interaction is not None:
                    interaction(app, wid, env, geometry)
                snapshot = capture_child(app, binary) if evidence else None
                command(["/usr/bin/xdotool", "windowactivate", "--sync", wid], env)
                command(["/usr/bin/xdotool", "key", "--clearmodifiers", "ctrl+q"], env)
                result = app.wait(timeout=10)
                if heartbeat_refused:
                    assert result == 1, "expected refused Agent parent exit"
                    log.seek(0, os.SEEK_END)
                    log.seek(max(0, log.tell() - 8192))
                    assert b"STATE_SCHEMA_OR_OWNER_REJECTED" in log.read(), "unexpected refusal"
                    print("PASS: native result closed; Agent refused non-idle state", flush=True)
                else:
                    assert result == 0, "candidate did not exit cleanly"
                    print("PASS: Ctrl+Q native action exited with code 0", flush=True)
                if evidence:
                    with SNAPSHOT.open("x", encoding="utf-8") as out:
                        json.dump(snapshot, out, indent=2, sort_keys=True)
                    print("PASS: bounded synthetic child library snapshot recorded", flush=True)
            except BaseException:
                if heartbeat_profile is not None and app is not None:
                    # Only the new isolated parent/GUI process group, never a host service.
                    try:
                        os.killpg(app.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                stop(app)
                if heartbeat_profile is not None or credential_fixture in ("input-lifecycle", "status") or ordinary_recovery_fixture:
                    # Recovery and secret-bearing fixtures must not dump raw logs.
                    print("Synthetic credential candidate failed; raw log suppressed", flush=True)
                else:
                    log.seek(0, os.SEEK_END)
                    log.seek(max(0, log.tell() - 8192))
                    print("Synthetic candidate log tail:", log.read().decode("utf-8", "replace"), flush=True)
                raise
            finally:
                stop(app)
                if terminal_master is not None:
                    os.close(terminal_master)
                stop(wm)
    print("PASS: disposable X11 smoke only; COSMIC/Wayland, IME and production release NOT APPROVED", flush=True)
    return metrics

if __name__ == "__main__":
    main()
