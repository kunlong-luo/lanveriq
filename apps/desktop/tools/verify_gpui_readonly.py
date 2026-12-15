#!/usr/bin/env python3
"""Reuse the reviewed GPUI nonprivileged source guard outside the build job.

Static source policy only, not a sandbox, dependency review or release approval.
The existing native build guard remains in place during the staged migration.
"""
import hashlib
import pathlib
import sys
import tomllib

DESKTOP = pathlib.Path(__file__).resolve().parents[1]


def validate(root=DESKTOP):
    if not __debug__:
        raise RuntimeError("source guard requires Python assertions enabled")
    root = pathlib.Path(root)
    p = tomllib.loads((root / "Cargo.toml").read_text())
    assert p["package"]["publish"] is False
    assert set(p["dependencies"]) == {"gpui-kit", "sysinfo", "zbus", "image"}
    assert p["dependencies"]["image"] == {"version": "=0.25.10", "default-features": False, "features": ["png"]}
    assert p["dependencies"]["zbus"] == "=5.19.0"
    assert p["dependencies"]["sysinfo"] == {"version": "=0.31.4", "default-features": False, "features": ["system"]}
    d = p["dependencies"]["gpui-kit"]
    assert d["version"] == "=0.11.0" and d["default-features"] is False
    assert set(d["features"]) == {"component", "assets", "x11"}
    assert not (root / "build.rs").exists()
    summary = (root / "src/system_summary.rs").read_text()
    assert "RefreshKind::new()" in summary and ".with_ram()" in summary
    assert all(token not in summary for token in ("new_all", "refresh_all", "refresh_processes", "with_processes", "Networks::", "Disks::", "Users::", "host_name", "Components::"))
    brand = root / "assets/branding/lanveriq.png"
    assert hashlib.sha256(brand.read_bytes()).hexdigest() == "f7d864c0310add909609b36e082a87aec561c9a8004d09f45e8daf857871cfa1"
    for path in (root / "src").rglob("*.rs"):
        data = path.read_text()
        path = path.relative_to(root)
        if path == pathlib.Path("src/broker_client.rs"):
            # Narrow exception for the exact nonexecuting prepare/cancel adapter.
            assert hashlib.sha256((root / path).read_bytes()).hexdigest() == "e1074a5f8151ff60236ec0b95d488900bff83e6cf086b8d6c02b9b737b354a2b", path
        if path == pathlib.Path("src/candidate_assets.rs"):
            # Only this reviewed public PNG may be embedded; all other
            # include_bytes!/include_str! uses remain prohibited.
            brand_include = 'include_bytes!("../assets/branding/lanveriq.png")'
            assert data.count(brand_include) == 1
            data = data.replace(brand_include, "", 1)
        for token in ("std::net", "unsafe {", "reqwest::", "zbus::", "tokio::", "include_bytes!", "include_str!", "OpenOptions", "File::create", "std::io::Write"):
            if token == "zbus::" and path == pathlib.Path("src/broker_client.rs"):
                continue
            if token == "std::io::Write" and path == pathlib.Path("src/runtime_metadata.rs"):
                # Exact fixed offline import adapter, not arbitrary file writes.
                continue
            assert token not in data, (path, token)
        if path == pathlib.Path("src/host_identity.rs"):
            assert data.count("std::fs") == 1 and "std::fs::File::open(path)" in data
            assert '"/proc/self/status"' in data and '"/etc/os-release"' in data
            assert "file.take(16_385)" in data and "ordinary_user" in data
        elif path == pathlib.Path("src/runtime_metadata.rs"):
            # The sole process/pipe-write exception is pinned as reviewed source.
            assert hashlib.sha256((root / path).read_bytes()).hexdigest() == "82fe347b3b52d0880b2f74e17d79eec6526d18f2c649bf88a9c0f4af5e01d693", path
            assert data.count("std::process") == 1 and data.count("Command::new") == 1
            assert data.count("std::io::Write") == 1 and data.count("pipe.write_all(body)") == 1
            assert data.count("Stdio::piped()") == 2 and data.count("child.stdin.take()") == 1
            assert 'Path::new("/etc/lanveriq-agent/enrollment-import.sha256")' in data
            assert '["/usr/bin/lanveriq-agent", "enrollment-import-reviewed-leaf", "--confirm"]' in data
            assert data.count('Some(payload.as_bytes())') == 1
            assert '"--kill-after=1s", "10s"' in data
            assert '"--kill-after=1s", "20s"' in data
            assert 'Path::new("/etc/lanveriq-agent/enrollment-prepare.sha256")' in data
            assert data.count('["/usr/bin/lanveriq-agent", "enrollment-prepare", "--confirm"]') == 2
            prepare = data.split("pub fn prepare_local_enrollment(", 1)[1].split("fn decode_pair_result", 1)[0]
            assert prepare.index('if !confirmed { return Unconfirmed; }') < prepare.index('trusted_agent_data_home(LocalEnrollmentAction::Prepare)')
            assert 'Some(data.as_os_str()), None)' in prepare
            assert 'Path::new("/etc/lanveriq-agent/enrollment-pair.sha256")' in data
            assert data.count('["/usr/bin/lanveriq-agent", "enrollment-pair-loopback", "--confirm"]') == 2
            assert data.index('if !confirmed || !crate::probe_channel::valid_pairing_input(&token)') < data.index('trusted_agent_data_home(LocalEnrollmentAction::Pair)')
            assert data.index('drop(token);') < data.index('Some(&frame)') < data.index('frame.fill(0);')
            assert 'trusted_agent_data_home(LocalEnrollmentAction::Import)' in data
            assert data.index('if !confirmed || !valid_public_handoff_input(&payload)') < data.index('trusted_agent_data_home(LocalEnrollmentAction::Import)')
            assert 'Path::new("/etc/lanveriq-agent/enrollment-activate.sha256")' in data
            assert data.count('["/usr/bin/lanveriq-agent", "enrollment-activate-loopback", "--confirm"]') == 2
            assert data.count('Some(b"ACTIVATE\\n")') == 1
            assert data.index('if !confirmed { return Unconfirmed; }') < data.index('trusted_agent_data_home(LocalEnrollmentAction::Activate)')
            assert data.count('fn bounded_process(') == 1 and 'pub fn bounded_process(' not in data
            assert 'value.len() <= 32768' in data
            assert 'Command::new("/usr/bin/timeout")' in data
            assert '"/usr/bin/dpkg-query"' in data and '"/usr/bin/systemctl"' in data
            assert '"--kill-after=1s", "3s"' in data and "out.take(4097)" in data
            assert ".env_clear()" in data and ".stderr(Stdio::null())" in data
            assert data.count("std::fs") == 3 and 'std::fs::symlink_metadata("/usr/local/bin/lanveriq-agent")' in data
            assert 'Path::new("/usr/bin/lanveriq-agent")' in data
            assert 'Path::new("/etc/lanveriq-agent/enrollment-status.sha256")' in data
            assert '["/usr/bin/sha256sum", "--", "/usr/bin/lanveriq-agent"]' in data
            assert '["/usr/bin/lanveriq-agent", "enrollment-status"]' in data
            handoff = data.split("pub fn observe_prepared_handoff()", 1)[1].split("fn decode_prepare_result", 1)[0]
            assert data.count('["/usr/bin/lanveriq-agent","enrollment-prepared-handoff"]') == 1
            assert handoff.index("trusted_agent_data_home(LocalEnrollmentAction::Status)") < handoff.index('bounded_query_inner(&["/usr/bin/lanveriq-agent","enrollment-prepared-handoff"]')
            assert "valid_prepared_handoff(&result).then_some(result)" in handoff
            assert "bounded_process" not in handoff and "Some(payload" not in handoff
            assert "meta.uid() != 0" in data and "meta.mode() & 0o022 != 0" in data
            assert "meta.mode() & 0o7000 != 0" in data and "path.ancestors()" in data
            assert "file.take(66)" in data and "valid_status_pin(&raw)" in data
            assert 'digest != format!("{expected}  /usr/bin/lanveriq-agent\\n")' in data
            assert data.index("digest != format!") < data.index('bounded_query_inner(&["/usr/bin/lanveriq-agent", "enrollment-status"]')
            assert 'Path::new("/etc/lanveriq-agent/enrollment-reviewed-status.sha256")' in data
            assert data.count('["/usr/bin/lanveriq-agent", "enrollment-reviewed-status"]') == 1
            assert data.index('if status != ReconciliationRequired { return (status, blocker); }') < data.index('trusted_agent_data_home(LocalEnrollmentAction::ReviewedStatus)')
            assert data.index('trusted_agent_data_home(LocalEnrollmentAction::ReviewedStatus)') < data.index('bounded_query_inner(&["/usr/bin/lanveriq-agent", "enrollment-reviewed-status"]')
            assert 'Path::new("/etc/lanveriq-agent/enrollment-history.sha256")' in data
            assert data.count('["/usr/bin/lanveriq-agent", "enrollment-historical-status"]') == 1
            assert data.index('if reviewed != ReconciliationRequired { return (reviewed, blocker); }') < data.index('trusted_agent_data_home(LocalEnrollmentAction::HistoricalStatus)')
            assert data.index('trusted_agent_data_home(LocalEnrollmentAction::HistoricalStatus)') < data.index('bounded_query_inner(&["/usr/bin/lanveriq-agent", "enrollment-historical-status"]')
            assert 'command.env("XDG_DATA_HOME", value)' in data
            assert not any(t in data for t in ('"/bin/sh"', '"/bin/bash"', '"sudo"', '"start"', '"stop"', '"enable"', '"install"', '"daemon-reload"'))
        else:
            assert "std::fs" not in data, path
        if path == pathlib.Path("src/probe_channel.rs"):
            # Exactly the nonrelease inherited stdio protocol; no command,
            # path, secret, socket or user-supplied payload accepted.
            assert "std::process" not in data and "Command::new" not in data
            assert data.count("std::env") == 2 and "std::env::args_os().skip(1)" in data
            assert 'std::env::var("LANVERIQ_SYNTHETIC_PF01_UI_INPUT")' in data
            assert data.count("std::io::stdout()") == data.count("std::io::stdin()") == 4
            heartbeat = data.split("const HEARTBEAT_START:", 1)[1].split("#[cfg(test)]", 1)[0]
            assert 'b"LANVERIQ_HEARTBEAT_START_V1\\n"' in heartbeat
            assert 'b"LANVERIQ_HEARTBEAT_STOP_V1\\n"' in heartbeat
            assert heartbeat.count("writer.write_all(frame)") == 1
            assert heartbeat.count("send_heartbeat_frame(") == 3
            assert heartbeat.count("session_mode() != SessionMode::Heartbeat") == 2
            assert "read_reply_frame(std::io::stdin().lock())" in heartbeat
            assert "self.accepted < 12" in heartbeat
            assert "self.phase != HeartbeatPhase::Consented" in heartbeat
            assert "self.phase != HeartbeatPhase::Running" in heartbeat
            assert "std::io::stdin().is_terminal()" in data and "std::io::stdout().is_terminal()" in data
            assert 'b"LANVERIQ_SYNTHETIC_INPUT_PAIRING_V1\\n"' in data
            assert "valid_pairing_input(&token)" in data and "SessionMode::InputLifecycle" in data
            assert data.index("drop(token);") < data.index("frame.fill(0);") < data.index("decode_pairing(&read_reply_frame")
            assert 'b"LANVERIQ_LOCAL_PROBE_V1\\n"' in data and 'reader.take(32)' in data
            assert '"--local-probe-session"' in data
            assert '"--local-enrollment-rehearsal"' in data
            assert 'b"LANVERIQ_SYNTHETIC_CSR_V1\\n"' in data
            assert '"--local-synthetic-pairing"' in data
            assert 'b"LANVERIQ_SYNTHETIC_PAIRING_V1\\n"' in data
            assert 'decode_pairing(&stdio_exchange(PAIRING_REQUEST))' in data
            assert data.count("stdio_exchange(PAIRING_REQUEST)") == 1
            for name, message in (("IMPORT", "IMPORT"), ("ACTIVATE", "ACTIVATE")):
                assert f'b"LANVERIQ_SYNTHETIC_{message}_V1\\n"' in data
                assert data.count(f"stdio_exchange({name}_REQUEST)") == 1
            assert '"--local-synthetic-import"' in data and '"--local-synthetic-activate"' in data
            assert '"--local-synthetic-lifecycle"' in data
            assert '"--local-synthetic-status"' in data
            assert 'b"LANVERIQ_SYNTHETIC_STATUS_V1\\n"' in data
            assert data.count("stdio_exchange(RECOVERY_REQUEST)") == 1
            assert 'for _ in 0..32' in data and 'reader.read_exact(&mut byte)' in data
            for name in ("PAIRING", "IMPORT", "ACTIVATE"):
                assert data.count(f"stdio_exchange_inner({name}_REQUEST, true)") == 1
            assert data.count("stdio_exchange_inner(request, false)") == 1
            assert 'CredentialAction::Pair => PairingState::Unconfirmed' in data
        elif path != pathlib.Path("src/runtime_metadata.rs"):
            assert "std::process" not in data and "Command::new" not in data and "std::env" not in data, path
            assert "std::io::stdin()" not in data and "std::io::stdout()" not in data
        else:
            assert data.count("std::env") == 5
            for name in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "WAYLAND_DISPLAY"):
                assert f'std::env::var("{name}")' in data
            for name in ("XDG_DATA_HOME", "HOME"):
                assert f'std::env::var_os("{name}")' in data
    assert (root / "src/broker_client.rs").is_file()
    main = (root / "src/main.rs").read_text()
    assert main.count("icon: Some(candidate_assets::window_icon()),") == 1
    navigation = main.split("fn navigate_to(", 1)[1].split("fn clear_prepared_handoff(", 1)[0]
    assert main.count("this.workspace.navigate(destination);") == 1
    assert "if this.workspace.page() == destination { return; }" in navigation
    assert main.count("this.navigate_to(destination, window, cx);") == 2
    for anchor in ("this.local_probe.invalidate()", "this.heartbeat.consent(false)",
                   "this.heartbeat.stop()", "this.recovery.invalidate()",
                   "this.clear_prepared_handoff()", "this.clear_pairing_editor(window, cx)",
                   "this.clear_import_editor(window, cx)", "this.workspace.navigate(destination)"):
        assert anchor in navigation
    guide = main.split('section_title("本机操作指引")', 1)[1].split("if page == Page::Service", 1)[0]
    assert "Page::LOCAL_WORKFLOW" in guide and "this.navigate_to(destination, window, cx);" in guide
    for forbidden in (".begin()", "background_spawn", "request_heartbeat_start(",
                      "prepare_local_enrollment(", "pair_local_enrollment(",
                      "import_local_reviewed_leaf(", "activate_local_enrollment("):
        assert forbidden not in guide
    assert 'if ordinary { inspect_local_enrollment_recovery_detailed() } else { (request_recovery_once(), None) }' in main
    clear = main.split("fn clear_ordinary_enrollment(", 1)[1].split("fn start_pairing_input(", 1)[0]
    for anchor in ("self.clear_prepared_handoff()", "self.recovery.invalidate()",
                   "self.ordinary_prepare.invalidate()", "self.pairing.invalidate()",
                   "self.ordinary_import.invalidate()", "self.ordinary_activation.invalidate()",
                   "self.clear_pairing_editor(window, cx)", "self.clear_import_editor(window, cx)"):
        assert anchor in clear
    pairing_editor = main.split("fn clear_pairing_editor(", 1)[1].split("fn clear_import_editor(", 1)[0]
    import_editor = main.split("fn clear_import_editor(", 1)[1].split("fn navigate_to(", 1)[0]
    for editor, field, deadline in (
        (pairing_editor, "pairing_input", "pairing_input_deadline"),
        (import_editor, "import_input", "import_deadline"),
    ):
        assert f'if let Some(input) = self.{field}.take() {{\n' in editor
        assert 'input.update(cx, |state, cx| state.set_value("", window, cx));' in editor
        assert editor.count('state.set_value("", window, cx)') == 1
        assert f"self.{deadline} = None;" in editor
        assert editor.index(f"self.{field}.take()") < editor.index('state.set_value("", window, cx)') < editor.index(f"self.{deadline} = None;")
        assert "background_spawn" not in editor and ".begin()" not in editor
    assert "self.pairing_input_invalid = false;" in pairing_editor
    assert "background_spawn" not in clear and ".begin()" not in clear
    for button in ("recovery-clear", "prepare-cancel", "pairing-cancel",
                   "ordinary-import-clear", "ordinary-activate-clear"):
        callback = main.split('Button::new("' + button + '")', 1)[1].split("cx.notify();", 1)[0]
        assert "this.clear_ordinary_enrollment(window, cx)" in callback, button
    assert main.count('this.recovery.prepare_blocked_recheck()') == 1
    recheck = main.split('Button::new("recovery-prepare-recheck")', 1)[1].split('.child(hint("处理阻塞后', 1)[0] if 'Button::new("recovery-prepare-recheck")' in main else ""
    for anchor in ('!this.ordinary_recovery', 'this.pairing != PairingState::Ready',
                   'this.ordinary_prepare != PairingState::Ready',
                   'this.ordinary_import != PairingState::Ready', 'this.ordinary_activation != PairingState::Ready',
                   'this.pairing_input.is_some()', 'this.import_input.is_some()',
                   'if this.recovery.prepare_blocked_recheck() { cx.notify(); }'):
        assert anchor in recheck
    assert 'begin()' not in recheck and 'background_spawn' not in recheck and 'consent(' not in recheck
    recovery = (root / "src/enrollment_recovery.rs").read_text()
    assert 'if !matches!(*self, Self::Blocked(_)) { return false; }' in recovery
    assert 'let ready = self.recovery == RecoveryView::Observed(RecoveryStatus::ReviewedLeaf);' in main
    assert '|| !this.ordinary_activation.begin()' in main
    assert 'if this.input_lifecycle && destination == Page::Enrollment' in main
    assert 'if this.ordinary_recovery && *checked && this.pairing == PairingState::Consented' in main
    assert 'if this.ordinary_recovery && this.recovery != RecoveryView::Observed(RecoveryStatus::PreparedCsr) { return; }' in main
    prepare_panel = main.split('Checkbox::new("prepare-consent")', 1)[1].split('if page == Page::Enrollment && self.pairing', 1)[0]
    for anchor in ('this.recovery != RecoveryView::Observed(RecoveryStatus::NotPrepared)',
                   '!this.ordinary_prepare.begin()', 'prepare_local_enrollment(true)',
                   'this.ordinary_prepare != PairingState::Running',
                   'RecoveryView::Observed(RecoveryStatus::PreparedCsr)', 'this.ordinary_prepare.cancel()'):
        assert anchor in prepare_panel
    assert prepare_panel.count('prepare_local_enrollment(true)') == 1
    assert 'if ordinary && this.recovery != RecoveryView::Observed(RecoveryStatus::PreparedCsr) { return; }' in main
    assert main.count('this.start_pairing_input(window, cx);') == 2
    handoff_panel = main.split('Button::new("prepared-handoff-observe")', 1)[1].split('if page == Page::Enrollment && self.pairing', 1)[0]
    for anchor in ("this.recovery != RecoveryView::Observed(RecoveryStatus::PreparedCsr)",
                   "this.pairing != PairingState::Ready", "this.handoff_generation != generation",
                   "observe_prepared_handoff()", "this.clear_prepared_handoff()"):
        assert anchor in handoff_panel
    assert "pair_local_enrollment(" not in handoff_panel and "prepare_local_enrollment(" not in handoff_panel
    assert 'if this.ordinary_recovery { this.clear_prepared_handoff(); }' in main
    import_panel = main.split('Checkbox::new("ordinary-import-consent")', 1)[1].split('Button::new("ordinary-import-submit")', 1)[0]
    assert 'if this.recovery != RecoveryView::Observed(RecoveryStatus::AwaitingReview) { return; }' in import_panel
    consent_anchor = 'if *checked && this.ordinary_import == PairingState::Consented && this.import_input.is_none()'
    focus_anchor = 'input.update(cx, |state, cx| state.focus(window, cx));'
    store_anchor = 'this.import_input = Some(input);'
    assert all(import_panel.count(anchor) == 1 for anchor in (consent_anchor, focus_anchor, store_anchor))
    assert import_panel.index(consent_anchor) < import_panel.index(focus_anchor) < import_panel.index(store_anchor)
    assert import_panel.count('state.focus(window, cx)') == 1
    assert 'std::time::Duration::from_secs(120)' in import_panel
    assert 'this.pairing_input = None;\n                                this.pairing_input_deadline = None;' in main
    assert 'if this.pairing_input_deadline == Some(deadline)' in main
    assert 'if !this.pairing_input_deadline.is_some_and(|deadline| std::time::Instant::now() < deadline)' in main
    assert '.disabled(true).tooltip("未获独立授权，当前不可操作")' in main
    heartbeat_panel = main.split('Button::new("heartbeat-start")', 1)[1].split('if matches!(page, Page::Setup | Page::Diagnostics)', 1)[0]
    assert "if !this.heartbeat.begin()" in heartbeat_panel
    assert heartbeat_panel.index("if !this.heartbeat.begin()") < heartbeat_panel.index("request_heartbeat_start()")
    assert "this.heartbeat.stop() && !request_heartbeat_stop()" in heartbeat_panel
    assert "read_heartbeat_event()" in heartbeat_panel
    assert 'this.heartbeat.consent(false);' in main
    return "PASS: GPUI read-only queries and fixed offline import, loopback pairing and activation source boundary (nonrelease)"


if __name__ == "__main__":
    try:
        if len(sys.argv) != 1:
            raise ValueError("unexpected arguments")
        print(validate())
    except (AssertionError, ValueError, KeyError, OSError, RuntimeError) as exc:
        print(f"FAIL: GPUI source boundary: {exc}", file=sys.stderr)
        sys.exit(1)
