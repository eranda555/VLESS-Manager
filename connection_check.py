import ipaddress
import json
import subprocess
from dataclasses import dataclass
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from vpn_system import SYSTEM_ENV, OperationError, request_operation, service_state


INTERFACE = "xray0"
SYS_NET = Path("/sys/class/net")
IP_URL = "https://api64.ipify.org"
CONNECTIVITY_URL = "https://connectivitycheck.gstatic.com/generate_204"
NETWORK_TIMEOUT = 5
IFF_UP = 0x1


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass(frozen=True)
class Connection:
    service: str
    service_error: str
    interface: str
    checked_at: datetime
    public_ip: str | None = None
    internet: str | None = None
    service_pid: str | None = None


@dataclass(frozen=True)
class OperationResult:
    message: str
    success: bool
    connection: Connection


def sysfs_tun_status():
    try:
        flags = int((SYS_NET / INTERFACE / "flags").read_text(), 16)
        state = (SYS_NET / INTERFACE / "operstate").read_text().strip()
    except FileNotFoundError:
        return "Absent" if SYS_NET.is_dir() and not (SYS_NET / INTERFACE).exists() else "Unavailable"
    except (OSError, ValueError):
        return "Unavailable"
    return "Up" if flags & IFF_UP and state not in {"down", "lowerlayerdown", "notpresent"} else "Down"


def tun_status():
    try:
        result = subprocess.run(
            ["/usr/sbin/ip", "-j", "link", "show", "dev", INTERFACE],
            capture_output=True, encoding="utf-8", errors="replace", timeout=4, env=SYSTEM_ENV,
        )
        if result.returncode:
            return "Absent" if "does not exist" in result.stderr else sysfs_tun_status()
        link = json.loads(result.stdout)[0]
        flags = link["flags"]
        if not isinstance(flags, list):
            return sysfs_tun_status()
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError, TypeError, KeyError):
        return sysfs_tun_status()
    return "Up" if "UP" in flags and link.get("operstate") not in {"DOWN", "LOWERLAYERDOWN", "NOTPRESENT"} else "Down"


def probe_internet():
    # The observed IP should represent this machine's route, without proxy environment variables.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    provider_reached = False
    try:
        with opener.open(IP_URL, timeout=NETWORK_TIMEOUT) as response:
            provider_reached = True
            address = ipaddress.ip_address(response.read(128).decode("ascii").strip())
        if address.is_global and not address.is_multicast and "%" not in str(address):
            return str(address), "Reachable"
    except HTTPError as error:
        provider_reached = True
        error.close()
    except (OSError, HTTPException, ValueError):
        pass

    try:
        with opener.open(CONNECTIVITY_URL, timeout=NETWORK_TIMEOUT) as response:
            if response.status == 204:
                return "Unavailable", "Reachable"
    except HTTPError as error:
        provider_reached = True
        error.close()
    except (OSError, HTTPException, ValueError):
        pass
    return "Unavailable", "Reachable" if provider_reached else "Unreachable"


def check_connection(include_internet=False):
    service_error = ""
    pid = None
    try:
        service, pid = service_state()
    except OperationError as error:
        service, service_error = "unavailable", str(error)
    interface = tun_status()
    public_ip, internet = probe_internet() if include_internet else (None, None)
    return Connection(
        service, service_error, interface, datetime.now().astimezone(), public_ip, internet, pid
    )


def operate_vpn(action, profile=None):
    try:
        message = request_operation(action, profile)
    except OperationError as error:
        return OperationResult(str(error), False, check_connection())
    return OperationResult(message, True, check_connection(include_internet=True))
