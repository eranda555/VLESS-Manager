# Linux networking guide

## Follow a packet

```text
Application -> route selection -> xray0 -> Xray inbound
            -> Xray routing -> mzvpn -> encrypted TLS session
            -> remote Xray -> destination
```

On Linux, the kernel chooses a route according to policies, prefix length and, where relevant, metric. Xray can add routes for networks assigned to its TUN interface. The existing configuration controls which traffic toward the remote server uses a physical interface. The app preserves this environment-specific setup during a profile switch.

## Diagnose one layer at a time

| Layer | Read-only check | How to interpret it |
| --- | --- | --- |
| Process | `systemctl is-active xray-tun.service` | An active service has started. |
| Interface | `ip -j link show dev xray0` | Check existence and flags. An administrative UP flag is separate from link state. |
| Address | `ip -brief address` | Compare IPv4 and IPv6 addresses assigned to each device. |
| Route | `ip route get 1.1.1.1` | Observe the selected path for this IPv4 destination. |
| DNS | `resolvectl query example.org` | Observe a name lookup where systemd-resolved is in use. |
| HTTPS/IP | **Check My IP** | Check direct HTTPS reachability and retrieve the visible source address. |

The app uses `ip -j link` and falls back to the Linux sysfs device information when needed. It uses a direct HTTPS IP lookup, then a second HTTPS endpoint when appropriate. It supplies a socket timeout per request. The system resolver's own timeout policy also applies. The UI thread stays free while the worker waits.

Public IP results describe the route to the lookup provider. With split routing, other destinations can follow different routes. A DNS failure, power-saving interface, Xray error and IP provider outage can all produce different local observations.

## Exercises

1. List your interfaces and identify the physical and virtual ones.
2. Compare the route for a local LAN address with a public address.
3. Compare service status, TUN status, and HTTPS status from the same instant.
4. In a test VM, reproduce a harmless DNS lookup failure and read the diagnostic before changing any routing.

Source [Linux kernel TUN/TAP](https://kernel.org/doc/html/latest/networking/tuntap.html).
