#!/usr/bin/env bash
set -Eeuo pipefail

source /usr/local/lib/clvps/core.sh

xray_setup() {
    clvps_root || return 1
    if ! command -v xray >/dev/null 2>&1; then
        apt-get update
        apt-get install -y curl ca-certificates
        # Resolve the official latest-release redirect to a version tag first.
        # Passing that explicit tag avoids the installer's GitHub Releases API lookup,
        # which can be rate-limited on fresh VPS/CI networks.
        local xray_version
        xray_version="$(curl -fsSL -o /dev/null -w '%{url_effective}' https://github.com/XTLS/Xray-core/releases/latest | awk -F/ '{print $NF}')"
        [[ "$xray_version" =~ ^v[0-9] ]] || { clvps_die "Could not resolve the official Xray release version."; return 1; }
        bash -c "$(curl -fL --retry 3 https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install --version "$xray_version"
    fi
    install -d -m 0755 /usr/local/etc/xray
    python3 /usr/local/lib/clvps/clvpsctl.py xray-init
    xray run -test -c /usr/local/etc/xray/config.json
    systemctl enable xray
    systemctl restart xray
    systemctl is-active --quiet xray || {
        journalctl -u xray -n 50 --no-pager
        clvps_die "Xray did not start."
    }
    if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then ufw allow 8081/tcp; fi
    echo "Xray is active: VLESS REALITY backend 127.0.0.1:1443 (public TCP 443 via HAProxy); VMess WS TCP 8081 path /planb-ws."
    echo "SSH WebSocket uses TCP 80 and forwards SSH sessions to Dropbear 2019.78. Open the required ports in your firewall."
}

trojan_setup() {
    clvps_root
    local domain="${1:-}" cert="${2:-}" key="${3:-}"
    if [[ -z "$domain" ]]; then
        read -r -p "Domain covered by your certificate: " domain
    fi
    cert="${cert:-/etc/letsencrypt/live/${domain}/fullchain.pem}"
    key="${key:-/etc/letsencrypt/live/${domain}/privkey.pem}"
    if [[ ! -s "$cert" ]]; then
        read -r -p "Full-chain certificate path [$cert]: " entered_cert
        cert="${entered_cert:-$cert}"
    fi
    if [[ ! -s "$key" ]]; then
        read -r -p "Private-key path [$key]: " entered_key
        key="${entered_key:-$key}"
    fi
    local backup_dir="/var/backups/clvps"
    local backup config cert_pub key_pub

    [[ "$domain" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$ ]] || { clvps_die "Enter a valid domain name (not an IP address)."; return 1; }
    [[ -s "$cert" && -s "$key" ]] || { clvps_die "Certificate or private key file is missing/empty."; return 1; }
    command -v openssl >/dev/null 2>&1 || { clvps_die "OpenSSL is required."; return 1; }

    openssl x509 -in "$cert" -noout >/dev/null 2>&1 ||
        { clvps_die "The certificate cannot be parsed."; return 1; }
    openssl pkey -in "$key" -noout >/dev/null 2>&1 ||
        { clvps_die "The private key cannot be parsed."; return 1; }
    openssl x509 -in "$cert" -checkend 0 -noout >/dev/null 2>&1 ||
        { clvps_die "The certificate is expired."; return 1; }
    openssl x509 -in "$cert" -noout -checkhost "$domain" >/dev/null 2>&1 ||
        { clvps_die "The certificate does not cover ${domain}."; return 1; }

    cert_pub="$(mktemp)"
    key_pub="$(mktemp)"
    trap 'rm -f "$cert_pub" "$key_pub"' RETURN
    openssl x509 -in "$cert" -pubkey -noout | openssl pkey -pubin -outform DER >"$cert_pub"
    openssl pkey -in "$key" -pubout -outform DER >"$key_pub"
    cmp -s "$cert_pub" "$key_pub" || { clvps_die "Certificate and private key do not match."; return 1; }
    rm -f "$cert_pub" "$key_pub"
    trap - RETURN

    config="/usr/local/etc/xray/config.json"
    [[ -s "$config" ]] || { clvps_die "Xray config not found. Run Xray setup first."; return 1; }
    install -d -m 0700 "$backup_dir"
    backup="${backup_dir}/xray-before-trojan-$(date +%Y%m%d-%H%M%S).json"
    cp -a "$config" "$backup"
    chmod 0600 "$backup"

    if ! python3 /usr/local/lib/clvps/clvpsctl.py trojan-add "$domain" "$cert" "$key"; then
        cp -a "$backup" "$config"
        clvps_die "Trojan configuration failed; previous Xray config restored."
        return 1
    fi

    if ! xray run -test -c "$config" || ! systemctl restart xray || ! systemctl is-active --quiet xray; then
        cp -a "$backup" "$config"
        if xray run -test -c "$config"; then
            systemctl restart xray || true
        fi
        journalctl -u xray -n 50 --no-pager || true
        clvps_die "Trojan activation failed; previous Xray config restored."
        return 1
    fi

    if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then ufw allow 8443/tcp; fi
    echo "Trojan is active on TCP 8443 for ${domain}."
    echo "Ensure TCP 8443 is allowed in the provider firewall."
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    case "${1:-}" in
        setup) xray_setup ;;
        trojan) shift; trojan_setup "$@" ;;
        *) echo "Usage: $0 setup | trojan DOMAIN [CERT_FILE] [KEY_FILE]"; exit 2 ;;
    esac
fi
