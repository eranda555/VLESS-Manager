# Testing guide

Use the project virtual environment to run the suite with a headless Qt platform. Test files generate synthetic credentials and simulate system changes.

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q *.py packaging tests
bash -n install-ubuntu.sh
git diff --check
```

| Area | Model used for verification |
| --- | --- |
| Parser | In-memory synthetic links and invalid options |
| Profile and settings storage | Temporary user directories and permission checks |
| Xray JSON | Synthetic full templates, mocked process errors, and installed Xray test mode when present |
| Backup and rollback | Temporary active files, real file replacement and mocked systemd |
| Internet and interface | Controlled HTTPS, DNS, interface JSON and sysfs responses |
| Qt actions | Offscreen widgets, simulated interactions, and worker result assertions |
| Package | Inspect payload ownership, contents and desktop metadata |

## Release verification

| Check | Observed result |
| --- | --- |
| Pre-change test suite | 53 passed |
| Full offscreen test suite | 69 passed |
| Python compilation, installer shell syntax and Git whitespace | Passed |
| Installed Xray 26.11.9 test mode | Accepted complete synthetic DNS and IPv6 drafts; rejected an invalid TLS fingerprint |
| Read-only live status | The loaded `xray-tun.service` reported active using `xray:xray` |

Privileged apply, backup restore and rollback were exercised with temporary files and mocked systemd. These tests do not alter the working VPN.

### Safe smoke tests

Launch in a regular user session. Use **Check Status** and **Check My IP** for read-only checks. Validate a synthetic profile using Xray test mode. Use the confirmation dialog to see the Apply or Restore selection and cancel to keep the live service unchanged. Live start, stop, apply, restart and rollback should be exercised only on a disposable VPN setup or in an approved maintenance window.
