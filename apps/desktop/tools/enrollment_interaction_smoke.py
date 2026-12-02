#!/usr/bin/env python3
"""Private synthetic X11 consent-to-pipe smoke, not CSR generation or L3."""
import os
import select
import subprocess
import sys
import time

from ui_interaction_smoke import stable_pixels, distance
from window_smoke import main as smoke, command, wait_for

REQUEST = b"LANVERIQ_SYNTHETIC_CSR_V1\n"


def exercise(app, wid, env, geometry, scenario="positive", request=REQUEST, reply=b"PREPARED\n",
             real_reply=None, expected_live=b"PENDING\n", retain_session=False, resume_session=False, pairing_token=None):
    if real_reply is not None and scenario != "positive":
        raise ValueError("live parent only for the explicit positive fixture")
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

    if resume_session:
        if not retain_session or scenario != "positive":
            raise ValueError("only continuous positive lifecycle can resume")
        no_request()
        before = view()
        enrollment_heading = stable_pixels(wid, env, "300x90+260+20")
        # The previous submit retained keyboard focus. Reverse traversal
        # must return to the newly reset consent checkbox; fail closed if
        # the actual UI does not produce the next exact request.
        key("shift+Tab", "space")
    else:
        command(["/usr/bin/xdotool", "windowsize", wid, "900", "620"], env)
        wait_for(lambda: geometry() == (900, 620))
        command(["/usr/bin/xdotool", "windowactivate", "--sync", wid], env)
        command(["/usr/bin/xdotool", "mousemove", "5", "5"], env)
        no_request()
        # Fourth of the seven native sidebar destinations: Enrollment.
        key("Tab", "Return", "Tab", "Return", "Tab", "Return", "Tab", "Return")
        no_request()
        before = view()
        enrollment_heading = stable_pixels(wid, env, "300x90+260+20")
        # Three remaining sidebar destinations, then the consent checkbox.
        key("Tab", "Tab", "Tab", "Tab", "space")
    no_request()
    consented = view()
    if distance(before, consented) <= 0.1:
        raise RuntimeError("explicit consent did not change native content")
    if scenario == "cancel-before":
        # The only next enabled controls are Prepare and Cancel.
        key("Tab", "Tab", "Return")
        no_request()
        cancelled = view()
        if distance(consented, cancelled) <= 0.1:
            raise RuntimeError("Cancel did not change native content")
        # Compare the state with the same page after withdrawing consent
        # using the checkbox in the positive scenario; pixel evidence alone
        # does not establish semantic labels or the absence of filesystem writes.
        print("PASS: explicit pre-start Cancel changed native content without request", flush=True)
        return
    # Withdraw consent before requesting anything, then explicitly restore it.
    key("space")
    no_request()
    withdrawn = view()
    if distance(consented, withdrawn) <= 0.1:
        raise RuntimeError("withdrawal did not change native content")
    key("space")
    no_request()
    if pairing_token is not None:
        # Only synthetic hosted X11 input. Token is passed by stdin, never argv.
        key("Tab")
        # A short value must be rejected before any pipe request. The
        # invalid editor is cleared, then an explicit valid submit is needed.
        subprocess.run(["/usr/bin/xdotool", "type", "--clearmodifiers", "--file", "-"],
                       env=env, input=b"short", stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=10)
        key("Tab", "Return")
        no_request()
        key("shift+Tab")
        subprocess.run(["/usr/bin/xdotool", "type", "--clearmodifiers", "--file", "-"],
                       env=env, input=pairing_token, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=10)
        no_request()
        print("PASS: native short pairing input rejected without a request", flush=True)
    key("Tab", "Return")
    received = b""
    deadline = time.monotonic() + 8
    while len(received) < len(request):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
            raise RuntimeError("explicit rehearsal did not produce complete request")
        part = os.read(pipe, min(32, len(request) - len(received)))
        if not part:
            raise RuntimeError("request pipe closed")
        received += part
    if received != request:
        raise RuntimeError("unexpected rehearsal protocol bytes")
    no_request()
    running = view()
    if scenario == "leave-running":
        def heading():
            return stable_pixels(wid, env, "300x90+260+20")

        def sidebar(y):
            command(["/usr/bin/xdotool", "mousemove", "--window", wid,
                     "90", str(y), "click", "1"], env)

        # Leave through the same sidebar region already used by the probe
        # smoke. Identify the return destination by its observed heading,
        # not by assuming the exact sidebar row offset or localized text.
        sidebar(145)
        if distance(enrollment_heading, heading()) <= 1.0:
            raise RuntimeError("sidebar did not leave Enrollment")
        no_request()
        for y in range(190, 351, 20):
            sidebar(y)
            if distance(enrollment_heading, heading()) <= 1.0:
                break
        else:
            raise RuntimeError("could not return to observed Enrollment heading")
        no_request()
        consumed = view()
        if distance(running, consumed) <= 0.1:
            raise RuntimeError("leaving did not change the running view")
        # Deliver a delayed fake success only after returning. It must not
        # change the already invalidated content or emit a second request.
        app.stdin.write(reply)
        app.stdin.flush()
        app.stdin.close()
        time.sleep(1.0)
        after = view()
        if distance(consumed, after) > 0.25:
            raise RuntimeError("late reply changed invalidated native content")
        no_request()
        print("PASS: leave during running rehearsal, return, late fake reply ignored; no repeat", flush=True)
        return
    # Existing standalone smoke uses a fake parent. Only the separately
    # gated live fixture supplies a callback, invoked after exact consent/request.
    if real_reply is not None:
        reply = real_reply(received) if pairing_token is not None else real_reply()
        received = b""
        if reply != expected_live:
            raise RuntimeError("actual pairing result not confirmed")
        no_request()
    app.stdin.write(reply)
    app.stdin.flush()
    if not retain_session:
        app.stdin.close()
    prepared = view()
    if distance(running, prepared) <= 0.1:
        raise RuntimeError("synthetic reply did not change native content")
    if retain_session:
        no_request()
        return
    key("Return", "space")
    no_request()
    command(["/usr/bin/xdotool", "mousemove", "--window", wid, "90", "145", "click", "1"], env)
    no_request()
    print("PASS: native consent/withdrawal, one fixed request and no repeat; "
          + ("actual bounded receipt" if real_reply is not None else "synthetic reply"), flush=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args not in ([], ["cancel-before"], ["leave-running"]):
        raise SystemExit("unexpected synthetic scenario")
    scenario = args[0] if args else "positive"
    smoke(evidence=False, interaction=lambda *values: exercise(*values, scenario=scenario),
          rehearsal_fixture=True)
