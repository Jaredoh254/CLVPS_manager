#!/usr/bin/env bash
source /usr/local/lib/clvps/core.sh
dropbear_setup() {
  clvps_root || return
  echo "This builds Dropbear 2019.78 from the upstream source tag."
  echo "It listens on localhost port 2222 as the backend for SSH WebSocket and Stunnel TLS. OpenSSH on port 22 is unchanged."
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
  # Dropbear 2019.78 also requires PAM to be enabled in default_options.h.
  # Disable its separate password backend so password authentication uses PAM.
  python3 - <<'PAMCFG'
from pathlib import Path
p = Path("default_options.h")
s = p.read_text()
replacements = {
    "#define DROPBEAR_SVR_PASSWORD_AUTH 1": "#define DROPBEAR_SVR_PASSWORD_AUTH 0",
    "#define DROPBEAR_SVR_PAM_AUTH 0": "#define DROPBEAR_SVR_PAM_AUTH 1",
}
for old, new in replacements.items():
    if s.count(old) != 1:
        raise SystemExit(f"Expected exactly one {old!r} in default_options.h")
    s = s.replace(old, new)
p.write_text(s)
PAMCFG
  grep -qx '#define DROPBEAR_SVR_PASSWORD_AUTH 0' default_options.h || { echo "Dropbear password backend was not disabled; refusing to install."; return 1; }
  grep -qx '#define DROPBEAR_SVR_PAM_AUTH 1' default_options.h || { echo "Dropbear PAM authentication was not enabled; refusing to install."; return 1; }
  make -j"$(nproc)" PROGRAMS="dropbear dropbearkey"
  [[ -x ./dropbear && -x ./dropbearkey ]] || { echo "Build did not produce both required binaries; refusing to install."; return 1; }
  test -s svr-authpam.o || { echo "PAM authentication object missing; refusing to install."; return 1; }
  nm -u svr-authpam.o | grep -q 'pam_start' || { echo "PAM authentication symbols missing; refusing to install."; return 1; }
  nm -u svr-authpam.o | grep -q 'pam_acct_mgmt' || { echo "PAM account-check symbols missing; refusing to install."; return 1; }
  ldd ./dropbear | grep -q 'libpam\.so' || { echo "Dropbear is not linked to libpam; refusing to install."; return 1; }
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
ExecStart=/usr/local/sbin/dropbear-2019.78 -F -E -p 127.0.0.1:2222 -r /etc/dropbear/dropbear_rsa_host_key
Restart=on-failure
RestartSec=3
LimitNOFILE=65535
[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable --now clvps-dropbear
  systemctl --no-pager --full status clvps-dropbear || true
  echo "Dropbear 2019.78 backend listens on 127.0.0.1:2222 (localhost only); proxy services provide external access."
}
