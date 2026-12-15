"""Synthetic mutations of the existing native CI source policy."""
import pathlib
import shutil
import tempfile
import unittest

import verify_gpui_readonly as guard


class GPUIReadonlyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        shutil.copytree(guard.DESKTOP / "src", self.root / "src")
        shutil.copy2(guard.DESKTOP / "Cargo.toml", self.root / "Cargo.toml")
        shutil.copytree(guard.DESKTOP / "assets/branding", self.root / "assets/branding")

    def mutate(self, path, old, new):
        target = self.root / path
        source = target.read_text()
        self.assertIn(old, source)
        target.write_text(source.replace(old, new))

    def test_import_focus_requires_observed_pending_and_explicit_consent(self):
        for old, new in (
            ('if this.recovery != RecoveryView::Observed(RecoveryStatus::AwaitingReview) { return; }', 'if false { return; }'),
            ('if *checked && this.ordinary_import == PairingState::Consented && this.import_input.is_none()', 'if this.import_input.is_none()'),
            ('input.update(cx, |state, cx| state.focus(window, cx));', '// editor focus omitted'),
        ):
            path = self.root / "src/main.rs"
            original = path.read_text()
            self.mutate("src/main.rs", old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            path.write_text(original)

    def test_ordinary_cancellation_invalidates_dependent_actions_and_editors(self):
        path = self.root / "src/main.rs"
        original = path.read_text()
        for old in ("self.ordinary_activation.invalidate();", "self.import_input.take()",
                    "self.pairing_input_deadline = None;",
                    "self.clear_pairing_editor(window, cx);",
                    "self.clear_import_editor(window, cx);",
                    "this.clear_pairing_editor(window, cx);",
                    "this.clear_ordinary_enrollment(window, cx);"):
            self.mutate("src/main.rs", old, "/* cancellation removed */")
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            path.write_text(original)

    def test_reviewed_source(self):
        self.assertIn("PASS", guard.validate(self.root))

    def test_brand_payload_tampering_rejected(self):
        (self.root / "assets/branding/lanveriq.png").write_bytes(b"not the reviewed PNG")
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_arbitrary_embedded_path_rejected(self):
        self.mutate("src/candidate_assets.rs",
                    'include_bytes!("../assets/branding/lanveriq.png")',
                    'include_bytes!("../assets/branding/other.png")')
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_extra_embedded_path_rejected(self):
        target = self.root / "src/candidate_assets.rs"
        target.write_text(target.read_text() + '\nconst EXTRA: &[u8] = include_bytes!("../Cargo.toml");\n')
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_native_window_icon_wiring_required(self):
        self.mutate("src/main.rs", "icon: Some(candidate_assets::window_icon()),", "icon: None,")
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_publish_rejected(self):
        self.mutate("Cargo.toml", "publish = false", "publish = true")
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_unreviewed_dependency_rejected(self):
        self.mutate("Cargo.toml", "[dependencies]", '[dependencies]\nreqwest = "0.12"')
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_build_script_rejected(self):
        (self.root / "build.rs").write_text("fn main() {}")
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_network_rejected(self):
        p = self.root / "src/main.rs"
        p.write_text(p.read_text() + "\nuse std::net::TcpStream;\n")
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_heartbeat_requires_fixed_frames_and_consent(self):
        for path, old, new in (
            ("src/probe_channel.rs", "LANVERIQ_HEARTBEAT_START_V1", "LANVERIQ_HEARTBEAT_START_V2"),
            ("src/probe_channel.rs", "self.phase != HeartbeatPhase::Consented", "false"),
            ("src/main.rs", "if !this.heartbeat.begin()", "if false"),
        ):
            with self.subTest(path=path, old=old):
                target = self.root / path
                original = target.read_text()
                self.mutate(path, old, new)
                with self.assertRaises(AssertionError):
                    guard.validate(self.root)
                target.write_text(original)

    def test_probe_channel_cannot_spawn_or_read_files(self):
        for source in ("use std::process::Command;", "use std::fs::File;", "use std::net::TcpStream;"):
            target = self.root / "src/probe_channel.rs"
            original = target.read_text()
            target.write_text(original + "\n" + source)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            target.write_text(original)

    def test_probe_protocol_not_extensible(self):
        self.mutate("src/probe_channel.rs", "reader.take(32)", "reader.take(4096)")
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_shell_rejected(self):
        self.mutate("src/runtime_metadata.rs", 'Command::new("/usr/bin/timeout")', 'Command::new("/bin/sh")')
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_local_status_requires_fixed_digest_and_command(self):
        for old, new in (
            ('Path::new("/etc/lanveriq-agent/enrollment-status.sha256")', 'Path::new("/tmp/pin")'),
            ('["/usr/bin/lanveriq-agent", "enrollment-status"]', '["/usr/bin/lanveriq-agent", "send"]'),
            ("meta.uid() != 0", "meta.uid() != 1000"),
        ):
            path = self.root / "src/runtime_metadata.rs"
            original = path.read_text()
            self.mutate("src/runtime_metadata.rs", old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            path.write_text(original)

    def test_reviewed_recovery_requires_separate_pin_and_readonly_command(self):
        for old, new in (
            ('Path::new("/etc/lanveriq-agent/enrollment-reviewed-status.sha256")', 'Path::new("/etc/lanveriq-agent/enrollment-status.sha256")'),
            ('["/usr/bin/lanveriq-agent", "enrollment-reviewed-status"]', '["/usr/bin/lanveriq-agent", "send"]'),
            ('if status != ReconciliationRequired { return (status, blocker); }', 'if false { return (status, blocker); }'),
        ):
            path = self.root / "src/runtime_metadata.rs"
            original = path.read_text()
            self.mutate("src/runtime_metadata.rs", old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            path.write_text(original)

    def test_ordinary_pairing_timer_requires_consent_and_withdrawal_clears(self):
        for old, new in (
            ('if this.input_lifecycle && destination == Page::Enrollment', 'if (this.input_lifecycle || this.ordinary_recovery) && destination == Page::Enrollment'),
            ('if this.ordinary_recovery && *checked && this.pairing == PairingState::Consented', 'if this.ordinary_recovery && *checked'),
            ('this.pairing_input = None;\n                                this.pairing_input_deadline = None;', 'this.pairing_input = None;\n                                // deadline retained'),
        ):
            path = self.root / "src/main.rs"
            original = path.read_text()
            self.mutate("src/main.rs", old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            path.write_text(original)

    def test_history_requires_distinct_pin_and_no_action_output(self):
        for old, new in (
            ('Path::new("/etc/lanveriq-agent/enrollment-history.sha256")', 'Path::new("/etc/lanveriq-agent/enrollment-import.sha256")'),
            ('["/usr/bin/lanveriq-agent", "enrollment-historical-status"]', '["/usr/bin/lanveriq-agent", "send"]'),
            ('if reviewed != ReconciliationRequired { return (reviewed, blocker); }', 'if false { return (reviewed, blocker); }'),
        ):
            path = self.root / "src/runtime_metadata.rs"
            original = path.read_text()
            self.mutate("src/runtime_metadata.rs", old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            path.write_text(original)

    def test_offline_import_requires_fixed_separate_pin_and_command(self):
        for old, new in (
            ('Path::new("/etc/lanveriq-agent/enrollment-import.sha256")', 'Path::new("/tmp/pin")'),
            ('["/usr/bin/lanveriq-agent", "enrollment-import-reviewed-leaf", "--confirm"]', '["/usr/bin/lanveriq-agent", "send", "--confirm"]'),
            ("value.len() <= 32768", "value.len() <= 999999"),
            ("pipe.write_all(body)", "pipe.write_all(b\"other\")"),
        ):
            path = self.root / "src/runtime_metadata.rs"
            original = path.read_text()
            self.mutate("src/runtime_metadata.rs", old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            path.write_text(original)

    def test_preparation_requires_separate_pin_consent_and_fixed_offline_command(self):
        for path, old, new in (
            ("src/runtime_metadata.rs", 'Path::new("/etc/lanveriq-agent/enrollment-prepare.sha256")', 'Path::new("/etc/lanveriq-agent/enrollment-pair.sha256")'),
            ("src/runtime_metadata.rs", '["/usr/bin/lanveriq-agent", "enrollment-prepare", "--confirm"]', '["/usr/bin/lanveriq-agent", "send", "--confirm"]'),
            ("src/main.rs", '!this.ordinary_prepare.begin()', 'false'),
            ("src/main.rs", 'this.ordinary_prepare != PairingState::Running', 'false'),
            ("src/main.rs", 'if ordinary && this.recovery != RecoveryView::Observed(RecoveryStatus::PreparedCsr) { return; }', 'if false { return; }'),
        ):
            target = self.root / path
            original = target.read_text()
            self.mutate(path, old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            target.write_text(original)

    def test_pairing_requires_separate_fixed_pin_and_exact_command(self):
        for old, new in (
            ('Path::new("/etc/lanveriq-agent/enrollment-pair.sha256")', 'Path::new("/tmp/pin")'),
            ('["/usr/bin/lanveriq-agent", "enrollment-pair-loopback", "--confirm"]', '["/usr/bin/lanveriq-agent", "send", "--confirm"]'),
            ('frame.fill(0);', 'drop(frame);'),
        ):
            path = self.root / "src/runtime_metadata.rs"
            original = path.read_text()
            self.mutate("src/runtime_metadata.rs", old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            path.write_text(original)

    def test_activation_requires_separate_pin_fixed_frame_and_command(self):
        for old, new in (
            ('Path::new("/etc/lanveriq-agent/enrollment-activate.sha256")', 'Path::new("/etc/lanveriq-agent/enrollment-import.sha256")'),
            ('["/usr/bin/lanveriq-agent", "enrollment-activate-loopback", "--confirm"]', '["/usr/bin/lanveriq-agent", "send", "--confirm"]'),
            ('Some(b"ACTIVATE\\n")', 'Some(b"OTHER\\n")'),
            ('if !confirmed { return Unconfirmed; }', 'if false { return Unconfirmed; }'),
        ):
            path = self.root / "src/runtime_metadata.rs"
            original = path.read_text()
            self.mutate("src/runtime_metadata.rs", old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            path.write_text(original)

    def test_readonly_recheck_cannot_reset_or_bypass_business_states(self):
        for path, old, new in (
            ("src/main.rs", "|| this.ordinary_import != PairingState::Ready", "|| false"),
            ("src/main.rs", "|| this.ordinary_activation != PairingState::Ready", "|| false"),
            ("src/main.rs", "if this.recovery.prepare_blocked_recheck() { cx.notify(); }",
             "if this.recovery.prepare_blocked_recheck() { this.recovery.consent(true); cx.notify(); }"),
            ("src/enrollment_recovery.rs", "if !matches!(*self, Self::Blocked(_)) { return false; }",
             "if false { return false; }"),
        ):
            target = self.root / path
            original = target.read_text()
            self.mutate(path, old, new)
            with self.assertRaises(AssertionError):
                guard.validate(self.root)
            target.write_text(original)

    def test_process_refresh_rejected(self):
        self.mutate("src/system_summary.rs", "RefreshKind::new()", "RefreshKind::new_all()")
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_broker_client_only_exact_readonly_source_allowed(self):
        self.mutate("src/broker_client.rs", '"GetCapabilities"', '"ConfirmPrepared"')
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_other_source_cannot_access_zbus(self):
        target = self.root / "src/main.rs"
        target.write_text(target.read_text() + "\nuse zbus::Connection;\n")
        with self.assertRaises(AssertionError):
            guard.validate(self.root)

    def test_disabled_actions_rejected(self):
        self.mutate("src/main.rs", ".disabled(true)", ".disabled(false)")
        with self.assertRaises(AssertionError):
            guard.validate(self.root)


if __name__ == "__main__":
    unittest.main()
