# CLVPS Manager — PLAN B NET (development build 0.2)

This is a staged installer for Ubuntu 24.04 LTS. It is **not yet a production-certified release**.
Do not run it on a VPS carrying services you need. Test on a fresh VPS first.

## Included in this build
- `clvps` terminal menu and persistent local customer database.
- SSH account create/delete/list/renew with expiry.
- Xray-core configuration generator for VLESS REALITY and VMess WebSocket.
- Trojan TLS configuration is generated only when a domain and certificate/key paths are supplied.
- SSH WebSocket reverse proxy service using the bundled Python standard-library server.
- OpenSSH is retained; the installer does not replace its configuration.
- Dropbear 2019.78 source-build attempt is optional and isolated from OpenSSH.

## Important limitations
- This build does not yet implement per-user connection limits or automatic subscription hosting.
- VMess WebSocket and SSH WebSocket require a reachable reverse-proxy/front-end arrangement if sharing ports.
- Trojan requires a valid domain certificate. A bare IP does not provide trusted public TLS.
- Xray and Dropbear downloads require internet access and upstream availability.
- The script does not configure cloud-provider firewalls.
- Client links are printed locally; no public subscription URL is created.
- Validate connectivity and client compatibility before using this on a production server.

## Install
Upload the files to one directory on a fresh Ubuntu 24.04 VPS, then:
```bash
chmod +x install.sh syntax-check.sh
sudo ./syntax-check.sh
sudo ./install.sh
```
After installation:
```bash
clvps
```

The installer backs up existing CLVPS files under `/var/backups/clvps/` before replacing them.
It does not wipe the VPS. It may install packages, add systemd services, and open local firewall
ports through UFW only if UFW is already active.

## Security
Use strong SSH passwords, keep OpenSSH on port 22 until an alternate access path is verified,
and keep the VPS updated. Do not share generated client links publicly.
