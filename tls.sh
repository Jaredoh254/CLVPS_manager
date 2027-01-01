#!/usr/bin/env bash
set -Eeuo pipefail
source /usr/local/lib/clvps/core.sh

ssh_tls_setup() {
  clvps_root || return 1
  local domain cert key cert_pub key_pub answer stamp router_was_active=0 haproxy_preinstalled=0
  read -r -p "SSH TLS certificate hostname (e.g. ssh.example.com): " domain
  [[ "$domain" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$ ]] || { echo "A valid DNS hostname is required." >&2; return 1; }
  cert="/etc/letsencrypt/live/$domain/fullchain.pem"
  key="/etc/letsencrypt/live/$domain/privkey.pem"
  read -r -p "Full-chain certificate path [$cert]: " answer; cert=${answer:-$cert}
  read -r -p "Private-key path [$key]: " answer; key=${answer:-$key}
  [[ -s "$cert" && -s "$key" ]] || { echo "Certificate or private key is missing." >&2; return 1; }
  openssl x509 -in "$cert" -noout >/dev/null 2>&1 || { echo "Invalid certificate." >&2; return 1; }
  openssl pkey -in "$key" -noout >/dev/null 2>&1 || { echo "Invalid private key." >&2; return 1; }
  openssl x509 -in "$cert" -checkend 0 -noout >/dev/null 2>&1 || { echo "Certificate is expired." >&2; return 1; }
  openssl x509 -in "$cert" -noout -checkhost "$domain" >/dev/null 2>&1 || { echo "Certificate does not cover $domain." >&2; return 1; }
  cert_pub="$(mktemp)"; key_pub="$(mktemp)"
  trap 'rm -f "$cert_pub" "$key_pub"' RETURN
  openssl x509 -in "$cert" -pubkey -noout | openssl pkey -pubin -outform DER >"$cert_pub"
  openssl pkey -in "$key" -pubout -outform DER >"$key_pub"
  cmp -s "$cert_pub" "$key_pub" || { echo "Certificate and private key do not match." >&2; return 1; }
  rm -f "$cert_pub" "$key_pub"; trap - RETURN

  systemctl is-active --quiet clvps-dropbear.service || { echo "Install Dropbear 2019.78 first (menu option 8)." >&2; return 1; }
  systemctl is-active --quiet xray.service || { echo "Configure Xray first (menu option 5)." >&2; return 1; }
  ss -H -ltn "sport = :1443" | grep -q . || { echo "Xray is not listening on 127.0.0.1:1443." >&2; return 1; }

  if systemctl is-active --quiet clvps-haproxy.service; then router_was_active=1; fi
  if [[ -x /usr/sbin/haproxy ]] || systemctl cat haproxy.service >/dev/null 2>&1; then
    haproxy_preinstalled=1
  fi
  if systemctl is-active --quiet haproxy.service; then
    echo "The distro haproxy.service is already active. Stop/reconfigure it manually before enabling the CLVPS router; no existing HAProxy service was changed." >&2
    return 1
  fi
  if systemctl is-enabled --quiet haproxy.service; then
    echo "The distro haproxy.service is enabled for boot. CLVPS will not disable or replace it; review that service manually before enabling the CLVPS router." >&2
    return 1
  fi
  if ss -H -ltn "sport = :443" | grep -q . && (( router_was_active == 0 )); then
    echo "TCP 443 is occupied by another service. Stop/reconfigure it before enabling the CLVPS SNI router." >&2
    return 1
  fi
  DEBIAN_FRONTEND=noninteractive apt-get update
  # Prevent package maintainer scripts from starting/restarting unrelated services.
  # Preserve an administrator-provided policy-rc.d exactly, and restore it on every exit.
  local policy_rc="/usr/sbin/policy-rc.d" saved_policy="" had_policy=0
  if [[ -e "$policy_rc" || -L "$policy_rc" ]]; then
    saved_policy="$(mktemp)"
    cp -a "$policy_rc" "$saved_policy"
    had_policy=1
  fi
  restore_policy_rc() {
    # Disable the RETURN trap before this function returns; otherwise Bash
    # would invoke the trap recursively when the cleanup function itself exits.
    trap - RETURN
    if (( had_policy )); then
      rm -f "$policy_rc"
      cp -a "$saved_policy" "$policy_rc"
      rm -f "$saved_policy"
    else
      rm -f "$policy_rc"
    fi
  }
  trap restore_policy_rc RETURN
  cat >"$policy_rc" <<'POLICY'
#!/bin/sh
exit 101
POLICY
  chmod 0755 "$policy_rc"
  DEBIAN_FRONTEND=noninteractive apt-get install -y haproxy stunnel4 openssl
  restore_policy_rc
  trap - RETURN
  # A newly installed distro unit may be enabled by package maintainer scripts.
  # Disable only that newly introduced unit; preserve any pre-existing unit state.
  if (( haproxy_preinstalled == 0 )); then
    if systemctl is-active --quiet haproxy.service; then
      echo "The newly installed distro HAProxy unexpectedly started; refusing to compete for TCP 443." >&2
      return 1
    fi
    systemctl disable haproxy.service >/dev/null 2>&1 || true
    if systemctl is-enabled --quiet haproxy.service; then
      echo "Could not disable the newly installed distro HAProxy unit; refusing to enable CLVPS router." >&2
      return 1
    fi
  fi
  install -d -m 0755 /etc/stunnel /etc/haproxy /var/backups/clvps
  stamp="$(date +%Y%m%d-%H%M%S)"
  [[ ! -e /etc/stunnel/clvps.conf ]] || cp -a /etc/stunnel/clvps.conf "/var/backups/clvps/stunnel-$stamp.conf"
  [[ ! -e /etc/haproxy/clvps.cfg ]] || cp -a /etc/haproxy/clvps.cfg "/var/backups/clvps/haproxy-$stamp.cfg"

  cat >/etc/stunnel/clvps.conf <<EOF
foreground = yes
client = no
[ssh-dropbear]
accept = 127.0.0.1:2443
connect = 127.0.0.1:2222
cert = $cert
key = $key
EOF
  chmod 0600 /etc/stunnel/clvps.conf
  cat >/etc/haproxy/clvps.cfg <<EOF
global
    log /dev/log local0
    maxconn 4096
    user haproxy
    group haproxy
defaults
    log global
    mode tcp
    option tcplog
    timeout connect 5s
    timeout client 1h
    timeout server 1h
frontend clvps_public_tls_443
    bind 0.0.0.0:443
    mode tcp
    tcp-request inspect-delay 5s
    acl vless_reality_sni req.ssl_sni -i www.microsoft.com
    acl clvps_tls req.ssl_hello_type 1
    acl clvps_trace_probe req.payload(0,7) -m str "GET /cd"
    acl clvps_unlock req.payload(0,7) -m str "UNLOCK "
    tcp-request content accept if clvps_tls or clvps_trace_probe or clvps_unlock
    use_backend clvps_vless_reality_xray if vless_reality_sni
    use_backend clvps_http_unlock if clvps_trace_probe or clvps_unlock
    default_backend clvps_ssh_tls_stunnel
backend clvps_http_unlock
    mode tcp
    server unlock 127.0.0.1:2444 check
backend clvps_ssh_tls_stunnel
    mode tcp
    server stunnel 127.0.0.1:2443 check
backend clvps_vless_reality_xray
    mode tcp
    server xray 127.0.0.1:1443 check
EOF
  chmod 0644 /etc/haproxy/clvps.cfg
  cat >/etc/systemd/system/clvps-stunnel.service <<'EOF'
[Unit]
Description=PLAN B NET SSH TLS via Stunnel to Dropbear 2019.78
After=network.target clvps-dropbear.service
Requires=clvps-dropbear.service
[Service]
Type=simple
ExecStart=/usr/bin/stunnel4 /etc/stunnel/clvps.conf
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
LimitNOFILE=65535
[Install]
WantedBy=multi-user.target
EOF
  cat >/etc/systemd/system/clvps-unlock.service <<'EOF'
[Unit]
Description=PLAN B NET HTTP UNLOCK raw SSH tunnel
After=network.target clvps-dropbear.service
Requires=clvps-dropbear.service
[Service]
Type=simple
ExecStart=/usr/bin/python3 /usr/local/lib/clvps/clvpsctl.py unlock-server 2444 2222 127.0.0.1
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
LimitNOFILE=65535
[Install]
WantedBy=multi-user.target
EOF
  cat >/etc/systemd/system/clvps-haproxy.service <<'EOF'
[Unit]
Description=PLAN B NET shared TCP 443 SNI router
After=network.target clvps-stunnel.service xray.service
Requires=clvps-stunnel.service xray.service
[Service]
Type=simple
ExecStart=/usr/sbin/haproxy -db -f /etc/haproxy/clvps.cfg
Restart=on-failure
RestartSec=3
LimitNOFILE=65535
[Install]
WantedBy=multi-user.target
EOF
  # Stunnel 5 on Ubuntu has no portable -test mode; systemd startup below validates the live configuration.
  /usr/sbin/haproxy -c -f /etc/haproxy/clvps.cfg || { echo "HAProxy rejected its configuration; public TCP 443 was not enabled." >&2; return 1; }
  systemctl stop clvps-haproxy.service 2>/dev/null || true
  systemctl daemon-reload
  systemctl enable --now clvps-stunnel.service
  systemctl is-active --quiet clvps-stunnel.service || { journalctl -u clvps-stunnel.service -n 40 --no-pager; return 1; }
  systemctl enable --now clvps-unlock.service
  systemctl is-active --quiet clvps-unlock.service || { journalctl -u clvps-unlock.service -n 40 --no-pager; return 1; }
  systemctl enable --now clvps-haproxy.service
  systemctl is-active --quiet clvps-haproxy.service || { journalctl -u clvps-haproxy.service -n 40 --no-pager; return 1; }
  if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then ufw allow 443/tcp; fi
  echo "SSH TLS is available on public TCP 443 for any SNI (and clients without SNI)."
  echo "Reserved VLESS REALITY SNI www.microsoft.com is routed to Xray 127.0.0.1:1443."
  echo "All other TLS SNI values are routed to Stunnel -> Dropbear 2019.78."
  echo "Plain HTTP GET /cdn-cgi/trace + UNLOCK upgrades on TCP 443 use the raw SSH tunnel."
  echo "Clients validating certificates must use an SNI covered by the installed certificate."
}
