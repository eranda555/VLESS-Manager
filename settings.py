"""Private user preferences. The privileged helper never reads this module."""

import json
import os
import re
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

from profiles import ProfileError
from vpn_system import ACTIVE_CONFIG, SERVICE
from xray_config import XRAY_BINARY, ConfigurationError, write_private_text


@dataclass(frozen=True)
class AppSettings:
    xray_binary: str = XRAY_BINARY
    config_path: str = str(ACTIVE_CONFIG)
    service: str = SERVICE
    interface: str = "xray0"
    timeout: int = 5
    refresh_seconds: int = 0
    theme: str = "dark"
    check_on_start: bool = True
    last_applied: str = ""

    @property
    def uses_system_target(self) -> bool:
        defaults = AppSettings()
        return (
            self.xray_binary, self.config_path, self.service, self.interface
        ) == (
            defaults.xray_binary, defaults.config_path, defaults.service, defaults.interface
        )


def checked_settings(values: dict) -> AppSettings:
    """Validate a settings form or file without authorizing a system operation."""
    defaults = asdict(AppSettings())
    if not isinstance(values, dict) or values.keys() - defaults.keys():
        raise ProfileError("The settings file has unsupported fields.")
    settings = defaults | values
    for key, caption in (("xray_binary", "Xray binary"), ("config_path", "Xray configuration")):
        value = settings[key]
        if not isinstance(value, str) or not Path(value).is_absolute() or not value.isprintable():
            raise ProfileError(f"Enter an absolute path for the {caption}.")
    if not isinstance(settings["service"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,124}\.service", settings["service"]):
        raise ProfileError("Enter a systemd service name ending in .service.")
    if not isinstance(settings["interface"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}", settings["interface"]):
        raise ProfileError("Enter a Linux interface name of up to 15 characters.")
    for key, minimum, maximum in (("timeout", 1, 30), ("refresh_seconds", 0, 3600)):
        if type(settings[key]) is not int or not minimum <= settings[key] <= maximum:
            raise ProfileError("A connection-check interval is outside the supported range.")
    if settings["refresh_seconds"] and settings["refresh_seconds"] < 10:
        raise ProfileError("Set automatic refresh to Off or at least 10 seconds.")
    if settings["theme"] not in ("dark", "system") or type(settings["check_on_start"]) is not bool:
        raise ProfileError("The theme or startup setting is invalid.")
    if not isinstance(settings["last_applied"], str) or len(settings["last_applied"]) > 120:
        raise ProfileError("The saved profile label is invalid.")
    return AppSettings(**settings)


class SettingsStore:
    def __init__(self, profiles):
        self.profiles = profiles
        self.path = profiles.path.with_name("settings.json")

    def load(self) -> AppSettings:
        try:
            self.profiles.check_directory()
            descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as file:
                info = os.fstat(file.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise PermissionError
                data = file.read(16_385)
        except FileNotFoundError:
            return AppSettings()
        except OSError:
            raise ProfileError("Could not read private application settings.") from None
        if len(data) > 16_384:
            raise ProfileError("The settings file is too large.")
        try:
            return checked_settings(json.loads(data))
        except (ValueError, RecursionError) as error:
            if isinstance(error, ProfileError):
                raise
            raise ProfileError("The settings file does not contain valid JSON.") from None

    def save(self, settings: AppSettings) -> None:
        checked_settings(asdict(settings))
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.profiles.check_directory()
            write_private_text(json.dumps(asdict(settings), indent=2) + "\n", self.path)
        except (OSError, ConfigurationError):
            raise ProfileError("Could not save private application settings.") from None
