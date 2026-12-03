# Ubuntu installation

## Requirements

- Ubuntu 26.04 Desktop with Universe available for the packaged PySide6 Qt Widgets dependency.
- A working Xray 26.11.9-compatible TUN setup. This project targets `/usr/local/bin/xray`, `xray-tun.service`, `/usr/local/etc/xray/mzvpn-tun.json`, service user and group `xray`, and interface `xray0`.
- An eligible VLESS URI from your VPN provider and an Ubuntu administrator account when authorizing system changes.

The Ubuntu package installs the desktop application, icon, launcher, and helper. The guides are available separately in the repository. Obtain and configure Xray separately. Use your own private template and credentials.

## Install from GitHub

```bash
sudo apt update
sudo apt install git python3
git clone https://github.com/eranda555/VLESS-Manager.git
cd VLESS-Manager
bash install-ubuntu.sh
```

The installer builds a local `.deb` and uses APT for its dependencies. It can copy the existing working config to a user-owned template if the template is absent. Use `bash install-ubuntu.sh --build-only` for a root-free build. Neither path performs a VPN service action. Run the installer as your ordinary desktop user.

Install a copied release file with `sudo apt install ./vless-manager_0.2.1_all.deb` from its containing folder. Launch from **Applications** or run `vless-manager`. Package dependencies handle the Qt binding. A source checkout uses the virtual environment steps in the root README.

## Manual template for a copied package

```bash
config_dir="${XDG_CONFIG_HOME:-$HOME/.config}/vless-manager"
install -d -m 0700 "$config_dir"
if [ ! -e "$config_dir/base-tun.json" ] && [ ! -L "$config_dir/base-tun.json" ]; then
    sudo install -m 0600 -o "$(id -un)" -g "$(id -gn)" \
        /usr/local/etc/xray/mzvpn-tun.json "$config_dir/base-tun.json"
fi
```

For a source run, the template goes beside `main.py`. If an older source launcher has the same application-menu ID, run `vless-manager` to select the packaged app explicitly.

## Verify, update, remove

```bash
dpkg-query -W vless-manager
/usr/local/bin/xray version
systemctl show xray-tun.service -p LoadState -p ActiveState -p User -p Group
```

An update needs a package version greater than the installed version. Build it with `python3 packaging/build_deb.py --version 0.2.2` and install that file with APT. Remove the packaged GUI with `sudo apt remove vless-manager`. The existing Xray service, per-user data, backups, and any manually installed development helper remain separately managed.

Source [Ubuntu archive for PySide6 Qt Widgets](https://packages.ubuntu.com/resolute/python3-pyside6.qtwidgets).
