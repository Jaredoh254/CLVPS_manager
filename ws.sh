#!/usr/bin/env bash
source /usr/local/lib/clvps/core.sh
ws_setup() {
  clvps_root || return
  read -r -p "SSH WebSocket listen port [8080]: " port; port=${port:-8080}
  [[ "$port" =~ ^[0-9]{1,5}$ ]] && (( port >= 1024 && port <= 65535 )) || { echo "Invalid port."; return; }
  cat >/etc/systemd/system/clvps-ws.service <<EOF
[Unit]
Description=PLAN B NET SSH WebSocket bridge
After=network.target
[Service]
Type=simple
ExecStart=/usr/bin/python3 /usr/local/lib/clvps/clvpsctl.py ws-server $port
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
  systemctl --no-pager --full status clvps-ws || true
  echo "WebSocket bridge installed on TCP $port; OpenSSH still enforces SSH password/key authentication on port 22."
  echo "The bridge applies handshake validation, frame-size limits and a concurrent-session limit."
}
