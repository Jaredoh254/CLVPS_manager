# CLVPS Manager

CLVPS Manager targets fresh Ubuntu 24.04 LTS VPS instances and provides a terminal menu branded **PLAN B NET — IS THE DEVELOPER**.

## Public service layout

| Service | Public port | Backend / notes |
|---|---:|---|
| OpenSSH | 22 | Existing OpenSSH service is left unchanged |
| SSH WebSocket | 80 | WebSocket bridge forwards to Dropbear 2019.78 at 127.0.0.1:2222 |
| SSH TLS (Stunnel) | 443 | HAProxy sends any TLS SNI except the reserved VLESS REALITY SNI to Stunnel at 127.0.0.1:2443 |
| VLESS REALITY + Vision | 443 | HAProxy routes the REALITY SNI to Xray at 127.0.0.1:1443 |
| VMess WebSocket | 8081 | Path `/planb-ws`; no TLS on this listener |
| Trojan TLS | 8443 | Optional; requires a valid domain certificate and matching private key |

Port 443 is shared using TCP passthrough and SNI inspection; HAProxy does not terminate TLS. The reserved VLESS REALITY SNI is `www.microsoft.com`; every other SNI (including no SNI) is routed to SSH TLS. A client that verifies the server certificate must still use an SNI covered by the installed certificate. SSH TLS and VLESS REALITY cannot bind the same public socket independently. If port 80 is free, the WebSocket bridge binds directly to it. If Nginx already owns port 80, CLVPS can instead bind the bridge to 127.0.0.1:7080 and generate an Nginx reverse-proxy snippet for the `/clvps-ws` path. The snippet is not inserted into or reloaded with existing site configuration automatically.

## Installation and setup

The bootstrap installer supports Ubuntu 24.04 only. It installs the manager, helper tools, Dropbear build dependencies, and the periodic protocol-account expiry timer. It does not silently expose or start every protocol. After installation, run `clvps` and configure services from the menu in this order:

1. Build/install Dropbear 2019.78 (menu option 8).
2. Install/configure Xray for VLESS REALITY and VMess WebSocket (option 5).
3. Configure SSH WebSocket on port 80 (option 7).
4. Configure SSH TLS shared port 443 (option 9), supplying a DNS hostname and its valid certificate/key.
5. Configure Trojan TLS on port 8443 (option 6) only if needed.

Allow the corresponding ports in both UFW (if active) and the VPS provider firewall. Keep OpenSSH port 22 available. When Nginx already owns port 80, add the generated `/etc/nginx/snippets/clvps-ws.conf` include inside the intended `server { }` block, then validate and reload Nginx with `nginx -t && systemctl reload nginx`. CLVPS deliberately does not edit or reload your existing website configuration. WebSocket clients must use path `/clvps-ws` in this mode. Do not run experimental versions on a production VPS.

## Remote proxy compatibility

SSH TLS supports direct connections and connections through user-selected third-party HTTP proxies. CLVPS does not hardcode or allowlist a proxy provider. See [Remote HTTP proxy compatibility](docs/REMOTE-PROXY-COMPATIBILITY.md) for the connection flow and client settings.

For proxy mode, the remote proxy host/port and any provider-required authentication or payload are configured in the client. The SSH destination and TLS SNI remain the CLVPS certificate hostname (for example, `jared.jaredplanb.online:443`). The selected proxy must support HTTP CONNECT to that destination and pass TLS through. Not every proxy hostname is an HTTP CONNECT service, so compatibility depends on the provider's capabilities and policy.

## Account management

The menu supports SSH account create/delete/renew/list and VLESS, VMess, and Trojan account create/delete/renew/list. Protocol account expiry is processed by a systemd timer every five minutes. Protocol account database writes are serialized and rollback-protected around Xray config activation.

Customer accounts start with **unlimited simultaneous connections per customer**. This does not remove server-wide service safeguards or the finite capacity of the VPS.

## Validation status

The latest GitHub Actions workflow on `main` passed all six jobs (run #143):

- Shell syntax, Python compilation, and protocol-account regression tests, including create/delete/renew/expiry and rollback cases.
- Dropbear 2019.78 build with PAM, real password authentication, and expired-account rejection.
- Nginx/WebSocket bridge integration and systemd automatic recovery after a forced bridge-process failure.
- Xray runtime validation for VLESS REALITY, VMess WebSocket, and Trojan TLS, including a real Trojan TLS handshake and certificate presentation.
- Real Stunnel + HAProxy + Xray shared-public-port-443 SNI routing test.
- Full bootstrap installer smoke test on a disposable, clean Ubuntu 24.04 systemd runner, including verification of the installed manager and active expiry timer.

These automated checks validate the tested code paths in clean CI environments. They do **not** prove compatibility with every client application, a VPS provider's firewall/network, an existing customized server, or a production workload. The first installation should therefore be on a fresh Ubuntu 24.04 VPS with console/provider access available. Keep OpenSSH port 22 available and open only the service ports you intend to use. If Nginx already owns port 80, follow the manual snippet-inclusion instructions above.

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

