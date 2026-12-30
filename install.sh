#!/usr/bin/env bash
set -Eeuo pipefail

# CLVPS Manager 0.1 — PLAN B NET
# Development foundation only. Does not install VPN protocol listeners.

[[ $EUID -eq 0 ]] || { echo "Run as root: sudo bash install.sh"; exit 1; }
[[ -r /etc/os-release ]] || { echo "Cannot identify operating system."; exit 1; }
. /etc/os-release
[[ "${ID:-}" == ubuntu && "${VERSION_ID:-}" == 24.04 ]] || {
  echo "CLVPS 0.1 targets Ubuntu 24.04 LTS only."; exit 1;
}

echo "Installing CLVPS Manager 0.1 development foundation..."
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends bash coreutils passwd util-linux

install -d -m 0750 /etc/clvps /var/lib/clvps /usr/local/lib/clvps/modules
install -d -m 0755 /usr/local/sbin

if [[ ! -f /etc/clvps/settings.conf ]]; then
  cat > /etc/clvps/settings.conf <<'CONF'
BRAND="PLAN B NET"
BANNER="PLAN B NET IS THE DEVELOPER"
CONF
  chmod 0600 /etc/clvps/settings.conf
fi

install -m 0644 lib/core.sh /usr/local/lib/clvps/core.sh
install -m 0644 modules/ssh_accounts.sh /usr/local/lib/clvps/modules/ssh_accounts.sh
install -m 0755 clvps /usr/local/sbin/clvps

# Do not change SSH ports, restart SSH, alter firewall rules, or remove users.
echo
echo "CLVPS Manager 0.1 development foundation installed."
echo "Run: clvps"
echo
echo "This build does NOT yet install Dropbear, Xray, VMess, VLESS, Trojan or SSH WebSocket."
