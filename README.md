# CLVPS Manager — development foundation

Brand: PLAN B NET

This package is a **development foundation only**, not the complete VPN installer.
It currently provides basic local SSH account management and a terminal menu.

Not yet implemented or production-tested: Dropbear 2019.78 integration, SSH WebSocket,
VMess, VLESS, Trojan, TLS automation, client-link generation, connection limits,
automated expiry enforcement, backups/restores, and full monitoring.

## Install
On a fresh Ubuntu 24.04 VPS, as root, after reviewing these scripts:
```bash
chmod +x install.sh clvps.sh syntax-check.sh
./syntax-check.sh
./install.sh
clvps
```

The installer does not change SSH ports, firewall rules, or restart SSH services.
Do not run the legacy `install-phase2.sh`; it is not part of this package.
