# System architecture

The application has two independent paths. The **control path** edits settings and calls system services. The **traffic path** carries data from Linux to the server. This design keeps credentials and root privileges away from general GUI code.

```text
User account                           Administrative boundary
+-------------------------+            +-------------------------------+
| Qt widgets in main.py   |            | PolicyKit -> vpn_helper.py    |
| TaskThread -> workers   | ---------> | fixed commands, fixed paths   |
| Profiles + Settings     |            | Xray validation as xray user  |
| Private log + preview   |            | backup -> replace -> restart  |
+-------------------------+            +---------------+---------------+
                                                       |
                                            systemd -> Xray process
                                                       |
                                       xray0 -> routed VLESS outbound
```

| Component | Responsibility |
| --- | --- |
| `main.py`, `app_pages.py`, `theme.py` | Navigation, VPN controls, dialogs and settings form |
| `profiles.py`, `profile_store.py` | URI parsing, normalization, import/export and private profile storage |
| `settings.py`, `activity.py` | Per-user preferences and bounded redacted activity |
| `xray_config.py` | Preserve system JSON structure, update the VLESS outbound and validate with Xray |
| `vpn_system.py` | Fixed process arguments, normalized status and typed backup-name responses |
| `vpn_helper.py` | Privileged allowlist, unit checks, backup transactions and rollback |
| `connection_check.py` | Local service, interface and direct HTTPS observations |

## Key boundaries

**Preview versus live apply.** The GUI builds a preview from a user-owned template and hides credentials. The helper starts from the current system config on each apply. It validates a root-owned candidate readable by the Xray service account before replacing the active file. The helper verifies the service account and ExecStart, and checks for a config change before replacement. The operational lock serializes app-driven actions.

**Custom targets.** User settings can change which unit and interface are observed and which template and executable are used for unprivileged draft validation. The helper resolves its own fixed system target. A custom setting therefore disables the GUI's privileged controls until the default target is restored.

**Activity versus service journal.** The application records redacted outcomes and errors to a private log. Xray creates separate service logs, which may include network details.

The app records the last known profile applied by the GUI. A change made directly to the system can invalidate that inference. After manual restore, the profile label is cleared.
