# CLVPS Manager

CLVPS Manager is an Ubuntu 24.04 LTS VPS management project under development.
It is intended to provide a terminal-based manager branded **PLAN B NET**.

## Intended service layout

| Service | Intended port | Notes |
|---|---:|---|
| OpenSSH | 22 | Existing system SSH service |
| SSH over WebSocket | 8080 | Custom WebSocket-to-SSH service; interoperability still requires runtime testing |
| Dropbear | 2222 | Dropbear 2019.78 built from source |
| VLESS REALITY + Vision | 443 | IP-based primary Xray protocol |
| VMess over WebSocket | 8081 | Path `/planb-ws`; this listener does not itself provide TLS |
| Trojan | 8443 | Optional; requires a valid domain certificate and matching private key |

Open the relevant TCP ports in both the VPS firewall and provider firewall. Do not expose optional ports unless the related service is configured.

## Installation status

This repository is still under development and is not certified for production use. The current installer deploys the management foundation; it does not automatically configure every service. Syntax checks do not prove live service startup, authentication, expiry enforcement, client links, or WebSocket interoperability.

Use a fresh Ubuntu 24.04 VPS for eventual testing. Do not run old or experimental scripts on a production server.

## Repository files

- `install.sh` — initial installer.
- `clvps.sh` — terminal menu.
- `clvpsctl.py` — Xray configuration and client helper.
- `xray.sh` — Xray and optional Trojan setup.
- `ssh_accounts.sh` — SSH account operations.
- `ws.sh` — SSH WebSocket service.
- `dropbear.sh` — Dropbear 2019.78 setup.
- `core.sh` — shared helpers.
- `syntax-check.sh` — syntax-only checks.
- `clvps-client` — client information helper.

The obsolete `install-phase2.sh` has been removed. Do not restore or run it.

## Customer connection policy

All customer accounts start with **unlimited simultaneous connections per customer**. The manager does not set an individual SSH, Dropbear, SSH WebSocket, VLESS, VMess, or Trojan connection cap. This does not remove server-wide service safeguards or the finite capacity of the VPS. Configurable per-customer limits are a future feature.

## Branding

Default server branding and login banner: **PLAN B NET** — **IS THE DEVELOPER**.

## Important limitations to resolve before production

- Runtime-test Dropbear 2019.78 compilation, service startup, and authentication.
- Test SSH WebSocket handshakes, frame handling, and common client compatibility.
- Customer connection policy: accounts start with UNLIMITED simultaneous connections per customer; no per-customer cap is applied by the manager. This is separate from server-wide resource or service safeguards. Configurable per-customer limits may be added later. Verify account expiry end-to-end.
- Verify Xray protocol configuration against the installed Xray release.
- Confirm firewall behavior and client links on a clean VPS.
- Trojan requires a trusted, unexpired certificate whose hostname and key match the configured domain.
