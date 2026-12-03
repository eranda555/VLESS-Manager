import io
import json
import os
import stat
import subprocess
import tempfile
import unittest
from copy import deepcopy
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

import profiles
import vpn_helper
import vpn_system
import xray_config


def example_link(client_id=None, **parameters):
    query = urlencode({"security": "tls", "type": "tcp", "sni": "tls.example.test", **parameters})
    return f"vless://{client_id if client_id is not None else uuid4()}@vpn.example.test:443?{query}#Sample"


def example_config():
    return {
        "log": {"loglevel": "warning"},
        "dns": {"servers": ["localhost"]},
        "routing": {"rules": [{"type": "field", "inboundTag": ["tun-in"], "outboundTag": "mzvpn"}]},
        "inbounds": [
            {"protocol": "http", "listen": "127.0.0.1", "port": 11080},
            {"protocol": "tun", "tag": "tun-in", "settings": {"name": "xray0", "mtu": 1500}},
        ],
        "outbounds": [
            {"protocol": "vless", "tag": "mzvpn", "settings": {"flow": "old"}},
            {"protocol": "freedom", "tag": "direct"},
        ],
    }


class ProfileParsingTests(unittest.TestCase):
    def test_supported_link(self):
        client_id = str(uuid4())
        profile = profiles.parse_link(example_link(client_id, fp="chrome", alpn="h2, http/1.1"))
        self.assertEqual(profile["uuid"], client_id)
        self.assertEqual(profile["name"], "Sample")
        self.assertEqual(profile["server"], "vpn.example.test")
        self.assertEqual(profile["port"], 443)
        self.assertEqual(profile["sni"], "tls.example.test")
        self.assertEqual(profile["network"], "tcp")
        self.assertEqual(profile["fingerprint"], "chrome")
        self.assertEqual(profile["alpn"], "h2,http/1.1")
        self.assertIn("T", profile["imported_at"])

    def test_invalid_links_do_not_echo_credentials(self):
        client_id = str(uuid4())
        for link, message in (
            ("https://example.test", "beginning with vless"),
            (example_link("").replace("@", "", 1), "missing its VLESS UUID"),
            (example_link("broken"), "UUID is invalid"),
            (example_link(client_id).replace("vpn.example.test", "-invalid"), "server address"),
            (example_link(client_id).replace(":443", ":65536"), "server port"),
            (example_link(client_id, type="ws"), "TCP transport"),
            (example_link(client_id, security="reality"), "TLS security"),
            (example_link(client_id, allowInsecure="1"), "certificate verification"),
            (example_link(client_id, sni="invalid/sni"), "TLS SNI"),
        ):
            with self.subTest(expected=message), self.assertRaisesRegex(profiles.ProfileError, message) as error:
                profiles.parse_link(link)
            self.assertNotIn(client_id, str(error.exception))

    def test_privileged_schema_rejects_unrecognized_keys(self):
        profile = profiles.parse_link(example_link())
        settings = {key: profile[key] for key in profiles.SETTINGS}
        self.assertEqual(profiles.checked_settings(settings), settings)
        with self.assertRaisesRegex(profiles.ProfileError, "unsupported"):
            profiles.checked_settings({**settings, "path": "/etc/passwd"})

    def test_encoded_credentials_ipv6_and_optional_parameters(self):
        client_id = str(uuid4())
        encoded = client_id.replace("-", "%2D")
        link = f"vless://{encoded}@[2001:db8::10]:443?SECURITY=tls&sni=VPN.Example.Test&alpn=h2%2Chttp%2F1.1#Caf%C3%A9%20%2B"
        profile = profiles.parse_link(link)
        self.assertEqual(profile["uuid"], client_id)
        self.assertEqual(profile["server"], "2001:db8::10")
        self.assertEqual(profile["sni"], "vpn.example.test")
        self.assertEqual(profile["fingerprint"], "chrome")
        self.assertEqual(profile["name"], "Café +")

    def test_ambiguous_or_unsupported_uri_options_are_rejected(self):
        for suffix, message in (
            ("&SNI=another.example.test", "repeats"),
            ("&fp=%ZZ", "URL encoding"),
            ("&fp=%FF", "UTF-8"),
            ("&vcn=other.example.test", "unsupported TLS options"),
            ("&HEADERtype=http", "TCP header"),
        ):
            link = example_link().replace("#Sample", suffix + "#Sample")
            with self.subTest(message=message), self.assertRaisesRegex(profiles.ProfileError, message):
                profiles.parse_link(link)


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.profile = profiles.parse_link(example_link(sni="tls.example.test", fp="chrome"))
        self.base = example_config()

    def test_preserve_everything_except_tagged_outbound(self):
        config = xray_config.merge_config(deepcopy(self.base), self.profile)
        outbound = config["outbounds"][0]
        self.assertEqual(outbound["settings"]["id"], self.profile["uuid"])
        self.assertNotIn("flow", outbound["settings"])
        self.assertEqual(outbound["streamSettings"]["method"], "raw")
        self.assertFalse(outbound["streamSettings"]["tlsSettings"]["allowInsecure"])
        config["outbounds"][0] = self.base["outbounds"][0]
        self.assertEqual(config, self.base)

    def test_append_missing_tag_and_reject_outbound_only_config(self):
        self.base["outbounds"].pop(0)
        config = xray_config.merge_config(deepcopy(self.base), self.profile)
        self.assertEqual(config["outbounds"][0], self.base["outbounds"][0])
        self.assertEqual(config["outbounds"][1]["tag"], "mzvpn")
        with self.assertRaisesRegex(xray_config.ConfigurationError, "inbounds"):
            xray_config.merge_config({"outbounds": []}, self.profile)

    def test_tun_fallback_preserves_existing_rules_and_other_defaults(self):
        self.base["outbounds"].reverse()
        rule = {"type": "field", "ip": ["192.0.2.0/24"], "outboundTag": "direct"}
        self.base["routing"]["rules"] = [rule]
        config = xray_config.merge_config(deepcopy(self.base), self.profile)
        self.assertEqual(config["outbounds"][0]["tag"], "direct")
        self.assertEqual(config["routing"]["rules"], [
            rule, {"type": "field", "inboundTag": ["tun-in"], "outboundTag": "mzvpn"},
        ])
        self.assertEqual(xray_config.merge_config(deepcopy(config), self.profile), config)

    def test_catch_all_away_from_the_vpn_fails_instead_of_overriding_policy(self):
        self.base["routing"]["rules"] = [{"network": "tcp,udp", "outboundTag": "direct"}]
        with self.assertRaisesRegex(xray_config.ConfigurationError, "all TUN traffic elsewhere"):
            xray_config.merge_config(self.base, self.profile)

    def test_tls_uses_the_new_sni_and_drops_stale_endpoint_overrides(self):
        outbound = self.base["outbounds"][0]
        outbound["settings"]["vnext"] = [{"address": "other.example.test", "users": [{"level": 2}]}]
        outbound["streamSettings"] = {"network": "ws", "tlsSettings": {
            "allowInsecure": True, "verifyPeerCertByName": "other.example.test", "pinnedPeerCertSha256": "old",
        }}
        xray_config.merge_config(self.base, self.profile)
        settings = outbound["settings"]
        tls = outbound["streamSettings"]["tlsSettings"]
        self.assertEqual(tls["serverName"], "tls.example.test")
        self.assertFalse(tls["allowInsecure"])
        self.assertEqual(settings["level"], 2)
        self.assertNotIn("verifyPeerCertByName", tls)
        self.assertNotIn("pinnedPeerCertSha256", tls)
        self.assertNotIn("network", outbound["streamSettings"])
        self.assertNotIn("vnext", settings)

    def test_reimport_keeps_existing_tls_verification_for_the_same_endpoint(self):
        outbound = self.base["outbounds"][0]
        outbound["settings"].update(address=self.profile["server"], port=self.profile["port"])
        outbound["streamSettings"] = {"security": "tls", "tlsSettings": {
            "serverName": self.profile["sni"], "verifyPeerCertByName": "trusted.example.test",
        }}
        xray_config.merge_config(self.base, self.profile)
        self.assertEqual(outbound["streamSettings"]["tlsSettings"]["verifyPeerCertByName"], "trusted.example.test")

    def test_duplicate_or_conflicting_tag_rejected(self):
        self.base["outbounds"].append(self.base["outbounds"][0])
        with self.assertRaisesRegex(xray_config.ConfigurationError, "More than one"):
            xray_config.merge_config(self.base, self.profile)
        self.base["outbounds"] = [{"protocol": "freedom", "tag": "mzvpn"}]
        with self.assertRaisesRegex(xray_config.ConfigurationError, "must use VLESS"):
            xray_config.merge_config(self.base, self.profile)
        self.base["outbounds"] = [{"protocol": "freedom", "tag": "direct"}] * 2
        with self.assertRaisesRegex(xray_config.ConfigurationError, "same tag"):
            xray_config.merge_config(self.base, self.profile)

    def test_template_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            template = Path(directory) / "base-tun.json"
            with patch.object(xray_config, "BASE_CONFIG", template):
                with self.assertRaisesRegex(xray_config.ConfigurationError, "Could not find"):
                    xray_config.build_config(self.profile)
                template.write_bytes(b"{bad")
                with self.assertRaisesRegex(xray_config.ConfigurationError, "valid UTF-8 JSON"):
                    xray_config.build_config(self.profile)
        for invalid in (b'{"log":{},"log":{}}', b'{"number":NaN}', b'{"number":1e999}'):
            with self.assertRaisesRegex(xray_config.ConfigurationError, "valid UTF-8 JSON"):
                xray_config.parse_config(invalid, "Configuration")

    def test_validation_uses_private_json_and_removes_it(self):
        paths = []

        def check(command, **options):
            self.assertEqual(command[:4], [xray_config.XRAY_BINARY, "run", "-test", "-config"])
            self.assertTrue(options["capture_output"])
            self.assertEqual(options["timeout"], 15)
            path = Path(command[-1])
            paths.append(path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            config = json.loads(path.read_bytes())
            self.assertEqual(config["inbounds"], self.base["inbounds"])
            return subprocess.CompletedProcess(command, 0, "Configuration OK.", "")

        with patch.object(xray_config, "build_config", return_value=self.base):
            with patch.object(xray_config.subprocess, "run", side_effect=check):
                self.assertEqual(xray_config.validate_config(self.profile), self.base)
        self.assertEqual(len(paths), 1)
        self.assertFalse(paths[0].exists())

    def test_validation_errors_are_sanitized(self):
        client_id = self.profile["uuid"]
        result = subprocess.CompletedProcess([], 23, "", f'unknown "fingerprint": {client_id}')
        with patch.object(xray_config.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(xray_config.ConfigurationError, "TLS fingerprint") as error:
                xray_config.validate_file("example.json")
        self.assertNotIn(client_id, str(error.exception))
        for failure, message in (
            (FileNotFoundError(), "not found"),
            (PermissionError(), "Permission"),
            (subprocess.TimeoutExpired("xray", 15), "timed out"),
        ):
            with patch.object(xray_config.subprocess, "run", side_effect=failure):
                with self.assertRaisesRegex(xray_config.ConfigurationError, message):
                    xray_config.validate_file("example.json")
        zero_without_confirmation = subprocess.CompletedProcess([], 0, "test skipped", "")
        with patch.object(xray_config.subprocess, "run", return_value=zero_without_confirmation):
            with self.assertRaisesRegex(xray_config.ConfigurationError, "without confirming"):
                xray_config.validate_file("example.json")

    @unittest.skipUnless(os.access(xray_config.XRAY_BINARY, os.X_OK), "Xray is not installed")
    def test_installed_xray_checks_the_complete_synthetic_config(self):
        with tempfile.TemporaryDirectory() as directory:
            template = Path(directory) / "base-tun.json"
            self.base["outbounds"].reverse()
            self.base["routing"]["rules"] = []
            template.write_text(json.dumps(self.base))
            with patch.object(xray_config, "BASE_CONFIG", template):
                config = xray_config.validate_config(self.profile)
                self.assertEqual(config["routing"]["rules"][0]["outboundTag"], "mzvpn")
                with self.assertRaisesRegex(xray_config.ConfigurationError, "TLS fingerprint"):
                    xray_config.validate_config({**self.profile, "fingerprint": str(uuid4())})


class HelperTransactionTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.active = directory / "mzvpn-tun.json"
        self.backups = directory / "backups"
        self.backups.mkdir(mode=0o700)
        self.previous = json.dumps(example_config()).encode()
        self.active.write_bytes(self.previous)
        self.active.chmod(0o640)
        self.profile = profiles.parse_link(example_link())
        self.enterContext(patch.object(vpn_helper, "ACTIVE_CONFIG", self.active))
        self.enterContext(patch.object(vpn_helper.pwd, "getpwnam", return_value=SimpleNamespace(pw_uid=os.getuid())))
        self.enterContext(patch.object(vpn_helper.grp, "getgrnam", return_value=SimpleNamespace(gr_gid=os.getgid())))
        self.enterContext(patch.object(vpn_helper.os, "getgrouplist", return_value=[os.getgid()]))
        self.enterContext(patch.object(vpn_helper, "verify_apply_unit"))
        self.restart = self.enterContext(patch.object(vpn_helper, "change_service"))
        self.validation = self.enterContext(patch.object(vpn_helper, "validate_file"))

    def test_success_validates_before_replacing_and_backs_up_exact_bytes(self):
        def check_candidate(path, **options):
            self.assertEqual(self.active.read_bytes(), self.previous)
            self.assertEqual(list(self.backups.iterdir()), [])
            self.assertEqual(json.loads(path.read_bytes())["inbounds"], example_config()["inbounds"])
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
            self.assertEqual(path.stat().st_uid, os.geteuid())
            self.assertEqual(options["user"], os.getuid())

        self.validation.side_effect = check_candidate
        old_inode = self.active.stat().st_ino
        self.assertIn("Configuration applied", vpn_helper.apply_config(self.profile, self.backups))
        self.restart.assert_called_once_with("restart")
        self.assertNotEqual(self.active.stat().st_ino, old_inode)
        self.assertEqual(stat.S_IMODE(self.active.stat().st_mode), 0o640)
        self.assertEqual(self.active.stat().st_uid, os.getuid())
        self.assertEqual(self.active.stat().st_gid, os.getgid())
        backup, = self.backups.glob("mzvpn-tun-*.backup")
        self.assertEqual(backup.read_bytes(), self.previous)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertEqual(list(self.active.parent.glob(".vless-stage-*")), [])
        self.assertEqual(list(self.active.parent.glob(".vless-install-*")), [])

    def test_validation_or_backup_failure_leaves_the_active_file_untouched(self):
        self.validation.side_effect = xray_config.ConfigurationError("Rejected config.")
        with self.assertRaisesRegex(xray_config.ConfigurationError, "Rejected"):
            vpn_helper.apply_config(self.profile, self.backups)
        self.validation.side_effect = None
        with patch.object(vpn_helper, "create_backup", side_effect=PermissionError):
            with self.assertRaisesRegex(vpn_system.OperationError, "back up"):
                vpn_helper.apply_config(self.profile, self.backups)
        self.assertEqual(self.active.read_bytes(), self.previous)
        self.assertEqual(list(self.backups.iterdir()), [])
        self.assertEqual(list(self.active.parent.glob(".vless-stage-*")), [])
        self.restart.assert_not_called()

    def test_failed_restart_rolls_back_before_retrying(self):
        contents = []

        def restart(action):
            contents.append((action, self.active.read_bytes()))
            if action == "restart":
                raise vpn_system.OperationError("Restart failed.")

        self.restart.side_effect = restart
        with self.assertRaisesRegex(vpn_system.OperationError, "restored.*service restarted"):
            vpn_helper.apply_config(self.profile, self.backups)
        self.assertEqual([action for action, _content in contents], ["restart", "stop", "start"])
        self.assertNotEqual(contents[0][1], self.previous)
        self.assertEqual(contents[1][1], self.previous)
        self.assertEqual(contents[2][1], self.previous)
        self.assertEqual(self.active.read_bytes(), self.previous)

    def test_restore_and_retry_failure_report_retained_backup(self):
        self.restart.side_effect = vpn_system.OperationError("Restart failed.")
        with self.assertRaisesRegex(vpn_system.OperationError, "restored.*could not restart"):
            vpn_helper.apply_config(self.profile, self.backups)
        self.assertEqual(self.active.read_bytes(), self.previous)
        real_replace = os.replace
        replacements = 0

        def fail_restore(source, target):
            nonlocal replacements
            replacements += 1
            if replacements == 2:
                raise PermissionError
            real_replace(source, target)

        with patch.object(vpn_helper.os, "replace", side_effect=fail_restore):
            with self.assertRaisesRegex(vpn_system.OperationError, "restoration failed.*backup"):
                vpn_helper.apply_config(self.profile, self.backups)
        self.assertEqual(len(list(self.backups.glob("*.backup"))), 2)

    def test_external_config_change_during_validation_is_preserved(self):
        updated = json.dumps({**example_config(), "log": {"loglevel": "error"}}).encode()
        self.validation.side_effect = lambda *_args, **_options: self.active.write_bytes(updated)
        with self.assertRaisesRegex(vpn_system.OperationError, "changed during validation"):
            vpn_helper.apply_config(self.profile, self.backups)
        self.assertEqual(self.active.read_bytes(), updated)
        self.assertEqual(list(self.backups.iterdir()), [])
        self.restart.assert_not_called()

    def test_refuses_unsafe_permissions_and_symlink(self):
        self.active.chmod(0o644)
        with self.assertRaisesRegex(vpn_system.OperationError, "restricted permissions"):
            vpn_helper.apply_config(self.profile, self.backups)
        target = self.active.with_suffix(".original")
        self.active.rename(target)
        self.active.symlink_to(target)
        with self.assertRaisesRegex(vpn_system.OperationError, "regular file"):
            vpn_helper.apply_config(self.profile, self.backups)
        self.assertEqual(target.read_bytes(), self.previous)
        self.restart.assert_not_called()


class ServiceTests(unittest.TestCase):
    def test_apply_unit_checks_configuration_and_account_before_writing(self):
        path = str(vpn_helper.ACTIVE_CONFIG)
        expected = {"User": "xray", "Group": "xray", "ExecStart":
                    f"{{ path=/usr/local/bin/xray ; argv[]=/usr/local/bin/xray run -config {path} ; ignore_errors=no }}"}
        with patch.object(vpn_helper, "service_properties", return_value=expected):
            vpn_helper.verify_apply_unit()
        with patch.object(vpn_helper, "service_properties", return_value={**expected, "User": "root"}):
            with self.assertRaisesRegex(vpn_system.OperationError, "expected Xray"):
                vpn_helper.verify_apply_unit()
    def test_helper_service_controls_do_not_access_config_storage(self):
        with patch.object(vpn_helper.os, "geteuid", return_value=0):
            with patch.object(vpn_helper, "operation_lock", return_value=nullcontext()):
                with patch.object(vpn_helper, "private_directory") as directory:
                    with patch.object(vpn_helper, "change_service", return_value="Stopped.") as change:
                        self.assertEqual(vpn_helper.main(["stop"], io.BytesIO()), "Stopped.")
                    directory.assert_not_called()
                    change.assert_called_once_with("stop")

    def test_status_and_missing_unit(self):
        state = subprocess.CompletedProcess([], 0, "LoadState=loaded\nActiveState=active\nMainPID=123\n", "")
        with patch.object(vpn_system, "systemctl", return_value=state):
            self.assertEqual(vpn_system.service_state(), ("active", "123"))
        missing = subprocess.CompletedProcess([], 1, "LoadState=not-found\n", "")
        with patch.object(vpn_system, "systemctl", return_value=missing):
            with self.assertRaisesRegex(vpn_system.OperationError, "not found"):
                vpn_system.service_state()

    def test_service_control_and_post_restart_failure(self):
        result = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(vpn_system, "systemctl", return_value=result):
            with patch.object(vpn_system, "service_state", side_effect=[("active", "10"), ("inactive", "0")]):
                self.assertIn("inactive", vpn_system.change_service("stop"))
            with patch.object(vpn_system, "service_state", side_effect=[("active", "10"), ("failed", "0")]):
                with self.assertRaisesRegex(vpn_system.OperationError, "stable state"):
                    vpn_system.change_service("restart")

    def test_restart_waits_for_a_new_stable_process(self):
        result = subprocess.CompletedProcess([], 0, "", "")
        states = [("active", "10"), ("active", "10"), ("active", "11"), ("active", "11")]
        with (
            patch.object(vpn_system, "systemctl", return_value=result),
            patch.object(vpn_system, "service_state", side_effect=states) as state,
            patch.object(vpn_system.time, "monotonic", side_effect=range(10)),
            patch.object(vpn_system.time, "sleep"),
        ):
            self.assertIn("restarted and is active", vpn_system.change_service("restart"))
        self.assertEqual(state.call_count, 4)

    def test_pkexec_arguments_never_include_profile_credentials(self):
        profile = profiles.parse_link(example_link())
        with tempfile.TemporaryDirectory() as directory:
            helper = Path(directory) / "helper"
            helper.touch()
            result = subprocess.CompletedProcess([], 0, "Applied.", "")
            with patch.object(vpn_system, "HELPER", helper):
                with patch.object(vpn_system.subprocess, "run", return_value=result) as run:
                    self.assertEqual(vpn_system.request_operation("apply", profile), "Applied.")
        args, options = run.call_args
        self.assertEqual(args[0], [vpn_system.PKEXEC, "--disable-internal-agent", str(helper), "apply"])
        self.assertEqual(json.loads(options["input"])["uuid"], profile["uuid"])

    def test_pkexec_authentication_errors_hide_raw_output(self):
        with patch.object(vpn_system.HELPER.__class__, "is_file", return_value=True):
            for code, expected in ((126, "canceled"), (127, "unavailable or denied")):
                result = subprocess.CompletedProcess([], code, "", "raw authentication details")
                with patch.object(vpn_system.subprocess, "run", return_value=result):
                    with self.assertRaisesRegex(vpn_system.OperationError, expected) as error:
                        vpn_system.request_operation("start")
                self.assertNotIn("raw authentication details", str(error.exception))
