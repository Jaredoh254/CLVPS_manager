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
    cfg = {
      "log": {"loglevel": "warning"},
      "inbounds": [
        {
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
        },
        {
          "listen": "127.0.0.1",
          "port": 10000,
          "protocol": "vmess",
          "settings": {
            "clients": [{"id": vmess_uid, "alterId": 0}],
            "disableInsecureEncryption": True
          },
          "streamSettings": {
            "network": "ws",
            "security": "none",
            "wsSettings": {"path": "/planb-ws"}
          }
        }
      ],
      "outbounds": [
        {"protocol": "freedom", "tag": "direct"},
        {"protocol": "blackhole", "tag": "blocked"}
      ]
    }

    META.parent.mkdir(parents=True, exist_ok=True)
    meta = {
      "vless_uuid": uid,
      "reality_private": private,
      "reality_public": public,
      "short_id": short,
      "server_name": "www.microsoft.com",
      "vmess_uuid": vmess_uid
    }

    # Validate the candidate before replacing an existing working config.
    fd, candidate = tempfile.mkstemp(prefix="clvps-xray-", suffix=".json", dir=str(CFG.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(cfg, handle, indent=2)
            handle.write("\n")
        os.chmod(candidate, 0o600)
        try:
            validation = subprocess.run(
                ["xray", "run", "-test", "-c", candidate],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )
        except FileNotFoundError:
            raise SystemExit("Xray binary disappeared before configuration validation.")
        if validation.returncode != 0:
            raise SystemExit("Xray rejected the generated configuration; existing config was left unchanged:\n" + validation.stdout[-4000:])
        os.replace(candidate, CFG)
        candidate = None
        tmp_meta = META.with_suffix(".json.tmp")
        tmp_meta.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        os.chmod(tmp_meta, 0o600)
        os.replace(tmp_meta, META)
    finally:
        if candidate and os.path.exists(candidate):
            os.unlink(candidate)

    print("Xray config validated and installed.")
    print("VLESS REALITY uses RAW transport with Vision flow.")
    print("Private key and client metadata are stored root-only.")


def trojan_add(domain, cert, key):
    cfg = json.loads(CFG.read_text())
    if any(i.get("protocol") == "trojan" for i in cfg["inbounds"]):
        raise SystemExit("Trojan inbound already exists.")
    cfg["inbounds"].append({
      "listen": "0.0.0.0", "port": 8443, "protocol": "trojan",
      "settings": {"clients": [{"password": secrets.token_urlsafe(24)}]},
      "streamSettings": {
        "network": "raw", "security": "tls",
        "tlsSettings": {
          "serverName": domain,
          "certificates": [{"certificateFile": cert, "keyFile": key}]
        }
      }
    })
    candidate = CFG.with_suffix(".json.tmp")
    candidate.write_text(json.dumps(cfg, indent=2) + "\n")
    os.chmod(candidate, 0o600)
    check = subprocess.run(["xray", "run", "-test", "-c", str(candidate)], text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if check.returncode:
        candidate.unlink(missing_ok=True)
        raise SystemExit("Xray rejected Trojan config; active config unchanged:\n" + check.stdout[-4000:])
    os.replace(candidate, CFG)
    print("Trojan added on TCP 8443. Client link can be displayed with clvps-client SERVER_IP_OR_HOST.")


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
                    print("VLESS REALITY: incomplete client metadata; link not generated.")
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

        elif protocol == "vmess":
            if listen in ("127.0.0.1", "::1", "localhost"):
                print(f"VMess: configured on {listen}:{port} only; not publicly reachable. No public client link generated.")
            else:
                print("VMess: public inbound detected, but this build does not yet validate its public WebSocket front-end; no link generated.")

    if not found:
        print("No complete externally usable VLESS REALITY or Trojan client entry was found.")
        print("Check that the required Xray public key, UUID, and TLS settings exist.")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "xray-init":
        xray_init()
    elif len(sys.argv) > 1 and sys.argv[1] == "trojan-add":
        trojan_add(*sys.argv[2:5])
    elif len(sys.argv) > 1 and sys.argv[1] == "ws-server":
        ws_server(sys.argv[2])
    elif len(sys.argv) > 1 and sys.argv[1] == "client-info" and len(sys.argv) == 3:
        client_info(sys.argv[2])
    else:
        raise SystemExit("Usage: clvpsctl.py {xray-init|trojan-add|ws-server|client-info SERVER}")
