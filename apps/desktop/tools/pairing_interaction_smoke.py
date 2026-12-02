"""Native X11 pairing consent/channel only; fake parent reply, no network or identity."""
import sys
from enrollment_interaction_smoke import exercise
from window_smoke import main as smoke

if __name__ == "__main__":
    if sys.argv[1:] not in (["positive"], ["cancel-before"], ["leave-running"]):
        raise SystemExit("unexpected synthetic pairing scenario")
    smoke(evidence=False, pairing_fixture=True, interaction=lambda *values: exercise(
        *values, scenario=sys.argv[1], request=b"LANVERIQ_SYNTHETIC_PAIRING_V1\n", reply=b"PENDING\n"))
