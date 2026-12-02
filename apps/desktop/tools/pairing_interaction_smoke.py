"""Native X11 pairing consent/channel only; fake parent reply, no network or identity."""
import os
import select
import subprocess
import sys
import time

from enrollment_interaction_smoke import exercise
from ui_interaction_smoke import stable_pixels, distance
from window_smoke import main as smoke, command, wait_for

INPUT_SCENARIOS = ("input-cancel", "input-expiry", "response-timeout")
DUMMY_TOKEN = b"A" * 43
REQUEST = b"LANVERIQ_SYNTHETIC_INPUT_PAIRING_V1\n" + DUMMY_TOKEN + b"\n"


def exercise_input(app, wid, env, geometry, scenario):
    """Actual native deadline/cancel interaction using only a dummy token."""
    if scenario not in INPUT_SCENARIOS or app.stdin is None or app.stdout is None:
        raise RuntimeError("invalid isolated input scenario")
    pipe = app.stdout.fileno()

    def key(*keys):
        if app.poll() is not None:
            raise RuntimeError("candidate exited during pairing exercise")
        command(["/usr/bin/xdotool", "key", "--clearmodifiers",
                 "--delay", "160", *keys], env)

    def no_request():
        if select.select([pipe], [], [], 0.35)[0]:
            raise RuntimeError("unexpected request or pipe closure")

    def view():
        return stable_pixels(wid, env, "620x580+260+20")

    command(["/usr/bin/xdotool", "windowsize", wid, "900", "620"], env)
    wait_for(lambda: geometry() == (900, 620))
    command(["/usr/bin/xdotool", "windowactivate", "--sync", wid], env)
    command(["/usr/bin/xdotool", "mousemove", "5", "5"], env)
    no_request()
    # The reviewed navigation and consent sequence is the same as the live
    # lifecycle. Capture only anonymous RGB deltas, never pixels on disk.
    entered = time.monotonic()
    key("Tab", "Return", "Tab", "Return", "Tab", "Return", "Tab", "Return")
    ready = view()
    key("Tab", "Tab", "Tab", "Tab", "space")
    consented = view()
    if distance(ready, consented) <= 0.1:
        raise RuntimeError("native consent not observed")
    key("Tab")
    subprocess.run(["/usr/bin/xdotool", "type", "--clearmodifiers", "--file", "-"],
                   env=env, input=DUMMY_TOKEN, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True, timeout=10)
    no_request()
    # Move focus off the editor before comparing stable content.
    key("Tab")
    filled = view()

    if scenario == "input-cancel":
        key("Tab", "Return")
        no_request()
        cancelled = view()
        if distance(filled, cancelled) <= 0.1:
            raise RuntimeError("native cancellation did not change content")
        key("Return", "space")
        no_request()
        print("PASS: native input cancelled before submit; no credential request", flush=True)
        return

    if scenario == "input-expiry":
        # Wait past the actual 120s editor deadline, not a shortened test clock.
        # The page was opened within the first few seconds of the sequence.
        remaining = entered + 126 - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        no_request()
        expired = view()
        if distance(filled, expired) <= 0.1:
            raise RuntimeError("native input deadline did not change content")
        key("Return", "space")
        no_request()
        print("PASS: native 120s input deadline elapsed; no credential request", flush=True)
        return

    # Submit exactly once, withhold the fake reply past the actual 45s UI
    # deadline, then send a late success. No Rust, TLS or server is involved.
    started = time.monotonic()
    key("Return")
    received = bytearray()
    deadline = started + 8
    while len(received) < len(REQUEST):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
            raise RuntimeError("native dummy request timed out")
        part = os.read(pipe, min(32, len(REQUEST) - len(received)))
        if not part:
            raise RuntimeError("native request pipe closed")
        received.extend(part)
    if received != REQUEST:
        raise RuntimeError("unexpected native dummy request")
    received[:] = b"\0" * len(received)
    no_request()
    running = view()
    remaining = started + 49 - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)
    no_request()
    expired = view()
    if distance(running, expired) <= 0.1:
        raise RuntimeError("native response deadline did not change content")
    app.stdin.write(b"PENDING\n")
    app.stdin.flush()
    time.sleep(1)
    after = view()
    if distance(expired, after) > 0.25:
        raise RuntimeError("late reply changed expired native content")
    no_request()
    print("PASS: native 45s response deadline; late fake success ignored; no repeat", flush=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) != 1:
        raise SystemExit("unexpected synthetic pairing scenario")
    scenario = args[0]
    if scenario in INPUT_SCENARIOS:
        if (os.environ.get("GITHUB_ACTIONS"), os.environ.get("RUNNER_ENVIRONMENT")) != ("true", "github-hosted"):
            raise SystemExit("explicit hosted fixture required")
        smoke(evidence=False, credential_fixture="input-lifecycle",
              interaction=lambda *values: exercise_input(*values, scenario=scenario))
    elif scenario in ("positive", "cancel-before", "leave-running"):
        smoke(evidence=False, pairing_fixture=True, interaction=lambda *values: exercise(
            *values, scenario=scenario, request=b"LANVERIQ_SYNTHETIC_PAIRING_V1\n", reply=b"PENDING\n"))
    else:
        raise SystemExit("unexpected synthetic pairing scenario")
