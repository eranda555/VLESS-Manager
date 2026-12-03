# Automation workflows

## Start and observe

```text
Button -> Qt handler -> TaskThread -> pkexec -> privileged helper
       -> systemctl -> Xray reads its JSON -> TUN and routes
       -> local status + direct HTTPS -> Dashboard and Activity
```

Qt emits the button signal. The GUI creates a task with a fixed action and shows progress while the worker runs. PolicyKit handles administrator authentication. Cancellation or denial comes back as an application error. The helper locks the operation so another app-driven write or service action cannot overlap it. After a successful service action, the worker reads systemd, verifies the configured interface, checks internet reachability and resolves the public IP when possible.

## Apply and restore

```text
Review draft -> confirmation -> validate candidate as xray
             -> compare current config -> preserve current config
             -> atomic replace -> restart and verify
             -> on failure, restore previous bytes -> stop -> start
```

For Apply, the GUI validates the local draft first and asks for approval. The helper builds the real candidate from the active system configuration and validates that candidate. For Restore, the GUI asks the helper for a validated backup name, then requests one chosen name after explicit confirmation. The helper reads that file in the protected backup directory and validates it as a complete config.

The installation stage lives on the same filesystem as the active config so replacement can be atomic. The existing config keeps its ownership and permissions. A failed restart triggers rollback and a fresh start of the previous config. If rollback also fails, the UI reports that failure and names the retained backup when available.

## Automatic observations

Settings can enable an initial local status check and periodic local refresh. These observations use no privileged action. User-initiated HTTPS checks run in the same background workflow. The app uses native systemd and Linux networking; it creates no duplicate service.
