# CLVPS Manager — PLAN B NET

**Target:** Fresh Ubuntu 24.04 LTS VPS.

## Current status

This repository package is an initial, deliberately conservative bootstrap—not yet the complete VPN panel described in the project plan.

Implemented:
- Installs OpenSSH without changing its port 22 configuration.
- Builds and installs upstream Dropbear **2019.78** from source.
- Runs Dropbear on port **109** as `clvps-dropbear.service`.
- Sets the login banner to **PLAN B NET / IS THE DEVELOPER**.
- Installs Xray-core.
- Provides `clvps` menu for SSH user create/delete/renew/list, public-IP display and service status.

Not implemented yet:
- VMess, VLESS and Trojan inbound provisioning and client-link generation.
- SSH WebSocket proxy.
- Domain/TLS automation and Trojan certificate lifecycle.
- Connection limits, bandwidth accounting, IP migration automation, backup/restore.
- A verified unattended upgrade path.

Do not use this as a production all-protocol installer until those pieces are completed and tested.

## Install

Use a clean Ubuntu 24.04 LTS VPS. The installer refuses to proceed if nginx, xray or stunnel4 is already active. It does not automatically alter UFW/security-group rules.

Upload `install.sh` to the public GitHub repository, then run:

```bash
apt-get update && apt-get install -y curl && bash <(curl -fsSL https://raw.githubusercontent.com/Jaredoh254/CLVPS_manager/main/install.sh)
```

After installation:

```bash
clvps
```

Ports:
- OpenSSH: 22
- Dropbear 2019.78: 109

Keep port 22 available until you have tested Dropbear from a second SSH session. Ensure your VPS provider firewall permits TCP 109 before relying on it.

## Security notes

- Use strong, unique passwords.
- Do not expose management endpoints or admin credentials.
- The banner is informational and is not an authentication control.
- IP-only TLS is not equivalent to a publicly trusted domain certificate. Trojan/TLS should be enabled only after a valid certificate strategy is selected.
