# VLESS VPN Manager

A PySide6 desktop application for Ubuntu that manages an existing Xray VLESS TUN setup. It supports VLESS links with **TCP, TLS, and `encryption=none`**. It can import and save server profiles, generate and validate full Xray configurations, control the existing VPN service, and check internet reachability and public IP.

The app uses Python 3, Qt for Python, and Xray's JSON configuration format. The privileged helper uses Ubuntu's PolicyKit authentication and systemd. Configuration validation was exercised with Xray 26.11.9.

## Ubuntu setup

### Verify the existing VPN setup

```bash
cd ~/Desktop/vless-manager
/usr/local/bin/xray version
systemctl cat xray-tun.service
sudo stat -c '%A %U:%G %n' /usr/local/etc/xray/mzvpn-tun.json
```

The app targets `xray-tun.service`, its `xray` service account and group, the `xray0` TUN interface, and `/usr/local/etc/xray/mzvpn-tun.json`. The active file should be readable by the service account and restricted to its trusted owner and group. A typical configuration uses `root:xray` and mode `0640`.

The local `base-tun.json` supplies the HTTP and TUN inbounds and any other local settings for preview and validation. If the local template is absent, make a private copy of your own working configuration.

```bash
if [ ! -e base-tun.json ]; then
    sudo install -m 0600 -o "$(id -un)" -g "$(id -gn)" \
        /usr/local/etc/xray/mzvpn-tun.json "$PWD/base-tun.json"
fi
```

### Create the virtual environment

```bash
sudo apt install python3-venv pkexec iproute2 libxcb-cursor0 libxkbcommon-x11-0
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Reuse the existing `.venv` if it already works.

### Install the privileged helper once

From the project directory, use the following commands to install the reviewed helper and its Python modules in a root-owned directory. Run these commands again after updating the helper or those modules.

```bash
sudo install -d -o root -g root -m 0755 /usr/local/libexec/vless-manager
sudo install -o root -g root -m 0644 profiles.py vpn_system.py xray_config.py \
    /usr/local/libexec/vless-manager/
sudo install -o root -g root -m 0755 vpn_helper.py \
    /usr/local/libexec/vless-manager/vpn_helper.py
```

Ubuntu's desktop authentication agent prompts for authorization when you apply a configuration or change the service state. Import, preview, validation, export, and connection checks run as your regular user. [PolicyKit pkexec manual](https://freedesktop.org/software/polkit/docs/0.105/pkexec.1.html)

### Launch

Install the app-menu entry and icon for your Ubuntu account.

```bash
cd ~/Desktop/vless-manager
.venv/bin/python desktop_integration.py
```

Open **VLESS VPN Manager** from Ubuntu's application menu. If you move the checkout, run the launcher installer again from its new location. To launch directly, use the virtual environment's interpreter.

```bash
cd ~/Desktop/vless-manager
QT_QPA_PLATFORM=xcb .venv/bin/python main.py
```

## Use the app

1. Open **Profiles**, paste a VLESS link, and click **Import Link**. Review the server, port, SNI, transport, fingerprint, ALPN, and import time. Use **Save Profile** to keep it. Reimporting matching settings selects the saved profile. Use **Rename** and **Delete** to manage saved profiles.
2. In **Configuration**, click **Generate Configuration** to preview the full JSON. Click **Validate Configuration** to run Xray's configuration test. **Save JSON** exports the complete configuration with owner-only permissions.
3. After validation succeeds, click **Apply Configuration** and review the confirmation. Choose **Cancel** to test the dialog without applying. To proceed, choose **Yes** and authenticate. The helper verifies the systemd unit, merges into the current system config, then validates the complete candidate as the service user. It keeps a timestamped backup, installs the new file atomically, and verifies a new Xray process. If the restart fails, it restores the backup and stops and starts the service to load the previous file.
4. On **Dashboard**, use **Connect VPN** to start the service with the applied configuration or **Disconnect VPN** to stop it. Choose **Restart VPN** to reload the active configuration. **Check Status** refreshes the service and TUN interface. **Check My IP** also runs a direct HTTPS check and shows the observed public IP. A successful service operation refreshes the connection results automatically. [ipify API](https://www.ipify.org/)
5. Open **Activity** for recent validation, profile, service, and connection results from this and previous sessions.

If the config has no `mzvpn` outbound, the app adds it. When another outbound is the default, it adds a last-priority rule for unmatched traffic from the tagged VPN TUN interface. Existing routing rules take precedence and the outbound order is preserved. Ambiguous TUN tags, custom routing scripts, and catch-all rules that send all selected TUN traffic elsewhere require administrator review before applying. [Xray routing reference](https://xtls.github.io/en/config/routing.html)

When switching endpoints, the TLS certificate is checked against the profile's SNI, or the server address when SNI is absent. Existing endpoint-specific verification settings are preserved when reapplying the same endpoint and TLS name. [Xray TLS reference](https://xtls.github.io/en/config/transports/tls.html)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Unsupported link | Use VLESS with TCP, TLS, `encryption=none`, and certificate verification. Xray checks the fingerprint and flow during validation. |
| Template or JSON error | Verify that `base-tun.json` is a complete UTF-8 JSON file with both HTTP and TUN inbounds. |
| Xray missing or incompatible | Run `/usr/local/bin/xray version` and verify that the binary is executable. |
| Helper missing or authorization denied | Run the helper installation commands and launch from your Ubuntu desktop session so PolicyKit can display its authentication dialog. |
| Service unavailable | Run `systemctl status xray-tun.service` and verify the existing unit, system bus, and configuration path. |
| Active config permissions rejected | Inspect its owner, group, and mode with the setup command. Have the system administrator review access for the `xray` account. |
| Apply failed | Read the app's rollback result. Check recent service messages with `sudo journalctl -u xray-tun.service -n 40 --no-pager`. Review journal output privately because Xray messages may include configuration details. |
| Backup or restore failed | The app identifies a retained backup when available. An administrator can inspect `/usr/local/etc/xray/.vless-manager-backups/` with `sudo ls -l /usr/local/etc/xray/.vless-manager-backups/`. |
| Public IP unavailable | Check **Internet** separately. If internet is reachable, the HTTPS IP lookup may be temporarily unavailable. If both checks fail, check the local network or VPN server and retry. |
| Qt cannot load XCB | Check the desktop session and the XCB packages in the setup commands. Use the supplied virtual environment's interpreter. |

An active systemd service confirms that Xray is running. The HTTPS check verifies reachability from the app, while the public IP helps you check the observed route.

## Security and files

Saved profiles and the bounded `activity.log` are stored in `${XDG_CONFIG_HOME:-$HOME/.config}/vless-manager/` with mode `0600` in a mode-`0700` directory. Saved profiles, the local template, exported JSON, and system backups contain plaintext configuration data. Treat those files as credentials. The dashboard, preview, and app activity hide UUIDs and complete VLESS links. The activity log records whether public IP was retrieved. TLS certificate verification stays enabled.

The helper accepts a fixed set of VLESS fields through standard input. It derives system paths itself and executes only the intended Xray validation and service operations. Backups have timestamped names and are stored in the root-only `/usr/local/etc/xray/.vless-manager-backups/` directory. Review and authorize each apply in the GUI. Imports only create a local draft.

Keep exports outside the repository, especially if you use a custom filename. The default export name, local template, profile files, temporary files, backups, and virtual environment are ignored by Git.

## Project structure

- `main.py` and `theme.py` implement the PySide6 interface.
- `profiles.py` parses VLESS links and enforces the supported profile fields. `profile_store.py` manages local profiles.
- `xray_config.py` merges, validates, previews, and exports Xray JSON.
- `vpn_system.py` handles the systemd and PolicyKit interfaces. `vpn_helper.py` handles privileged operations and rollback. `connection_check.py` checks TUN and internet connectivity.
- `activity.py` manages the private activity history. `desktop_integration.py` installs the per-user menu entry and `vless-manager.png` icon.
- `requirements.txt` lists the GUI dependency. `tests/` contains tests with temporary files and mocked privileged operations.

## Automated tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q *.py tests
```

The suite exercises parsing, profile persistence, the GUI, configuration generation and validation, service controls, backup and restore, and network error handling. It uses synthetic credentials and temporary files. When the Xray binary is available, the suite runs its real test-only mode on synthetic configurations.
