#!/usr/bin/env bash
set -Eeuo pipefail

# CLVPS Manager Phase 2 protocol module - PLAN B NET
# Adds VLESS REALITY and VMess WebSocket to an existing CLVPS bootstrap.
# It does not overwrite SSH/Dropbear settings. Trojan/TLS is intentionally
# deferred until a real domain and certificate are configured.

[[ ${EUID} -eq 0 ]] || { echo 'Run as root.'; exit 1; }
. /etc/os-release
[[ ${ID:-} == ubuntu && ${VERSION_ID:-} == 24.04 ]] || { echo 'Requires Ubuntu 24.04 LTS.'; exit 1; }
command -v xray >/dev/null 2>&1 || { echo 'Xray is not installed. Install the CLVPS bootstrap first.'; exit 1; }

XRAY_BIN="$(command -v xray)"
XRAY_CONFIG="/usr/local/etc/xray/config.json"
[[ -d /usr/local/etc/xray ]] || install -d -m 0755 /usr/local/etc/xray
install -d -m 0700 /etc/clvps /var/lib/clvps

# Locate the service's active config before making any change.
if ! systemctl cat xray 2>/dev/null | grep -Eq '/usr/local/etc/xray/(config\.json|)'; then
  echo 'The installed Xray service does not clearly use /usr/local/etc/xray/config.json.'
  echo 'No changes made. Please resolve the service config path first.'
  exit 1
fi

if [[ -f "$XRAY_CONFIG" ]]; then
  cp -a "$XRAY_CONFIG" "${XRAY_CONFIG}.backup.$(date +%Y%m%d%H%M%S)"
fi

# Xray's x25519 command output labels differ slightly between releases.
KEY_OUTPUT="$($XRAY_BIN x25519 2>&1)"
PRIVATE_KEY="$(printf '%s\n' "$KEY_OUTPUT" | awk -F': *' '/PrivateKey:|Private key:/{print $2; exit}')"
PUBLIC_KEY="$(printf '%s\n' "$KEY_OUTPUT" | awk -F': *' '/Password:|PublicKey:|Public key:/{print $2; exit}')"
if [[ -z "$PRIVATE_KEY" || -z "$PUBLIC_KEY" ]]; then
  echo 'Could not parse Xray REALITY key output. No configuration installed.'
  printf '%s\n' "$KEY_OUTPUT"
  exit 1
fi

UUID="$(cat /proc/sys/kernel/random/uuid)"
SHORT_ID="$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
PUBLIC_IP="$(curl -4fsS --max-time 6 https://api.ipify.org 2>/dev/null || true)"
[[ -n "$PUBLIC_IP" ]] || PUBLIC_IP="$(hostname -I | awk '{print $1}')"
[[ -n "$PUBLIC_IP" ]] || { echo 'Could not determine public IPv4 address.'; exit 1; }

cat > /etc/clvps/protocols.env <<EOF2
PUBLIC_IP='$PUBLIC_IP'
VLESS_UUID='$UUID'
VLESS_PRIVATE_KEY='$PRIVATE_KEY'
VLESS_PUBLIC_KEY='$PUBLIC_KEY'
VLESS_SHORT_ID='$SHORT_ID'
VLESS_PORT='443'
VMESS_PORT='10000'
VMESS_UUID='$UUID'
REALITY_SNI='www.microsoft.com'
EOF2
chmod 0600 /etc/clvps/protocols.env

# Build a minimal, valid Xray configuration. Existing unknown inbounds are
# not merged because their semantics cannot safely be inferred automatically.
python3 - <<'PY'
import json, os
p='/etc/clvps/protocols.env'
vals={}
for line in open(p):
    line=line.strip()
    if not line or '=' not in line: continue
    k,v=line.split('=',1); vals[k]=v.strip("'")
config={
  "log":{"loglevel":"warning"},
  "inbounds":[
    {"tag":"clvps-vless-reality","listen":"0.0.0.0","port":443,"protocol":"vless",
     "settings":{"clients":[{"id":vals['VLESS_UUID'],"flow":"xtls-rprx-vision"}],"decryption":"none"},
     "streamSettings":{"network":"tcp","security":"reality","realitySettings":{
       "show":False,"dest":"www.microsoft.com:443","xver":0,
       "serverNames":[vals['REALITY_SNI']],"privateKey":vals['VLESS_PRIVATE_KEY'],
       "shortIds":[vals['VLESS_SHORT_ID']]}}},
    {"tag":"clvps-vmess-ws","listen":"0.0.0.0","port":10000,"protocol":"vmess",
     "settings":{"clients":[{"id":vals['VMESS_UUID'],"alterId":0}]},
     "streamSettings":{"network":"ws","security":"none","wsSettings":{"path":"/vmess"}}}
  ],
  "outbounds":[{"protocol":"freedom","tag":"direct"},{"protocol":"blackhole","tag":"blocked"}],
  "routing":{"domainStrategy":"IPIfNonMatch","rules":[{"type":"field","ip":["geoip:private"],"outboundTag":"blocked"}]}
}
os.makedirs('/usr/local/etc/xray',exist_ok=True)
tmp='/usr/local/etc/xray/config.json.clvps-tmp'
with open(tmp,'w') as f: json.dump(config,f,indent=2); f.write('\n')
os.chmod(tmp,0o600)
os.replace(tmp,'/usr/local/etc/xray/config.json')
PY

# Validate before restarting. Restore the prior config if validation fails.
if ! "$XRAY_BIN" run -test -config "$XRAY_CONFIG"; then
  latest="$(ls -1t "${XRAY_CONFIG}".backup.* 2>/dev/null | head -1 || true)"
  if [[ -n "$latest" ]]; then cp -a "$latest" "$XRAY_CONFIG"; else rm -f "$XRAY_CONFIG"; fi
  echo 'Xray config validation failed; previous config restored.'
  exit 1
fi
systemctl enable xray >/dev/null
systemctl restart xray
sleep 2
if ! systemctl is-active --quiet xray; then
  echo 'Xray did not become active. Check: journalctl -u xray -n 50 --no-pager'
  exit 1
fi

cat > /usr/local/sbin/clvps-protocols <<'MENU'
#!/usr/bin/env bash
set -Eeuo pipefail
source /etc/clvps/protocols.env
case "${1:-show}" in
  show)
    echo 'PLAN B NET - ACTIVE PROTOCOLS'
    echo "Public IP: $PUBLIC_IP"
    echo "VLESS REALITY: TCP/$VLESS_PORT (recommended)"
    echo "VMess WebSocket: TCP/$VMESS_PORT, path /vmess"
    echo 'Trojan TLS: not enabled (requires a domain and trusted certificate)'
    echo 'SSH WebSocket: not enabled in this phase'
    ;;
  links)
    echo 'VLESS REALITY link:'
    printf 'vless://%s@%s:%s?encryption=none&flow=xtls-rprx-vision&security=reality&sni=%s&fp=chrome&pbk=%s&sid=%s&type=tcp&headerType=none#PLAN-B-NET-VLESS\n' "$VLESS_UUID" "$PUBLIC_IP" "$VLESS_PORT" "$REALITY_SNI" "$VLESS_PUBLIC_KEY" "$VLESS_SHORT_ID"
    echo
    echo 'VMess WebSocket link:'
    python3 - <<'PY'
import os,json,base64
v={}
for line in open('/etc/clvps/protocols.env'):
 k,x=line.strip().split('=',1); v[k]=x.strip("'")
obj={"v":"2","ps":"PLAN-B-NET-VMESS-WS","add":v['PUBLIC_IP'],"port":v['VMESS_PORT'],"id":v['VMESS_UUID'],"aid":"0","scy":"auto","net":"ws","type":"none","host":"","path":"/vmess","tls":"","sni":""}
print('vmess://'+base64.b64encode(json.dumps(obj,separators=(',',':')).encode()).decode())
PY
    ;;
  *) echo 'Usage: clvps-protocols [show|links]'; exit 2 ;;
esac
MENU
chmod 0755 /usr/local/sbin/clvps-protocols

# Add a menu entry without replacing the existing SSH manager.
if [[ -f /usr/local/sbin/clvps ]] && ! grep -q 'clvps-protocols' /usr/local/sbin/clvps; then
  echo 'Protocol module installed. Run clvps-protocols show or clvps-protocols links.'
  echo 'The existing clvps menu was left unchanged to avoid overwriting local edits.'
fi

echo 'Phase 2 installed: VLESS REALITY and VMess WebSocket.'
echo 'Check listeners: ss -lntp | grep -E ":(443|10000)\\b"'
echo 'Show status: clvps-protocols show'
echo 'Get client links: clvps-protocols links'
echo 'Ensure TCP 443 and 10000 are allowed in the VPS provider firewall and UFW, if enabled.'
