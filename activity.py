import fcntl
import os
import stat
from datetime import datetime

from profiles import ProfileError
from xray_config import redact_text


MAX_BYTES = 128 * 1024
MAX_ENTRIES = 300


class ActivityLog:
    def __init__(self, store):
        self.store = store
        self.path = store.path.with_name("activity.log")
        self.error = ""

    def open(self, flags):
        self.store.check_directory()
        descriptor = os.open(self.path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            os.close(descriptor)
            raise PermissionError
        return descriptor

    def recent(self):
        try:
            with os.fdopen(self.open(os.O_RDONLY), "rb") as file:
                fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
                content = file.read(MAX_BYTES).decode("utf-8", errors="replace")
        except FileNotFoundError:
            return []
        except (OSError, ProfileError):
            self.error = "Could not read saved application activity."
            return []
        return [redact_text(line) for line in content.splitlines()[-MAX_ENTRIES:]]

    def record(self, message):
        safe = " ".join(redact_text(message).split())[:600]
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {safe}"
        content = (line + "\n").encode("utf-8")
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with os.fdopen(self.open(os.O_RDWR | os.O_CREAT), "r+b") as file:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                size = file.seek(0, os.SEEK_END)
                if size + len(content) > MAX_BYTES:
                    file.seek(size - MAX_BYTES // 2)
                    retained = file.read(MAX_BYTES // 2).partition(b"\n")[2]
                    file.seek(0)
                    file.truncate()
                    file.write(retained)
                file.write(content)
        except (OSError, ProfileError):
            self.error = "Could not save application activity. Recent events are visible in this window."
        else:
            self.error = ""
        return line

    def clear(self) -> None:
        """Truncate only the application's private log under the same writer lock."""
        try:
            with os.fdopen(self.open(os.O_RDWR), "r+b") as file:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                file.truncate()
        except FileNotFoundError:
            pass
        except (OSError, ProfileError):
            raise ProfileError("Could not clear private application activity.") from None
        self.error = ""
