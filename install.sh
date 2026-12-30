#!/usr/bin/env bash
set -Eeuo pipefail

# CLVPS Manager - PLAN B NET
# Target: Ubuntu 24.04 LTS, fresh installation.
# This installer intentionally refuses to overwrite an existing VPN stack.

[[ $EUID -eq 0 ]] || { echo "Run as root."; exit 1; }
. /etc/os-release
[[ "${ID:-}" == "ubuntu" && "${VERSION_ID:-}" == "24.04" ]] || {
  echo "CLVPS currently targets Ubuntu 24.04 LTS only."; exit 1;
}

if systemctl is-active --quiet nginx 2>/dev/null || \
   systemctl is-active --quiet xray 2>/dev/null || \
   systemctl is-active --quiet stunnel4 2>/dev/null; then
  echo "An existing web/VPN service is active. Use a clean VPS; refusing to overwrite it."
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  ca-certificates curl wget git build-essential zlib1g-dev libssl-dev \
  libpam0g-dev libwrap0-dev libsystemd-dev pkg-config tar gzip xz-utils \
  openssh-server python3

# Preserve the OpenSSH service. Do not change its port or firewall rules.
systemctl enable --now ssh

# Build the exact requested Dropbear release from the upstream release archive.
DB_VER="2019.78"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cd "$TMP"
curl -fL --retry 3 "https://matt.ucc.asn.au/dropbear/releases/dropbear-${DB_VER}.tar.bz2" -o dropbear.tar.bz2
tar -xjf dropbear.tar.bz2
cd "dropbear-${DB_VER}"
./configure --prefix=/usr --sysconfdir=/etc/dropbear --disable-zlib
make -j"$(nproc)"
make install
install -d -m 0755 /etc/dropbear
[[ -f /etc/dropbear/dropbear_ed25519_host_key ]] || dropbearkey -t ed25519 -f /etc/dropbear/dropbear_ed25519_host_key
[[ -f /etc/dropbear/dropbear_rsa_host_key ]] || dropbearkey -t rsa -s 3072 -f /etc/dropbear/dropbear_rsa_host_key

# Keep Dropbear on its own port; OpenSSH remains on port 22.
cat >/etc/systemd/system/clvps-dropbear.service <<'UNIT'
[Unit]
Description=CLVPS Dropbear SSH Server 2019.78 - PLAN B NET
After=network.target
Wants=network.target

[Service]
Type=simple
ExecStart=/usr/sbin/dropbear -F -E -p 109 -b /etc/issue.net -r /etc/dropbear/dropbear_ed25519_host_key -r /etc/dropbear/dropbear_rsa_host_key
Restart=on-failure
RestartSec=3
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
UNIT

cat >/etc/issue.net <<'BANNER'
========================================
             PLAN B NET
          IS THE DEVELOPER
       WELCOME TO CLVPS MANAGER
========================================
BANNER

# Install Xray core from its upstream installer. No inbound listeners are
# enabled automatically; the admin menu creates/validates the configuration.
bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install

install -d -m 0750 /etc/clvps /var/lib/clvps
cat >/etc/clvps/settings.conf <<'CONF'
PUBLIC_IP=AUTO
DROPBEAR_PORT=109
SSH_PORT=22
DOMAIN=
CONF
chmod 0600 /etc/clvps/settings.conf

cat >/usr/local/sbin/clvps <<'MENU'
#!/usr/bin/env bash
set -Eeuo pipefail
CONF=/etc/clvps/settings.conf
banner() {
  clear 2>/dev/null || true
  echo "========================================"
  echo "             PLAN B NET"
  echo "          IS THE DEVELOPER"
  echo "          CLVPS MANAGER"
  echo "========================================"
}
get_ip() {
  curl -4fsS --max-time 5 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}'
}
create_user() {
  read -rp "Username: " u
  [[ "$u" =~ ^[a-z_][a-z0-9_-]{1,31}$ ]] || { echo "Invalid username."; return; }
  id "$u" &>/dev/null && { echo "User already exists."; return; }
  read -rsp "Password: " p; echo
  [[ ${#p} -ge 10 ]] || { echo "Use at least 10 characters."; return; }
  read -rp "Expiry date (YYYY-MM-DD): " exp
  date -d "$exp" >/dev/null 2>&1 || { echo "Invalid date."; return; }
  useradd -m -s /usr/sbin/nologin -e "$exp" "$u"
  printf '%s:%s\n' "$u" "$p" | chpasswd
  unset p
  echo "Created. SSH host: $(get_ip), OpenSSH port 22, Dropbear port 109"
}
delete_user() {
  read -rp "Username to delete: " u
  id "$u" &>/dev/null || { echo "User not found."; return; }
  userdel -r "$u"
  echo "Deleted $u."
}
renew_user() {
  read -rp "Username: " u
  id "$u" &>/dev/null || { echo "User not found."; return; }
  read -rp "New expiry (YYYY-MM-DD): " exp
  date -d "$exp" >/dev/null 2>&1 || { echo "Invalid date."; return; }
  chage -E "$exp" "$u"
  echo "Updated expiry."
}
list_users() {
  printf "%-20s %-18s\n" USER EXPIRES
  while IFS=: read -r u _ uid _ _ _ shell; do
    (( uid >= 1000 && uid < 60000 )) || continue
    printf "%-20s %-18s\n" "$u" "$(chage -l "$u" | awk -F': ' '/Account expires/{print $2}')"
  done </etc/passwd
}
services() {
  systemctl --no-pager --full status clvps-dropbear xray 2>&1 | sed -n '1,28p'
}
while true; do
  banner
  echo "1) Create SSH account"
  echo "2) Delete SSH account"
  echo "3) Renew SSH account"
  echo "4) List SSH accounts"
  echo "5) Show public IP"
  echo "6) Service status"
  echo "7) Restart Dropbear and Xray"
  echo "8) Show protocol setup status"
  echo "0) Exit"
  read -rp "Select: " n
  case "$n" in
    1) create_user ;;
    2) delete_user ;;
    3) renew_user ;;
    4) list_users ;;
    5) echo "Detected public IP: $(get_ip)" ;;
    6) services ;;
    7) systemctl restart clvps-dropbear xray; echo "Restart requested." ;;
    8) echo "Xray core installed. VMess/VLESS/Trojan listeners are NOT enabled by this bootstrap." ;;
    0) exit 0 ;;
    *) echo "Invalid choice." ;;
  esac
  read -rp "Press Enter to continue..." _
done
MENU
chmod 0755 /usr/local/sbin/clvps

systemctl daemon-reload
systemctl enable --now clvps-dropbear
systemctl enable xray

echo
echo "CLVPS bootstrap installed."
echo "Dropbear version: $(/usr/sbin/dropbear -V 2>&1 | head -1)"
echo "Dropbear port: 109; OpenSSH port: 22"
echo "Run: clvps"
echo
echo "NOTE: This bootstrap provides SSH account management and installs Xray core."
echo "It does NOT yet configure VMess, VLESS or Trojan inbounds, WebSocket routing,"
echo "TLS/domain automation, connection quotas, or IP migration. Do not advertise"
echo "those features as active until they are implemented and tested."
