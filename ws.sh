#!/usr/bin/env bash
set -Eeuo pipefail
source /usr/local/lib/clvps/core.sh

ws_setup() {
  clvps_root || return 1
  local port=80 answer bind_host=0.0.0.0 backend_port=2222 listen_port=80 nginx_mode=0
  local nginx_snippet=/etc/nginx/snippets/clvps-ws.conf
  read -r -p "SSH WebSocket public listen port [80]: " answer
  port=${answer:-80}
  [[ "$port" =~ ^[0-9]{1,5}$ ]] && (( port >= 1 && port <= 65535 )) || { echo "Invalid port."; return 1; }
  systemctl is-active --quiet clvps-dropbear.service || {
    echo "Install and start Dropbear 2019.78 first (menu option 8)." >&2
    return 1
  }

  if command -v ss >/dev/null 2>&1 && ss -H -ltn "sport = :$port" | grep -q .; then
    local current_exec listener
    current_exec="$(systemctl show -p ExecStart --value clvps-ws 2>/dev/null || true)"
    if systemctl is-active --quiet clvps-ws && [[ "$current_exec" == *"ws-server $port 2222"* ]]; then
      :
    else
      listener="$(ss -H -ltnp "sport = :$port" 2>/dev/null || true)"
      if [[ "$port" == "80" ]] && systemctl is-active --quiet nginx.service && grep -q nginx <<<"$listener"; then
        nginx_mode=1
        bind_host=127.0.0.1
        backend_port=7080
        listen_port=$backend_port
        if systemctl is-active --quiet clvps-ws && [[ "$current_exec" == *"ws-server 7080 2222 127.0.0.1"* ]]; then
          :
        elif ss -H -ltn "sport = :$backend_port" | grep -q .; then
          echo "Local WebSocket backend port $backend_port is already occupied; no service was changed." >&2
          return 1
        fi
      else
        echo "TCP port $port is already occupied by a non-Nginx listener."
        echo "CLVPS will not stop or overwrite that service."
        return 1
      fi
    fi
  fi

  if (( nginx_mode )); then
    install -d -m 0755 /etc/nginx/snippets
    if [[ -e "$nginx_snippet" ]]; then
      cp -a "$nginx_snippet" "${nginx_snippet}.clvps-backup.$(date +%Y%m%d-%H%M%S)"
    fi
    cat >"$nginx_snippet" <<'NGINX'
# Include this file inside the intended Nginx server { } block.
location /clvps-ws {
    proxy_pass http://127.0.0.1:7080;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_read_timeout 3600s;
    proxy_send_timeout 3600s;
}
NGINX
    chmod 0644 "$nginx_snippet"
  fi

  cat >/etc/systemd/system/clvps-ws.service <<EOF
[Unit]
Description=PLAN B NET SSH WebSocket bridge to Dropbear 2019.78
After=network.target clvps-dropbear.service
Requires=clvps-dropbear.service
[Service]
Type=simple
ExecStart=/usr/bin/python3 /usr/local/lib/clvps/clvpsctl.py ws-server $listen_port 2222 $bind_host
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
  systemctl daemon-reload
  systemctl enable --now clvps-ws
  systemctl is-active --quiet clvps-ws || { journalctl -u clvps-ws -n 40 --no-pager; return 1; }

  if (( nginx_mode )); then
    echo
    echo "Nginx remains in control of public TCP $port. CLVPS listens only on 127.0.0.1:$backend_port."
    echo "A reverse-proxy snippet was created at: $nginx_snippet"
    echo "To enable it, add this line INSIDE the intended Nginx server { } block:"
    echo "  include $nginx_snippet;"
    echo "Then run: nginx -t && systemctl reload nginx"
    echo "Configure SSH WebSocket clients to use path /clvps-ws."
    echo "CLVPS did not edit or reload your existing Nginx site configuration."
  else
    if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then ufw allow "$port/tcp"; fi
    echo "WebSocket listens on TCP $port and forwards SSH to Dropbear 2019.78 at 127.0.0.1:2222."
  fi
  echo "Dropbear handles SSH authentication and account-expiry checks."
  echo "The bridge applies WebSocket validation, frame-size limits and a service-wide concurrency safeguard."
}
