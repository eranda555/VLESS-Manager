import json
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import connection_check
from activity import ActivityLog
from profile_store import ProfileStore
from profiles import ProfileError, parse_link
from test_config_and_service import example_config, example_link
from vpn_system import OperationError
from xray_config import export_config, merge_config, preview_config


class ProfileStoreTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = directory / "private" / "profiles.json"
        self.store = ProfileStore(self.path)
        self.profile = parse_link(example_link())

    def test_save_load_rename_and_delete(self):
        self.assertEqual(self.store.load(), {})
        first, _ = self.store.save(self.profile)
        second, saved = ProfileStore(self.path).save(parse_link(example_link()))
        self.assertEqual(set(saved), {first, second})
        self.assertEqual(self.store.load()[first], self.profile)
        renamed = {**self.profile, "name": "Renamed"}
        _, saved = self.store.save(renamed, first)
        self.assertEqual(saved[first], renamed)
        self.assertEqual(set(self.store.delete(first)), {second})
        self.assertEqual(set(ProfileStore(self.path).load()), {second})
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.path.parent.stat().st_mode), 0o700)

    def test_permissions_invalid_json_and_atomic_failure(self):
        self.store.save(self.profile)
        original = self.path.read_bytes()
        with patch("profile_store.os.replace", side_effect=PermissionError):
            with self.assertRaisesRegex(ProfileError, "Could not update"):
                self.store.save(parse_link(example_link()))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.glob(".profiles-*")), [])
        self.path.chmod(0o644)
        with self.assertRaisesRegex(ProfileError, "mode 0600"):
            self.store.load()
        self.path.chmod(0o600)
        self.path.write_text("not JSON")
        with self.assertRaisesRegex(ProfileError, "valid JSON"):
            self.store.save(self.profile)
        self.assertEqual(self.path.read_text(), "not JSON")

    def test_duplicate_settings_are_rejected_across_instances(self):
        key, _profiles = self.store.save(self.profile)
        duplicate = {**self.profile, "name": "Different name", "server": self.profile["server"] + "."}
        with self.assertRaisesRegex(ProfileError, "already saved"):
            ProfileStore(self.path).save(duplicate)
        self.assertEqual(list(self.store.load()), [key])

    def test_activity_is_private_and_redacted_across_sessions(self):
        history = ActivityLog(self.store)
        client_id = self.profile["uuid"]
        history.record("Profile saved.")
        history.record(f"Validation failed for {client_id}")
        history.record(example_link(client_id))
        loaded = ActivityLog(self.store).recent()
        self.assertEqual(len(loaded), 3)
        self.assertIn("Profile saved.", loaded[0])
        self.assertNotIn(client_id, "\n".join(loaded))
        self.assertNotIn("vless://", "\n".join(loaded))
        self.assertEqual(stat.S_IMODE(history.path.stat().st_mode), 0o600)

    def test_symlink_is_refused(self):
        self.path.parent.mkdir(mode=0o700)
        target = self.path.with_name("unrelated.json")
        target.write_text("{}")
        self.path.symlink_to(target)
        with self.assertRaisesRegex(ProfileError, "private profile file"):
            self.store.save(self.profile)
        self.assertEqual(target.read_text(), "{}")

    def test_export_keeps_full_json_and_preview_masks_credentials(self):
        config = merge_config(example_config(), self.profile)
        file = self.path.parent.parent / "export.json"
        export_config(config, file)
        self.assertEqual(json.loads(file.read_bytes()), config)
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        redacted = preview_config(config)
        self.assertNotIn(self.profile["uuid"], json.dumps(redacted))
        self.assertEqual(config["outbounds"][0]["settings"]["id"], self.profile["uuid"])


class ConnectionTests(unittest.TestCase):
    def test_interface_flags_absence_and_errors(self):
        for result, expected in (
            (subprocess.CompletedProcess([], 0, '[{"flags": ["UP"]}]', ""), "Up"),
            (subprocess.CompletedProcess([], 0, '[{"flags": []}]', ""), "Down"),
            (subprocess.CompletedProcess([], 1, "", "Device xray0 does not exist."), "Absent"),
            (subprocess.CompletedProcess([], 0, "(bad json", ""), "Unavailable"),
        ):
            with (
                patch.object(connection_check, "sysfs_tun_status", return_value="Unavailable"),
                patch.object(connection_check.subprocess, "run", return_value=result) as run,
            ):
                self.assertEqual(connection_check.tun_status(), expected)
                self.assertEqual(run.call_args.args[0][-2:], ["dev", "xray0"])

    def test_sysfs_reports_tun_state_when_netlink_is_unavailable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tun = root / "xray0"
            tun.mkdir()
            (tun / "flags").write_text("0x1091")
            (tun / "operstate").write_text("unknown")
            denied = subprocess.CompletedProcess([], 1, "", "Cannot open netlink socket")
            with (
                patch.object(connection_check, "SYS_NET", root),
                patch.object(connection_check.subprocess, "run", return_value=denied),
            ):
                self.assertEqual(connection_check.tun_status(), "Up")
                (tun / "operstate").write_text("down")
                self.assertEqual(connection_check.tun_status(), "Down")

    def test_public_ip_with_https_and_timeout(self):
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value.read.return_value = b"8.8.8.8\n"
        with patch.object(connection_check, "build_opener", return_value=opener) as build:
            self.assertEqual(connection_check.probe_internet(), ("8.8.8.8", "Reachable"))
        self.assertEqual(build.call_args.args[0].proxies, {})
        opener.open.assert_called_once_with(connection_check.IP_URL, timeout=5)

    def test_unavailable_ip_is_distinct_from_no_internet(self):
        opener = MagicMock()
        good = MagicMock()
        good.__enter__.return_value.status = 204
        opener.open.side_effect = [URLError("not found"), good]
        with patch.object(connection_check, "build_opener", return_value=opener):
            self.assertEqual(connection_check.probe_internet(), ("Unavailable", "Reachable"))
            opener.open.side_effect = TimeoutError
            self.assertEqual(connection_check.probe_internet(), ("Unavailable", "Unreachable"))

    def test_https_provider_error_still_proves_reachability(self):
        opener = MagicMock()
        opener.open.side_effect = [
            HTTPError(connection_check.IP_URL, 503, "Unavailable", None, None),
            TimeoutError(),
        ]
        with patch.object(connection_check, "build_opener", return_value=opener):
            self.assertEqual(connection_check.probe_internet(), ("Unavailable", "Reachable"))

    def test_service_activity_does_not_imply_network_connectivity(self):
        with patch.object(connection_check, "service_state", return_value=("active", "10")):
            with patch.object(connection_check, "tun_status", return_value="Up"):
                with patch.object(
                    connection_check, "probe_network",
                    return_value=connection_check.InternetProbe("Unavailable", "Could not reach"),
                ):
                    connection = connection_check.check_connection(include_internet=True)
        self.assertEqual(connection.service, "active")
        self.assertEqual(connection.internet, "Could not reach")
        self.assertIsNotNone(connection.checked_at.tzinfo)

    def test_operation_status_refresh_and_permission_error(self):
        with patch.object(connection_check, "request_operation", return_value="VPN service is inactive."):
            with patch.object(connection_check, "check_connection") as check:
                self.assertTrue(connection_check.operate_vpn("stop").success)
                check.assert_called_once_with(include_internet=True)
        with patch.object(connection_check, "request_operation", side_effect=OperationError("Denied.")):
            with patch.object(connection_check, "check_connection") as check:
                result = connection_check.operate_vpn("start")
                self.assertFalse(result.success)
                self.assertEqual(result.message, "Denied.")
                check.assert_called_once_with()
