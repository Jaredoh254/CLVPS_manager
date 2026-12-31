# CLVPS Manager

CLVPS Manager is an Ubuntu 24.04 LTS VPS management project under development.
It is intended to provide a terminal-based manager branded **PLAN B NET**.

## Intended service layout

| Service | Intended port | Notes |
|---|---:|---|
| OpenSSH | 22 | Existing system SSH service |
| SSH over WebSocket | 80 | WebSocket bridge forwards to Dropbear 2019.78 on localhost port 2222; runtime interoperability testing remains pending |
| Dropbear backend | 127.0.0.1:2222 | Dropbear 2019.78; localhost-only backend for WebSocket and planned Stunnel proxying |
| VLESS REALITY + Vision | 443 | Intended primary Xray protocol; sharing TCP 443 with planned Stunnel requires a tested SNI/TLS routing layer |
| VMess over WebSocket | 8081 | Path `/planb-ws`; this listener does not itself provide TLS |
| Trojan TLS | 8443 | Optional; requires a valid domain certificate and matching private key |
| SSH over TLS (Stunnel) | 443 planned | Intended to forward TLS to Dropbear; cannot be enabled alongside VLESS REALITY on the same socket until TLS/SNI multiplexing is implemented and tested |

Open the relevant TCP ports in both the VPS firewall and provider firewall. Do not expose optional ports unless the related service is configured.

## Installation status

This repository is still under development and is not certified for production use. The installer deploys the management foundation and menu modules. Protocol services remain explicitly configured from the menu; SSH TLS requires a domain certificate and user-supplied hostname. Syntax checks do not prove live service startup, authentication, expiry enforcement, client links, or WebSocket interoperability.

Use a fresh Ubuntu 24.04 VPS for eventual testing. Do not run old or experimental scripts on a production server.

## Repository files

- `install.sh` — initial installer.
- `clvps.sh` — terminal menu.
- `clvpsctl.py` — Xray configuration and client helper.
- `xray.sh` — Xray and optional Trojan setup.
- `ssh_accounts.sh` — SSH account operations.
- `ws.sh` — SSH WebSocket service.
- `tls.sh` — Stunnel and HAProxy shared TCP 443 setup (requires Dropbear, Xray and a valid SSH TLS certificate).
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

- Runtime-test Dropbear 2019.78 compilation, localhost-only service startup, PAM authentication, and account expiry.
- Verify the SSH WebSocket bridge on TCP 80 authenticates through Dropbear 2019.78 rather than OpenSSH.
- Runtime-test Stunnel-to-Dropbear TLS and HAProxy SNI routing on a clean VPS; unknown SNI is rejected.
- Test SSH WebSocket handshakes, frame handling, and common client compatibility.
- Customer connection policy: accounts start with UNLIMITED simultaneous connections per customer; no per-customer cap is applied by the manager. This is separate from server-wide resource or service safeguards. Configurable per-customer limits may be added later. Verify account expiry end-to-end.
- Verify Xray protocol configuration against the installed Xray release.
- Confirm firewall behavior and client links on a clean VPS.
- Trojan requires a trusted, unexpired certificate whose hostname and key match the configured domain.
