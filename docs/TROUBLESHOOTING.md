# Troubleshooting

Treat each observation as evidence about one layer. The Activity page is the first place to look for a recent application error.

| Symptom | Check | Action |
| --- | --- | --- |
| Import rejected | Scheme, UUID, port, type, security and query options | Obtain a supported TCP/TLS profile. Keep the full URI private. |
| Generate says the template is missing | Packaged template lives in the user's config directory | Follow the installation guide for a private copy of your working template. |
| Xray returns a validation error | The config preview and the activity summary | Correct the profile option or have the administrator review its template. |
| Apply says owner or permissions are restricted | `sudo stat -c '%a %U:%G' /usr/local/etc/xray/mzvpn-tun.json` | Review access for service user `xray`. A typical file is `root:xray` at `0640`. |
| Helper unavailable | Which launcher started the app and whether the package is current | Use `vless-manager` for the packaged build and upgrade the package if needed. |
| Authorization canceled or denied | Ubuntu desktop authentication agent and administrator access | Reopen from your desktop session and authorize the intended action. |
| Systemd unit unavailable | `systemctl show xray-tun.service -p LoadState -p User -p Group` | Check the unit name and account in your Xray installation. |
| Unit active, interface absent | `ip -j link show dev xray0` | Inspect the TUN name, capability and Xray startup errors. |
| DNS failure | `resolvectl query example.org` | Investigate the resolver and its network path. |
| Internet reachable, IP unavailable | The public IP provider detail in Dashboard | Retry the IP lookup when the provider is available. |
| Restore controls are disabled | Review the Settings target and load backup history | Use the built-in target and select a managed backup after authorization. |
| Package cannot be found | Current shell directory and filename | Pass the absolute path of the built package to APT. |

For recent Xray service diagnostics use `journalctl -u xray-tun.service -n 40 --no-pager`. Administrator access may be required for the journal. Review output privately before sharing it. For a rollback failure, retain the reported backup and consult the Xray administrator before making another live change.
