# Libraries and functions reference

PySide6 is the only external Python runtime dependency of the application. Ubuntu installs its distribution package for the `.deb` build. The bundled PDF is built separately using ReportLab.

| Standard library | Where it appears | Useful functions and classes |
| --- | --- | --- |
| `json` | Profiles, settings, system properties, Xray configuration and backup identifiers | `loads`, `dumps`, object-pairs hooks |
| `subprocess` | Xray validation, systemd, interface status, PolicyKit, packaging and tests | `run`, `CompletedProcess`, `TimeoutExpired` |
| `urllib.parse`, `urllib.request`, `urllib.error` | Share links and direct HTTPS checks | `urlsplit`, `parse_qs`, `urlencode`, `ProxyHandler`, `HTTPError` |
| `ipaddress`, `socket`, `ssl`, `http.client` | IP validation and network diagnostics | `ip_address`, `gaierror`, `SSLCertVerificationError`, `HTTPException` |
| `dataclasses`, `datetime` | Result values, app preferences and timestamps | `dataclass`, `asdict`, `replace`, `now`, `fromisoformat` |
| `os`, `pathlib`, `tempfile`, `stat` | Safe paths, file type and mode checks, stable writes | `Path`, `mkstemp`, `TemporaryDirectory`, `fstat`, `fchmod`, `replace` |
| `fcntl`, `contextlib` | Locks and staging scope | `flock`, `contextmanager` |
| `pwd`, `grp`, `shlex` | Resolve the Xray service account and inspect ExecStart | `getpwnam`, `getgrnam`, `split` |
| `uuid`, `re`, `math` | Credential canonicalization, allowlists and finite JSON numbers | `UUID`, `uuid4`, `fullmatch`, `isfinite` |
| `functools`, `sys`, `time` | Worker callables, protected entry points and monotonic service checks | `partial`, `argv`, `flags`, `monotonic` |
| `argparse`, `shutil` | Debian builder | `ArgumentParser`, `which` |
| `unittest`, `threading`, `io`, `tarfile` | Tests and package inspection | `TestCase`, `patch`, `Event`, `BytesIO`, `open` |

## Important project interfaces

| Interface | Input and result |
| --- | --- |
| `parse_link(link)` | Takes one URI string and returns a normalized profile. Raises `ProfileError` for input outside the supported schema. |
| `format_link(profile)` | Returns a complete portable URI. Keep the returned string private. |
| `ProfileStore.save(profile, key)` | Normalizes and stores a profile under a stable key using a lock. |
| `build_config(profile, template=...)` | Loads the whole template and returns merged JSON data while preserving existing service settings. |
| `validate_config(profile, ...)` | Stages a private draft, runs Xray test mode, returns the draft or raises `ConfigurationError`. |
| `request_operation(action, ...)` | Invokes an installed helper. Returns safe text or a list of validated backup names. |
| `restore_config(name, directory)` | Selects one managed backup; validates, preserves the active file and installs atomically. |
| `check_connection(include_internet, ...)` | Returns a dataclass with independently observed status values and a timestamp. |
| `TaskThread.run()` | Executes a callable and makes its result or safe error available for the GUI slot. |
| `ActivityLog.record(message)` | Records a redacted message to the private activity store and supplies the display line. |

The runtime also uses system programs **Xray**, **systemctl**, **ip** and **pkexec**. The packaging tools **dpkg** and **dpkg-deb** run at build time.
