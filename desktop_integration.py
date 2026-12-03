"""Install a per-user desktop menu entry for this checkout."""

import os
import tempfile
from pathlib import Path


APP_ID = "vless-manager"


def desktop_argument(path):
    value = str(path)
    if not value.isprintable():
        raise ValueError("The project path contains unsupported characters.")
    value = value.replace("%", "%%")
    quoted = "".join(f"\\{character}" if character in '\\"$`' else character for character in value)
    return '"' + quoted.replace("\\", "\\\\") + '"'


def install_file(content, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(content)
            file.flush()
            temporary.chmod(0o644)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)


def install_desktop(project, data_directory):
    interpreter = project / ".venv/bin/python"
    if not interpreter.is_file() or not os.access(interpreter, os.X_OK):
        raise ValueError("Set up the project virtual environment before installing the launcher.")
    entry = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=VLESS VPN Manager\n"
        "Comment=Manage the existing Xray VLESS TUN service\n"
        f"Exec={desktop_argument(interpreter)} {desktop_argument(project / 'main.py')}\n"
        f"Icon={APP_ID}\n"
        "Terminal=false\n"
        f"StartupWMClass={APP_ID}\n"
        "Categories=Network;\n"
    )
    icon = data_directory / "icons/hicolor/128x128/apps" / f"{APP_ID}.png"
    launcher = data_directory / "applications" / f"{APP_ID}.desktop"
    install_file((project / f"{APP_ID}.png").read_bytes(), icon)
    install_file(entry.encode("utf-8"), launcher)
    return launcher


if __name__ == "__main__":
    data_directory = Path(os.environ.get("XDG_DATA_HOME", ""))
    if not data_directory.is_absolute():
        data_directory = Path.home() / ".local/share"
    try:
        launcher = install_desktop(Path(__file__).resolve().parent, data_directory)
    except (OSError, ValueError) as error:
        raise SystemExit(f"Could not install the desktop launcher. {error}") from None
    print(f"Installed desktop launcher at {launcher}")
