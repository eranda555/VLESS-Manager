import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vpn_system import PACKAGE_DIR
from xray_config import template_path


class PackageTests(unittest.TestCase):
    def test_template_path_in_packaged_and_checkout_modes(self):
        checkout = Path("/tmp/source-checkout")
        with patch.dict(os.environ, XDG_CONFIG_HOME="/tmp/user-config"):
            self.assertEqual(template_path(PACKAGE_DIR), Path("/tmp/user-config/vless-manager/base-tun.json"))
            self.assertEqual(template_path(checkout), checkout / "base-tun.json")

    @unittest.skipUnless(shutil.which("dpkg-deb") and shutil.which("dpkg"), "Debian packaging tools are unavailable")
    def test_package_contains_launcher_and_root_owned_helper_without_local_data(self):
        builder = Path(__file__).resolve().parents[1] / "packaging/build_deb.py"
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            subprocess.run(
                [sys.executable, str(builder), "--output-dir", directory],
                check=True, capture_output=True,
            )
            deb = output / "vless-manager_0.2.1_all.deb"
            data = subprocess.check_output(["dpkg-deb", "--fsys-tarfile", str(deb)])
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                members = {item.name.removeprefix("./"): item for item in archive.getmembers()}
                helper = members["usr/libexec/vless-manager/vpn_helper.py"]
                launcher = members["usr/bin/vless-manager"]
                for member in (helper, launcher):
                    self.assertEqual((member.uid, member.gid, member.mode), (0, 0, 0o755))
                self.assertIn("usr/share/applications/vless-manager.desktop", members)
                self.assertIn("usr/share/icons/hicolor/128x128/apps/vless-manager.png", members)
                self.assertIn("usr/libexec/vless-manager/xray_config.py", members)
                self.assertIn("usr/libexec/vless-manager/settings.py", members)
                self.assertEqual(
                    {name for name, item in members.items()
                     if name.startswith("usr/share/doc/vless-manager/") and item.isfile()},
                    {"usr/share/doc/vless-manager/README.md"},
                )
                self.assertFalse(any(
                    name.startswith(("etc/", "usr/local/"))
                    or Path(name).name in {"base-tun.json", "profiles.json", "vless-config.json"}
                    for name in members
                ))

            validator = shutil.which("desktop-file-validate")
            if validator:
                subprocess.run(["dpkg-deb", "--extract", str(deb), str(output)], check=True)
                subprocess.run(
                    [validator, str(output / "usr/share/applications/vless-manager.desktop")],
                    check=True, capture_output=True,
                )
