#!/usr/bin/env python3
"""Private synthetic X11 consent-to-pipe smoke, not CSR generation or L3."""
import os
import select
import time

from ui_interaction_smoke import stable_pixels, distance
from window_smoke import main as smoke, command, wait_for

REQUEST = b"LANVERIQ_SYNTHETIC_CSR_V1\n"


def exercise(app, wid, env, geometry):
    assert app.stdin is not None and app.stdout is not None
    pipe = app.stdout.fileno()

    def key(*keys):
        assert app.poll() is None
        command(["/usr/bin/xdotool", "key", "--clearmodifiers",
                 "--delay", "160", *keys], env)

    def no_request():
        if select.select([pipe], [], [], 0.35)[0]:
            raise RuntimeError("unexpected rehearsal request or pipe closure")

    def view():
        return stable_pixels(wid, env, "620x580+260+20")

    command(["/usr/bin/xdotool", "windowsize", wid, "900", "620"], env)
    wait_for(lambda: geometry() == (900, 620))
    command(["/usr/bin/xdotool", "windowactivate", "--sync", wid], env)
    command(["/usr/bin/xdotool", "mousemove", "5", "5"], env)
    no_request()
    # Fourth of the seven native sidebar destinations: Enrollment.
    key("Tab", "Return", "Tab", "Return", "Tab", "Return", "Tab", "Return")
    no_request()
    before = view()
    # Three remaining sidebar destinations, then the consent checkbox.
    key("Tab", "Tab", "Tab", "Tab", "space")
    no_request()
    consented = view()
    if distance(before, consented) <= 0.1:
        raise RuntimeError("explicit consent did not change native content")
    # Withdraw consent before requesting anything, then explicitly restore it.
    key("space")
    no_request()
    withdrawn = view()
    if distance(consented, withdrawn) <= 0.1:
        raise RuntimeError("withdrawal did not change native content")
    key("space")
    no_request()
    key("Tab", "Return")
    received = b""
    deadline = time.monotonic() + 8
    while len(received) < len(REQUEST):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
            raise RuntimeError("explicit rehearsal did not produce complete request")
        part = os.read(pipe, 32 - len(received))
        if not part:
            raise RuntimeError("request pipe closed")
        received += part
    if received != REQUEST:
        raise RuntimeError("unexpected rehearsal protocol bytes")
    no_request()
    running = view()
    # Deliberately fake parent response, never a real CSR/registration claim.
    app.stdin.write(b"PREPARED\n")
    app.stdin.flush()
    app.stdin.close()
    prepared = view()
    if distance(running, prepared) <= 0.1:
        raise RuntimeError("synthetic reply did not change native content")
    key("Return", "space")
    no_request()
    command(["/usr/bin/xdotool", "mousemove", "--window", wid, "90", "145", "click", "1"], env)
    no_request()
    print("PASS: native consent/withdrawal, one fixed CSR request, synthetic reply and no repeat", flush=True)


if __name__ == "__main__":
    smoke(evidence=False, interaction=exercise, rehearsal_fixture=True)
