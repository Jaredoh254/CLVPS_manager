#!/usr/bin/env bash
source /usr/local/lib/clvps/core.sh
dropbear_setup() {
  clvps_root || return
  echo "This builds Dropbear 2019.78 from the upstream source tag."
  echo "It uses port 2222 and does not change OpenSSH or port 22."
  read -r -p "Continue? [y/N]: " yn
  [[ "$yn" =~ ^[Yy]$ ]] || return
  local tmp original_dir="$PWD"
  tmp="$(mktemp -d)"
  trap 'cd "$original_dir" 2>/dev/null || true; rm -rf "$tmp"' RETURN
  cd "$tmp"
  curl -fL --retry 3 -o dropbear.tar.bz2 https://matt.ucc.asn.au/dropbear/releases/dropbear-2019.78.tar.bz2
  tar -xjf dropbear.tar.bz2
  cd dropbear-2019.78
  # PAM account checks are required so Linux account expiry (chage) is enforced.
  ./configure --prefix=/usr/local --disable-zlib --enable-pam
  make -j"$(nproc)" PROGRAMS="dropbear dropbearkey"
  [[ -x ./dropbear && -x ./dropbearkey ]] || { echo "Build did not produce both required binaries; refusing to install."; return 1; }
  install -m 0755 ./dropbear /usr/local/sbin/dropbear-2019.78
  install -m 0755 ./dropbearkey /usr/local/bin/dropbearkey
  # Dropbear uses its own PAM service file; keep authentication/account policy
  # aligned with Ubuntu's standard system PAM configuration.
  if [[ ! -e /etc/pam.d/dropbear ]]; then
    cat >/etc/pam.d/dropbear <<'PAMEOF'
@include common-auth
@include common-account
@include common-session
PAMEOF
    chmod 0644 /etc/pam.d/dropbear
  fi
  mkdir -p /etc/dropbear
  if [[ ! -s /etc/dropbear/dropbear_rsa_host_key ]]; then
    /usr/local/bin/dropbearkey -t rsa -s 3072 -f /etc/dropbear/dropbear_rsa_host_key
  fi
  chmod 0600 /etc/dropbear/dropbear_rsa_host_key
  cat >/etc/systemd/system/clvps-dropbear.service <<'EOF'
[Unit]
Description=PLAN B NET Dropbear 2019.78 SSH
After=network.target
[Service]
Type=simple
ExecStart=/usr/local/sbin/dropbear-2019.78 -F -E -p 2222 -r /etc/dropbear/dropbear_rsa_host_key
Restart=on-failure
RestartSec=3
LimitNOFILE=65535
[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable --now clvps-dropbear
  systemctl --no-pager --full status clvps-dropbear || true
  echo "Dropbear 2019.78 service uses TCP 2222. Open the firewall/provider port separately."
}
