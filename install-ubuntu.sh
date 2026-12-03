#!/usr/bin/env bash
set -euo pipefail

if [[ $# -gt 1 || ( $# -eq 1 && $1 != --build-only ) ]]; then
    printf 'Usage: bash install-ubuntu.sh [--build-only]\n' >&2
    exit 2
fi

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ ${1:-} != --build-only && $(id -u) -eq 0 ]]; then
    printf 'Run this installer as your Ubuntu desktop user. It will call sudo when needed.\n' >&2
    exit 1
fi

package=$(python3 "$project_dir/packaging/build_deb.py")
printf 'Package built at %s\n' "$package"
if [[ ${1:-} == --build-only ]]; then
    exit 0
fi

printf 'APT will install the desktop application and its helper. Existing Xray services are managed separately.\n'
sudo apt install "$package"

default_config=/usr/local/etc/xray/mzvpn-tun.json
if [[ ${XDG_CONFIG_HOME:-} == /* ]]; then
    user_config="$XDG_CONFIG_HOME/vless-manager"
else
    user_config="$HOME/.config/vless-manager"
fi
if [[ ! -e "$user_config/base-tun.json" && ! -L "$user_config/base-tun.json" ]]; then
    if sudo test -f "$default_config"; then
        printf 'Making a private template copy for your Ubuntu account.\n'
        install -d -m 0700 "$user_config"
        sudo install -m 0600 -o "$(id -un)" -g "$(id -gn)" \
            "$default_config" "$user_config/base-tun.json"
    else
        printf 'The Xray template still needs setup. Follow docs/INSTALLATION_GUIDE.md.\n'
    fi
fi
printf 'Open VLESS VPN Manager from Applications or run vless-manager as your regular user.\n'
