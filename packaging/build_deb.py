"""Build the Ubuntu 26.04 application package from an explicit file list."""

import argparse
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
APP_DIR = "usr/libexec/vless-manager"
APP_FILES = (
    "activity.py", "app_pages.py", "connection_check.py", "main.py", "profile_store.py",
    "profiles.py", "settings.py", "theme.py", "vless-manager.png", "vpn_helper.py",
    "vpn_system.py", "xray_config.py",
)
PACKAGE_VERSION = "0.2.1"

INSTALLED_README = """# VLESS VPN Manager

Open VLESS VPN Manager from the application menu, or run `vless-manager` as
your regular Ubuntu user. The application manages an existing Xray TUN setup.

[Project setup and documentation](https://github.com/eranda555/VLESS-Manager)
"""

CONTROL = """Package: vless-manager
Version: {version}
Section: net
Priority: optional
Architecture: all
Maintainer: VLESS VPN Manager contributors <maintainers@example.invalid>
Depends: python3, python3-pyside6.qtwidgets, qt6-qpa-plugins, libxcb-cursor0, libxkbcommon-x11-0, pkexec, systemd, iproute2, ca-certificates
Description: Desktop manager for an existing Xray VLESS TUN service
 Import and validate VLESS profiles, control the existing TUN service,
 and monitor internet connectivity from the Ubuntu desktop.
"""

DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=VLESS VPN Manager
Comment=Manage the existing Xray VLESS TUN service
Exec=/usr/bin/vless-manager
Icon=vless-manager
Terminal=false
StartupWMClass=vless-manager
Categories=Network;
"""

LAUNCHER = '#!/bin/sh\nexec /usr/bin/python3 /usr/libexec/vless-manager/main.py "$@"\n'


def put(root, relative_path, content, mode=0o644):
    destination = root / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    destination.chmod(mode)


def build(version, output_dir):
    if not re.fullmatch(r"[0-9][0-9A-Za-z.+~\-]*", version):
        raise ValueError("Supply a Debian version such as 0.1.0 or 0.1.0-1.")
    subprocess.run(["dpkg", "--validate-version", version], check=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    package = output_dir / f"vless-manager_{version}_all.deb"
    with tempfile.TemporaryDirectory(dir=output_dir) as temporary:
        root = Path(temporary) / "root"
        root.mkdir(mode=0o755)
        put(root, "DEBIAN/control", CONTROL.format(version=version).encode())
        put(root, "usr/bin/vless-manager", LAUNCHER.encode(), mode=0o755)
        put(root, "usr/share/applications/vless-manager.desktop", DESKTOP_ENTRY.encode())
        put(root, "usr/share/icons/hicolor/128x128/apps/vless-manager.png", (PROJECT / "vless-manager.png").read_bytes())
        put(root, "usr/share/doc/vless-manager/README.md", INSTALLED_README.encode())
        for name in APP_FILES:
            mode = 0o755 if name == "vpn_helper.py" else 0o644
            put(root, f"{APP_DIR}/{name}", (PROJECT / name).read_bytes(), mode=mode)
        # Normalize staging directory permissions even when built with a restrictive umask.
        for directory in root.rglob("*"):
            if directory.is_dir():
                directory.chmod(0o755)
        staged = Path(temporary) / package.name
        subprocess.run(
            ["dpkg-deb", "--root-owner-group", "--build", str(root), str(staged)],
            check=True, stdout=subprocess.DEVNULL,
        )
        staged.replace(package)
    return package


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=PACKAGE_VERSION, help=f"package version (default: {PACKAGE_VERSION})")
    parser.add_argument("--output-dir", type=Path, default=PROJECT / "dist", help="directory for the built package")
    args = parser.parse_args()
    for tool in ("dpkg", "dpkg-deb"):
        if not shutil.which(tool):
            parser.error(f"{tool} is required to build the Ubuntu package.")
    try:
        print(build(args.version, args.output_dir))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Package build failed. {error}\n")
