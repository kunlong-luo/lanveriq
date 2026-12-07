#!/usr/bin/env python3
"""Synthetic X11 click-to-pipe proof; no Agent, PKI, network or L3 claim."""
import os
import pathlib
import select
import sys
import time

from ui_interaction_smoke import stable_pixels, distance
from window_smoke import main as smoke, command, wait_for

REQUEST = b"LANVERIQ_LOCAL_PROBE_V1\n"


def exercise(app, wid, env, geometry):
    assert app.stdin is not None and app.stdout is not None
    pipe = app.stdout.fileno()

    def key(*keys):
        assert app.poll() is None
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
    # The existing seven-destination smoke establishes this tab order.
    key("Tab", "Return", "Tab", "Return", "Tab", "Return")
    no_request()
    before = view()
    # Four remaining navigation items, then the configuration's first
    # enabled native button (validate). No network request on validation.
    key("Tab", "Tab", "Tab", "Tab", "Tab", "Return")
    no_request()
    validated = view()
    if distance(before, validated) <= 0.1:
        raise RuntimeError("validation did not change native content")
    # Clear then probe are the next two buttons.
    key("Tab", "Tab", "Return")
    if not select.select([pipe], [], [], 8)[0]:
        raise RuntimeError("explicit local probe did not produce a request")
    received = b""
    deadline = time.monotonic() + 3
    while len(received) < len(REQUEST):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
            raise RuntimeError("incomplete fixed request")
        part = os.read(pipe, 32 - len(received))
        if not part:
            raise RuntimeError("request pipe closed")
        received += part
    if received != REQUEST:
        raise RuntimeError("unexpected protocol bytes")
    no_request()
    running = view()
    # Fake, explicitly synthetic parent reply, never real trust evidence.
    app.stdin.write(b"OBSERVED\n")
    app.stdin.flush()
    app.stdin.close()
    observed = view()
    if distance(running, observed) <= 0.1:
        raise RuntimeError("fixed reply did not change native content")
    key("Return", "space")
    no_request()
    print("PASS: native configuration validation then explicit single fixed request; synthetic reply changes content", flush=True)
    # Navigate by clicking the stable sidebar region rather than relying
    # on the focus order after the probe button becomes disabled.
    command(["/usr/bin/xdotool", "mousemove", "--window", wid, "90", "145", "click", "1"], env)
    time.sleep(0.35)
    no_request()
    print("PASS: no repeated request after synthetic reply and sidebar interaction", flush=True)


def exercise_live_heartbeat(app, wid, env, geometry, leave=False, refused=False):
    """Real Agent parent and exact native GPUI, not injected replies."""
    assert app.stdout is not None
    pipe = app.stdout.fileno()
    output = b""

    def key(*keys):
        assert app.poll() is None
        command(["/usr/bin/xdotool", "key", "--clearmodifiers", "--delay", "160", *keys], env)

    def read_until(marker, seconds):
        nonlocal output
        deadline = time.monotonic() + seconds
        while marker not in output:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
                raise RuntimeError("real heartbeat session marker missing")
            part = os.read(pipe, 4096)
            if not part or len(output) + len(part) > 65536:
                raise RuntimeError("real heartbeat parent exited or exceeded output bound")
            output += part

    def no_parent_output():
        if select.select([pipe], [], [], 0.35)[0]:
            raise RuntimeError("heartbeat parent started before consent")

    def view():
        return stable_pixels(wid, env, "820x780+260+20")

    command(["/usr/bin/xdotool", "windowsize", wid, "1100", "900"], env)
    wait_for(lambda: geometry() == (1100, 900))
    command(["/usr/bin/xdotool", "windowactivate", "--sync", wid], env)
    command(["/usr/bin/xdotool", "mousemove", "5", "5"], env)
    no_parent_output()
    # Fifth sidebar destination, then two remaining destinations, refresh,
    # and consent. A separate start action is required.
    key(*(["Tab", "Return"] * 5))
    before = view()
    key("Tab", "Tab", "Tab", "Tab", "space")
    no_parent_output()
    consented = view()
    if distance(before, consented) <= 0.1:
        raise RuntimeError("native heartbeat consent not observed")
    key("space")
    no_parent_output()
    key("space")
    no_parent_output()
    key("Tab", "Return")
    if refused:
        read_until(b"QUEUE_OBSERVED\n", 8)
        observed = view()
        if distance(consented, observed) <= 0.1:
            raise RuntimeError("native queue observation/refusal did not change content")
        no_parent_output()
        assert b"ACKNOWLEDGED" not in output and b"SESSION:" not in output
        print("PASS: PF-04 real Agent queue frame, native content change and no ACK", flush=True)
        return
    read_until(b"SESSION: foreground only;", 8)
    read_until(b"ACKNOWLEDGED\n", 50)
    acknowledged = view()
    # The observed ACK event comes from the real parent after durable commit.
    # A fast ACK may already be rendered before the first running capture.
    if distance(consented, acknowledged) <= 0.1:
        wait_for(lambda: distance(consented, view()) > 0.1, seconds=5)
    if leave:
        command(["/usr/bin/xdotool", "mousemove", "--window", wid,
                 "90", "145", "click", "1"], env)
    else:
        key("Tab", "Return")
    read_until(b"SESSION_END=STOPPED\n", 20)
    if output.count(b"ACKNOWLEDGED\n") != 1 or b"ACKNOWLEDGED_COUNT=1\n" not in output:
        raise RuntimeError("native session did not stop after one durable ACK")
    stopped = view()
    if distance(acknowledged, stopped) <= 0.1:
        wait_for(lambda: distance(acknowledged, view()) > 0.1, seconds=5)
    print("PASS: actual Agent/GPUI native consent, durable ACK and " +
          ("leave-page stop" if leave else "explicit stop") + "; no injected reply", flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        smoke(evidence=False, interaction=exercise, probe_fixture=True)
    elif len(sys.argv) == 4 and sys.argv[1] == "live-heartbeat" and sys.argv[3] in ("stop", "leave", "refused"):
        smoke(evidence=False, heartbeat_profile=pathlib.Path(sys.argv[2]),
              heartbeat_refused=sys.argv[3] == "refused",
              interaction=lambda *args: exercise_live_heartbeat(*args, leave=sys.argv[3] == "leave",
                                                                 refused=sys.argv[3] == "refused"))
    else:
        raise SystemExit("unexpected heartbeat smoke arguments")
