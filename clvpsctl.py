#!/usr/bin/env python3
import base64
import fcntl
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

    managed_tags = {"clvps-vless-reality", "clvps-vmess-ws"}
    existing = {
        item.get("tag"): item for item in inbounds
        if isinstance(item, dict) and item.get("tag") in managed_tags
    }
    for port in (443, 1443, 8081):
        if any(
            isinstance(item, dict) and item.get("tag") not in managed_tags
            and item.get("port") == port
            for item in inbounds
        ):
            raise SystemExit(
                f"TCP port {port} is already assigned to an unrelated Xray inbound; "
                "existing configuration was not changed."
            )

    old_meta = {}
    if META.exists():
        try:
            old_meta = json.loads(META.read_text(encoding="utf-8"))
            if not isinstance(old_meta, dict):
                raise ValueError("metadata is not an object")
        except Exception as exc:
            raise SystemExit("Existing Xray metadata is unreadable; no files changed: " + str(exc))

    old_reality = existing.get("clvps-vless-reality")
    if old_reality:
        old_stream = old_reality.get("streamSettings", {})
        old_reality_settings = old_stream.get("realitySettings", {})
        private = old_reality_settings.get("privateKey")
        short_ids = old_reality_settings.get("shortIds") or []
        public = old_meta.get("reality_public")
        if not private or not public or not short_ids:
            raise SystemExit(
                "Existing managed REALITY settings are incomplete. Refusing to rotate keys "
                "or overwrite customer access; repair metadata first."
            )
        try:
            parse_x25519_output(f"Private key: {private}\nPublic key: {public}")
        except ValueError as exc:
            raise SystemExit("Existing REALITY key metadata is invalid: " + str(exc))
        short = short_ids[0]
    else:
        try:
            output = run("xray", "x25519")
            private, public = parse_x25519_output(output)
        except Exception as exc:
            raise SystemExit("Could not generate/parse Xray REALITY keys: " + str(exc))
        short = secrets.token_hex(8)

    uid = old_meta.get("vless_uuid") or str(uuid.uuid4())
    vmess_uid = old_meta.get("vmess_uuid") or str(uuid.uuid4())
    vless_clients = []
    vmess_clients = []
    if old_reality:
        vless_clients = old_reality.get("settings", {}).get("clients", [])
        if not isinstance(vless_clients, list):
            raise SystemExit("Existing managed VLESS clients are invalid; config left unchanged.")
    old_vmess = existing.get("clvps-vmess-ws")
    if old_vmess:
        vmess_clients = old_vmess.get("settings", {}).get("clients", [])
        if not isinstance(vmess_clients, list):
            raise SystemExit("Existing managed VMess clients are invalid; config left unchanged.")

    reality_inbound = {
      "tag": "clvps-vless-reality",
      "listen": "127.0.0.1",
      "port": 1443,
      "protocol": "vless",
      "settings": {"clients": vless_clients, "decryption": "none"},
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
    vmess_inbound = {
      "tag": "clvps-vmess-ws",
      "listen": "0.0.0.0",
      "port": 8081,
      "protocol": "vmess",
      "settings": {
        "clients": vmess_clients,
        "disableInsecureEncryption": True
      },
      "streamSettings": {
        "network": "ws",
        "security": "none",
        "wsSettings": {"path": "/planb-ws"}
      }
    }
    kept = [
        item for item in inbounds
        if not (isinstance(item, dict) and item.get("tag") in managed_tags)
    ]
    cfg["inbounds"] = kept + [reality_inbound, vmess_inbound]
    cfg.setdefault("outbounds", [
        {"protocol": "freedom", "tag": "direct"},
        {"protocol": "blackhole", "tag": "blocked"}
    ])

    META.parent.mkdir(parents=True, exist_ok=True)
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
    print("VLESS REALITY + Vision: internal TCP 127.0.0.1:1443; public TCP 443 is handled by the CLVPS TLS router.")
    print("VMess WebSocket: public TCP 8081, path /planb-ws.")
    print("Existing unrelated inbounds/outbounds and managed customer clients were preserved.")
    print("Existing config and metadata backups are in /var/backups/clvps/ (when prior files existed).")


def trojan_add(domain, cert, key):
    try:
        cfg = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit("Cannot read current Xray config: " + str(exc))
    if any(i.get("tag") == "clvps-trojan" for i in cfg.get("inbounds", []) if isinstance(i, dict)):
        raise SystemExit("CLVPS Trojan inbound already exists; refusing to create a duplicate.")
    # Start with no unmanaged/default credential. All Trojan credentials must
    # be created through the protocol account manager so expiry, renewal and
    # deletion operate on every usable account.
    cfg.setdefault("inbounds", []).append({
      "tag": "clvps-trojan",
      "listen": "0.0.0.0", "port": 8443, "protocol": "trojan",
      "settings": {"clients": []},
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


def ws_server(port, ssh_port=2222, bind_host="0.0.0.0"):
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

    def read_message(sock, client_sock):
        """Read one complete masked client message, handling fragmentation and ping/pong."""
        fragments = []
        message_opcode = None
        total = 0
        while True:
            h = recv_exact(sock, 2)
            b1, b2 = h[0], h[1]
            fin = bool(b1 & 0x80)
            if b1 & 0x70:
                raise ValueError("reserved WebSocket bits must be zero")
            opcode = b1 & 0x0f
            if not (b2 & 0x80):
                raise ValueError("client WebSocket frames must be masked")
            length = b2 & 0x7f
            if length == 126:
                length = struct.unpack("!H", recv_exact(sock, 2))[0]
                if length < 126:
                    raise ValueError("non-canonical WebSocket length")
            elif length == 127:
                raw_length = recv_exact(sock, 8)
                if raw_length[0] & 0x80:
                    raise ValueError("invalid WebSocket payload length")
                length = struct.unpack("!Q", raw_length)[0]
                if length < 65536:
                    raise ValueError("non-canonical WebSocket length")
            if length > 1024 * 1024:
                raise ValueError("frame too large")
            control = opcode >= 8
            if control and (not fin or length > 125):
                raise ValueError("invalid control frame")
            if opcode not in (0, 1, 2, 8, 9, 10):
                raise ValueError("unsupported WebSocket opcode")
            mask = recv_exact(sock, 4)
            data = recv_exact(sock, length)
            data = bytes(v ^ mask[i % 4] for i, v in enumerate(data))

            if opcode == 9:
                send_frame(client_sock, data, 10)
                continue
            if opcode == 10:
                continue
            if opcode == 8:
                return 8, data

            if opcode in (1, 2):
                if message_opcode is not None:
                    raise ValueError("new data frame before fragmented message completed")
                message_opcode = opcode
            elif opcode == 0:
                if message_opcode is None:
                    raise ValueError("unexpected continuation frame")

            total += len(data)
            if total > 1024 * 1024:
                raise ValueError("message too large")
            fragments.append(data)
            if fin:
                return message_opcode, b"".join(fragments)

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
                # Establish the SSH backend before acknowledging the WebSocket
                # upgrade. Otherwise clients can receive HTTP 101 even when
                # Dropbear is down, leaving them with a false-positive session.
                try:
                    upstream = socket.create_connection(("127.0.0.1", ssh_port), timeout=5)
                except OSError:
                    self.send_error(503, "SSH backend unavailable")
                    return
                upstream.settimeout(300)
                self.send_response(101, "Switching Protocols")
                self.send_header("Upgrade", "websocket")
                self.send_header("Connection", "Upgrade")
                self.send_header("Sec-WebSocket-Accept", accept)
                self.end_headers()

                def client_to_ssh():
                    try:
                        while True:
                            opcode, data = read_message(client, client)
                            if opcode == 8:
                                break
                            if data:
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

        def log_message(self, *args):
            pass

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True

        # Enforce the session cap before ThreadingMixIn creates a worker
        # thread, preventing unbounded request-thread creation under load.
        def process_request(self, request, client_address):
            if not max_clients.acquire(blocking=False):
                try:
                    request.sendall(
                        b"HTTP/1.1 503 Service Unavailable\\r\\n"
                        b"Connection: close\\r\\n"
                        b"Content-Length: 0\\r\\n\\r\\n"
                    )
                except OSError:
                    pass
                self.shutdown_request(request)
                return
            try:
                super().process_request(request, client_address)
            except Exception:
                max_clients.release()
                raise

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                max_clients.release()

    Server((bind_host, int(port)), Handler).serve_forever()




def unlock_server(port, ssh_port=2222, bind_host="127.0.0.1"):
    """Handle the GET trace probe followed by UNLOCK/101 raw SSH upgrade."""
    import socket
    import socketserver
    import threading

    max_clients = threading.BoundedSemaphore(128)

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            client = self.request
            client.settimeout(300)
            buffer = bytearray()

            def read_headers():
                nonlocal buffer
                while b"\r\n\r\n" not in buffer:
                    if len(buffer) > 16384:
                        raise ValueError("HTTP request headers too large")
                    chunk = client.recv(4096)
                    if not chunk:
                        raise ConnectionError("client closed")
                    buffer.extend(chunk)
                end = buffer.index(b"\r\n\r\n") + 4
                raw = bytes(buffer[:end])
                del buffer[:end]
                return raw

            try:
                request = read_headers()
                first = request.split(b"\r\n", 1)[0].decode("latin-1", "replace").split()
                if len(first) != 3 or first[0] != "GET" or first[1] != "/cdn-cgi/trace":
                    client.sendall(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                    return
                headers = {}
                for line in request.split(b"\r\n")[1:]:
                    if b":" in line:
                        name, value = line.split(b":", 1)
                        headers[name.strip().lower()] = value.strip().decode("latin-1", "replace")
                host = headers.get(b"host", "localhost")
                trace = (
                    f"fl=clvps\nh={host}\nip={self.client_address[0]}\n"
                    "loc=KE\ntls=off\nsni=off\nwarp=off\n"
                ).encode()
                client.sendall(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n"
                    + f"Content-Length: {len(trace)}\r\n".encode()
                    + b"Connection: keep-alive\r\n\r\n" + trace
                )

                request = read_headers()
                first = request.split(b"\r\n", 1)[0].decode("latin-1", "replace").split()
                if len(first) != 3 or first[0] != "UNLOCK":
                    client.sendall(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                    return
                headers = {}
                for line in request.split(b"\r\n")[1:]:
                    if b":" in line:
                        name, value = line.split(b":", 1)
                        headers[name.strip().lower()] = value.strip().decode("latin-1", "replace").lower()
                if headers.get(b"upgrade") != "websocket" or "upgrade" not in headers.get(b"connection", ""):
                    client.sendall(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                    return

                try:
                    upstream = socket.create_connection(("127.0.0.1", ssh_port), timeout=5)
                except OSError:
                    client.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                    return
                with upstream:
                    upstream.settimeout(300)
                    client.sendall(
                        b"HTTP/1.1 101 Switching Protocols\r\n"
                        b"Connection: upgrade\r\nUpgrade: websocket\r\n\r\n"
                    )
                    if buffer:
                        upstream.sendall(bytes(buffer))
                        buffer.clear()

                    def client_to_ssh():
                        try:
                            while True:
                                data = client.recv(65536)
                                if not data:
                                    break
                                upstream.sendall(data)
                        except OSError:
                            pass
                        finally:
                            try:
                                upstream.shutdown(socket.SHUT_WR)
                            except OSError:
                                pass

                    worker = threading.Thread(target=client_to_ssh, daemon=True)
                    worker.start()
                    try:
                        while True:
                            data = upstream.recv(65536)
                            if not data:
                                break
                            client.sendall(data)
                    except OSError:
                        pass
                    finally:
                        try:
                            client.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
                        worker.join(timeout=1)
            except (OSError, ValueError, ConnectionError):
                return

    class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
        allow_reuse_address = True
        daemon_threads = True

        def process_request(self, request, client_address):
            if not max_clients.acquire(blocking=False):
                try:
                    request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                except OSError:
                    pass
                self.shutdown_request(request)
                return
            try:
                super().process_request(request, client_address)
            except Exception:
                max_clients.release()
                raise

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                max_clients.release()

    with Server((bind_host, int(port)), Handler) as server:
        server.serve_forever()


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
        port = 443 if inbound.get("tag") == "clvps-vless-reality" else inbound.get("port")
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




PROTOCOL_DB = Path("/var/lib/clvps/protocol-users.json")
MANAGED_INBOUNDS = {
    "vless": ("clvps-vless-reality", "id"),
    "vmess": ("clvps-vmess-ws", "id"),
    "trojan": ("clvps-trojan", "password"),
}


def load_protocol_db():
    if not PROTOCOL_DB.exists():
        return {}
    try:
        value = json.loads(PROTOCOL_DB.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit("Protocol account database is unreadable; no changes made: " + str(exc))
    if not isinstance(value, dict):
        raise SystemExit("Protocol account database has an invalid format.")
    return value


def save_protocol_db(value):
    PROTOCOL_DB.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="clvps-users-", suffix=".json", dir=str(PROTOCOL_DB.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2)
            handle.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, PROTOCOL_DB)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def find_managed_inbound(cfg, protocol):
    tag, _ = MANAGED_INBOUNDS[protocol]
    for inbound in cfg.get("inbounds", []):
        if isinstance(inbound, dict) and inbound.get("tag") == tag:
            return inbound
    raise SystemExit(f"Managed {protocol.upper()} inbound is not configured. Run its service setup first.")


def commit_xray_config(cfg, label):
    """Validate, back up and atomically replace config, then restart Xray with rollback."""
    fd, candidate = tempfile.mkstemp(prefix="clvps-account-", suffix=".json", dir=str(CFG.parent))
    backup = backup_file(CFG, label)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(cfg, handle, indent=2)
            handle.write("\n")
        os.chmod(candidate, 0o600)
        check = subprocess.run(
            ["xray", "run", "-test", "-c", candidate],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
        if check.returncode:
            raise SystemExit("Xray rejected the account change; active config was not changed:\n" + check.stdout[-3000:])
        os.replace(candidate, CFG)
        candidate = None
        restart = subprocess.run(["systemctl", "restart", "xray"], text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        active = subprocess.run(["systemctl", "is-active", "--quiet", "xray"])
        if restart.returncode or active.returncode:
            if backup and backup.exists():
                import shutil
                shutil.copy2(backup, CFG)
                subprocess.run(["systemctl", "restart", "xray"], check=False)
            raise SystemExit("Xray failed after the account change; the previous config was restored.")
    finally:
        if candidate and os.path.exists(candidate):
            os.unlink(candidate)


def protocol_account(action, protocol, username, days=None):
    protocol = protocol.lower()
    if protocol not in MANAGED_INBOUNDS:
        raise SystemExit("Protocol must be vless, vmess, or trojan.")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{1,31}", username):
        raise SystemExit("Username must be 2-32 characters and start with a letter.")
    if action in ("create", "renew"):
        if days is None or not str(days).isdigit() or not (1 <= int(days) <= 3650):
            raise SystemExit("Validity must be between 1 and 3650 days.")
    try:
        cfg = json.loads(CFG.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit("Cannot read Xray config: " + str(exc))
    inbound = find_managed_inbound(cfg, protocol)
    settings = inbound.setdefault("settings", {})
    clients = settings.setdefault("clients", [])
    if not isinstance(clients, list):
        raise SystemExit("Managed inbound clients field is invalid.")
    db = load_protocol_db()
    key = f"{protocol}:{username}"
    entry = db.get(key)

    if action == "list":
        print(f"{'PROTOCOL':<9} {'USERNAME':<22} {'EXPIRES':<12} STATUS")
        today = __import__("datetime").date.today().isoformat()
        prefix = protocol + ":"
        for record_key, record in sorted(db.items()):
            if not record_key.startswith(prefix) or not isinstance(record, dict):
                continue
            name = record_key[len(prefix):]
            expiry = record.get("expires", "unknown")
            active = any(isinstance(c, dict) and c.get("email") == name for c in clients)
            status = "ACTIVE" if active and expiry >= today else "EXPIRED"
            print(f"{protocol.upper():<9} {name:<22} {expiry:<12} {status}")
        return

    if action == "create":
        if entry or any(isinstance(c, dict) and c.get("email") == username for c in clients):
            raise SystemExit("That protocol account already exists.")
        secret = str(uuid.uuid4()) if protocol in ("vless", "vmess") else secrets.token_urlsafe(24)
        client = {"email": username}
        client["id" if protocol in ("vless", "vmess") else "password"] = secret
        if protocol == "vless":
            client["flow"] = "xtls-rprx-vision"
        clients.append(client)
        expiry = (__import__("datetime").date.today() + __import__("datetime").timedelta(days=int(days))).isoformat()
        previous_db = json.loads(json.dumps(db))
        db[key] = {"expires": expiry, "client": client}
        save_protocol_db(db)
        try:
            commit_xray_config(cfg, "xray-before-account-create")
        except BaseException:
            save_protocol_db(previous_db)
            raise
        print(f"Created {protocol.upper()} account {username}; expires {expiry}.")
        print("Generate its client link with: clvps-client SERVER_IP_OR_HOST")
        return

    if action == "delete":
        existing = any(
            isinstance(c, dict) and c.get("email") == username for c in clients
        )
        if not existing and not entry:
            raise SystemExit("Account not found.")
        previous_db = json.loads(json.dumps(db))
        if existing:
            inbound["settings"]["clients"] = [
                c for c in clients
                if not (isinstance(c, dict) and c.get("email") == username)
            ]
        db.pop(key, None)
        save_protocol_db(db)
        if existing:
            try:
                commit_xray_config(cfg, "xray-before-account-delete")
            except BaseException:
                save_protocol_db(previous_db)
                raise
        print(f"Deleted {protocol.upper()} account {username}.")
        return

    if action == "renew":
        if not entry:
            raise SystemExit("Account not found in the protocol account database.")
        existing = next((c for c in clients
                         if isinstance(c, dict) and c.get("email") == username), None)
        if existing is None:
            saved_client = entry.get("client")
            if not isinstance(saved_client, dict) or saved_client.get("email") != username:
                raise SystemExit("Saved client credentials are unavailable; cannot safely restore this account.")
            clients.append(saved_client)
        today = __import__("datetime").date.today()
        try:
            current = __import__("datetime").date.fromisoformat(entry["expires"])
        except (KeyError, TypeError, ValueError):
            current = today
        base = max(today, current)
        expiry = (base + __import__("datetime").timedelta(days=int(days))).isoformat()
        previous_db = json.loads(json.dumps(db))
        db[key] = {"expires": expiry, "client": existing or entry["client"]}
        save_protocol_db(db)
        if existing is None:
            try:
                commit_xray_config(cfg, "xray-before-account-renew")
            except BaseException:
                save_protocol_db(previous_db)
                raise
        print(f"Renewed {protocol.upper()} account {username} until {expiry}.")
        return

    raise SystemExit("Action must be create, delete, renew, or list.")


def expire_protocol_accounts():
    today = __import__("datetime").date.today().isoformat()
    db = load_protocol_db()
    expired = {
        key for key, record in db.items()
        if isinstance(record, dict)
        and isinstance(record.get("expires"), str)
        and record["expires"] < today
        and not record.get("disabled", False)
    }
    if not expired:
        print("No newly expired protocol accounts.")
        return

    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    changed = False
    for protocol, (tag, _) in MANAGED_INBOUNDS.items():
        inbound = next(
            (item for item in cfg.get("inbounds", [])
             if isinstance(item, dict) and item.get("tag") == tag),
            None
        )
        if inbound is None:
            continue
        settings = inbound.setdefault("settings", {})
        clients = settings.get("clients", [])
        if not isinstance(clients, list):
            raise SystemExit(f"Managed {protocol.upper()} client list is invalid; no expiry changes saved.")

        kept = []
        for client in clients:
            key = f"{protocol}:{client.get('email', '')}" if isinstance(client, dict) else ""
            if key in expired:
                db[key]["client"] = client
                changed = True
            else:
                kept.append(client)
        if len(kept) != len(clients):
            settings["clients"] = kept

    # Mark every expired record, even if its client was already absent from Xray.
    # This prevents the timer from repeatedly processing an orphaned database entry.
    for key in expired:
        db[key]["disabled"] = True

    previous_db = json.loads(json.dumps(load_protocol_db()))
    save_protocol_db(db)
    if changed:
        try:
            commit_xray_config(cfg, "xray-before-expiry-cleanup")
        except BaseException:
            save_protocol_db(previous_db)
            raise
    print(f"Disabled {len(expired)} expired protocol account(s); records retained for renewal.")

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        raise SystemExit("Usage: clvpsctl.py xray-init | trojan-add DOMAIN CERT KEY | ws-server PORT [SSH_BACKEND_PORT] [BIND_HOST] | unlock-server PORT [SSH_BACKEND_PORT] [BIND_HOST] | client-info SERVER")
    command, *args = argv
    lock_fd = None
    if command in ("account", "expire"):
        lock_path = Path("/var/lib/clvps/protocol-accounts.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
    try:
        if command == "xray-init" and not args:
            xray_init()
        elif command == "trojan-add" and len(args) == 3:
            trojan_add(*args)
        elif command == "ws-server" and len(args) in (1, 2, 3):
            if not args[0].isdigit() or not (1 <= int(args[0]) <= 65535):
                raise SystemExit("WebSocket port must be between 1 and 65535.")
            ssh_port = args[1] if len(args) >= 2 else "2222"
            if not ssh_port.isdigit() or not (1 <= int(ssh_port) <= 65535):
                raise SystemExit("SSH backend port must be between 1 and 65535.")
            bind_host = args[2] if len(args) == 3 else "0.0.0.0"
            if bind_host not in ("0.0.0.0", "127.0.0.1", "::"):
                raise SystemExit("WebSocket bind host must be 0.0.0.0, 127.0.0.1, or ::.")
            ws_server(int(args[0]), int(ssh_port), bind_host)
        elif command in ("ws-server", "unlock-server") and len(args) in (1, 2, 3):
            if not args[0].isdigit() or not (1 <= int(args[0]) <= 65535):
                raise SystemExit("Tunnel port must be between 1 and 65535.")
            ssh_port = args[1] if len(args) >= 2 else "2222"
            if not ssh_port.isdigit() or not (1 <= int(ssh_port) <= 65535):
                raise SystemExit("SSH backend port must be between 1 and 65535.")
            bind_host = args[2] if len(args) == 3 else ("0.0.0.0" if command == "ws-server" else "127.0.0.1")
            if bind_host not in ("0.0.0.0", "127.0.0.1", "::"):
                raise SystemExit("Tunnel bind host must be 0.0.0.0, 127.0.0.1, or ::.")
            if command == "ws-server":
                ws_server(int(args[0]), int(ssh_port), bind_host)
            else:
                unlock_server(int(args[0]), int(ssh_port), bind_host)
        elif command == "client-info" and len(args) == 1:
            client_info(args[0])
        elif command == "account" and len(args) in (3, 4):
            action, protocol, username, *rest = args
            days = rest[0] if rest else None
            protocol_account(action, protocol, username, days)
        elif command == "expire" and not args:
            expire_protocol_accounts()
        else:
            raise SystemExit("Invalid command or arguments. Run without arguments for usage.")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"CLVPS operation failed: {exc}") from exc
    finally:
        if lock_fd is not None:
            os.close(lock_fd)


if __name__ == "__main__":
    main()
