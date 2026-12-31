#!/usr/bin/env python3
import base64
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import urllib.parse
import uuid
from pathlib import Path

CFG = Path("/usr/local/etc/xray/config.json")
DB = Path("/var/lib/clvps/users.tsv")
META = Path("/etc/clvps/xray-admin.json")


def run(*cmd):
    return subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT).strip()


def parse_x25519_output(output):
    """Accept old and current Xray x25519 text labels."""
    values = {}
    for line in output.replace("\r", "").splitlines():
        if ":" not in line:
            continue
        label, value = line.split(":", 1)
        key = re.sub(r"[^a-z]", "", label.lower())
        value = value.strip()
        if key.startswith("privatekey"):
            values["private"] = value
        elif key.startswith("password") or key.startswith("publickey"):
            values["public"] = value

    private = values.get("private")
    public = values.get("public")
    if not private or not public:
        raise ValueError("Xray output did not contain both private and public key labels.")

    def valid_key(value, name):
        try:
            raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        except Exception as exc:
            raise ValueError(f"Invalid {name} encoding from Xray.") from exc
        if len(raw) != 32:
            raise ValueError(f"Xray {name} must decode to exactly 32 bytes.")
        return value

    return valid_key(private, "private key"), valid_key(public, "public key")


def backup_file(path, label):
    """Keep a root-only timestamped copy before replacing an existing file."""
    import shutil
    if not path.exists():
        return None
    backup_dir = Path("/var/backups/clvps")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = __import__("datetime").datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = backup_dir / f"{label}-{stamp}.bak"
    shutil.copy2(path, target)
    os.chmod(target, 0o600)
    return target



def xray_init():
    CFG.parent.mkdir(parents=True, exist_ok=True)
    try:
        output = run("xray", "x25519")
        private, public = parse_x25519_output(output)
    except Exception as exc:
        raise SystemExit("Could not generate/parse Xray REALITY keys: " + str(exc))

    uid = str(uuid.uuid4())
    short = secrets.token_hex(8)
    vmess_uid = str(uuid.uuid4())

    # Preserve unrelated settings and services already present in Xray.
    if CFG.exists():
        try:
            cfg = json.loads(CFG.read_text(encoding="utf-8"))
        except Exception as exc:
            raise SystemExit("Existing Xray config is unreadable; it was not changed: " + str(exc))
        if not isinstance(cfg, dict):
            raise SystemExit("Existing Xray config is not a JSON object; it was not changed.")
    else:
        cfg = {"log": {"loglevel": "warning"}, "inbounds": [], "outbounds": [
            {"protocol": "freedom", "tag": "direct"},
            {"protocol": "blackhole", "tag": "blocked"}
        ]}

    inbounds = cfg.setdefault("inbounds", [])
    if not isinstance(inbounds, list):
        raise SystemExit("Existing Xray inbounds is not a list; config left unchanged.")

    kept = []
    for inbound in inbounds:
        protocol = str(inbound.get("protocol", "")).lower()
        stream = inbound.get("streamSettings", {})
        port = inbound.get("port")
        path = (stream.get("wsSettings") or {}).get("path", "")
        is_managed_reality = protocol == "vless" and stream.get("security") == "reality" and port == 443
        is_managed_vmess = protocol == "vmess" and path == "/planb-ws"
        if not (is_managed_reality or is_managed_vmess):
            kept.append(inbound)

    reality_inbound = {
      "tag": "clvps-vless-reality",
      "listen": "0.0.0.0",
      "port": 443,
      "protocol": "vless",
      "settings": {
        "clients": [{"id": uid, "email": "admin@planbnet", "flow": "xtls-rprx-vision"}],
        "decryption": "none"
      },
      "streamSettings": {
        "network": "raw",
        "security": "reality",
        "realitySettings": {
          "show": False,
          "target": "www.microsoft.com:443",
          "serverNames": ["www.microsoft.com"],
          "privateKey": private,
          "shortIds": [short]
        }
      }
    }

    # Public VMess WS listener uses 8081; SSH WebSocket defaults to 8080.
    vmess_inbound = {
      "tag": "clvps-vmess-ws",
      "listen": "0.0.0.0",
      "port": 8081,
      "protocol": "vmess",
      "settings": {
        "clients": [{"id": vmess_uid, "alterId": 0, "email": "admin@planbnet"}],
        "disableInsecureEncryption": True
      },
      "streamSettings": {
        "network": "ws",
        "security": "none",
        "wsSettings": {"path": "/planb-ws"}
      }
    }
    cfg["inbounds"] = kept + [reality_inbound, vmess_inbound]
    cfg.setdefault("outbounds", [
        {"protocol": "freedom", "tag": "direct"},
        {"protocol": "blackhole", "tag": "blocked"}
    ])

    META.parent.mkdir(parents=True, exist_ok=True)
    old_meta = {}
    if META.exists():
        try:
            old_meta = json.loads(META.read_text(encoding="utf-8"))
            if not isinstance(old_meta, dict):
                old_meta = {}
        except Exception as exc:
            raise SystemExit("Existing Xray metadata is unreadable; no files changed: " + str(exc))
    meta = dict(old_meta)
    meta.update({
      "vless_uuid": uid,
      "reality_private": private,
      "reality_public": public,
      "short_id": short,
      "server_name": "www.microsoft.com",
      "vmess_uuid": vmess_uid,
      "vmess_port": 8081,
      "vmess_path": "/planb-ws"
    })

    fd, candidate = tempfile.mkstemp(prefix="clvps-xray-", suffix=".json", dir=str(CFG.parent))
    meta_tmp = META.with_suffix(".json.tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(cfg, handle, indent=2)
            handle.write("\n")
        os.chmod(candidate, 0o600)
        validation = subprocess.run(
            ["xray", "run", "-test", "-c", candidate],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
        if validation.returncode != 0:
            raise SystemExit("Xray rejected the candidate config; existing config was left unchanged:\n" + validation.stdout[-4000:])

        meta_tmp.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        os.chmod(meta_tmp, 0o600)

        # Back up both current files before either is replaced.
        cfg_backup = backup_file(CFG, "xray-config")
        meta_backup = backup_file(META, "xray-metadata")
        try:
            os.replace(candidate, CFG)
            candidate = None
            os.replace(meta_tmp, META)
        except Exception:
            import shutil
            if cfg_backup and cfg_backup.exists():
                shutil.copy2(cfg_backup, CFG)
            elif CFG.exists():
                CFG.unlink()
            if meta_backup and meta_backup.exists():
                shutil.copy2(meta_backup, META)
            raise

    finally:
        if candidate and os.path.exists(candidate):
            os.unlink(candidate)
        if meta_tmp.exists():
            meta_tmp.unlink()

    print("Xray configuration validated and installed.")
    print("VLESS REALITY + Vision: TCP 443.")
    print("VMess WebSocket: public TCP 8081, path /planb-ws.")
    print("Existing unrelated Xray inbounds/outbounds were preserved.")
    print("Existing config and metadata backups are in /var/backups/clvps/ (when prior files existed).")



def trojan_add(domain, cert, key):
    try:
        cfg = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit("Cannot read current Xray config: " + str(exc))
    if any(i.get("protocol") == "trojan" for i in cfg.get("inbounds", [])):
        raise SystemExit("Trojan inbound already exists; refusing to create a duplicate.")
    password = secrets.token_urlsafe(24)
    cfg.setdefault("inbounds", []).append({
      "tag": "clvps-trojan",
      "listen": "0.0.0.0", "port": 8443, "protocol": "trojan",
      "settings": {"clients": [{"password": password}]},
      "streamSettings": {
        "network": "raw", "security": "tls",
        "tlsSettings": {
          "serverName": domain,
          "certificates": [{"certificateFile": cert, "keyFile": key}]
        }
      }
    })
    fd, candidate = tempfile.mkstemp(prefix="clvps-trojan-", suffix=".json", dir=str(CFG.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(cfg, handle, indent=2)
            handle.write("\n")
        os.chmod(candidate, 0o600)
        check = subprocess.run(["xray", "run", "-test", "-c", candidate], text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if check.returncode:
            raise SystemExit("Xray rejected Trojan config; active config unchanged:\n" + check.stdout[-4000:])
        backup_file(CFG, "xray-config")
        os.replace(candidate, CFG)
        candidate = None
    finally:
        if candidate and os.path.exists(candidate):
            os.unlink(candidate)
    print("Trojan added on TCP 8443. Client link: clvps-client SERVER_IP_OR_HOST")


def ws_server(port):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import socket
    import threading
    import hashlib
    import struct

    max_clients = threading.BoundedSemaphore(128)

    def recv_exact(sock, n):
        chunks = []
        while n:
            part = sock.recv(n)
            if not part:
                raise ConnectionError("peer closed")
            chunks.append(part)
            n -= len(part)
        return b"".join(chunks)

    def read_frame(sock):
        h = recv_exact(sock, 2)
        b1, b2 = h[0], h[1]
        opcode = b1 & 0x0f
        if not (b2 & 0x80):
            raise ValueError("client WebSocket frames must be masked")
        length = b2 & 0x7f
        if length == 126:
            length = struct.unpack("!H", recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", recv_exact(sock, 8))[0]
        if length > 1024 * 1024:
            raise ValueError("frame too large")
        mask = recv_exact(sock, 4)
        data = recv_exact(sock, length)
        data = bytes(v ^ mask[i % 4] for i, v in enumerate(data))
        if opcode >= 8 and (length > 125 or not (b1 & 0x80)):
            raise ValueError("invalid control frame")
        return opcode, data

    def send_frame(sock, payload, opcode=2):
        n = len(payload)
        if n > 1024 * 1024:
            raise ValueError("outgoing frame too large")
        if n < 126:
            head = bytes([0x80 | opcode, n])
        elif n < 65536:
            head = bytes([0x80 | opcode, 126]) + struct.pack("!H", n)
        else:
            head = bytes([0x80 | opcode, 127]) + struct.pack("!Q", n)
        sock.sendall(head + payload)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            if not max_clients.acquire(blocking=False):
                self.send_error(503, "WebSocket session limit reached")
                return
            upstream = None
            client = self.connection
            try:
                client.settimeout(300)
                key = self.headers.get("Sec-WebSocket-Key", "")
                try:
                    decoded = base64.b64decode(key, validate=True)
                except Exception:
                    decoded = b""
                if (self.headers.get("Upgrade", "").lower() != "websocket"
                    or "upgrade" not in self.headers.get("Connection", "").lower()
                    or self.headers.get("Sec-WebSocket-Version") != "13"
                    or len(decoded) != 16):
                    self.send_error(400, "Invalid WebSocket handshake")
                    return
                accept = base64.b64encode(hashlib.sha1(
                    (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()
                ).digest()).decode()
                self.send_response(101, "Switching Protocols")
                self.send_header("Upgrade", "websocket")
                self.send_header("Connection", "Upgrade")
                self.send_header("Sec-WebSocket-Accept", accept)
                self.end_headers()
                upstream = socket.create_connection(("127.0.0.1", 22), timeout=10)
                upstream.settimeout(300)

                def client_to_ssh():
                    try:
                        while True:
                            opcode, data = read_frame(client)
                            if opcode == 8:
                                break
                            if opcode == 9:
                                send_frame(client, data, 10)
                            elif opcode in (1, 2, 0) and data:
                                upstream.sendall(data)
                    except (OSError, ConnectionError, ValueError):
                        pass
                    finally:
                        try:
                            upstream.shutdown(socket.SHUT_WR)
                        except OSError:
                            pass

                thread = threading.Thread(target=client_to_ssh, daemon=True)
                thread.start()
                try:
                    while True:
                        data = upstream.recv(65536)
                        if not data:
                            break
                        send_frame(client, data, 2)
                except (OSError, ValueError):
                    pass
                finally:
                    try:
                        client.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    thread.join(timeout=1)
            except (OSError, ConnectionError):
                pass
            finally:
                if upstream is not None:
                    upstream.close()
                max_clients.release()

        def log_message(self, *args):
            pass

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

    Server(("0.0.0.0", int(port)), Handler).serve_forever()



def client_info(server):
    if not server or any(ch.isspace() for ch in server) or "/" in server:
        raise SystemExit("Provide a valid server IP address or hostname.")
    try:
        cfg = json.loads(CFG.read_text())
    except FileNotFoundError:
        raise SystemExit("Xray config not found. Install/configure Xray first.")
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit("Cannot read Xray config: " + str(exc))
    try:
        meta = json.loads(META.read_text())
    except FileNotFoundError:
        meta = {}
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit("Cannot read Xray metadata: " + str(exc))

    found = False
    for inbound in cfg.get("inbounds", []):
        protocol = inbound.get("protocol", "").lower()
        stream = inbound.get("streamSettings", {})
        listen = inbound.get("listen", "0.0.0.0")
        port = inbound.get("port")
        settings = inbound.get("settings", {})

        if protocol == "vless" and stream.get("security") == "reality":
            reality = stream.get("realitySettings", {})
            for client in settings.get("clients", []):
                uid = client.get("id")
                public_key = meta.get("reality_public")
                short_ids = reality.get("shortIds") or []
                server_names = reality.get("serverNames") or []
                if not (uid and public_key and short_ids and server_names and port):
                    continue
                params = {
                    "encryption": "none", "security": "reality",
                    "sni": server_names[0], "fp": "chrome", "pbk": public_key,
                    "sid": short_ids[0], "type": stream.get("network", "raw")
                }
                if client.get("flow"):
                    params["flow"] = client["flow"]
                query = urllib.parse.urlencode(params)
                label = urllib.parse.quote(client.get("email", "PLAN B NET"), safe="")
                print(f"VLESS REALITY: vless://{uid}@{server}:{port}?{query}#{label}")
                found = True

        elif protocol == "vmess":
            ws = stream.get("wsSettings", {})
            path = ws.get("path", "")
            if not (port and path and settings.get("clients")):
                continue
            if listen in ("127.0.0.1", "::1", "localhost"):
                print(f"VMess is localhost-only on {listen}:{port}; no public link generated.")
                continue
            for client in settings.get("clients", []):
                uid = client.get("id")
                if not uid:
                    continue
                vmess_config = {
                    "v": "2",
                    "ps": client.get("email", "PLAN B NET VMess"),
                    "add": server,
                    "port": str(port),
                    "id": uid,
                    "aid": str(client.get("alterId", 0)),
                    "scy": "auto",
                    "net": "ws",
                    "type": "none",
                    "host": ws.get("host", ""),
                    "path": path,
                    "tls": "",
                    "sni": "",
                    "alpn": "",
                    "fp": ""
                }
                encoded = base64.b64encode(json.dumps(vmess_config, separators=(",", ":")).encode()).decode()
                print("VMess WebSocket: vmess://" + encoded)
                found = True

        elif protocol == "trojan":
            tls = stream.get("tlsSettings", {})
            domain = tls.get("serverName")
            for client in settings.get("clients", []):
                password = client.get("password")
                if not (password and port):
                    continue
                host = domain or server
                label = urllib.parse.quote("PLAN B NET Trojan", safe="")
                print(f"Trojan: trojan://{urllib.parse.quote(password, safe='')}@{server}:{port}?security=tls&sni={urllib.parse.quote(host, safe='')}#{label}")
                found = True

    if not found:
        print("No complete externally usable VLESS REALITY, VMess WS, or Trojan client entry was found.")
        print("Check that the Xray service is configured and the required client metadata exists.")



def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        raise SystemExit("Usage: clvpsctl.py xray-init | trojan-add DOMAIN CERT KEY | ws-server PORT | client-info SERVER")
    command, *args = argv
    try:
        if command == "xray-init" and not args:
            xray_init()
        elif command == "trojan-add" and len(args) == 3:
            trojan_add(*args)
        elif command == "ws-server" and len(args) == 1:
            if not args[0].isdigit() or not (1024 <= int(args[0]) <= 65535):
                raise SystemExit("WebSocket port must be between 1024 and 65535.")
            ws_server(int(args[0]))
        elif command == "client-info" and len(args) == 1:
            client_info(args[0])
        else:
            raise SystemExit("Invalid command or arguments. Run without arguments for usage.")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"CLVPS operation failed: {exc}") from exc


if __name__ == "__main__":
    main()
