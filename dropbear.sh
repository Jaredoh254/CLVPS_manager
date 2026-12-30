#!/usr/bin/env bash
source /usr/local/lib/clvps/core.sh
dropbear_setup() {
  clvps_root || return
  echo "This builds Dropbear 2019.78 from the upstream source tag."
  echo "It uses port 2222 and does not change OpenSSH or port 22."
  read -r -p "Continue? [y/N]: " yn
  [[ "$yn" =~ ^[Yy]$ ]] || return
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' RETURN
  cd "$tmp"
  curl -fL --retry 3 -o dropbear.tar.bz2 https://matt.ucc.asn.au/dropbear/releases/dropbear-2019.78.tar.bz2
  tar -xjf dropbear.tar.bz2
  cd dropbear-2019.78
  ./configure --prefix=/usr/local --disable-zlib
  make -j"$(nproc)"
  install -m 0755 dropbear /usr/local/sbin/dropbear-2019.78
  mkdir -p /etc/dropbear
  [[ -s /etc/dropbear/dropbear_rsa_host_key ]] || /usr/local/bin/dropbearkey -t rsa -s 3072 -f /etc/dropbear/dropbear_rsa_host_key
  cat >/etc/systemd/system/clvps-dropbear.service <<'EOF'
[Unit]
Description=PLAN B NET Dropbear 2019.78 SSH
After=network.target
[Service]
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
