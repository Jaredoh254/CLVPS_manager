import base64
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CTL = ROOT / "clvpsctl.py"


def free_port(exclude=()):
    while True:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        if port not in exclude:
            return port


def recv_exact(sock, length):
    data = bytearray()
    while len(data) < length:
        part = sock.recv(length - len(data))
        if not part:
            raise ConnectionError("socket closed during frame")
        data.extend(part)
    return bytes(data)


def wait_listening(port, process, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError("WebSocket bridge exited before listening")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise AssertionError("WebSocket bridge did not start listening")


def websocket_handshake(sock, path="/"):
    key = base64.b64encode(os.urandom(16)).decode()
    request = (
        f"GET {path} HTTP/1.1\r\n"
        "Host: 127.0.0.1\r\n"
        "Upgrade: websocket\r\n"
        "Connection: keep-alive, Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    )
    sock.sendall(request.encode())
    response = bytearray()
    while b"\r\n\r\n" not in response:
        part = sock.recv(1)
        if not part:
            break
        response.extend(part)
    return bytes(response)


def masked_frame(payload):
    mask = os.urandom(4)
    data = bytes(value ^ mask[index % 4] for index, value in enumerate(payload))
    if len(data) < 126:
        header = bytes([0x82, 0x80 | len(data)])
    elif len(data) < 65536:
        header = bytes([0x82, 0x80 | 126]) + struct.pack("!H", len(data))
    else:
        header = bytes([0x82, 0x80 | 127]) + struct.pack("!Q", len(data))
    return header + mask + data


def read_server_frame(sock):
    first, second = recv_exact(sock, 2)
    length = second & 0x7f
    if length == 126:
        length = struct.unpack("!H", recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", recv_exact(sock, 8))[0]
    payload = bytearray()
    while len(payload) < length:
        part = sock.recv(length - len(payload))
        if not part:
            raise ConnectionError("bridge closed before returning SSH data")
        payload.extend(part)
    return first & 0x0f, bytes(payload)


class WebSocketBridgeIntegrationTests(unittest.TestCase):
    def start_bridge(self, public_port, backend_port):
        process = subprocess.Popen(
            [sys.executable, str(CTL), "ws-server", str(public_port), str(backend_port)],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        self.addCleanup(self.stop_process, process)
        wait_listening(public_port, process)
        return process

    @staticmethod
    def stop_process(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)

    def test_backend_unavailable_returns_503_before_upgrade(self):
        public_port = free_port()
        backend_port = free_port((public_port,))
        self.start_bridge(public_port, backend_port)
        with socket.create_connection(("127.0.0.1", public_port), timeout=3) as client:
            response = websocket_handshake(client)
        self.assertIn(b"503", response.split(b"\r\n", 1)[0])
        self.assertNotIn(b"101 Switching Protocols", response)

    def test_bridge_can_restart_and_rebind_same_port(self):
        public_port = free_port()
        backend_port = free_port((public_port,))
        first = self.start_bridge(public_port, backend_port)
        self.stop_process(first)
        second = self.start_bridge(public_port, backend_port)
        with socket.create_connection(("127.0.0.1", public_port), timeout=3) as client:
            response = websocket_handshake(client)
        self.assertIn(b"503", response.split(b"\\r\\n", 1)[0])

    def test_bridge_supports_loopback_bind_for_nginx_proxy(self):
        public_port = free_port()
        backend_port = free_port((public_port,))
        process = subprocess.Popen(
            [sys.executable, str(CTL), "ws-server", str(public_port), str(backend_port), "127.0.0.1"],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        self.addCleanup(self.stop_process, process)
        wait_listening(public_port, process)
        with socket.create_connection(("127.0.0.1", public_port), timeout=3) as client:
            response = websocket_handshake(client)
        self.assertIn(b"503", response.split(b"\\r\\n", 1)[0])

    def test_bridge_fails_to_start_when_port_is_occupied(self):
        public_port = free_port()
        backend_port = free_port((public_port,))
        with socket.socket() as occupied:
            occupied.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            occupied.bind(("127.0.0.1", public_port))
            occupied.listen(1)
            process = subprocess.Popen(
                [sys.executable, str(CTL), "ws-server", str(public_port), str(backend_port)],
                cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            try:
                self.assertIsNotNone(process.wait(timeout=5))
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=3)

    def test_invalid_handshake_is_rejected(self):
        public_port = free_port()
        backend_port = free_port((public_port,))
        self.start_bridge(public_port, backend_port)
        with socket.create_connection(("127.0.0.1", public_port), timeout=3) as client:
            client.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            response = bytearray()
            while b"\r\n\r\n" not in response:
                part = client.recv(1)
                if not part:
                    break
                response.extend(part)
        self.assertIn(b"400", bytes(response).split(b"\r\n", 1)[0])

    def test_websocket_stream_is_forwarded_to_ssh_backend(self):
        public_port, backend_port = free_port(), free_port()
        backend_ready = threading.Event()

        def echo_backend():
            with socket.socket() as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", backend_port))
                listener.listen(8)
                listener.settimeout(5)
                backend_ready.set()
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        conn, _ = listener.accept()
                    except (OSError, TimeoutError):
                        break
                    with conn:
                        conn.settimeout(2)
                        try:
                            while True:
                                data = conn.recv(65536)
                                if not data:
                                    break
                                conn.sendall(data)
                        except (OSError, TimeoutError):
                            pass
        backend = threading.Thread(target=echo_backend, daemon=True)
        backend.start()
        self.assertTrue(backend_ready.wait(2))
        self.start_bridge(public_port, backend_port)

        with socket.create_connection(("127.0.0.1", public_port), timeout=3) as client:
            client.settimeout(3)
            response = websocket_handshake(client)
            self.assertIn(b"101 Switching Protocols", response)
            payload = b"SSH protocol integration test"
            client.sendall(masked_frame(payload))
            opcode, echoed = read_server_frame(client)
            self.assertEqual(opcode, 2)
            self.assertEqual(echoed, payload)

    @unittest.skipUnless(__import__("shutil").which("nginx"), "nginx is not installed")
    def test_nginx_reverse_proxy_forwards_websocket_to_loopback_bridge(self):
        public_port, bridge_port, backend_port = free_port(), free_port(), free_port()
        ready = threading.Event()

        def echo_backend():
            with socket.socket() as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", backend_port))
                listener.listen(8)
                listener.settimeout(8)
                ready.set()
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    try:
                        conn, _ = listener.accept()
                    except (OSError, TimeoutError):
                        break
                    with conn:
                        conn.settimeout(2)
                        try:
                            while True:
                                data = conn.recv(65536)
                                if not data:
                                    break
                                conn.sendall(data)
                        except (OSError, TimeoutError):
                            pass

        threading.Thread(target=echo_backend, daemon=True).start()
        self.assertTrue(ready.wait(2))
        bridge = subprocess.Popen(
            [sys.executable, str(CTL), "ws-server", str(bridge_port), str(backend_port), "127.0.0.1"],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        self.addCleanup(self.stop_process, bridge)
        wait_listening(bridge_port, bridge)

        with tempfile.TemporaryDirectory(prefix="clvps-nginx-test-") as prefix:
            config = Path(prefix) / "nginx.conf"
            config.write_text(f"""
daemon off;
master_process off;
pid {prefix}/nginx.pid;
error_log stderr;
events {{ worker_connections 128; }}
http {{
    access_log off;
    server {{
        listen 127.0.0.1:{public_port};
        location /clvps-ws {{
            proxy_pass http://127.0.0.1:{bridge_port};
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection "upgrade";
            proxy_set_header Host $host;
        }}
    }}
}}
""", encoding="utf-8")
            check = subprocess.run(
                ["nginx", "-t", "-p", prefix, "-c", str(config)],
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )
            self.assertEqual(check.returncode, 0, check.stdout)
            nginx = subprocess.Popen(
                ["nginx", "-p", prefix, "-c", str(config)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            self.addCleanup(self.stop_process, nginx)
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                if nginx.poll() is not None:
                    self.fail("Nginx exited before accepting connections")
                try:
                    with socket.create_connection(("127.0.0.1", public_port), timeout=0.2):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                self.fail("Nginx did not start listening")

            with socket.create_connection(("127.0.0.1", public_port), timeout=3) as client:
                client.settimeout(3)
                response = websocket_handshake(client, "/clvps-ws")
                self.assertIn(b"101 Switching Protocols", response)
                payload = b"Nginx-to-loopback-WebSocket-integration"
                client.sendall(masked_frame(payload))
                opcode, echoed = read_server_frame(client)
                self.assertEqual(opcode, 2)
                self.assertEqual(echoed, payload)


class UnlockTunnelIntegrationTests(unittest.TestCase):
    def test_trace_then_unlock_bridges_raw_ssh_stream(self):
        public_port, backend_port = free_port(), free_port()
        ready = threading.Event()
        received = []

        def echo_backend():
            with socket.socket() as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", backend_port))
                listener.listen(1)
                listener.settimeout(8)
                ready.set()
                conn, _ = listener.accept()
                with conn:
                    conn.settimeout(5)
                    received.append(conn.recv(4096))
                    conn.sendall(b"SSH_RAW_TUNNEL_OK")
        backend = threading.Thread(target=echo_backend, daemon=True)
        backend.start()
        self.assertTrue(ready.wait(2))
        process = subprocess.Popen(
            [sys.executable, str(CTL), "unlock-server", str(public_port), str(backend_port), "127.0.0.1"],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        self.addCleanup(self.stop_process, process)
        wait_listening(public_port, process)

        with socket.create_connection(("127.0.0.1", public_port), timeout=3) as client:
            client.settimeout(3)
            client.sendall(b"GET /cdn-cgi/trace HTTP/1.1\\r\\nHost: test.example\\r\\n\\r\\n")
            response = bytearray()
            while b"\\r\\n\\r\\n" not in response:
                response.extend(client.recv(1))
            self.assertIn(b"200 OK", response.split(b"\\r\\n", 1)[0])
            body_len = int(next(x.split(b":",1)[1] for x in response.split(b"\\r\\n") if x.lower().startswith(b"content-length:")))
            body = bytearray()
            while len(body) < body_len:
                body.extend(client.recv(body_len-len(body)))
            self.assertIn(b"loc=KE", body)

            client.sendall(
                b"UNLOCK /? HTTP/1.1\\r\\nHost: test.example\\r\\n"
                b"Connection: upgrade\\r\\nUser-Agent: test\\r\\n"
                b"Upgrade: websocket\\r\\n\\r\\n"
            )
            headers = bytearray()
            while b"\\r\\n\\r\\n" not in headers:
                headers.extend(client.recv(1))
            self.assertIn(b"101 Switching Protocols", headers.split(b"\\r\\n",1)[0])
            client.sendall(b"SSH_CLIENT_BYTES")
            self.assertEqual(client.recv(64), b"SSH_RAW_TUNNEL_OK")
        backend.join(timeout=2)
        self.assertEqual(received, [b"SSH_CLIENT_BYTES"])

    @staticmethod
    def stop_process(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
