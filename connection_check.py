import ipaddress
import json
import socket
import ssl
import subprocess
from dataclasses import dataclass
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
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
    detail: str = ""


@dataclass(frozen=True)
class InternetProbe:
    public_ip: str
    internet: str
    detail: str = ""


@dataclass(frozen=True)
class OperationResult:
    message: str
    success: bool
    connection: Connection


def sysfs_tun_status(interface=INTERFACE):
    try:
        flags = int((SYS_NET / interface / "flags").read_text(), 16)
        state = (SYS_NET / interface / "operstate").read_text().strip()
    except FileNotFoundError:
        return "Absent" if SYS_NET.is_dir() and not (SYS_NET / interface).exists() else "Unavailable"
    except (OSError, ValueError):
        return "Unavailable"
    return "Up" if flags & IFF_UP and state not in {"down", "lowerlayerdown", "notpresent"} else "Down"


def tun_status(interface=INTERFACE):
    try:
        result = subprocess.run(
            ["/usr/sbin/ip", "-j", "link", "show", "dev", interface],
            capture_output=True, encoding="utf-8", errors="replace", timeout=4, env=SYSTEM_ENV,
        )
        if result.returncode:
            return "Absent" if "does not exist" in result.stderr else sysfs_tun_status(interface)
        link = json.loads(result.stdout)[0]
        flags = link["flags"]
        if not isinstance(flags, list):
            return sysfs_tun_status(interface)
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError, TypeError, KeyError):
        return sysfs_tun_status(interface)
    return "Up" if "UP" in flags and link.get("operstate") not in {"DOWN", "LOWERLAYERDOWN", "NOTPRESENT"} else "Down"


def probe_network(timeout=NETWORK_TIMEOUT) -> InternetProbe:
    """Observe direct HTTPS reachability and report why IP lookup failed."""
    # The observed IP should represent this machine's route, without proxy environment variables.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    provider_reached = False
    ip_failure = "Public IP provider returned an invalid address."
    try:
        with opener.open(IP_URL, timeout=timeout) as response:
            provider_reached = True
            address = ipaddress.ip_address(response.read(128).decode("ascii").strip())
        if address.is_global and not address.is_multicast and "%" not in str(address):
            return InternetProbe(str(address), "Reachable")
    except HTTPError as error:
        provider_reached = True
        ip_failure = "Public IP provider returned an HTTP error."
        error.close()
    except (OSError, HTTPException, ValueError) as error:
        ip_failure = f"Public IP lookup {network_failure(error)}."

    secondary_failure = ""
    try:
        with opener.open(CONNECTIVITY_URL, timeout=timeout) as response:
            provider_reached = True
            if response.status == 204:
                return InternetProbe("Unavailable", "Reachable", ip_failure)
    except HTTPError as error:
        provider_reached = True
        error.close()
    except (OSError, HTTPException, ValueError) as error:
        secondary_failure = network_failure(error)
    if provider_reached:
        return InternetProbe("Unavailable", "Reachable", ip_failure)
    if secondary_failure == "failed at DNS resolution" and "DNS resolution" in ip_failure:
        return InternetProbe("Unavailable", "Unreachable", "DNS resolution failed for both check endpoints.")
    return InternetProbe("Unavailable", "Unreachable", f"Neither HTTPS check reached the internet. {ip_failure}")


def network_failure(error) -> str:
    reason = error.reason if isinstance(error, URLError) else error
    if isinstance(reason, socket.gaierror):
        return "failed at DNS resolution"
    if isinstance(reason, TimeoutError):
        return "timed out"
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "failed certificate verification"
    return "failed"


def probe_internet():
    probe = probe_network()
    return probe.public_ip, probe.internet


def check_connection(include_internet=False, *, settings=None):
    """Collect systemd, interface and optional internet observations independently."""
    service_error = ""
    pid = None
    try:
        service, pid = service_state() if settings is None else service_state(settings.service)
    except OperationError as error:
        service, service_error = "unavailable", str(error)
    interface = tun_status() if settings is None else tun_status(settings.interface)
    probe = probe_network(settings.timeout if settings is not None else NETWORK_TIMEOUT) if include_internet else None
    return Connection(
        service, service_error, interface, datetime.now().astimezone(),
        probe.public_ip if probe else None, probe.internet if probe else None,
        pid, probe.detail if probe else "",
    )


def operate_vpn(action, profile=None, *, backup=None, settings=None):
    try:
        message = request_operation(action, profile) if backup is None else request_operation(action, backup=backup)
    except OperationError as error:
        return OperationResult(str(error), False, check_connection())
    connection = (
        check_connection(include_internet=True) if settings is None
        else check_connection(include_internet=True, settings=settings)
    )
    return OperationResult(message, True, connection)
