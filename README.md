# CLVPS Manager

CLVPS Manager targets fresh Ubuntu 24.04 LTS VPS instances and provides a terminal menu branded **PLAN B NET — IS THE DEVELOPER**.

## Public service layout

| Service | Public port | Backend / notes |
|---|---:|---|
| OpenSSH | 22 | Existing OpenSSH service is left unchanged |
| SSH WebSocket | 80 | WebSocket bridge forwards to Dropbear 2019.78 at 127.0.0.1:2222 |
| SSH TLS (Stunnel) | 443 | HAProxy TCP/SNI router sends the configured SSH hostname to Stunnel at 127.0.0.1:2443 |
| VLESS REALITY + Vision | 443 | HAProxy routes the REALITY SNI to Xray at 127.0.0.1:1443 |
| VMess WebSocket | 8081 | Path `/planb-ws`; no TLS on this listener |
| Trojan TLS | 8443 | Optional; requires a valid domain certificate and matching private key |

Port 443 is shared using TCP passthrough and SNI inspection; HAProxy does not terminate TLS. SSH TLS and VLESS REALITY cannot bind the same public socket independently. Port 80 must be free for the direct WebSocket bridge; it cannot independently share a listener with Nginx or another HTTP server.

## Installation and setup

The bootstrap installer supports Ubuntu 24.04 only. It installs the manager, helper tools, Dropbear build dependencies, and the periodic protocol-account expiry timer. It does not silently expose or start every protocol. After installation, run `clvps` and configure services from the menu in this order:

1. Build/install Dropbear 2019.78 (menu option 8).
2. Install/configure Xray for VLESS REALITY and VMess WebSocket (option 5).
3. Configure SSH WebSocket on port 80 (option 7).
4. Configure SSH TLS shared port 443 (option 9), supplying a DNS hostname and its valid certificate/key.
5. Configure Trojan TLS on port 8443 (option 6) only if needed.

Allow the corresponding ports in both UFW (if active) and the VPS provider firewall. Keep OpenSSH port 22 available. Port 80 must be free; if Nginx or another web server is already bound there, the WebSocket service cannot bind directly. Do not run experimental versions on a production VPS.

## Account management

The menu supports SSH account create/delete/renew/list and VLESS, VMess, and Trojan account create/delete/renew/list. Protocol account expiry is processed by a systemd timer every five minutes. Protocol account database writes are serialized and rollback-protected around Xray config activation.

Customer accounts start with **unlimited simultaneous connections per customer**. This does not remove server-wide service safeguards or the finite capacity of the VPS.

## Validation status

GitHub Actions currently pass shell syntax, Python compilation, protocol-account regression tests (including rollback cases), and the Dropbear 2019.78 PAM build. These checks do not prove live service startup, end-to-end authentication, client interoperability, firewall behavior, or routing on a real VPS. A clean Ubuntu 24.04 end-to-end installation and connectivity test is still required before production use.

## Files

- `setup.sh` — one-command bootstrap.
- `install.sh` — manager installation.
- `clvps.sh` — terminal menu.
- `clvpsctl.py` — Xray configuration, account lifecycle, WebSocket bridge, and client helper.
- `dropbear.sh` — Dropbear 2019.78 build and localhost service.
- `ws.sh` — SSH WebSocket service.
- `tls.sh` — Stunnel and HAProxy shared TCP 443 setup.
- `xray.sh` — Xray and optional Trojan setup.
- `ssh_accounts.sh` — Linux SSH account operations.
- `core.sh` — shared helpers.
- `clvps-client` — client information helper.
- `syntax-check.sh` and `tests/` — local validation.

