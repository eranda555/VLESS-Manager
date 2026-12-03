import ipaddress
import os
import re
import stat
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit


SETTINGS = (
    "server", "port", "uuid", "security", "network", "sni",
    "fingerprint", "encryption", "alpn", "flow",
)
MAX_PAYLOAD_BYTES = 8192
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.I | re.ASCII)
OPTION = re.compile(r"[a-z0-9_/-]*", re.I | re.ASCII)
ALPN_ID = re.compile(r"[a-z0-9_.+/-]{1,255}", re.I | re.ASCII)
URI_PARAMETERS = {
    "security", "type", "sni", "fp", "encryption", "alpn", "flow", "headertype",
    "allowinsecure", "insecure", "ech", "pcs", "vcn", "pbk", "sid",
}
BAD_ESCAPE = re.compile(r"%(?![0-9a-fA-F]{2})")


class ProfileError(ValueError):
    """A profile error safe for the interface and activity log."""


def config_directory():
    home = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not home.is_absolute():
        home = Path.home() / ".config"
    return home / "vless-manager"


def host_name(value, label):
    if not value or "%" in value:
        raise ProfileError(f"Enter a valid {label}.")
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        pass

    try:
        host = value.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ProfileError(f"Enter a valid {label}.") from None
    labels = host.removesuffix(".").split(".")
    if (
        len(host.removesuffix(".")) > 253
        or not all(DNS_LABEL.fullmatch(part) for part in labels)
        or all(part.isdigit() for part in labels)
    ):
        raise ProfileError(f"Enter a valid {label}.")
    return host


def checked_settings(data):
    """Accept only the fields that may be updated by the privileged helper."""
    if not isinstance(data, dict) or set(data) != set(SETTINGS):
        raise ProfileError("The profile settings are incomplete or unsupported.")
    if any(type(data[key]) is not str for key in SETTINGS if key != "port"):
        raise ProfileError("The profile settings are invalid.")
    if type(data["port"]) is not int or not 1 <= data["port"] <= 65535:
        raise ProfileError("Enter a server port between 1 and 65535.")

    if not data["uuid"]:
        raise ProfileError("The link is missing its VLESS UUID.")
    try:
        client_id = str(uuid.UUID(data["uuid"]))
    except ValueError:
        raise ProfileError("The VLESS UUID is invalid.") from None

    if data["network"] != "tcp":
        raise ProfileError("This version supports TCP transport only.")
    if data["security"] != "tls":
        raise ProfileError("This version supports TLS security only.")
    if data["encryption"] != "none":
        raise ProfileError("This version supports VLESS encryption=none only.")
    for key, label in (("fingerprint", "TLS fingerprint"), ("flow", "VLESS flow")):
        if len(data[key]) > 64 or not OPTION.fullmatch(data[key]):
            raise ProfileError(f"The {label} setting is invalid.")

    alpn = [item.strip() for item in data["alpn"].split(",") if item.strip()]
    if len(alpn) > 16 or any(not ALPN_ID.fullmatch(item) for item in alpn):
        raise ProfileError("The TLS ALPN setting is invalid.")

    result = data.copy()
    result["server"] = host_name(data["server"], "server address")
    result["uuid"] = client_id
    result["sni"] = host_name(data["sni"], "TLS SNI") if data["sni"] else ""
    result["fingerprint"] = data["fingerprint"].lower()
    result["alpn"] = ",".join(alpn)
    return result


def profile_identity(profile):
    values = {key: profile[key] for key in SETTINGS}
    values["server"] = values["server"].removesuffix(".")
    values["sni"] = (values["sni"] or values["server"]).removesuffix(".")
    return tuple(values[key] for key in SETTINGS)


def parse_link(link):
    link = link.strip()
    if len(link) > MAX_PAYLOAD_BYTES:
        raise ProfileError("The VLESS link is too long.")
    if any(character.isspace() or ord(character) < 32 for character in link) or BAD_ESCAPE.search(link):
        raise ProfileError("The VLESS link contains invalid URL encoding.")
    try:
        parsed = urlsplit(link)
    except ValueError:
        raise ProfileError("The VLESS server address is invalid.") from None
    if parsed.scheme.lower() != "vless":
        raise ProfileError("Enter a link beginning with vless://.")
    if parsed.password is not None:
        raise ProfileError("VLESS links must use a UUID without a password.")
    if parsed.path not in {"", "/"}:
        raise ProfileError("A TCP VLESS link cannot specify a URL path.")
    try:
        port = parsed.port
    except ValueError:
        raise ProfileError("Enter a server port between 1 and 65535.") from None

    try:
        params = {}
        for key, values in parse_qs(parsed.query, keep_blank_values=True, errors="strict").items():
            key = key.lower()
            if key not in URI_PARAMETERS:
                raise ProfileError("The VLESS link contains an unsupported query parameter.")
            if key in params or len(values) != 1:
                raise ProfileError("The VLESS link repeats a connection setting.")
            params[key] = values[0]
        server = unquote(parsed.hostname or "", errors="strict")
        client_id = unquote(parsed.username or "", errors="strict")
        name = unquote(parsed.fragment, errors="strict")
    except UnicodeError:
        raise ProfileError("The VLESS link contains invalid UTF-8 encoding.") from None

    def param(name, default=""):
        return params.get(name, default)

    if any(
        param(key).lower() not in {"", "0", "false"}
        for key in ("allowinsecure", "insecure")
    ):
        raise ProfileError("TLS certificate verification is required.")
    if param("headertype").lower() not in {"", "none"}:
        raise ProfileError("TCP header camouflage is unsupported.")
    if any(param(key) for key in ("ech", "pcs", "vcn", "pbk", "sid")):
        raise ProfileError("This link requires unsupported TLS options such as ECH or certificate overrides.")

    result = checked_settings({
        "server": server,
        "port": port,
        "uuid": client_id,
        "security": param("security").lower(),
        "network": param("type", "tcp").lower(),
        "sni": param("sni"),
        "fingerprint": param("fp", "chrome"),
        "encryption": param("encryption", "none"),
        "alpn": param("alpn"),
        "flow": param("flow"),
    })
    result["name"] = " ".join(name.split())[:120] or "VLESS Server"
    result["imported_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    return result


def format_link(profile: dict) -> str:
    """Serialize a validated profile as a share link containing its credential."""
    settings = checked_settings({key: profile[key] for key in SETTINGS})
    host = settings["server"]
    authority = f"[{host}]" if ":" in host else host
    query = {
        "type": settings["network"], "security": settings["security"],
        "encryption": settings["encryption"], "fp": settings["fingerprint"],
    }
    for option in ("sni", "alpn", "flow"):
        if settings[option]:
            query[option] = settings[option]
    name = quote(profile["name"], safe="")
    return f"vless://{settings['uuid']}@{authority}:{settings['port']}?{urlencode(query)}#{name}"


def read_link_file(path: Path) -> str:
    """Read one small UTF-8 share link while keeping contents out of errors."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise ProfileError("Select a regular file containing one VLESS link.")
            content = file.read(MAX_PAYLOAD_BYTES + 1)
        if len(content) > MAX_PAYLOAD_BYTES:
            raise ProfileError("The profile file is too large.")
        return content.decode("utf-8-sig").strip()
    except (OSError, UnicodeError):
        raise ProfileError("Could not read a UTF-8 VLESS link from the selected file.") from None
