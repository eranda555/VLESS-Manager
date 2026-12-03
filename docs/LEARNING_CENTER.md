# Learning Center

Use the modules in order the first time. Commands marked as observations only read information. The link and network addresses in the examples are synthetic.

## 1. VPN fundamentals

A Virtual Private Network gives a computer a path to a network through another connection. People use VPNs to reach a private company network, connect sites, or send selected traffic through a different network exit. The **client** runs on the device. The **server** accepts the client and forwards traffic according to its configuration.

**Tunnelling** carries one stream of traffic inside another connection. On Linux, a **TUN interface** is a virtual network interface that hands IP packets to software. Here that software is Xray. Linux routes eligible packets to `xray0`, and Xray sends them to the configured server using VLESS over TLS. TLS encrypts the transport and checks the server's certificate.

| Term | Example |
| --- | --- |
| Private IP | A laptop can use `192.168.1.24` on its home network. |
| Public IP | A public website sees a globally reachable source address from the connection. |
| Default route | Linux uses the default route when no more specific route matches. |
| TUN interface | `xray0` carries IP packets between Linux and Xray. |

A public IP check shows the address observed by one HTTPS provider at that moment. Split routing can send other destinations through other paths. Internet reachability and a running systemd service are separate observations.

**Try it.** In Dashboard, click **Check Status** and compare **VPN service** with **TUN interface**. Then click **Check My IP** and identify the two new observations. You can do this while leaving your connection as it is.

## 2. VLESS protocol

VLESS lets an Xray client authenticate to and transfer traffic through a compatible server. A share URI describes how to reach that server. Each option belongs to a layer.

```text
vless://00000000-0000-4000-8000-000000000001@vpn.example.test:443?type=tcp&security=tls&encryption=none&sni=cert.example.test&fp=chrome&alpn=h2%2Chttp%2F1.1#Lab%20Profile
```

| Component | How to read it |
| --- | --- |
| `vless://` | The scheme identifying the profile type. |
| UUID before `@` | The user's credential on the remote server. The example above is fake. |
| `vpn.example.test:443` | The address and TCP port Xray dials. |
| `type=tcp` | TCP is the transport with an ordered, reliable byte stream. Xray calls its corresponding transport RAW. |
| `security=tls` | TLS protects the connection and verifies the remote certificate. |
| `encryption=none` | VLESS-level encryption is disabled for this profile. TLS still protects the transport. |
| `sni=cert.example.test` | Server Name Indication gives the server a hostname during TLS setup and helps choose the certificate. |
| `fp=chrome` | The requested style of TLS client handshake. |
| `alpn=h2%2Chttp%2F1.1` | ALPN, or Application-Layer Protocol Negotiation, proposes `h2` and `http/1.1` during TLS setup. |
| `#Lab%20Profile` | A URL-encoded label. The app displays **Lab Profile**. |

The app also accepts a supported `flow` option. Xray validates the fingerprint and flow. WebSocket, gRPC, XHTTP, REALITY, alternate VLESS encryption formats, and unrecognized parameters are outside the supported importer. Use the provider's compatible link format and keep the credential private.

**Try it.** Import the synthetic link to inspect the parsed server, TLS SNI, and ALPN. Add `&unknown=1` before the fragment and see the validation error. The fake server is useful for parsing practice and local Xray validation.

Sources [Project X VLESS](https://xtls.github.io/en/config/outbounds/vless.html), [Project X TLS](https://xtls.github.io/en/config/transports/tls.html), and [Project X RAW](https://xtls.github.io/en/config/transports/raw.html).

## 3. Xray architecture

Xray Core is the process that receives and sends VPN traffic. The desktop GUI manages profiles, writes configuration, and observes status. It delegates packet handling to Xray.

```text
Traffic path
Browser --> Linux routing --> xray0 --> Xray TUN inbound
        --> Xray routing --> mzvpn outbound --> TLS --> VPN server

Control path
Desktop GUI --> validated profile --> PolicyKit helper --> systemd
            --> Xray reads the active JSON --> Dashboard observes state
```

An **inbound** accepts traffic into Xray. This project preserves both the existing HTTP inbound and the TUN inbound. An **outbound** chooses the next hop. The VPN outbound has the tag `mzvpn`. **Routing** applies matching rules and can send different destinations to different outbounds. When another outbound is first, the app can add a fallback scoped to the managed TUN inbound. Existing routing rules retain their precedence. **DNS** translates names to addresses in the systems involved. The application preserves the existing DNS configuration.

The local template is a complete JSON document. For previews the app merges the profile into that template. For a real apply, the helper merges it into the current active system configuration. Xray tests the staged file before installation. Endpoint-specific TLS verification settings can be preserved when the host, port, and TLS name match. A changed endpoint uses its new TLS name.

**Try it.** Generate a preview and locate `inbounds`, `outbounds`, and `streamSettings`. Validate the preview. Xray validation confirms it can load the file in test mode. An actual connection test verifies reachability afterward.

Sources [Project X routing](https://xtls.github.io/en/config/routing.html) and [Project X TUN](https://xtls.github.io/en/config/inbounds/tun.html).

## 4. Linux networking

A network interface is a Linux object that sends or receives traffic. Physical Wi-Fi and Ethernet interfaces connect to a network. TUN gives a userspace process an IP-level connection to the network stack. A device can have several addresses. A route matches a destination prefix, then identifies an interface and sometimes a next-hop gateway. Within comparable routes, metrics help choose the preferred route. **DNS resolution** obtains addresses for names such as `example.org`.

| Read-only command | What to look for |
| --- | --- |
| `ip -brief link` | Interface names and link state. |
| `ip -brief address` | Assigned IPv4 and IPv6 addresses. |
| `ip -j link show dev xray0` | Machine-readable interface fields and flags. |
| `ip route show` | IPv4 routes, gateways, and metrics. |
| `ip route get 1.1.1.1` | The route the kernel would select for that IPv4 destination. |
| `resolvectl query example.org` | A name lookup on a host using systemd-resolved. |
| `systemctl is-active xray-tun.service` | The unit's activity state. |
| `journalctl -u xray-tun.service -n 30 --no-pager` | Recent service diagnostics. Review them privately. |

**systemd** supervises the Xray process and handles start, stop, and restart requests. The service runs as the `xray` account. Linux **capabilities** let a process receive specific privileges. `CAP_NET_ADMIN` covers network administration tasks such as creating devices or configuring routes. The trusted unit grants the networking permissions to Xray. PolicyKit authorizes service and configuration changes while the desktop GUI keeps regular user permissions.

**Try it.** Run `ip route show` and label the default gateway, device and metric. Compare the output with the Dashboard observation. Avoid changing routes or stopping services while practising.

Source [Linux kernel TUN/TAP documentation](https://kernel.org/doc/html/latest/networking/tuntap.html).

## 5. Python in this codebase

Trace one button click first. `button()` in `main.py` connects the Qt `clicked` signal to a Python callable. The handler constructs a task with `partial`, starts a `TaskThread`, and returns to the Qt event loop. When the thread emits `finished`, the GUI reads its result and updates widgets. The GUI feels asynchronous because I/O runs off the UI thread. The code uses Qt threads for this workflow.

| Concept | Where to read it |
| --- | --- |
| Variables, dictionaries, lists | `profiles.parse_link()` builds a profile dictionary. `xray_config.merge_config()` traverses a list of outbounds. |
| Functions, classes and objects | `parse_link()` performs a single conversion. `ProfileStore` represents a store. The `VlessManager` object owns the widgets and worker. |
| Dataclasses and hints | `connection_check.Connection` groups measurements. `settings.AppSettings` groups user preferences. |
| Imports, modules and packages | `main.py` imports project modules and the external PySide6 package. |
| JSON and files | `parse_config()` calls `json.loads()` for validated input. `export_config()` serializes with `json.dumps()` and replaces the output atomically. |
| Context managers | `with` closes files and releases an advisory lock even if a profile edit raises. |
| Subprocesses | `vpn_system.systemctl()` runs an explicit argument list with a timeout. Xray validation also uses a subprocess. |
| HTTP | `connection_check.probe_network()` uses `urllib.request` for HTTPS probes and disables environment proxy discovery. |
| Exceptions | `ProfileError`, `ConfigurationError` and `OperationError` carry human-readable messages into the GUI. |
| Logging and unit tests | `ActivityLog` records redacted app events. The test suite uses `unittest` to check output and mock external operations. |

**Try it.** Find `TaskThread.run()` and `VlessManager.task_finished()`. Write down which method may take seconds and which method touches widgets. Extend one parser test with a new malformed URI and keep its error message credential-free.

See [Python standard library](https://docs.python.org/3/library/) and [Qt for Python](https://doc.qt.io/qtforpython-6/).

## 6. Libraries and dependencies

| Library | Source | Important examples used in this project |
| --- | --- | --- |
| PySide6 | Installed package | `QApplication`, `QMainWindow`, `QThread`, `Signal`, and QtTest provide UI and GUI tests. |
| json | Standard library | `loads()` validates data syntax. `dumps()` serializes profiles, settings and configurations. |
| subprocess | Standard library | `run()` executes Xray, systemctl, ip, and pkexec. |
| ipaddress | Standard library | `ip_address()` canonicalizes literal addresses and validates public-IP responses. |
| urllib | Standard library | `urlsplit()`, `parse_qs()`, and `urlencode()` handle share links. `build_opener()` produces the HTTPS client. |
| dataclasses | Standard library | `dataclass`, `replace()`, and `asdict()` describe and persist state. |
| datetime | Standard library | `now()` dates activity and backups. `fromisoformat()` reads saved import dates. |
| pathlib | Standard library | `Path` models user settings, configuration, and backup paths. |
| fcntl, os, pathlib and tempfile | Standard library | File locks, ownership checks, private staging, and atomic replacement protect local data. |
| unittest | Standard library | `TestCase`, `Mock`, and `patch()` implement the automated suite. |
| threading | Standard library, tests | `Event` holds a test task open while Qt proves its event loop is still responsive. |

The activity store is a small project class in `activity.py`. Tests use `unittest`. The separate PDF generator uses ReportLab and is outside the application runtime. See the Libraries and Functions guide for the supporting standard-library modules and package tools.

**Try it.** Open `connection_check.py`. Follow the imports for `ProxyHandler`, `ip_address`, and `TimeoutExpired`, then locate the line where each is used.

## 7. Automation workflow

1. Click **Connect VPN**. Qt delivers the click to `run_service_action("start")`.
2. The GUI verifies that the trusted system target is selected and gives the work to `TaskThread`.
3. `request_operation()` invokes the root-installed helper with the allowlisted action. PolicyKit can ask you to authenticate.
4. The helper validates the action and holds a lock while calling `systemctl start` for the fixed unit.
5. systemd starts Xray with its configured JSON and network capabilities. Xray establishes the TUN interface and configured routes.
6. The worker reads service status and interface flags, then tries HTTPS and IP checks.
7. Qt delivers the result to the GUI, which updates the Dashboard and records a redacted outcome.

Apply adds a validate, backup, and atomic-install transaction before the restart. Restore chooses a managed backup identifier and goes through validation and backup again. Settings overrides let you observe a custom target and draft an alternative configuration. The helper continues to operate only on its trusted target.

**Try it.** Read the tests for a failed restart and describe the order of file writes and service requests. Run just the helper tests on temporary files before changing any system service.

## 8. Security

A desktop GUI accepts input from files, clipboard, and dialogs. Running it with regular user permissions limits what a bug in those paths can change. A separate root-installed **privileged helper** performs the few system operations that need authority. It accepts fixed actions, validated settings or a managed backup ID, and uses known system paths.

A shell interprets special characters as commands or operators. This project uses argument lists with subprocesses. A VLESS UUID is a credential. The helper receives it on standard input, and the GUI redacts secrets from the preview and activity. Exported links and full JSON contain credentials. Private user files use mode `0600`; app settings live under a mode-`0700` directory. Root-only backups hold previous configurations.

The helper validates the candidate as the service account, stages it with protected permissions, backs up the previous file, and replaces it atomically. A failed restart triggers rollback. Administrator confirmation remains necessary for a live restore or service change.

**Try it.** Open the Security Guide and explain why a syntactically valid JSON file still needs Xray validation. Then find the backup ID allowlist in `vpn_system.py` and the no-symlink open in `vpn_helper.py`.

Source [PolicyKit pkexec reference](https://www.freedesktop.org/software/polkit/docs/latest/pkexec.1.html).

## 9. Testing and debugging

A **unit test** checks small behavior such as URI parsing. An **integration test** combines components, such as the configuration builder and the installed Xray binary in test mode. A **GUI test** clicks controls and checks visible state with Qt in offscreen mode. A **mock** supplies a controlled response for a dependency such as systemd. Coverage describes the code exercised by tests. A **regression test** captures a specific failure so it can be detected later.

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

Use the first failure and its traceback as a starting point. For a live connection issue, first read the app outcome, then compare the systemd status and interface. If internet is reachable while the IP provider fails, use the provider detail shown by the app. For a DNS error, use a local resolver command to verify name resolution. Read service logs privately, because Xray diagnostics can contain network or configuration details.

**Roadmap.**

1. Parse the synthetic profile and find its fields in `profiles.py`.
2. Save and load a profile with a temporary directory.
3. Follow the Qt worker from one button click to the Dashboard.
4. Draw the two paths in the Xray architecture module from memory.
5. Run and extend one mocked rollback test.
6. Build a package and inspect its file list before trying it on another Ubuntu desktop.
