#!/usr/bin/env python3
"""Same-runner debug/release baseline, synthetic X11 only, no Agent or install."""
import json
import os
import pathlib
import re
import statistics
import subprocess
import time

from package_audit import ROOT, NAME, check, digest
from window_smoke import main as smoke, command, wait_for
from ui_interaction_smoke import stable_pixels, distance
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


def configuration_observation(process, binary, wid, env, geometry):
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

def main():
    check(os.getuid() != 0 and os.geteuid() != 0, "non-root CI only")
    rows = {}
    for profile in PROFILES:
        binary = ROOT / "target" / profile / NAME
        check(binary.is_file() and not binary.is_symlink(), "missing exact binary")
        dynamic = subprocess.check_output(["/usr/bin/readelf", "-d", str(binary)], text=True, timeout=20)
        needed = sorted(set(re.findall(r"\(NEEDED\).*\[([^\]]+)\]", dynamic)))
        allowed = {"libxcb.so.1", "libxkbcommon.so.0", "libxkbcommon-x11.so.0", "libgcc_s.so.1",
                   "libm.so.6", "libc.so.6", "ld-linux-x86-64.so.2"}
        check("libc.so.6" in needed and set(needed) <= allowed, "unexpected direct ELF dependency")
        check(not any(key in dynamic for key in ("(RPATH)", "(RUNPATH)")), "unreviewed runtime path")
        rows[profile] = {"elf_sha256": digest(binary), "elf_bytes": binary.stat().st_size,
                         "direct_needed": needed, "samples": []}
    for index in range(SAMPLES):
        # Alternate first profile to reduce ordering bias; no filesystem cache flush.
        for profile in (PROFILES if index % 2 == 0 else PROFILES[::-1]):
            binary = ROOT / "target" / profile / NAME
            interaction = {}
            def observe(process, wid, env, geometry):
                interaction.update(configuration_observation(process, binary, wid, env, geometry))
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
    report = {"schema": "lanveriq.gpui.untrusted-x11-performance-v4",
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
    print("PASS: six clean synthetic native window runs; not a Tauri comparison or physical performance proof")

if __name__ == "__main__":
    main()
