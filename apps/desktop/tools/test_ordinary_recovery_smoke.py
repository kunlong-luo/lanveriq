"""Fast fixture-only negative tests; no X11, subprocess, key or real credentials."""
import contextlib
import io
import unittest
from unittest.mock import Mock, patch

import ordinary_recovery_smoke as fixture

PUBLIC = b'{"fingerprint":"synthetic","pem":"public fixture only"}'


class PublicHandoff(unittest.TestCase):
    def exercise(self, copy_value, fail_on=None, before_copy=False, changed_during_read=False):
        """Model selection ownership and editor operations, not native GPUI."""
        clipboard = b""
        editor = b""
        xid = 0
        keys = []
        env = {"DISPLAY": "synthetic-only"}
        source = Mock()
        source.poll.return_value = None

        def own(actual_env, value):
            nonlocal clipboard, xid
            self.assertIs(actual_env, env)
            clipboard = value
            xid = 17
            return source

        def key(*sequence):
            nonlocal clipboard, editor, xid
            keys.append(sequence)
            if sequence == fail_on:
                raise RuntimeError("synthetic keyboard failure")
            if sequence == ("ctrl+v",):
                editor = clipboard
                if before_copy:
                    xid = 29
            elif sequence == ("ctrl+a", "ctrl+c"):
                xid, clipboard = copy_value(editor, clipboard)

        def read(_):
            nonlocal xid
            if changed_during_read and xid == 23:
                xid = 31
            return clipboard

        def wait(predicate, seconds):
            self.assertEqual(seconds, 8)
            if not predicate():
                raise RuntimeError("synthetic bounded wait failed")

        unchanged = Mock()
        with patch.multiple(fixture, clipboard_owner=Mock(side_effect=own),
                            clipboard_selection_owner=Mock(side_effect=lambda _: xid),
                            clipboard_read=Mock(side_effect=read),
                            wait_for=Mock(side_effect=wait), stop=Mock()) as _:
            try:
                fixture.paste_verified_public_handoff(env, key, unchanged, PUBLIC)
            except (RuntimeError, AssertionError):
                outcome = False
            else:
                outcome = True
            fixture.stop.assert_called_once_with(source)
            fixture.clipboard_owner.assert_called_once_with(env, PUBLIC)
        self.assertEqual(unchanged.call_count, 2 if outcome else (0 if fail_on == ("ctrl+v",) else 1))
        return outcome, keys

    def test_exact_editor_copy_from_new_owner(self):
        outcome, keys = self.exercise(lambda editor, _: (23, editor))
        self.assertTrue(outcome)
        self.assertEqual(keys, [("ctrl+v",), ("ctrl+a", "ctrl+c"), ("End",)])

    def test_noop_copy_cannot_reuse_original_clipboard(self):
        outcome, keys = self.exercise(lambda _, clipboard: (17, clipboard))
        self.assertFalse(outcome)
        self.assertNotIn(("End",), keys)

    def test_missing_owner_is_not_a_copy(self):
        outcome, keys = self.exercise(lambda editor, _: (0, editor))
        self.assertFalse(outcome)
        self.assertNotIn(("End",), keys)

    def test_owner_lost_before_copy_is_denied(self):
        outcome, keys = self.exercise(lambda editor, _: (23, editor), before_copy=True)
        self.assertFalse(outcome)
        self.assertEqual(keys, [("ctrl+v",)])

    def test_owner_change_during_read_is_denied(self):
        outcome, keys = self.exercise(lambda editor, _: (23, editor), changed_during_read=True)
        self.assertFalse(outcome)
        self.assertNotIn(("End",), keys)

    def test_truncated_or_changed_editor_copy_is_denied(self):
        for mutation in (lambda editor, _: (23, editor[:-1]), lambda editor, _: (23, editor + b" ")):
            with self.subTest(mutation=mutation):
                outcome, keys = self.exercise(mutation)
                self.assertFalse(outcome)
                self.assertNotIn(("End",), keys)

    def test_paste_and_copy_failure_cleanup(self):
        for sequence in (("ctrl+v",), ("ctrl+a", "ctrl+c")):
            with self.subTest(sequence=sequence):
                outcome, keys = self.exercise(lambda editor, _: (23, editor), fail_on=sequence)
                self.assertFalse(outcome)
                self.assertNotIn(("End",), keys)

    def test_invalid_payload_never_opens_selection(self):
        for value in (b"", b"x" * 32769, b"PRIVATE KEY"):
            with self.subTest(size=len(value)), patch.object(fixture, "clipboard_owner") as owner:
                with self.assertRaises(AssertionError):
                    fixture.paste_verified_public_handoff({}, Mock(), Mock(), value)
                owner.assert_not_called()

    def test_owner_failure_is_stopped(self):
        process = Mock()
        with patch.object(fixture.subprocess, "Popen", return_value=process), \
                patch.object(fixture, "clipboard_selection_owner", return_value=0), \
                patch.object(fixture, "wait_for", side_effect=RuntimeError("unavailable selection")), \
                patch.object(fixture, "stop") as stop:
            with self.assertRaises(RuntimeError):
                fixture.clipboard_owner({}, PUBLIC)
            process.stdin.write.assert_called_once_with(PUBLIC)
            process.stdin.close.assert_called_once()
            stop.assert_called_once_with(process)


class OrdinaryImportConsent(unittest.TestCase):
    def test_skips_disabled_controls_and_consents_once(self):
        # Model the pinned Base Button rule, not native X11. The disabled
        # submit keeps current focus but disabled prepare/pair buttons
        # cannot be reached by Tab. The old three-Tab route would leave
        # import consent and wrap to the next eligible control.
        order = ["recovery-submit", "recovery-clear", "import-consent", "other"]
        focused = 0
        activations = []

        def key(*sequence):
            nonlocal focused
            for value in sequence:
                if value == "Tab":
                    focused += 1
                elif value == "space":
                    activations.append(order[focused])
                else:
                    self.fail("unexpected key")

        unchanged = Mock()
        before, after = object(), object()
        with patch.object(fixture.time, "sleep"), \
                patch.object(fixture, "distance", return_value=2.0):
            self.assertIs(fixture.consent_ordinary_import(
                key, Mock(return_value=before), Mock(return_value=after), unchanged), after)
        self.assertEqual(activations, ["import-consent"])
        self.assertEqual(unchanged.call_count, 2)

    def test_no_visual_change_fails_closed(self):
        key = Mock()
        with patch.object(fixture.time, "sleep"), \
                patch.object(fixture, "distance", return_value=0.0):
            with self.assertRaises(AssertionError):
                fixture.consent_ordinary_import(key, Mock(), Mock(), Mock())
        self.assertEqual([c.args for c in key.call_args_list],
                         [("Tab", "Tab"), ("space",)])

    def test_unexpected_execution_blocks_consent(self):
        key = Mock()
        with self.assertRaises(AssertionError):
            fixture.consent_ordinary_import(
                key, Mock(), Mock(), Mock(side_effect=AssertionError))
        key.assert_called_once_with("Tab", "Tab")


class ExplicitCancel(unittest.TestCase):
    def test_clear_after_verified_editor_never_activates_submit(self):
        key = Mock()
        unchanged = Mock()
        snapshot = Mock(return_value={"pending": b"synthetic"})
        with patch.object(fixture, "distance", return_value=2.0):
            fixture.cancel_verified_import(key, Mock(), unchanged, snapshot,
                                           {"pending": b"synthetic"})
        self.assertEqual([c.args for c in key.call_args_list],
                         [("Tab",), ("Tab",), ("Return",), ("Return",)])
        self.assertEqual(unchanged.call_count, 4)
        self.assertEqual(snapshot.call_count, 2)

    def test_unexpected_exec_or_changed_bundle_or_unchanged_view_denied(self):
        before = {"pending": b"synthetic"}
        cases = [
            (Mock(side_effect=AssertionError), before, 2.0),
            (Mock(), dict(before, leaf=b"unexpected"), 2.0),
            (Mock(), before, 0.0),
        ]
        for unchanged, actual, delta in cases:
            with self.subTest(delta=delta):
                with patch.object(fixture, "distance", return_value=delta):
                    with self.assertRaises(AssertionError):
                        fixture.cancel_verified_import(Mock(), Mock(), unchanged,
                                                       Mock(return_value=actual), before)


class RedactedDiagnostics(unittest.TestCase):
    def test_exact_allowlist_only(self):
        valid = [
            b"PF01_RESTART_STAGE=import_consent",
            b"PF01_RESTART_STAGE=import_clipboard_ready",
            b"PF01_RESTART_STAGE=import_paste_sent",
            b"PF01_RESTART_STAGE=import_copy_sent",
            b"PF01_RESTART_STAGE=oci_cancel",
            b"PF01_RESTART_STAGE=import_cancel_start",
            b"PF01_RESTART_STAGE=import_cancel_verified",
            b"PF01_RESTART_STAGE=import_input_verified",
            b"PF01_RESTART_STAGE=import_submit",
            b"PF01_RESTART_STAGE=import_exec",
            b"PF01_RESTART_STAGE=import_leaf",
            b"PF01_RESTART_STAGE=import_verified",
            b"PF01_RESTART_FAILURE=ordinary_recovery_smoke:123",
        ]
        rejected = [
            b"PF01_RESTART_STAGE=import_exec extra",
            b"prefix PF01_RESTART_STAGE=import_verified",
            b"PF01_RESTART_STAGE=unknown",
            b"PF01_RESTART_FAILURE=/private/window_smoke:33",
            b"PF01_RESTART_FAILURE=window_smoke:123456",
            b"PF01_RESTART_FAILURE=window_smoke:33 secret",
            b"raw synthetic secret",
            b"\xff",
        ]
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            fixture.relay_stages(b"\n".join(valid + rejected))
        self.assertEqual(output.getvalue().splitlines(), [v.decode("ascii") for v in valid])


if __name__ == "__main__":
    unittest.main()
