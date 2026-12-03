# User guide

## Find your way around

| Area | Purpose |
| --- | --- |
| Dashboard | Service, last applied profile, TUN state, HTTPS reachability and public IP |
| Profiles | Paste or import a file, edit fields, rename, duplicate, export or delete |
| Configuration | Generate, validate, save JSON, apply, list backups and restore |
| Activity | Local redacted events and application log clearing |
| Settings | Diagnostic target, timeout, refresh interval, theme and startup status check |

The [technical lessons](LEARNING_CENTER.md) and [PDF guide](VLESS_VPN_MANAGER_COMPLETE_GUIDE.pdf) are available in the separate documentation directory.

## Import and manage profiles

Open **Profiles** and paste a VLESS share link. Use **Import Link**, or choose **Import File** for a UTF-8 text file containing one link. Review the server details and click **Save Profile**. Supported links use TCP, TLS and `encryption=none`. The importer reports unrecognized parameters and rejects unsupported transport or security options.

Select a profile and choose **Edit Profile** to change the name, server, port, TLS fields or flow. Leave the UUID field blank to retain the saved value. **Rename** edits only the label. **Duplicate Profile** intentionally copies a saved profile into a new entry that can be edited independently. **Export Profile** writes a complete portable share link to a mode-`0600` text file. Treat every export as a credential.

## Validate and apply

Select the profile and open **Configuration**. **Generate Configuration** builds a preview with secrets hidden. **Validate Configuration** runs Xray test mode and also shows the draft. **Save JSON** writes the full JSON, including credentials, with private permissions.

After validation, select **Apply Configuration** and approve the Ubuntu authentication prompt. The helper merges the selected profile into the active Xray configuration, validates the complete candidate and saves the previous configuration before restarting Xray. The Dashboard records the last profile successfully applied by this app. Changes made outside it can leave that label out of date.

Use **Check Status** for local status or **Check My IP** for HTTPS reachability and the observed public IP. A running service is evidence about the process; the independent checks describe the interface and the tested traffic path. **Connect VPN** starts the last applied system configuration. Select another profile and use **Apply Configuration** to switch servers.

## Backups and activity

Choose **Load Backups** and authenticate to list up to 100 managed backups. Select one and choose **Restore Backup**. The confirmation names the backup. The helper validates it first, saves the current config, and restarts Xray if installation succeeds. A restore can briefly interrupt internet connectivity. Your historical backups remain available. The app clears its last-applied profile label when a backup replaces the config because it does not infer a profile from private backup bytes.

Use **Clear Activity** to clear the app's log after confirmation. Systemd journals and configuration backups are managed separately. In Settings, a custom target enables diagnostic status and draft operations. Restore, Apply, and systemd controls become available again once the built-in system target is selected.
