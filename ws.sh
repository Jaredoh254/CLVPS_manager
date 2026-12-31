#!/usr/bin/env bash
source /usr/local/lib/clvps/core.sh
ws_setup() {
  clvps_root || return
  local port=80 answer
  read -r -p "SSH WebSocket listen port [80]: " answer
  port=${answer:-80}
  [[ "$port" =~ ^[0-9]{1,5}$ ]] && (( port >= 1 && port <= 65535 )) || { echo "Invalid port."; return 1; }
  if ! systemctl is-active --quiet clvps-dropbear.service; then
    echo "Install and start Dropbear 2019.78 first (menu option 8)."
    return 1
  fi
  if command -v ss >/dev/null 2>&1 && ss -H -ltn "sport = :$port" | grep -q .; then
    # Permit re-running this menu item when the existing CLVPS bridge already
    # owns the requested port. Do not mistake our own listener for a conflict.
    local current_exec
    current_exec="$(systemctl show -p ExecStart --value clvps-ws 2>/dev/null || true)"
    if ! systemctl is-active --quiet clvps-ws || [[ "$current_exec" != *"ws-server $port 2222"* ]]; then
      echo "TCP port $port is already occupied by another listener."
      echo "Stop or reconfigure Nginx or the other service before assigning this port to SSH WebSocket."
      return 1
    fi
  fi
  cat >/etc/systemd/system/clvps-ws.service <<EOF
[Unit]
Description=PLAN B NET SSH WebSocket bridge to Dropbear 2019.78
After=network.target clvps-dropbear.service
Requires=clvps-dropbear.service
[Service]
Type=simple
ExecStart=/usr/bin/python3 /usr/local/lib/clvps/clvpsctl.py ws-server $port 2222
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
  if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then ufw allow "$port/tcp"; fi
  echo "WebSocket listens on TCP $port and forwards SSH to Dropbear 2019.78 at 127.0.0.1:2222."
  echo "Dropbear handles SSH authentication and account-expiry checks."
  echo "The bridge applies WebSocket validation, frame-size limits and a service-wide concurrency safeguard."
}
