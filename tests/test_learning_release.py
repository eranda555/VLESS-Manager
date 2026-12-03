import io
import json
import socket
import stat
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import URLError
from uuid import uuid4

from activity import ActivityLog
from connection_check import probe_network
from profile_store import ProfileStore
from profiles import ProfileError, format_link, parse_link, profile_identity, read_link_file
from settings import AppSettings, SettingsStore, checked_settings
from test_config_and_service import example_link
from vpn_system import OperationError, request_operation
from xray_config import ConfigurationError
import connection_check
import test_config_and_service
import vpn_helper
import vpn_system


class ApplicationDataTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = ProfileStore(directory / "private/profiles.json")

    def test_link_file_round_trip_preserves_ipv6_and_url_encoded_name(self):
        client_id = str(uuid4())
        raw = f"vless://{client_id}@[2001:db8::2]:443?security=tls&alpn=h2%2Chttp%2F1.1#Caf%C3%A9%20Lab"
        source = self.store.path.parent.parent / "example.txt"
        source.write_text("\ufeff" + raw + "\n")
        original = parse_link(read_link_file(source))
        round_trip = parse_link(format_link(original))
        self.assertEqual(profile_identity(original), profile_identity(round_trip))
        self.assertEqual(round_trip["name"], "Café Lab")
        source.write_bytes(b"a" * 8193)
        with self.assertRaisesRegex(ProfileError, "too large"):
            read_link_file(source)

    def test_unknown_uri_fields_are_reported_without_echoing_values(self):
        value = str(uuid4())
        link = example_link().replace("#Sample", f"&unexpected={value}#Sample")
        with self.assertRaisesRegex(ProfileError, "unsupported query") as error:
            parse_link(link)
        self.assertNotIn(value, str(error.exception))

    def test_explicit_duplicate_can_be_edited_without_mutating_original(self):
        original = parse_link(example_link())
        key, _ = self.store.save(original)
        copy_key, values = self.store.duplicate(key)
        self.assertNotEqual(key, copy_key)
        self.assertNotEqual(values[copy_key]["name"], values[key]["name"])
        self.assertEqual(profile_identity(values[copy_key]), profile_identity(values[key]))
        self.store.save({**values[copy_key], "port": 8443}, copy_key)
        self.assertEqual(self.store.load()[copy_key]["port"], 8443)
        self.assertEqual(self.store.load()[key], original)

    def test_settings_round_trip_keeps_local_overrides_unprivileged(self):
        preferences = SettingsStore(self.store)
        self.assertEqual(preferences.load(), AppSettings())
        custom = replace(AppSettings(), service="custom-xray.service", timeout=12, refresh_seconds=15)
        preferences.save(custom)
        self.assertFalse(preferences.load().uses_system_target)
        self.assertEqual(preferences.load(), custom)
        self.assertEqual(stat.S_IMODE(preferences.path.stat().st_mode), 0o600)
        with self.assertRaisesRegex(ProfileError, "service name"):
            checked_settings({"service": "--unsafe.service"})
        with self.assertRaisesRegex(ProfileError, "absolute path"):
            checked_settings({"xray_binary": "xray"})

    def test_clear_activity_leaves_profiles_intact(self):
        key, _ = self.store.save(parse_link(example_link()))
        history = ActivityLog(self.store)
        history.record("Profile saved.")
        history.clear()
        self.assertEqual(history.recent(), [])
        self.assertIn(key, self.store.load())

    def test_dns_failure_remains_independent_of_service_state(self):
        opener = MagicMock()
        opener.open.side_effect = URLError(socket.gaierror(socket.EAI_AGAIN, "secret host"))
        with patch.object(connection_check, "build_opener", return_value=opener):
            probe = probe_network(8)
        self.assertEqual(probe.internet, "Unreachable")
        self.assertIn("DNS resolution", probe.detail)
        self.assertNotIn("secret host", probe.detail)


class BackupRestoreTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_config_and_service.HelperTransactionTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_restore_validates_then_replaces_and_backs_up_active_bytes(self):
        fixture = self.fixture
        history = fixture.backups
        restored = json.dumps({"inbounds": [{"protocol": "http"}, {"protocol": "tun"}]}).encode()
        approved = vpn_helper.create_backup(history, restored)
        unrelated = history / "unrelated.backup"
        unrelated.write_text("not managed")
        self.assertEqual(vpn_helper.list_backups(history), [approved.name])
        result = vpn_helper.restore_config(approved.name, history)
        self.assertIn("Backup restored", result)
        self.assertEqual(fixture.active.read_bytes(), restored)
        self.assertIn(fixture.previous, [p.read_bytes() for p in history.glob("mzvpn-tun-*.backup")])
        fixture.validation.assert_called_once()
        fixture.restart.assert_called_once_with("restart")

    def test_invalid_or_rejected_backup_never_replaces_active_bytes(self):
        fixture = self.fixture
        bad = vpn_helper.create_backup(fixture.backups, b'{"outbounds":[]}')
        with self.assertRaisesRegex(ConfigurationError, "inbounds"):
            vpn_helper.restore_config(bad.name, fixture.backups)
        good = vpn_helper.create_backup(fixture.backups, fixture.previous)
        fixture.validation.side_effect = ConfigurationError("Xray rejected the backup.")
        with self.assertRaisesRegex(ConfigurationError, "rejected"):
            vpn_helper.restore_config(good.name, fixture.backups)
        self.assertEqual(fixture.active.read_bytes(), fixture.previous)
        fixture.restart.assert_not_called()

    def test_restore_path_traversal_rejected_before_helper_call_or_authentication(self):
        with patch.object(vpn_helper.os, "geteuid", return_value=0):
            with self.assertRaisesRegex(OperationError, "invalid"):
                vpn_helper.main(["restore"], io.BytesIO(b"../../outside.backup"))
        with (
            patch.object(vpn_system.HELPER.__class__, "is_file", return_value=True),
            patch.object(vpn_system.subprocess, "run") as run,
        ):
            with self.assertRaisesRegex(OperationError, "invalid"):
                request_operation("restore", backup="../outside.backup")
            run.assert_not_called()

    def test_backup_response_parser_exposes_names_only(self):
        name = "mzvpn-tun-20261203T101010Z-for_test.backup"
        result = subprocess.CompletedProcess([], 0, json.dumps([name]), "")
        with (
            patch.object(vpn_system.HELPER.__class__, "is_file", return_value=True),
            patch.object(vpn_system.subprocess, "run", return_value=result),
        ):
            self.assertEqual(request_operation("backups"), [name])
            result.stdout = json.dumps(["/usr/local/etc/xray/secret.json"])
            with self.assertRaisesRegex(OperationError, "invalid backup history"):
                request_operation("backups")
