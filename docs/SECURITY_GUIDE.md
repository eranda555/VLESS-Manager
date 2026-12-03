# Security guide

## Protect the identity

A VLESS UUID belongs to the connection credential. Share links and exported JSON can contain that credential. The app masks the pasted link field and hides UUIDs and other recognized secret keys in previews. Exports use owner-only permissions. Treat profile exports, active Xray files and backups as private.

## Separate privileges

| Operation | Trust boundary |
| --- | --- |
| Import, preview, validate a draft, status and HTTPS probes | Regular user |
| Start, stop, restart, apply, backup listing and restore | Root-owned helper through PolicyKit |
| Xray test for system apply or restore | The Xray service user, reading a staged candidate |
| Xray traffic | Existing systemd unit and its assigned Linux capabilities |

The helper uses installed code in known root-owned locations. It accepts a fixed action plus a validated JSON profile or managed backup ID. Commands use explicit argument lists. Backup IDs are checked against a narrow filename pattern and opened with no symlink following in the private directory. A user settings file never changes helper paths.

## Keep changes recoverable

The helper checks the loaded unit and executable, stages the complete file, validates it, and backs up the old bytes before replacement. It checks for external changes before writing. Backups live under `/usr/local/etc/xray/.vless-manager-backups/` with root-only permissions. A failed restart invokes rollback. The UI describes the result but service logs should be inspected privately.

The owner and group of the active config must let the Xray service read it. `root:xray` with mode `0640` is a common setup. Profiles, settings, application activity and credential exports use mode `0600`. Review system ownership changes with your administrator.

**Exercise.** Trace a malicious backup path through both GUI request validation and helper-side matching. Identify why user input cannot choose a system path.

Source [PolicyKit pkexec](https://www.freedesktop.org/software/polkit/docs/latest/pkexec.1.html).
