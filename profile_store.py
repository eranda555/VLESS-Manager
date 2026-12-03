import fcntl
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from profiles import SETTINGS, ProfileError, checked_settings, config_directory, profile_identity


MAX_STORE_BYTES = 1024 * 1024
PROFILE_KEY = re.compile(r"[a-f0-9]{32}")


def profile_path():
    return config_directory() / "profiles.json"


def normalize_profile(profile):
    if not isinstance(profile, dict) or set(profile) != {*SETTINGS, "name", "imported_at"}:
        raise ProfileError("The saved profile has invalid fields.")
    stored = checked_settings({key: profile[key] for key in SETTINGS})
    name = profile["name"]
    if not isinstance(name, str) or not (name := " ".join(name.split())) or len(name) > 120:
        raise ProfileError("Enter a profile name of 1 to 120 characters.")
    imported_at = profile["imported_at"]
    try:
        date = datetime.fromisoformat(imported_at)
    except (TypeError, ValueError):
        raise ProfileError("The saved profile has an invalid import date.") from None
    if date.tzinfo is None:
        raise ProfileError("The saved profile has an invalid import date.")
    return {**stored, "name": name, "imported_at": date.isoformat(timespec="seconds")}


class ProfileStore:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else profile_path()

    def check_directory(self):
        info = self.path.parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ProfileError("The profile directory must belong to you and have mode 0700.")

    def load(self):
        try:
            self.check_directory()
            descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as file:
                info = os.fstat(file.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise ProfileError("The profile file must belong to you and have mode 0600.")
                content = file.read(MAX_STORE_BYTES + 1)
        except FileNotFoundError:
            return {}
        except OSError:
            raise ProfileError("Could not read the private profile file.") from None
        if len(content) > MAX_STORE_BYTES:
            raise ProfileError("The profile file is too large.")
        try:
            data = json.loads(content)
        except (ValueError, RecursionError):
            raise ProfileError("The profile file does not contain valid JSON.") from None
        if not isinstance(data, dict) or not all(PROFILE_KEY.fullmatch(key) for key in data):
            raise ProfileError("The profile file format is invalid.")
        return {key: normalize_profile(profile) for key, profile in data.items()}

    @contextmanager
    def edit(self):
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.check_directory()
            descriptor = os.open(
                self.path.with_suffix(".lock"),
                os.O_NOFOLLOW | os.O_CREAT | os.O_RDWR | os.O_NONBLOCK, 0o600,
            )
            with os.fdopen(descriptor, "rb") as lock:
                if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                    raise ProfileError("Could not lock the profile file.")
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ProfileError("Another window is updating profiles. Try again.") from None
                data = self.load()
                yield data
                self.write(data)
        except OSError:
            raise ProfileError("Could not update the private profile file.") from None

    def write(self, data):
        content = (json.dumps(data, indent=2) + "\n").encode()
        if len(content) > MAX_STORE_BYTES:
            raise ProfileError("The profile file is full.")
        descriptor, filename = tempfile.mkstemp(prefix=".profiles-", dir=self.path.parent)
        temporary = Path(filename)
        try:
            with os.fdopen(descriptor, "wb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def save(self, profile, key=None):
        profile = normalize_profile(profile)
        with self.edit() as data:
            if key is not None and key not in data:
                raise ProfileError("The selected profile no longer exists.")
            identity = profile_identity(profile)
            settings_changed = key is None or profile_identity(data[key]) != identity
            if settings_changed and any(
                profile_identity(stored) == identity for entry, stored in data.items() if entry != key
            ):
                raise ProfileError("These VLESS connection settings are already saved.")
            if key is None:
                key = uuid4().hex
            data[key] = profile
        return key, data

    def delete(self, key):
        with self.edit() as data:
            if key not in data:
                raise ProfileError("The selected profile no longer exists.")
            del data[key]
        return data

    def duplicate(self, key: str) -> tuple[str, dict]:
        """Make an explicit copy without changing the credential or system configuration."""
        with self.edit() as data:
            if key not in data:
                raise ProfileError("The selected profile no longer exists.")
            source = data[key]
            names = {profile["name"] for profile in data.values()}
            suffix = " (copy)"
            name = source["name"][:120 - len(suffix)] + suffix
            counter = 2
            while name in names:
                suffix = f" (copy {counter})"
                name = source["name"][:120 - len(suffix)] + suffix
                counter += 1
            new_key = uuid4().hex
            data[new_key] = {**source, "name": name}
        return new_key, data
