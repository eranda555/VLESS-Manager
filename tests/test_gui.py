import json
import os
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import main
from connection_check import Connection, OperationResult
from profile_store import ProfileStore
from test_config_and_service import example_config, example_link
from xray_config import ConfigurationError, merge_config


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.connection = Connection("inactive", "", "Absent", datetime.now().astimezone())
        self.check = self.enterContext(patch.object(main, "check_connection", return_value=self.connection))
        self.store = ProfileStore(self.directory / "private" / "profiles.json")
        self.window = main.VlessManager(store=self.store)
        self.addCleanup(self.close_window)
        self.window.show()
        self.wait_until(lambda: self.check.called and self.window.worker is None)

    def close_window(self):
        self.window.close()
        self.wait_until(lambda: not self.window.isVisible())

    def wait_until(self, condition):
        for _ in range(150):
            if condition():
                return
            QTest.qWait(20)
        self.fail("Timed out waiting for the window")

    def import_profile(self, client_id=None):
        self.window.tabs.setCurrentIndex(1)
        self.window.link_input.setText(example_link(client_id))
        self.window.import_button.click()
        self.assertIsNotNone(self.window.profile)
        self.assertEqual(self.window.link_input.text(), "")

    def test_profile_actions_and_selection_invalidate_the_draft(self):
        self.import_profile()
        self.window.save_profile_button.click()
        self.assertEqual(self.window.profile_list.count(), 1)
        self.assertIn("Sample", self.window.profile_fields["name"].text())
        self.import_profile()
        self.window.save_profile_button.click()
        self.assertEqual(self.window.profile_list.count(), 2)

        with patch.object(main, "validate_config", side_effect=lambda profile: merge_config(example_config(), profile)):
            self.window.validate_button.click()
            self.wait_until(lambda: self.window.worker is None)
        self.assertTrue(self.window.apply_button.isEnabled())
        self.window.profile_list.setCurrentRow(0)
        self.assertFalse(self.window.apply_button.isEnabled())
        self.assertEqual(self.window.config_output.toPlainText(), "")
        with patch.object(main.QInputDialog, "getText", return_value=("Renamed", True)):
            self.window.rename_button.click()
        self.assertEqual(self.window.profile_fields["name"].text(), "Renamed")
        with patch.object(self.window, "confirm", return_value=True):
            self.window.delete_button.click()
        self.assertEqual(self.window.profile_list.count(), 1)
        self.assertEqual(len(self.store.load()), 1)

    def test_apply_requires_successful_validation_and_confirmation(self):
        client_id = str(uuid4())
        self.import_profile(client_id)
        self.window.tabs.setCurrentIndex(2)
        self.assertFalse(self.window.apply_button.isEnabled())
        with patch.object(main, "validate_config", side_effect=ConfigurationError("Validation rejected the config.")):
            self.window.validate_button.click()
            self.wait_until(lambda: self.window.worker is None)
        self.assertFalse(self.window.apply_button.isEnabled())
        self.assertIn("rejected", self.window.validation_status.text())
        with patch.object(main, "validate_config", side_effect=lambda profile: merge_config(example_config(), profile)):
            self.window.validate_button.click()
            self.wait_until(lambda: self.window.worker is None)
        self.assertTrue(self.window.apply_button.isEnabled())
        self.assertNotIn(client_id, self.window.config_output.toPlainText())

        path = self.directory / "export.json"
        with patch.object(main.QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            self.window.save_config_button.click()
        self.assertEqual(json.loads(path.read_bytes())["outbounds"][0]["settings"]["id"], client_id)

        with patch.object(main, "operate_vpn", return_value=OperationResult("Applied.", True, self.connection)) as operate:
            with patch.object(self.window, "confirm", return_value=False):
                self.window.apply_button.click()
            operate.assert_not_called()
            with patch.object(self.window, "confirm", return_value=True):
                self.window.apply_button.click()
                self.wait_until(lambda: self.window.worker is None)
            self.assertEqual(operate.call_args.args[0], "apply")
        self.assertNotIn(client_id, self.window.activity.toPlainText())

    def test_dashboard_controls_and_https_results(self):
        active = Connection("active", "", "Up", datetime.now().astimezone(), "8.8.8.8", "Reachable")
        self.check.return_value = active
        self.window.ip_button.setCheckable(True)
        self.window.ip_button.click()
        self.wait_until(lambda: self.window.worker is None)
        self.check.assert_called_with(True)
        self.assertEqual(self.window.ip_value.text(), "8.8.8.8")
        self.assertEqual(self.window.internet_value.text(), "Reachable")
        self.assertEqual(self.window.service_badge.text(), "Active")
        self.window.status_button.setCheckable(True)
        self.window.status_button.click()
        self.wait_until(lambda: self.window.worker is None)
        self.check.assert_called_with(False)
        for button, action in (
            (self.window.connect_button, "start"),
            (self.window.disconnect_button, "stop"),
            (self.window.restart_button, "restart"),
        ):
            with patch.object(main, "operate_vpn", return_value=OperationResult("Checked.", True, active)) as operate:
                button.setCheckable(True)
                button.click()
                self.wait_until(lambda: self.window.worker is None)
                operate.assert_called_once_with(action)

    def test_dashboard_clears_stale_ip_and_updates_failed_states(self):
        active = Connection("active", "", "Up", datetime.now().astimezone(), "8.8.8.8", "Reachable", "123")
        self.window.display_connection(active)
        failed = Connection("failed", "", "Absent", datetime.now().astimezone(), service_pid="0")
        self.check.return_value = failed
        self.window.status_button.click()
        self.wait_until(lambda: self.window.worker is None)
        self.assertEqual(self.window.service_badge.text(), "Failed")
        self.assertEqual(self.window.tun_value.text(), "Absent")
        self.assertEqual(self.window.ip_value.text(), "Not checked")
        self.assertEqual(self.window.internet_value.text(), "Not checked")
        self.assertNotEqual(self.window.checked_value.text(), "Not checked")

    def test_dashboard_controls_reflow_at_the_minimum_width(self):
        self.window.resize(660, 510)
        QTest.qWait(30)
        dashboard = self.window.tabs.widget(0)
        self.assertEqual(dashboard.horizontalScrollBar().maximum(), 0)
        self.assertEqual(self.window.service_action_columns, 2)
        self.window.resize(840, 610)
        QTest.qWait(30)
        self.assertEqual(self.window.service_action_columns, 4)

    def test_duplicate_import_selects_saved_profile(self):
        client_id = str(uuid4())
        self.import_profile(client_id)
        self.window.save_profile_button.click()
        key = self.window.profile_key
        self.import_profile(client_id)
        self.assertEqual(self.window.profile_key, key)
        self.assertFalse(self.window.save_profile_button.isEnabled())
        self.assertEqual(self.window.profile_list.count(), 1)

    def test_profile_file_duplicate_and_export_buttons(self):
        text = example_link()
        source = self.directory / "import.txt"
        source.write_text(text)
        with patch.object(main.QFileDialog, "getOpenFileName", return_value=(str(source), "")):
            self.window.import_file_button.click()
        self.window.save_profile_button.click()
        self.window.duplicate_button.click()
        self.assertEqual(self.window.profile_list.count(), 2)
        destination = self.directory / "export.txt"
        with (
            patch.object(self.window, "confirm", return_value=True),
            patch.object(main.QFileDialog, "getSaveFileName", return_value=(str(destination), "")),
        ):
            self.window.export_profile_button.click()
        self.assertEqual(main.parse_link(destination.read_text())["uuid"], self.window.profile["uuid"])

    def test_profile_editor_changes_fields_and_retains_masked_credential(self):
        self.import_profile()
        self.window.save_profile_button.click()
        key = self.window.profile_key
        original_uuid = self.window.profile["uuid"]

        def accept_editor(editor):
            self.assertEqual(editor.uuid.text(), "")
            editor.fields["name"].setText("Edited profile")
            editor.port.setValue(8443)
            return True

        with patch.object(main.ProfileEditor, "exec", new=accept_editor):
            self.window.edit_profile_button.click()
        saved = self.store.load()[key]
        self.assertEqual((saved["name"], saved["port"], saved["uuid"]), ("Edited profile", 8443, original_uuid))

    def test_settings_custom_diagnostics_keep_system_operation_buttons_disabled(self):
        preferences = self.window.preferences
        preferences.fields["service"].setText("test-xray.service")
        preferences.fields["interface"].setText("test0")
        self.window.preferences.save_button.click()
        self.wait_until(lambda: self.window.worker is None)
        self.assertFalse(self.window.connect_button.isEnabled())
        self.assertFalse(self.window.backup_history_button.isEnabled())
        self.assertTrue(self.window.status_button.isEnabled())
        self.assertEqual(self.window.settings_store.load().interface, "test0")
        self.assertEqual(self.check.call_args.kwargs["settings"].service, "test-xray.service")

    def test_navigation_contains_only_the_five_vpn_management_pages(self):
        tabs = self.window.tabs
        expected = (
            ("Dashboard", self.window.connect_button),
            ("Profiles", self.window.import_button),
            ("Configuration", self.window.validate_button),
            ("Activity", self.window.clear_activity_button),
            ("Settings", self.window.preferences.save_button),
        )
        self.assertEqual([tabs.tabText(index) for index in range(tabs.count())],
                         [title for title, _ in expected])
        for index, (title, control) in enumerate(expected):
            with self.subTest(page=title):
                tabs.setCurrentIndex(index)
                self.assertTrue(tabs.currentWidget().isAncestorOf(control))
                self.assertTrue(control.isVisibleTo(self.window))

    def test_backup_restore_requires_selection_and_confirmation(self):
        name = "mzvpn-tun-20261203T101010Z-for_test.backup"
        with patch.object(main, "request_operation", return_value=[name]):
            self.window.backup_history_button.click()
            self.wait_until(lambda: self.window.worker is None)
        self.assertFalse(self.window.restore_button.isEnabled())
        self.window.backup_list.setCurrentIndex(0)
        self.assertTrue(self.window.restore_button.isEnabled())
        with patch.object(main, "operate_vpn", return_value=OperationResult("Restored.", True, self.connection)) as operate:
            with patch.object(self.window, "confirm", return_value=False):
                self.window.restore_button.click()
            operate.assert_not_called()
            with patch.object(self.window, "confirm", return_value=True):
                self.window.restore_button.click()
                self.wait_until(lambda: self.window.worker is None)
        operate.assert_called_once_with("restore", backup=name)

    def test_clear_activity_clears_the_local_view_and_file(self):
        self.window.log("Example event")
        self.assertIn("Example event", self.window.activity.toPlainText())
        with patch.object(self.window, "confirm", return_value=True):
            self.window.clear_activity_button.click()
        self.assertEqual(self.window.activity.toPlainText(), "")
        self.assertEqual(self.window.history.recent(), [])

    def test_ip_lookup_runs_in_a_worker(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        calls = []

        def check(include_internet):
            calls.append((include_internet, threading.current_thread() is threading.main_thread()))
            gate.wait(2)
            return self.connection

        self.check.side_effect = check
        self.window.ip_button.click()
        events = []
        QTimer.singleShot(0, lambda: events.append(True))
        self.wait_until(lambda: events and calls)
        self.assertEqual(calls, [(True, False)])
        self.assertIsNotNone(self.window.worker)
        gate.set()
        self.wait_until(lambda: self.window.worker is None)
    def test_long_validation_keeps_event_loop_responsive_and_defers_close(self):
        self.import_profile()
        finished = threading.Event()
        self.addCleanup(finished.set)
        timer_events = []

        def validate(profile):
            if not finished.wait(2):
                raise ConfigurationError("Test timer expired.")
            return merge_config(example_config(), profile)

        with patch.object(main, "validate_config", side_effect=validate):
            self.window.validate_button.click()
            QTimer.singleShot(0, lambda: timer_events.append(True))
            self.wait_until(lambda: timer_events)
            self.assertIsNotNone(self.window.worker)
            self.assertFalse(self.window.validate_button.isEnabled())
            self.window.close()
            self.assertTrue(self.window.isVisible())
            finished.set()
            self.wait_until(lambda: not self.window.isVisible())
        self.assertIsNone(self.window.worker)
