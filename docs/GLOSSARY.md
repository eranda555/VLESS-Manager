# Glossary

| Term | Meaning in this project |
| --- | --- |
| Activity log | Private, bounded history of normalized desktop events. |
| ALPN | TLS extension for selecting a protocol such as HTTP/2. |
| Atomic replacement | Same-filesystem rename that replaces a path in one filesystem operation. |
| Backup | Protected previous active Xray configuration. |
| Capability | A specific Linux privilege, such as `CAP_NET_ADMIN` for networking operations. |
| DNS | Maps names to addresses and other records. |
| Fingerprint | Profile setting that chooses a style of TLS handshake in Xray. |
| Flow | Optional VLESS flow mode that Xray validates. |
| Inbound | Where traffic enters Xray, such as the TUN or HTTP inbound. |
| JSON | Text format for the Xray configuration and local app data. |
| Outbound | The route or upstream service Xray uses to forward traffic. |
| PolicyKit | Ubuntu authorization framework used by `pkexec`. |
| Public IP | Visible source address observed by the tested internet service. |
| Private IP | Address used inside a local/private network. |
| Rollback | Restoring the previous active configuration after a failed service start. |
| Route | A rule in the network stack for forwarding an IP destination. |
| SNI | Hostname sent in TLS setup for server selection. |
| systemd | Supervisor used to run and manage Xray as a service. |
| TLS | Transport encryption and server certificate validation. |
| TUN | Operating system interface for IP packets handled by software. |
| uTLS fingerprint | Name of a browser-like TLS handshake behavior supported by Xray. |
| URI | Text expression that identifies a resource or carries a connection profile. |
| UUID | Identifier used here as a VLESS user credential. |
| VLESS | Protocol used between this Xray client and its remote server. |
| Worker | Code running on a background Qt thread for blocking tasks. |
| Xray | The process that loads JSON and implements TUN, TLS, VLESS and routing. |
