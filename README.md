# CLVPS Manager 0.1 — PLAN B NET (development foundation)

This is the first unified development scaffold for a fresh Ubuntu 24.04 LTS VPS.

## Current scope
- One entry-point installer (`install.sh`).
- One management command (`clvps`).
- Basic local SSH account create/delete/renew/list functions.
- PLAN B NET banner.
- Configuration and account operations are kept in separate modules.

## Not implemented in this build
- Dropbear 2019.78 build/service integration.
- Xray installation and VMess/VLESS/Trojan inbounds.
- SSH WebSocket.
- Per-protocol customer identities and client links.
- Connection quotas, bandwidth accounting, backups/restores, TLS automation.

This is a development foundation, **not a production VPN installer**. Do not run it on a server carrying active services. Test only on a disposable Ubuntu 24.04 VM after reviewing the scripts.

## Install (development test only)
```bash
sudo bash install.sh
```

Then run:
```bash
clvps
```

## Safety notes
- The installer does not alter SSH daemon ports or firewall rules.
- It does not overwrite Xray configuration or install/restart Xray.
- Account deletion removes the selected user's home directory (`userdel -r`).
- Use only on a fresh test VPS until the remaining modules and end-to-end tests are complete.
