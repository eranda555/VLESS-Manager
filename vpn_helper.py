#!/usr/bin/python3 -I
"""Root-installed entry point for changes to the existing Xray TUN service."""

import fcntl
import grp
import json
import os
import pwd
import re
import shlex
import stat
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


INSTALL_DIRS = {Path("/usr/local/libexec/vless-manager"), Path("/usr/libexec/vless-manager")}
LOCK_DIR = Path("/run/vless-manager")


def trusted_directory(path):
    for directory in (path, *path.parents):
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise PermissionError


if __name__ == "__main__":
    try:
        entry = Path(__file__)
        if not sys.flags.isolated or entry.parent not in INSTALL_DIRS or entry.name != "vpn_helper.py":
            raise PermissionError
        trusted_directory(entry.parent)
    except OSError:
        sys.exit("Run the root-installed helper through the desktop application.")
    sys.path.insert(0, str(entry.parent))


from profiles import MAX_PAYLOAD_BYTES, ProfileError, checked_settings
from vpn_system import (
    ACTIVE_CONFIG, BACKUP_LIMIT, BACKUP_NAME, HELPER_ACTIONS, SYSTEM_ENV,
    OperationError, change_service, service_properties,
)
from xray_config import (
    MAX_CONFIG_BYTES, XRAY_BINARY, ConfigurationError, merge_config,
    parse_config, require_tun_inbounds, validate_file,
)


def verify_apply_unit():
    properties = service_properties("User", "Group", "ExecStart")
    commands = re.findall(r"argv\[\]=([^;{}]+)", properties.get("ExecStart", ""))
    try:
        args = shlex.split(commands[0]) if len(commands) == 1 else []
    except ValueError:
        args = []
    path = str(ACTIVE_CONFIG)
    options = (["-config", path], ["-c", path], [f"-config={path}"], [f"-c={path}"])
    if (
        properties.get("User") != "xray"
        or properties.get("Group") != "xray"
        or args[:2] != [XRAY_BINARY, "run"]
        or args[2:] not in options
    ):
        raise OperationError("The VPN unit does not run the expected Xray executable, service account, and configuration.")


def sync_directory(path):
    descriptor = os.open(path, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def private_directory(directory, error_message):
    try:
        trusted_directory(directory.parent)
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError
    except OSError:
        raise OperationError(error_message) from None
    return directory


@contextmanager
def operation_lock():
    directory = private_directory(LOCK_DIR, "Could not open the private VPN runtime directory.")
    try:
        descriptor = os.open(
            directory / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600
        )
    except OSError:
        raise OperationError("Could not open the VPN operation lock.") from None
    with os.fdopen(descriptor, "rb") as lock:
        try:
            if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                raise PermissionError
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise OperationError("Another VPN operation is in progress.") from None
        except OSError:
            raise OperationError("Could not lock the VPN configuration.") from None
        yield


def read_active_config(uid, gid):
    try:
        descriptor = os.open(ACTIVE_CONFIG, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as file:
            info = os.fstat(file.fileno())
            mode = stat.S_IMODE(info.st_mode)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid not in (0, uid)
                or mode & ~0o640
                or (mode & 0o040 and info.st_gid not in (0, gid))
            ):
                raise OperationError("The active configuration needs restricted permissions and a trusted owner.")
            content = file.read(MAX_CONFIG_BYTES + 1)
    except FileNotFoundError:
        raise OperationError("The active Xray configuration is missing.") from None
    except OSError:
        raise OperationError("Could not read the active Xray configuration as a regular file.") from None
    if len(content) > MAX_CONFIG_BYTES:
        raise OperationError("The active Xray configuration is too large.")
    return content, (info.st_uid, info.st_gid, mode)


@contextmanager
def staged_config(content, metadata, directory=None):
    uid, gid, mode = metadata
    descriptor, filename = tempfile.mkstemp(
        prefix=".vless-stage-", suffix=".json", dir=directory or ACTIVE_CONFIG.parent,
    )
    path = Path(filename)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(content)
            file.flush()
            os.fchown(file.fileno(), uid, gid)
            os.fchmod(file.fileno(), mode)
            os.fsync(file.fileno())
        yield path
    finally:
        path.unlink(missing_ok=True)


@contextmanager
def installation_stage(content, metadata):
    # A service-owned final file is never exposed under a writable staging path.
    with tempfile.TemporaryDirectory(prefix=".vless-install-", dir=ACTIVE_CONFIG.parent) as directory:
        with staged_config(content, metadata, directory=directory) as path:
            yield path


def create_backup(directory, content):
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    descriptor, name = tempfile.mkstemp(prefix=f"mzvpn-tun-{timestamp}-", suffix=".backup", dir=directory)
    path = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        sync_directory(directory)
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return path


def restore_after_failure(backup, metadata, action="Apply"):
    try:
        with installation_stage(backup.read_bytes(), metadata) as path:
            os.replace(path, ACTIVE_CONFIG)
            sync_directory(ACTIVE_CONFIG.parent)
    except OSError:
        raise OperationError(f"{action} failed and restoration failed. Backup retained as {backup.name}.") from None

    try:
        # Finish a pending restart before starting with the restored bytes.
        change_service("stop")
        change_service("start")
    except OperationError:
        raise OperationError(f"Previous configuration restored from {backup.name}. Its service could not restart.") from None
    raise OperationError(f"{action} failed. Previous configuration restored from {backup.name} and service restarted.")


def service_ids():
    try:
        uid = pwd.getpwnam("xray").pw_uid
        gid = grp.getgrnam("xray").gr_gid
    except KeyError:
        raise OperationError("The Xray service account or group is missing.") from None

    return uid, gid


def install_candidate(candidate, snapshot, account, backup_directory, action):
    """Validate staged bytes, preserve the previous file, and roll back a failed restart."""
    previous, metadata = snapshot
    uid, gid = account
    try:
        with staged_config(candidate, (os.geteuid(), gid, 0o640)) as path:
            validate_file(
                path, user=uid, group=gid, extra_groups=os.getgrouplist("xray", gid),
                env=SYSTEM_ENV, cwd="/", umask=0o077,
            )
        if read_active_config(uid, gid) != (previous, metadata):
            raise OperationError("The active configuration changed during validation. Try Apply again.")
        with installation_stage(candidate, metadata) as path:
            try:
                backup = create_backup(backup_directory, previous)
            except OSError:
                raise OperationError(f"Could not back up the configuration. {action} stopped.") from None
            if read_active_config(uid, gid) != (previous, metadata):
                raise OperationError(f"The active configuration changed before installation. {action} stopped.")
            os.replace(path, ACTIVE_CONFIG)
            try:
                sync_directory(ACTIVE_CONFIG.parent)
                change_service("restart")
            except (OSError, OperationError):
                restore_after_failure(backup, metadata, action)
    except OSError:
        raise OperationError("Could not stage or atomically install the configuration.") from None
    return backup.name


def apply_config(profile, backup_directory):
    verify_apply_unit()
    account = service_ids()
    snapshot = read_active_config(*account)
    config = parse_config(snapshot[0], "The active Xray configuration")
    candidate = (json.dumps(merge_config(config, profile), indent=4) + "\n").encode()
    backup = install_candidate(candidate, snapshot, account, backup_directory, "Apply")
    return f"Configuration applied and VPN service is active. Backup saved as {backup}."


def is_private_backup(info):
    return stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and not (info.st_mode & 0o077)


def list_backups(directory):
    names = (
        entry.name for entry in directory.iterdir()
        if BACKUP_NAME.fullmatch(entry.name) and is_private_backup(entry.lstat())
    )
    return sorted(names, reverse=True)[:BACKUP_LIMIT]


def restore_config(name: str, directory: Path) -> str:
    """Restore a known backup by ID after validating it as the Xray service account."""
    if not BACKUP_NAME.fullmatch(name):
        raise OperationError("The selected backup name is invalid.")
    verify_apply_unit()
    try:
        descriptor = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as file:
            if not is_private_backup(os.fstat(file.fileno())):
                raise PermissionError
            candidate = file.read(MAX_CONFIG_BYTES + 1)
    except OSError:
        raise OperationError("Could not read the selected private backup.") from None
    require_tun_inbounds(parse_config(candidate, "The backup"))
    account = service_ids()
    snapshot = read_active_config(*account)
    backup = install_candidate(candidate, snapshot, account, directory, "Restore")
    return f"Backup restored and VPN service is active. Previous configuration saved as {backup}."


def main(arguments, stream):
    if os.geteuid() != 0:
        raise OperationError("Administrator authorization is required.")
    if len(arguments) != 1 or arguments[0] not in HELPER_ACTIONS:
        raise OperationError("Unsupported VPN operation.")
    action = arguments[0]
    profile = None
    if action == "apply":
        data = stream.read(MAX_PAYLOAD_BYTES + 1)
        if len(data) > MAX_PAYLOAD_BYTES:
            raise ProfileError("The profile settings are too large.")
        try:
            settings = json.loads(data)
        except (ValueError, RecursionError):
            raise ProfileError("The profile settings are invalid.") from None
        profile = checked_settings(settings)
    name = ""
    if action == "restore":
        try:
            name = stream.read(100).decode("ascii")
        except UnicodeError:
            raise OperationError("The selected backup name is invalid.") from None
        if not BACKUP_NAME.fullmatch(name):
            raise OperationError("The selected backup name is invalid.")
    with operation_lock():
        if action in {"apply", "backups", "restore"}:
            path = ACTIVE_CONFIG.parent / ".vless-manager-backups"
            if action == "backups" and not path.exists() and not path.is_symlink():
                return "[]"
            directory = private_directory(
                path, "Could not open the protected VPN backup directory.",
            )
            if action == "apply":
                return apply_config(profile, directory)
            if action == "restore":
                return restore_config(name, directory)
            return json.dumps(list_backups(directory))
        return change_service(action)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(main(sys.argv[1:], sys.stdin.buffer))
    except (OperationError, ProfileError, ConfigurationError) as error:
        print(str(error))
        sys.exit(1)
    except OSError:
        print("The privileged VPN operation could not complete.")
        sys.exit(1)
