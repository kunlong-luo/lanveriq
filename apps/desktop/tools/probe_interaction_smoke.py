#!/usr/bin/env python3
"""Synthetic X11 click-to-pipe proof; no Agent, PKI, network or L3 claim."""
import os
import select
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


if __name__ == "__main__":
    smoke(evidence=False, interaction=exercise, probe_fixture=True)
