# VLESS VPN Manager

A PySide6 desktop application for Ubuntu that manages an existing Xray VLESS TUN setup. It supports VLESS links with **TCP, TLS, and `encryption=none`**. Import and edit profiles, validate and restore configurations, manage the service, and check internet reachability.

The app uses Python 3, Qt for Python, and Xray's JSON configuration format. The privileged helper uses Ubuntu's PolicyKit authentication and systemd. Configuration validation was exercised with Xray 26.11.9.

## Quick start from GitHub

### 1. Check the requirements

- Ubuntu 26.04 LTS with the Universe repository enabled. APT installs PySide6 and the other desktop dependencies. [Ubuntu PySide6 Qt Widgets package](https://packages.ubuntu.com/resolute/python3-pyside6.qtwidgets)
- A working Xray TUN setup with `/usr/local/bin/xray`, `xray-tun.service` running as `xray:xray`, and `/usr/local/etc/xray/mzvpn-tun.json` containing HTTP and TUN inbounds. The app checks the `xray0` interface.
- Your own VLESS link using TCP, TLS, and `encryption=none`, plus administrator access for package installation and VPN control.

The package installs the desktop app and its privileged helper. Set up Xray separately if your computer does not already have the service above. [Xray TUN configuration reference](https://xtls.github.io/en/config/inbounds/tun.html)

To verify an existing installation, check that Xray prints its version and systemd shows the unit as loaded with user and group `xray`.

```bash
/usr/local/bin/xray version
systemctl show xray-tun.service -p LoadState -p User -p Group
```

### 2. Clone, build, and install

Run these commands from your regular Ubuntu account.

```bash
sudo apt update
sudo apt install git python3
git clone https://github.com/eranda555/VLESS-Manager.git
cd VLESS-Manager
bash install-ubuntu.sh
```

Use `bash install-ubuntu.sh --build-only` to create the package without installing it. If someone gave you the built `.deb`, open a terminal in the directory containing the file and run `sudo apt install ./vless-manager_0.2.1_all.deb`. A package install includes the app-menu entry and helper.

### 3. Create your private configuration template

The installer can copy the working template when it is missing. If you installed a copied package directly, run this once per Ubuntu account to enable **Generate Configuration** and **Validate Configuration**.

```bash
config_dir="${XDG_CONFIG_HOME:-$HOME/.config}/vless-manager"
install -d -m 0700 "$config_dir"
if [ ! -e "$config_dir/base-tun.json" ]; then
    sudo install -m 0600 -o "$(id -un)" -g "$(id -gn)" \
        /usr/local/etc/xray/mzvpn-tun.json "$config_dir/base-tun.json"
fi
```

### 4. Launch the app

Open **VLESS VPN Manager** from the Ubuntu application menu, or run `vless-manager` as your regular user. The terminal command opens the packaged version even if you previously created a per-user launcher for a source checkout.

## Use the app

1. Open **Profiles**, paste a VLESS link, and click **Import Link**. Review the server, port, SNI, transport, fingerprint, ALPN, and import time. Use **Save Profile** to keep it. Reimporting matching settings selects the saved profile. Use **Rename** and **Delete** to manage saved profiles.
2. In **Configuration**, click **Generate Configuration** to preview the full JSON. Click **Validate Configuration** to run Xray's configuration test. **Save JSON** exports the complete configuration with owner-only permissions.
3. After validation succeeds, click **Apply Configuration**, review the confirmation, and approve the Ubuntu authentication prompt. This applies the selected profile and starts or restarts Xray. The helper verifies the unit, validates the complete system configuration, keeps a timestamped backup, and restores the previous configuration if the restart fails.
4. On **Dashboard**, use **Check Status** to verify the service and TUN interface, then **Check My IP** to check internet reachability over HTTPS and see the observed public IP. **Disconnect VPN** stops the service. **Connect VPN** starts it again with the last configuration you applied. [ipify API](https://www.ipify.org/)
5. Use **Load Backups** in Configuration to view the managed backup history, then select and confirm a backup to restore it. Open **Activity** for recent results and **Clear Activity** to clear the app log.
6. Use **Settings** to adjust the diagnostic target, timeout, refresh interval, theme and launch status check. Privileged operations use the fixed installed target.

If the config has no `mzvpn` outbound, the app adds it. When another outbound is the default, it adds a last-priority rule for unmatched traffic from the tagged VPN TUN interface. Existing routing rules take precedence and the outbound order is preserved. Ambiguous TUN tags, custom routing scripts, and catch-all rules that send all selected TUN traffic elsewhere require administrator review before applying. [Xray routing reference](https://xtls.github.io/en/config/routing.html)

When switching endpoints, the TLS certificate is checked against the profile's SNI, or the server address when SNI is absent. Existing endpoint-specific verification settings are preserved when reapplying the same endpoint and TLS name. [Xray TLS reference](https://xtls.github.io/en/config/transports/tls.html)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| APT says the local `.deb` is unsupported | Open a terminal in the checkout and use the absolute path from the install step. A root login shell starts in root's home directory, where the relative `./dist/` path points somewhere else. |
| APT cannot find `python3-pyside6.qtwidgets` | Check that you are on Ubuntu 26.04 LTS, enable Universe in Software & Updates, then run `sudo apt update`. |
| Unsupported link | Use VLESS with TCP, TLS, `encryption=none`, and certificate verification. Xray checks the fingerprint and flow during validation. |
| Template or JSON error | For the installed app, follow the private template step above. For source mode, put `base-tun.json` in the clone. The template needs both HTTP and TUN inbounds. |
| Xray missing or incompatible | Run `/usr/local/bin/xray version` and verify that the binary is executable. |
| Helper missing or authorization denied | Launch `vless-manager` from your desktop session so Ubuntu can show the authentication dialog. The `.deb` installs the helper. Install it separately if you run from source. |
| Service unavailable | Run `systemctl status xray-tun.service` and verify the existing unit, system bus, and configuration path. |
| Active config permissions rejected | Inspect its owner, group, and mode with the setup command. Have the system administrator review access for the `xray` account. |
| Apply failed | Read the app's rollback result. Check recent service messages with `sudo journalctl -u xray-tun.service -n 40 --no-pager`. Review journal output privately because Xray messages may include configuration details. |
| Backup or restore failed | The app identifies a retained backup when available. An administrator can inspect `/usr/local/etc/xray/.vless-manager-backups/` with `sudo ls -l /usr/local/etc/xray/.vless-manager-backups/`. |
| Public IP unavailable | Check **Internet** separately. If internet is reachable, the HTTPS IP lookup may be temporarily unavailable. If both checks fail, check the local network or VPN server and retry. |
| Qt cannot load XCB | Launch from a signed-in Ubuntu desktop session. For source mode, install the XCB packages and use the virtual environment's interpreter. |

An active systemd service confirms that Xray is running. The HTTPS check verifies reachability from the app, while the public IP helps you check the observed route.

## Update or remove the app

To build and install an update from the existing clone, pull the latest source and choose a package version higher than the one installed.

```bash
git pull
python3 packaging/build_deb.py --version 0.2.2
sudo apt install "$PWD/dist/vless-manager_0.2.2_all.deb"
```

To remove the desktop app and its packaged helper, run `sudo apt remove vless-manager`. Xray and the private data stored by your Ubuntu account are managed separately.

## Documentation and learning

The Markdown guides and PDF are available separately in the repository's `docs/` directory.

- [Documentation index](docs/README.md)
- [Installation](docs/INSTALLATION_GUIDE.md) and [usage](docs/USER_GUIDE.md)
- [Technical lessons and exercises](docs/LEARNING_CENTER.md)
- [Complete technical guide PDF](docs/VLESS_VPN_MANAGER_COMPLETE_GUIDE.pdf)

## Security and files

Saved profiles and the bounded `activity.log` are stored in `${XDG_CONFIG_HOME:-$HOME/.config}/vless-manager/` with mode `0600` in a mode-`0700` directory. Saved profiles, the local template, exported JSON, and system backups contain plaintext configuration data. Treat those files as credentials. The dashboard, preview, and app activity hide UUIDs and complete VLESS links. The activity log records whether public IP was retrieved. TLS certificate verification stays enabled.

The helper accepts a fixed set of VLESS fields through standard input. It derives system paths itself and executes only the intended Xray validation and service operations. Backups have timestamped names and are stored in the root-only `/usr/local/etc/xray/.vless-manager-backups/` directory. Review and authorize each apply in the GUI. Imports only create a local draft.

Keep exports outside the repository, especially if you use a custom filename. The default export name, local template, profile files, temporary files, backups, and virtual environment are ignored by Git.

## Run from the source checkout

Use this option for development. Run the commands from your cloned `VLESS-Manager` directory.

### Verify the existing VPN setup

```bash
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
.venv/bin/python desktop_integration.py
```

Open **VLESS VPN Manager** from Ubuntu's application menu. If you move the checkout, run the launcher installer again from its new location. You can also launch from the cloned repository with the virtual environment's interpreter.

```bash
.venv/bin/python main.py
```

## Project structure

- `main.py` and `theme.py` implement the PySide6 interface.
- `profiles.py` parses VLESS links and enforces the supported profile fields. `profile_store.py` manages local profiles.
- `xray_config.py` merges, validates, previews, and exports Xray JSON.
- `vpn_system.py` handles the systemd and PolicyKit interfaces. `vpn_helper.py` handles privileged operations and rollback. `connection_check.py` checks TUN and internet connectivity.
- `activity.py` manages the private activity history. `desktop_integration.py` installs the per-user menu entry and `vless-manager.png` icon.
- `requirements.txt` lists the GUI dependency. `tests/` contains tests with temporary files and mocked privileged operations.
- `packaging/build_deb.py` builds the Ubuntu application package from an explicit list of application files.

## Automated tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q *.py tests
```

The suite exercises parsing, profile persistence, the GUI, configuration generation and validation, service controls, backup and restore, and network error handling. It uses synthetic credentials and temporary files. When the Xray binary is available, the suite runs its real test-only mode on synthetic configurations.
