import unittest
from performance_baseline import (parse_memory, parse_status, parse_mapping_memory, summary,
                                  MAX_SMAPS, MAX_MAPPING_BYTES, startup_summary, paired_deltas)

class PerformanceBaseline(unittest.TestCase):
    def test_memory_units_and_keys(self):
        self.assertEqual(parse_memory("Rss: 4096 kB\nPss: 2048 kB\n"), {"rss_kib": 4096, "pss_kib": 2048})
        for raw in ("", "Rss: 10 kB\nPss: 11 kB", "Rss: 10 kB\nRss: 10 kB\nPss: 5 kB",
                    "Rss: 10 MB\nPss: 5 kB", "x" * (MAX_SMAPS + 1)):
            with self.assertRaises(ValueError):
                parse_memory(raw)

    def test_status_peak_and_zero_categories(self):
        raw = "VmHWM: 4096 kB\nRssAnon: 2048 kB\nRssFile: 1024 kB\nRssShmem: 0 kB\n"
        self.assertEqual(parse_status(raw), {"peak_rss_kib": 4096, "rss_anon_kib": 2048,
                                           "rss_file_kib": 1024, "rss_shmem_kib": 0})
        for bad in ("", raw.replace("VmHWM: 4096", "VmHWM: 0"),
                    raw.replace("RssFile: 1024 kB", "RssFile: 1024 MB"),
                    raw + "RssAnon: 1 kB\n", "x" * (MAX_SMAPS + 1)):
            with self.assertRaises(ValueError):
                parse_status(bad)

    def test_mapping_attribution_is_bounded_and_redacted(self):
        def mapping(path, rss, pss):
            return f"1000-2000 r-xp 00000000 08:01 1 {path}\nRss: {rss} kB\nPss: {pss} kB\n"
        elf = "/tmp/synthetic-candidate"
        raw = (mapping(elf, 100, 100) +
               mapping("/usr/lib/x86_64-linux-gnu/libLLVM.so.1", 80, 40) +
               mapping("/usr/lib/x86_64-linux-gnu/dri/swrast_dri.so", 20, 10) +
               mapping("/usr/share/fonts/test.ttf", 10, 5) +
               mapping("/usr/lib/x86_64-linux-gnu/libc.so.6", 30, 15) +
               mapping("/private/synthetic-name", 7, 4) +
               mapping("[heap]", 11, 11))
        totals = parse_mapping_memory(raw, elf)
        self.assertEqual(totals["candidate_elf"], {"rss_kib":100, "pss_kib":100})
        self.assertEqual(totals["graphics_libraries"], {"rss_kib":100, "pss_kib":50})
        self.assertEqual(totals["fonts"]["rss_kib"], 10)
        self.assertEqual(totals["other_system_libraries"]["rss_kib"], 30)
        self.assertEqual(totals["other_file"]["rss_kib"], 7)
        self.assertEqual(totals["anonymous_or_special"]["rss_kib"], 11)
        self.assertNotIn("/private", str(totals))
        for bad in ("", raw.replace("Pss: 100 kB", "Pss: 101 kB"),
                    raw.replace("Rss: 100 kB", "Rss: 100 MB"),
                    raw + "Rss: 1 kB\n", "x" * (MAX_MAPPING_BYTES + 1)):
            with self.assertRaises(ValueError):
                parse_mapping_memory(bad, elf)

    def test_detailed_mapping_is_bounded_and_redacted(self):
        elf = "/tmp/synthetic-candidate"
        raw = ("1000-2000 r-xp 00000000 08:01 1 " + elf + "\n"
               "Rss: 100 kB\nPss: 80 kB\nShared_Clean: 30 kB\nShared_Dirty: 0 kB\n"
               "Private_Clean: 50 kB\nPrivate_Dirty: 20 kB\nAnonymous: 20 kB\n")
        totals = parse_mapping_memory(raw, elf, detailed=True)
        self.assertEqual(totals["candidate_elf"], {"rss_kib": 100, "pss_kib": 80,
            "shared_clean_kib": 30, "shared_dirty_kib": 0, "private_clean_kib": 50,
            "private_dirty_kib": 20, "anonymous_kib": 20})
        self.assertNotIn(elf, str(totals))
        for bad in (raw.replace("Anonymous: 20 kB\n", ""), raw + "Private_Dirty: 1 kB\n",
                    raw.replace("Private_Dirty: 20", "Private_Dirty: 21"),
                    raw.replace("Anonymous: 20", "Anonymous: 101"),
                    raw.replace("Shared_Clean: 30 kB", "Shared_Clean: 30 MB")):
            with self.assertRaises(ValueError):
                parse_mapping_memory(bad, elf, detailed=True)

    def test_startup_summary_requires_consistent_intervals_and_cycles(self):
        sample = {"spawn_to_first_pixel_ms": 480, "spawn_to_input_injection_ms": 520,
                  "spawn_to_changed_stable_heading_ms": 900,
                  "input_to_changed_stable_heading_ms": 380, "cycles": [{}, {}, {}]}
        self.assertEqual(startup_summary([sample] * 3)["spawn_to_changed_stable_heading_ms"],
                         {"median": 900, "min": 900, "max": 900})
        for change in ({"spawn_to_input_injection_ms": 470}, {"input_to_changed_stable_heading_ms": 379},
                       {"spawn_to_changed_stable_heading_ms": float("nan")}, {"cycles": []}):
            with self.assertRaises(ValueError):
                startup_summary([{**sample, **change}, sample, sample])
        with self.assertRaises(ValueError):
            startup_summary([sample] * 2)

    def test_paired_deltas_keep_signed_pairs(self):
        before = [{"rss": 100}, {"rss": 120}, {"rss": 110}]
        after = [{"rss": 95}, {"rss": 121}, {"rss": 100}]
        self.assertEqual(paired_deltas(before, after, ("rss",))["rss"],
                         {"candidate_minus_baseline": [-5, 1, -10], "median": -5})
        for bad in (after[:2], [{"rss": 0}, *after[1:]],
                    [{"rss": float("nan")}, *after[1:]], [{"other": 95}, *after[1:]]):
            with self.assertRaises(ValueError):
                paired_deltas(before, bad, ("rss",))

    def test_summary_three_samples(self):
        samples = [{"spawn_to_nonuniform_pixel_probe_ms": v, "rss_kib": v*2, "pss_kib": v,
                    "configuration_rss_kib": v*3, "configuration_pss_kib": v*2,
                    "configuration_rss_anon_kib": v, "configuration_rss_file_kib": v,
                    "configuration_rss_shmem_kib": 0, "pre_exit_peak_rss_kib": v*4,
                    "validate_to_stable_pixel_probe_ms": v*10}
                   for v in (3, 1, 2)]
        self.assertEqual(summary(samples)["rss_kib"], {"median": 4, "min": 2, "max": 6})
        self.assertEqual(summary(samples)["configuration_rss_kib"], {"median": 6, "min": 3, "max": 9})
        self.assertEqual(summary(samples)["pre_exit_peak_rss_kib"], {"median": 8, "min": 4, "max": 12})
        incomplete = [dict(sample) for sample in samples]
        del incomplete[0]["configuration_rss_kib"]
        with self.assertRaises(ValueError):
            summary(incomplete)
        with self.assertRaises(ValueError):
            summary(samples[:2])
