import json
import re
import subprocess
import time
from pathlib import Path

from profiles import SETTINGS


ACTIVE_CONFIG = Path("/usr/local/etc/xray/mzvpn-tun.json")
SERVICE = "xray-tun.service"
PACKAGE_DIR = Path("/usr/libexec/vless-manager")
SOURCE_HELPER_DIR = Path("/usr/local/libexec/vless-manager")
APP_DIR = Path(__file__).resolve().parent
HELPER = (PACKAGE_DIR if APP_DIR == PACKAGE_DIR else SOURCE_HELPER_DIR) / "vpn_helper.py"
PKEXEC = "/usr/bin/pkexec"
SYSTEMCTL = "/usr/bin/systemctl"
SYSTEM_ENV = {"PATH": "/usr/sbin:/usr/bin", "LANG": "C"}
SERVICE_ACTIONS = {
    "start": "VPN service is active.",
    "stop": "VPN service is inactive.",
    "restart": "VPN service restarted and is active.",
}
SERVICE_STATES = {"active", "inactive", "failed", "activating", "deactivating", "reloading"}
BACKUP_NAME = re.compile(r"mzvpn-tun-[0-9]{8}T[0-9]{6}Z-[a-z0-9_]{8}\.backup")
BACKUP_LIMIT = 100
HELPER_ACTIONS = {*SERVICE_ACTIONS, "apply", "backups", "restore"}


class OperationError(Exception):
    """A system operation error that omits raw subprocess output."""


def systemctl(*arguments, service=SERVICE):
    try:
        return subprocess.run(
            [SYSTEMCTL, "--no-pager", "--no-ask-password", *arguments, service],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env=SYSTEM_ENV,
            timeout=20,
        )
    except FileNotFoundError:
        raise OperationError("systemctl is unavailable.") from None
    except PermissionError:
        raise OperationError("Permission to run systemctl was denied.") from None
    except subprocess.TimeoutExpired:
        raise OperationError("systemctl did not respond in time.") from None
    except OSError:
        raise OperationError("Could not run systemctl.") from None


def service_properties(*names, service=SERVICE):
    result = systemctl("show", f"--property=LoadState,{','.join(names)}", service=service)
    properties = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if properties.get("LoadState") == "not-found":
        raise OperationError(f"{service} was not found.")
    if result.returncode or properties.get("LoadState") != "loaded":
        raise OperationError(f"{service} is unavailable. Check the systemd unit and system bus.")
    return properties


def service_state(service=SERVICE):
    properties = service_properties("ActiveState", "MainPID", service=service)
    state = properties.get("ActiveState")
    if state not in SERVICE_STATES:
        raise OperationError("Systemd could not report the VPN service state.")
    return state, properties.get("MainPID", "0")


def change_service(action):
    if action not in SERVICE_ACTIONS:
        raise OperationError("Unsupported VPN service operation.")
    _, previous_pid = service_state()
    if systemctl(action).returncode:
        raise OperationError(f"Systemd could not {action} {SERVICE}.")

    # A Type=simple unit can become active before the process has initialized.
    deadline = time.monotonic() + 8
    stable_since = None
    active_pid = None
    while time.monotonic() < deadline:
        state, pid = service_state()
        if action == "stop" and state == "inactive":
            return SERVICE_ACTIONS[action]
        if state == "failed":
            break
        new_process = action != "restart" or pid != previous_pid
        if action != "stop" and state == "active" and pid.isdecimal() and pid != "0" and new_process:
            if pid != active_pid:
                active_pid, stable_since = pid, time.monotonic()
            if time.monotonic() - stable_since >= 2:
                return SERVICE_ACTIONS[action]
        else:
            active_pid = None
        time.sleep(0.25)
    raise OperationError(f"{SERVICE} did not reach a stable state after {action}.")


def request_operation(action, profile=None, *, backup=None):
    """Call only the installed helper, with credentials or a backup ID on stdin."""
    if action not in HELPER_ACTIONS:
        raise OperationError("Unsupported VPN operation.")
    if not HELPER.is_file():
        raise OperationError("Install the privileged helper using the README setup commands.")
    payload = ""
    if action == "apply":
        payload = json.dumps({key: profile[key] for key in SETTINGS})
    elif action == "restore":
        if not isinstance(backup, str) or not BACKUP_NAME.fullmatch(backup):
            raise OperationError("The selected backup name is invalid.")
        payload = backup
    try:
        # The helper bounds each privileged step. Let its rollback finish if needed.
        result = subprocess.run(
            [PKEXEC, "--disable-internal-agent", str(HELPER), action],
            input=payload,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        raise OperationError("pkexec is unavailable. Install pkexec and sign into Ubuntu Desktop.") from None
    except PermissionError:
        raise OperationError("Permission to run the privileged helper was denied.") from None
    except OSError:
        raise OperationError("Could not run the privileged helper.") from None

    if result.returncode == 126:
        raise OperationError("Administrator authentication was canceled.")
    if result.returncode == 127:
        raise OperationError("Administrator authorization was unavailable or denied.")
    message = result.stdout.strip()
    limit = 6000 if action == "backups" and result.returncode == 0 else 500
    if result.returncode not in (0, 1) or not message or len(message) > limit or not message.isprintable():
        raise OperationError("The privileged helper did not report a result. Check the VPN status.")
    if result.returncode:
        raise OperationError(message)
    if action == "backups":
        try:
            names = json.loads(message)
        except (ValueError, RecursionError):
            names = None
        if not isinstance(names, list) or len(names) > BACKUP_LIMIT or not all(
            isinstance(name, str) and BACKUP_NAME.fullmatch(name) for name in names
        ):
            raise OperationError("The helper returned an invalid backup history.")
        return names
    return message
