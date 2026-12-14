#!/usr/bin/env python3
"""Same-runner debug/release baseline, synthetic X11 only, no Agent or install."""
import json
import os
import pathlib
import re
import statistics
import subprocess
import sys
import time

from package_audit import ROOT, NAME, check, digest
from window_smoke import main as smoke, command, wait_for
from ui_interaction_smoke import stable_pixels, distance, read_pixels, REGIONS, VIEW_DELTA
from runtime_evidence import system_library

PROFILES = ("debug", "release")
SAMPLES = 3
MAX_SMAPS = 65536
MAX_MAPPING_BYTES = 8 * 1024 * 1024
MAPPING_GROUPS = ("candidate_elf", "graphics_libraries", "fonts", "other_system_libraries",
                  "other_file", "anonymous_or_special")

def parse_memory(raw):
    check(len(raw) <= MAX_SMAPS, "smaps_rollup bound")
    values = {}
    for line in raw.splitlines():
        match = re.fullmatch(r"(Rss|Pss):\s+(\d+)\s+kB", line)
        if match:
            key, value = match.groups()
            check(key not in values and 0 < int(value) < 2**32, "invalid memory sample")
            values[key] = int(value)
    check(set(values) == {"Rss", "Pss"} and values["Pss"] <= values["Rss"],
          "incomplete or inconsistent memory sample")
    return {"rss_kib": values["Rss"], "pss_kib": values["Pss"]}

def parse_status(raw):
    check(len(raw) <= MAX_SMAPS, "status bound")
    fields = {"VmHWM": "peak_rss_kib", "RssAnon": "rss_anon_kib",
              "RssFile": "rss_file_kib", "RssShmem": "rss_shmem_kib"}
    values = {}
    for line in raw.splitlines():
        match = re.fullmatch(r"(VmHWM|RssAnon|RssFile|RssShmem):\s+(\d+)\s+kB", line)
        if match:
            key, value = match.groups()
            check(key not in values and 0 <= int(value) < 2**32, "invalid status sample")
            values[key] = int(value)
    check(set(values) == set(fields) and values["VmHWM"] > 0, "incomplete status sample")
    return {fields[key]: value for key, value in values.items()}


def mapping_group(path, executable):
    if path == executable:
        return "candidate_elf"
    if system_library(path):
        name = pathlib.PurePosixPath(path).name
        if "/dri/" in path or name.startswith(("libLLVM", "libGL", "libEGL",
                                                "libgbm", "libvulkan", "libdrm", "libgallium")):
            return "graphics_libraries"
        return "other_system_libraries"
    if path.startswith(("/usr/share/fonts/", "/usr/local/share/fonts/")):
        return "fonts"
    if path.startswith("/"):
        return "other_file"
    return "anonymous_or_special"


MAPPING_DETAIL_FIELDS = {"Shared_Clean": "shared_clean_kib", "Shared_Dirty": "shared_dirty_kib",
                         "Private_Clean": "private_clean_kib", "Private_Dirty": "private_dirty_kib",
                         "Anonymous": "anonymous_kib"}


def parse_mapping_memory(raw, executable, *, detailed=False):
    """Aggregate only fixed categories; never retain paths or virtual addresses."""
    check(len(raw) <= MAX_MAPPING_BYTES, "smaps mapping bound")
    names = {"Rss": "rss_kib", "Pss": "pss_kib"}
    if detailed:
        names.update(MAPPING_DETAIL_FIELDS)
    totals = {group: dict.fromkeys(names.values(), 0) for group in MAPPING_GROUPS}
    group = None
    fields = {}
    count = 0

    def finish():
        if group is None:
            return
        check(set(fields) == set(names) and fields["Pss"] <= fields["Rss"],
              "incomplete mapping memory")
        if detailed:
            check(sum(fields[k] for k in MAPPING_DETAIL_FIELDS if k != "Anonymous") <= fields["Rss"]
                  and fields["Anonymous"] <= fields["Rss"], "inconsistent mapping detail")
        for key, metric in names.items():
            totals[group][metric] += fields[key]

    for line in raw.splitlines():
        header = re.fullmatch(r"[0-9a-f]+-[0-9a-f]+ [r-][w-][x-][ps] [0-9a-f]+ [0-9a-f]+:[0-9a-f]+ +[0-9]+(?: +(.*))?", line)
        if header:
            finish()
            group = mapping_group(header.group(1) or "", executable)
            fields = {}
            count += 1
            continue
        match = re.fullmatch(r"(Rss|Pss|Shared_Clean|Shared_Dirty|Private_Clean|Private_Dirty|Anonymous):\s+(\d+)\s+kB", line)
        if match and match.group(1) in names:
            key, value = match.groups()
            check(group is not None and key not in fields and 0 <= int(value) < 2**32,
                  "invalid mapping memory")
            fields[key] = int(value)
    finish()
    check(0 < count <= 16384 and totals["candidate_elf"]["rss_kib"] > 0,
          "missing exact ELF or excessive mapping count")
    return totals


def observe_mapping_memory(process, binary):
    proc = pathlib.Path("/proc") / str(process.pid)
    expected = binary.resolve(strict=True)
    check(process.poll() is None and (proc / "exe").resolve(strict=True) == expected,
          "unexpected mapping child")
    with (proc / "smaps").open("r", encoding="utf-8", errors="replace") as stream:
        totals = parse_mapping_memory(stream.read(MAX_MAPPING_BYTES + 1), str(expected), detailed=True)
    check(process.poll() is None and (proc / "exe").resolve(strict=True) == expected,
          "mapping child changed")
    return totals


def process_memory(process, binary):
    proc = pathlib.Path("/proc") / str(process.pid)
    expected = binary.resolve(strict=True)
    check(process.poll() is None and (proc / "exe").resolve(strict=True) == expected,
          "expected exact running synthetic child")
    with (proc / "smaps_rollup").open("r", encoding="ascii") as stream:
        memory = parse_memory(stream.read(MAX_SMAPS + 1))
    with (proc / "status").open("r", encoding="ascii") as stream:
        status = parse_status(stream.read(MAX_SMAPS + 1))
    check(process.poll() is None and (proc / "exe").resolve(strict=True) == expected,
          "child changed during memory observation")
    return {**memory, **status}


def measure(process, binary, elapsed_ns):
    check(type(elapsed_ns) is int and 0 < elapsed_ns <= 120_000_000_000,
          "invalid startup observation")
    time.sleep(1.0)  # fixed delay after first positive pixel probe; not peak memory
    memory = process_memory(process, binary)
    return {"spawn_to_nonuniform_pixel_probe_ms": round(elapsed_ns / 1_000_000, 3),
            "rss_kib": memory["rss_kib"], "pss_kib": memory["pss_kib"]}


def configuration_observation(process, binary, wid, env, geometry, reference=None):
    # Ordinary offline window only. Same keyboard order as existing native
    # probe smoke; stop at offline draft validation, never click a probe.
    command(["/usr/bin/xdotool", "windowsize", wid, "900", "620"], env)
    wait_for(lambda: geometry() == (900, 620))
    command(["/usr/bin/xdotool", "windowactivate", "--sync", wid], env)
    command(["/usr/bin/xdotool", "mousemove", "5", "5"], env)
    crop = "620x580+260+20"
    overview = stable_pixels(wid, env, crop)
    command(["/usr/bin/xdotool", "key", "--clearmodifiers", "--delay", "160",
             "Tab", "Return", "Tab", "Return", "Tab", "Return"], env)
    configuration = stable_pixels(wid, env, crop)
    check(distance(overview, configuration) > 1.0, "configuration view not observed")
    samples = []
    for index in range(3):
        if index:
            time.sleep(1.0)
        samples.append(process_memory(process, binary))
    mapping_memory = observe_mapping_memory(process, binary)
    if reference is not None:
        reference.append(stable_pixels(wid, env, REGIONS["heading"]))
    # Focus validation (four remaining sidebar items, then first control).
    command(["/usr/bin/xdotool", "key", "--clearmodifiers", "--delay", "160",
             "Tab", "Tab", "Tab", "Tab", "Tab"], env)
    before = stable_pixels(wid, env, crop)
    started = time.monotonic_ns()
    command(["/usr/bin/xdotool", "key", "--clearmodifiers", "Return"], env)
    after = stable_pixels(wid, env, crop)
    elapsed = time.monotonic_ns() - started
    check(distance(before, after) > 0.1, "offline draft validation not observed")
    check(0 < elapsed <= 20_000_000_000, "invalid interaction observation")
    after_mapping = observe_mapping_memory(process, binary)
    final = process_memory(process, binary)
    return {"configuration_memory_samples": samples,
            "post_validation_memory": final,
            "post_validation_mapping_memory": after_mapping,
            "configuration_mapping_memory": mapping_memory,
            "configuration_rss_kib": statistics.median(x["rss_kib"] for x in samples),
            "configuration_pss_kib": statistics.median(x["pss_kib"] for x in samples),
            "configuration_rss_anon_kib": statistics.median(x["rss_anon_kib"] for x in samples),
            "configuration_rss_file_kib": statistics.median(x["rss_file_kib"] for x in samples),
            "configuration_rss_shmem_kib": statistics.median(x["rss_shmem_kib"] for x in samples),
            "pre_exit_peak_rss_kib": final["peak_rss_kib"],
            "validate_to_stable_pixel_probe_ms": round(elapsed / 1_000_000, 3)}

LIFECYCLE_CYCLES = 3


def startup_observation(process, wid, env, geometry, started, first_pixels):
    # A separate ordinary Release launch: no legacy one-second sampling wait.
    width, height = geometry()
    check(width >= 760 and height >= 110, "unexpected initial geometry")
    command(["/usr/bin/xdotool", "windowactivate", "--sync", wid], env)
    command(["/usr/bin/xdotool", "mousemove", "5", "5"], env)
    crop = REGIONS["heading"]
    before = read_pixels(wid, env, crop)
    injected = time.monotonic_ns()
    # Select the third sidebar button without activating Setup on the way.
    command(["/usr/bin/xdotool", "key", "--clearmodifiers", "--delay", "40",
             "Tab", "Tab", "Tab", "Return"], env)
    previous = None

    def changed_and_settled():
        nonlocal previous
        check(process.poll() is None, "startup child exited")
        current = read_pixels(wid, env, crop)
        settled = (previous is not None and distance(current, previous) <= 0.25
                   and distance(current, before) > VIEW_DELTA)
        previous = current
        return settled

    wait_for(changed_and_settled, seconds=8)
    observed = time.monotonic_ns()
    return {"spawn_to_first_pixel_ms": round((first_pixels - started) / 1_000_000, 3),
            "spawn_to_input_injection_ms": round((injected - started) / 1_000_000, 3),
            "spawn_to_changed_stable_heading_ms": round((observed - started) / 1_000_000, 3),
            "input_to_changed_stable_heading_ms": round((observed - injected) / 1_000_000, 3)}


def lifecycle_observation(process, binary, wid, env, geometry, reference):
    # Confirm the initial input selected the independently observed configuration
    # heading, then revisit About (IME entity) and Configuration three times.
    command(["/usr/bin/xdotool", "windowsize", wid, "900", "620"], env)
    wait_for(lambda: geometry() == (900, 620))
    crop = REGIONS["heading"]
    initial = stable_pixels(wid, env, crop)
    check(distance(initial, reference) <= VIEW_DELTA, "startup target did not match configuration")
    initial_memory = process_memory(process, binary)
    initial_mapping = observe_mapping_memory(process, binary)
    about_reference = None
    cycles = []
    for _ in range(LIFECYCLE_CYCLES):
        command(["/usr/bin/xdotool", "key", "--clearmodifiers", "--delay", "80",
                 *(["Tab"] * 4), "Return"], env)
        about = stable_pixels(wid, env, crop)
        check(distance(about, initial) > VIEW_DELTA, "About transition not observed")
        if about_reference is None:
            about_reference = about
        else:
            check(distance(about, about_reference) <= VIEW_DELTA, "About heading changed")
        entered = process_memory(process, binary)
        command(["/usr/bin/xdotool", "key", "--clearmodifiers", "--delay", "80",
                 *(["shift+Tab"] * 4), "Return"], env)
        returned = stable_pixels(wid, env, crop)
        check(distance(returned, reference) <= VIEW_DELTA, "configuration return not observed")
        cycles.append({"entered_about": entered, "returned_configuration": process_memory(process, binary)})
    return {"configuration_initial": initial_memory, "configuration_initial_mapping": initial_mapping,
            "cycles": cycles, "configuration_final_mapping": observe_mapping_memory(process, binary)}


def startup_summary(samples):
    check(len(samples) == SAMPLES, "missing startup samples")
    keys = ("spawn_to_first_pixel_ms", "spawn_to_input_injection_ms",
            "spawn_to_changed_stable_heading_ms", "input_to_changed_stable_heading_ms")
    for sample in samples:
        check(all(type(sample.get(k)) in (int, float) and 0 < sample[k] <= 120000 for k in keys),
              "invalid startup sample")
        first, injected, observed, duration = (sample[k] for k in keys)
        check(first <= injected < observed and abs(observed - injected - duration) <= 0.002,
              "inconsistent startup timing")
        check(len(sample.get("cycles", [])) == LIFECYCLE_CYCLES, "missing lifecycle cycles")
    return {key: {"median": statistics.median(s[key] for s in samples),
                  "min": min(s[key] for s in samples), "max": max(s[key] for s in samples)}
            for key in keys}


def summary(samples):
    check(len(samples) == SAMPLES, "missing performance samples")
    keys = ("spawn_to_nonuniform_pixel_probe_ms", "rss_kib", "pss_kib",
            "configuration_rss_kib", "configuration_pss_kib",
            "configuration_rss_anon_kib", "configuration_rss_file_kib",
            "configuration_rss_shmem_kib", "pre_exit_peak_rss_kib",
            "validate_to_stable_pixel_probe_ms")
    check(all(all(key in sample for key in keys) for sample in samples),
          "missing configuration performance metrics")
    return {key: {"median": statistics.median(s[key] for s in samples),
                  "min": min(s[key] for s in samples), "max": max(s[key] for s in samples)}
            for key in keys}

def binary_metadata(binary):
    check(binary.is_file() and not binary.is_symlink(), "missing exact binary")
    dynamic = subprocess.check_output(["/usr/bin/readelf", "-d", str(binary)], text=True, timeout=20)
    needed = sorted(set(re.findall(r"\(NEEDED\).*\[([^\]]+)\]", dynamic)))
    allowed = {"libxcb.so.1", "libxkbcommon.so.0", "libxkbcommon-x11.so.0", "libgcc_s.so.1",
               "libm.so.6", "libc.so.6", "ld-linux-x86-64.so.2"}
    check("libc.so.6" in needed and set(needed) <= allowed, "unexpected direct ELF dependency")
    check(not any(key in dynamic for key in ("(RPATH)", "(RUNPATH)")), "unreviewed runtime path")
    return {"elf_sha256": digest(binary), "elf_bytes": binary.stat().st_size, "direct_needed": needed}


def main():
    check(os.getuid() != 0 and os.geteuid() != 0, "non-root CI only")
    rows = {}
    release_reference = []
    for profile in PROFILES:
        binary = ROOT / "target" / profile / NAME
        rows[profile] = {**binary_metadata(binary), "samples": []}
    for index in range(SAMPLES):
        # Alternate first profile to reduce ordering bias; no filesystem cache flush.
        for profile in (PROFILES if index % 2 == 0 else PROFILES[::-1]):
            binary = ROOT / "target" / profile / NAME
            interaction = {}
            def observe(process, wid, env, geometry):
                interaction.update(configuration_observation(process, binary, wid, env, geometry,
                    release_reference if profile == "release" and not release_reference else None))
            sample = smoke(binary=binary, evidence=False, measure=measure, interaction=observe)
            check(bool(interaction), "missing configuration observation")
            sample.update(interaction)
            check(digest(binary) == rows[profile]["elf_sha256"], "benchmark ELF changed")
            rows[profile]["samples"].append(sample)
            print("PERF", profile, index + 1, json.dumps(sample, sort_keys=True), flush=True)
    for profile in PROFILES:
        rows[profile]["summary"] = summary(rows[profile]["samples"])
        for label, sample_key in (("mapping_medians_kib", "configuration_mapping_memory"),
                                  ("post_validation_mapping_medians_kib", "post_validation_mapping_memory")):
            rows[profile][label] = {
                group: {metric: statistics.median(s[sample_key][group][metric]
                                                  for s in rows[profile]["samples"])
                        for metric in ("rss_kib", "pss_kib", *MAPPING_DETAIL_FIELDS.values())}
                for group in MAPPING_GROUPS}
            print("PERF", label, profile, json.dumps(rows[profile][label], sort_keys=True))
        print("PERF summary", profile, json.dumps(rows[profile]["summary"], sort_keys=True))
    check(len(release_reference) == 1, "missing independent Release heading reference")
    binary = ROOT / "target" / "release" / NAME
    startup_samples = []
    for index in range(SAMPLES):
        sample = {}
        def observe_startup(*args):
            sample.update(startup_observation(*args))
        def observe_lifecycle(process, wid, env, geometry):
            sample.update(lifecycle_observation(process, binary, wid, env, geometry, release_reference[0]))
        smoke(binary=binary, evidence=False, startup=observe_startup, interaction=observe_lifecycle)
        check(digest(binary) == rows["release"]["elf_sha256"], "startup ELF changed")
        startup_samples.append(sample)
        print("PERF startup_lifecycle release", index + 1, json.dumps(sample, sort_keys=True), flush=True)
    startup_metrics = startup_summary(startup_samples)
    print("PERF startup_lifecycle summary", json.dumps(startup_metrics, sort_keys=True), flush=True)
    report = {"schema": "lanveriq.gpui.untrusted-x11-performance-v5",
              "release_startup_lifecycle_samples": startup_samples,
              "release_startup_lifecycle_summary": startup_metrics,
              "startup_input_metric": "new Release process to first changed stable heading after keyboard selection, verified against independent configuration heading at 900x620; includes capture, polling and injection overhead; cold cache NOT RUN",
              "lifecycle_metric": "three About/configuration keyboard round trips per new Release process; single-process RSS/PSS/HWM and initial/final mapping classes; not allocator or leak proof",
              "source_sha": os.environ["GITHUB_SHA"], "lock_sha256": digest(ROOT / "Cargo.lock"),
              "profile_settings": "Cargo dev debug=0 versus default Cargo release",
              "scope": "SAME_RUNNER_X11_SOFTWARE_RENDERED_SINGLE_PROCESS_WARM_CACHE_UNCONTROLLED",
              "startup_metric": "Popen to first positive nonuniform-window-pixel probe including polling overhead",
              "memory_metric": "legacy one-second RSS/PSS; three configuration-page samples one second apart; /proc/status RSS categories and VmHWM before exit, single process only",
              "interaction_metric": "offline draft Return injection to stable changed pixels, includes X11 capture, sleep and polling; not spawn-to-interactive, frame time or input latency alone",
              "mapping_metric": "bounded child smaps before and after offline validation; fixed pathname classes, RSS/PSS, shared/private clean/dirty and anonymous (overlapping category), not allocator or driver attribution",
              "cold_cache_control": "NOT_RUN", "process_tree_memory": "NOT_RUN",
              "samples_per_profile": SAMPLES, "profiles": rows,
              "tauri_comparison": "NOT_RUN", "physical_cosmic": "NOT_RUN",
              "install_authorized": False, "release_approved": False}
    with (ROOT / "candidate-performance.json").open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2, sort_keys=True)
    print("PASS: six legacy and three startup/lifecycle synthetic window runs; not cold-cache or physical performance proof")

def paired_deltas(baseline, candidate, keys):
    check(len(baseline) == len(candidate) == SAMPLES, "missing paired samples")
    result = {}
    for key in keys:
        values = []
        for before, after in zip(baseline, candidate):
            check(all(type(s.get(key)) in (int, float) and 0 < s[key] < 2**32
                      for s in (before, after)), "invalid paired metric")
            values.append(round(after[key] - before[key], 3))
        result[key] = {"candidate_minus_baseline": values, "median": statistics.median(values)}
    return result


def thin_lto_comparison():
    check(os.getuid() != 0 and os.geteuid() != 0, "non-root CI only")
    check(os.environ.get("GITHUB_ACTIONS") == "true"
          and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted", "hosted CI only")
    variants = {"default": ROOT / "target/release" / NAME,
                "thin": ROOT / "target/eq03-thin/release" / NAME}
    rows = {key: {**binary_metadata(binary), "samples": [], "startup_samples": []}
            for key, binary in variants.items()}
    check(rows["default"]["elf_sha256"] != rows["thin"]["elf_sha256"], "identical comparison ELFs")
    check(rows["default"]["direct_needed"] == rows["thin"]["direct_needed"], "different direct dependencies")
    reference = []
    order = []
    for index in range(SAMPLES):
        keys = ("default", "thin") if index % 2 == 0 else ("thin", "default")
        order.append(list(keys))
        for key in keys:
            binary = variants[key]
            observed = {}
            def observe(process, wid, env, geometry):
                observed.update(configuration_observation(process, binary, wid, env, geometry,
                    reference if key == "default" and not reference else None))
            sample = smoke(binary=binary, evidence=False, measure=measure, interaction=observe)
            check(bool(observed), "missing comparison observation")
            sample.update(observed)
            check(digest(binary) == rows[key]["elf_sha256"], "comparison ELF changed")
            rows[key]["samples"].append(sample)
            print("PERF eq03_thin", key, index + 1, json.dumps(sample, sort_keys=True), flush=True)
    check(len(reference) == 1, "missing comparison reference heading")
    for index, keys in enumerate(order):
        for key in reversed(keys):
            binary = variants[key]
            sample = {}
            def startup(*args):
                sample.update(startup_observation(*args))
            def lifecycle(process, wid, env, geometry):
                sample.update(lifecycle_observation(process, binary, wid, env, geometry, reference[0]))
            smoke(binary=binary, evidence=False, startup=startup, interaction=lifecycle)
            check(digest(binary) == rows[key]["elf_sha256"], "comparison startup ELF changed")
            rows[key]["startup_samples"].append(sample)
            print("PERF eq03_thin startup", key, index + 1, json.dumps(sample, sort_keys=True), flush=True)
    for row in rows.values():
        row["summary"] = summary(row["samples"])
        row["startup_summary"] = startup_summary(row["startup_samples"])
    deltas = paired_deltas(rows["default"]["samples"], rows["thin"]["samples"],
                          ("configuration_rss_kib", "configuration_pss_kib", "pre_exit_peak_rss_kib",
                           "spawn_to_nonuniform_pixel_probe_ms", "validate_to_stable_pixel_probe_ms"))
    startup_deltas = paired_deltas(rows["default"]["startup_samples"], rows["thin"]["startup_samples"],
                                   ("spawn_to_changed_stable_heading_ms",))
    report = {"schema": "lanveriq.eq03-thin-lto-untrusted-x11-v1",
              "source_sha": os.environ["GITHUB_SHA"], "lock_sha256": digest(ROOT / "Cargo.lock"),
              "scope": "SAME_RUNNER_X11_SOFTWARE_RENDERED_UNCONTROLLED_CACHE",
              "build_difference": "Cargo release default versus CARGO_PROFILE_RELEASE_LTO=thin; separate target directory",
              "order": order, "startup_order": [list(reversed(keys)) for keys in order],
              "variants": rows, "paired_deltas": deltas, "startup_paired_deltas": startup_deltas,
              "cold_cache_control": "NOT_RUN", "physical_gpu": "NOT_RUN",
              "install_authorized": False, "release_approved": False}
    with (ROOT / "candidate-eq03-thin.json").open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2, sort_keys=True)
    print("PERF eq03_thin summary", json.dumps({
        "elf_bytes": {key: row["elf_bytes"] for key, row in rows.items()},
        "paired_deltas": deltas, "startup_paired_deltas": startup_deltas}, sort_keys=True), flush=True)
    print("PASS: paired nonrelease build experiment; no default profile or release change")


if __name__ == "__main__":
    if sys.argv[1:] == ["--eq03-thin"]:
        thin_lto_comparison()
    else:
        check(not sys.argv[1:], "unexpected performance arguments")
        main()
