import json
import math
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

from profiles import config_directory
from vpn_system import APP_DIR, PACKAGE_DIR


def template_path(app_dir):
    template_dir = config_directory() if app_dir == PACKAGE_DIR else app_dir
    return template_dir / "base-tun.json"


BASE_CONFIG = template_path(APP_DIR)
XRAY_BINARY = "/usr/local/bin/xray"
VALIDATION_TIMEOUT = 15
MAX_CONFIG_BYTES = 4 * 1024 * 1024
VPN_TAG = "mzvpn"
SENSITIVE_KEYS = {
    "id", "uuid", "password", "pass", "privatekey", "key", "secret",
    "token", "psk", "presharedkey", "authorization", "apikey", "accesstoken", "clientsecret",
}
UUID_TEXT = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}|[a-f0-9]{32}", re.I)


class ConfigurationError(Exception):
    """A configuration problem that can be shown without revealing inputs."""


def redact_text(value):
    if "vless://" in value.lower():
        return "[hidden]"
    return UUID_TEXT.sub("[hidden]", value)


def preview_config(value):
    if isinstance(value, dict):
        return {
            redact_text(key): "[hidden]" if key.lower() in SENSITIVE_KEYS else preview_config(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [preview_config(item) for item in value]
    return redact_text(value) if isinstance(value, str) else value


def write_private_text(content: str, path: Path) -> None:
    """Atomically replace a user-selected file with owner-only UTF-8 text."""
    try:
        descriptor, filename = tempfile.mkstemp(prefix=".vless-export-", dir=path.parent)
        temporary = Path(filename)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    except OSError:
        raise ConfigurationError("Could not save the file to the selected location.") from None


def export_config(config, path):
    write_private_text(json.dumps(config, indent=4) + "\n", path)


def build_config(profile, *, template=None):
    source = BASE_CONFIG if template is None else Path(template)
    try:
        descriptor = os.open(source, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise ConfigurationError("The Xray template must be a regular file.")
            content = file.read(MAX_CONFIG_BYTES + 1)
    except FileNotFoundError:
        if template is None:
            raise ConfigurationError(f"Could not find base-tun.json in {BASE_CONFIG.parent}. See the setup instructions.") from None
        raise ConfigurationError("Could not find the configuration selected in Settings.") from None
    except OSError:
        raise ConfigurationError("Could not read the Xray template.") from None
    return merge_config(parse_config(content, "The Xray template"), profile)


def parse_config(content, label):
    if len(content) > MAX_CONFIG_BYTES:
        raise ConfigurationError(f"{label} is too large.")

    def unique_object(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError
        return result

    def reject_nonfinite(_value):
        raise ValueError

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError
        return number

    try:
        config = json.loads(
            content.decode("utf-8"), object_pairs_hook=unique_object,
            parse_constant=reject_nonfinite, parse_float=finite_float,
        )
    except (ValueError, RecursionError):
        raise ConfigurationError(f"{label} must contain valid UTF-8 JSON.") from None
    if not isinstance(config, dict):
        raise ConfigurationError(f"{label} must contain a JSON object.")
    pending = [(config, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > 128:
            raise ConfigurationError(f"{label} is nested too deeply.")
        if isinstance(item, dict):
            pending.extend((value, depth + 1) for value in item.values())
        elif isinstance(item, list):
            pending.extend((value, depth + 1) for value in item)
    return config


def ensure_tun_routing(config, inbounds, default_is_vpn):
    routing = config.get("routing", {})
    if not isinstance(routing, dict):
        raise ConfigurationError("The routing settings must be a JSON object.")
    if routing.get("script"):
        raise ConfigurationError("A custom routing script controls TUN traffic. Review its mzvpn routing before applying.")
    rules = routing.get("rules", [])
    if not isinstance(rules, list) or not all(isinstance(rule, dict) for rule in rules):
        raise ConfigurationError("The routing rules must be a list of JSON objects.")

    tun_inbounds = [item for item in inbounds if item.get("protocol") == "tun"]
    managed = [item for item in tun_inbounds if isinstance(item.get("settings"), dict)
               and item["settings"].get("name") == "xray0"]
    if not managed and len(tun_inbounds) == 1:
        managed = tun_inbounds
    if not managed:
        raise ConfigurationError("Could not identify the xray0 inbound among the configured TUN interfaces.")
    tags = {item.get("tag") for item in managed if isinstance(item.get("tag"), (str, type(None)))}
    if len(tags) != len(managed):
        raise ConfigurationError("The TUN inbound tag is invalid.")
    unmatched = {(tag, network) for tag in tags for network in ("tcp", "udp")}
    routes_to_vpn = False
    metadata = {"type", "inboundTag", "network", "outboundTag", "balancerTag", "ruleTag", "webhook"}
    for rule in rules:
        if rule.keys() - metadata:
            continue
        inbound_tags = rule.get("inboundTag", [])
        network = rule.get("network", "")
        if not isinstance(inbound_tags, list) or not isinstance(network, str):
            continue
        transports = {item.strip().lower() for item in network.split(",")} if network else {"tcp", "udp"}
        matches = {(tag, protocol) for tag, protocol in unmatched
                   if (not inbound_tags or tag in inbound_tags) and protocol in transports}
        if matches and rule.get("outboundTag") == VPN_TAG:
            routes_to_vpn = True
        unmatched.difference_update(matches)

    if not unmatched:
        if not routes_to_vpn:
            raise ConfigurationError("The existing routing rules send all TUN traffic elsewhere. Review the mzvpn route.")
        return
    if default_is_vpn:
        return
    fallback_tags = {tag for tag, _network in unmatched}
    if not all(fallback_tags) or any(
        sum(item.get("tag") == tag for item in inbounds) != 1 for tag in fallback_tags
    ):
        raise ConfigurationError("A non-default VPN outbound needs a unique tag on each affected TUN inbound.")
    fallback = {"type": "field", "inboundTag": sorted(fallback_tags), "outboundTag": VPN_TAG}
    config.setdefault("routing", {})["rules"] = [*rules, fallback]


def require_tun_inbounds(config):
    """Reject drafts or backups that would remove the HTTP or TUN inbound."""
    inbounds = config.get("inbounds")
    if not isinstance(inbounds, list) or not all(isinstance(item, dict) for item in inbounds):
        raise ConfigurationError("The configuration must contain its existing inbounds.")
    if not all(any(item.get("protocol") == protocol for item in inbounds)
               for protocol in ("tun", "http")):
        raise ConfigurationError("The configuration must contain both TUN and HTTP inbounds.")
    return inbounds


def merge_config(config, profile):
    """Update the tagged outbound while retaining the rest of the complete config."""
    inbounds = require_tun_inbounds(config)

    outbounds = config.setdefault("outbounds", [])
    if not isinstance(outbounds, list) or not all(isinstance(item, dict) for item in outbounds):
        raise ConfigurationError("The configuration must contain a valid outbounds list.")
    tags = [item.get("tag", "") for item in outbounds]
    if any(not isinstance(tag, str) for tag in tags):
        raise ConfigurationError("Outbound tags must be strings.")
    named = [tag for tag in tags if tag]
    if len(named) != len(set(named)):
        raise ConfigurationError("More than one outbound uses the same tag.")
    outbound = next((item for item in outbounds if item.get("tag") == VPN_TAG), None)
    if outbound is None:
        outbound = {"tag": VPN_TAG, "protocol": "vless"}
        outbounds.append(outbound)
    if outbound.get("protocol") != "vless":
        raise ConfigurationError("The 'mzvpn' outbound must use VLESS.")
    ensure_tun_routing(config, inbounds, outbounds[0] is outbound)

    settings = outbound.setdefault("settings", {})
    stream = outbound.setdefault("streamSettings", {})
    if not isinstance(settings, dict) or not isinstance(stream, dict):
        raise ConfigurationError("The 'mzvpn' outbound settings must be JSON objects.")

    tls = stream.setdefault("tlsSettings", {})
    if not isinstance(tls, dict):
        raise ConfigurationError("The 'mzvpn' TLS settings must be a JSON object.")

    previous_endpoint = settings
    old_vnext = settings.pop("vnext", None)
    if "address" not in settings and isinstance(old_vnext, list) and old_vnext and isinstance(old_vnext[0], dict):
        previous_endpoint = old_vnext[0]
        users = previous_endpoint.get("users")
        if isinstance(users, list) and users and isinstance(users[0], dict):
            for key in ("level", "email"):
                if key in users[0]:
                    settings.setdefault(key, users[0][key])
    tls_name = profile["sni"] or profile["server"]
    server_name = f"[{tls_name}]" if ":" in tls_name else tls_name
    same_endpoint = (
        previous_endpoint.get("address") == profile["server"]
        and previous_endpoint.get("port") == profile["port"]
        and (tls.get("serverName") or previous_endpoint.get("address")) in (tls_name, server_name)
        and stream.get("security") == "tls"
    )
    if not same_endpoint:
        for key in ("verifyPeerCertByName", "pinnedPeerCertSha256", "echConfigList"):
            tls.pop(key, None)

    settings.update(
        address=profile["server"],
        port=profile["port"],
        id=profile["uuid"],
        encryption=profile["encryption"],
    )
    if profile["flow"]:
        settings["flow"] = profile["flow"]
    else:
        settings.pop("flow", None)

    # Keep the transport format used by the existing Xray 26 configuration.
    stream.pop("network", None)
    stream.update(method="raw", security="tls")
    for key in ("rawSettings", "tcpSettings"):
        if isinstance(stream.get(key), dict):
            stream[key].pop("header", None)
    tls.update(
        serverName=server_name,
        useSystemCA=True,
        allowInsecure=False,
    )
    if profile["fingerprint"]:
        tls["fingerprint"] = profile["fingerprint"]
    else:
        tls.pop("fingerprint", None)

    if profile["alpn"]:
        tls["alpn"] = [
            item.strip() for item in profile["alpn"].split(",") if item.strip()
        ]
    else:
        tls.pop("alpn", None)

    return config


def validate_config(profile, *, template=None, xray_binary=None):
    config = build_config(profile) if template is None else build_config(profile, template=template)
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", prefix="vless-validation-", suffix=".json"
        ) as file:
            json.dump(config, file, indent=4)
            file.flush()
            if xray_binary is None:
                validate_file(file.name)
            else:
                validate_file(file.name, xray_binary=xray_binary)
    except OSError:
        raise ConfigurationError("Could not prepare or remove the temporary configuration.") from None
    return config


def validate_file(path, *, xray_binary=None, **run_options):
    binary = XRAY_BINARY if xray_binary is None else xray_binary
    try:
        result = subprocess.run(
            [binary, "run", "-test", "-config", str(path)],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=VALIDATION_TIMEOUT,
            **run_options,
        )
    except FileNotFoundError:
        raise ConfigurationError(f"Xray was not found at {binary}.") from None
    except PermissionError:
        raise ConfigurationError(f"Permission to run {binary} was denied.") from None
    except subprocess.TimeoutExpired:
        raise ConfigurationError(f"Xray validation timed out after {VALIDATION_TIMEOUT} seconds.") from None
    except OSError:
        raise ConfigurationError("Could not run Xray.") from None

    if result.returncode == 0 and "Configuration OK." in result.stdout.splitlines():
        return
    if result.returncode == 0:
        raise ConfigurationError("Xray exited without confirming that the configuration passed.")

    # Xray can quote rejected inputs. Show only messages written by the app.
    diagnostic = f"{result.stdout}\n{result.stderr}".casefold()
    if 'unknown "fingerprint"' in diagnostic:
        reason = "Xray does not support the TLS fingerprint in this link."
    elif 'vless users: "flow" doesn\'t support' in diagnostic:
        reason = "Xray does not support the VLESS flow in this link."
    elif 'vless users: unsupported "encryption"' in diagnostic:
        reason = "Xray does not support the VLESS encryption setting."
    elif "failed to build tls config" in diagnostic:
        reason = "Xray rejected the TLS settings."
    elif "permission denied" in diagnostic:
        reason = "Xray could not read the configuration or one of its dependencies."
    elif "failed to build inbound" in diagnostic:
        reason = "Xray rejected an inbound in the configuration."
    elif "failed to build outbound" in diagnostic:
        reason = "Xray rejected an outbound. Check the server link and base-tun.json."
    else:
        reason = f"Xray exited with status {result.returncode}. Check base-tun.json."
    raise ConfigurationError(reason)
