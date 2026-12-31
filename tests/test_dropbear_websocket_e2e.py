#!/usr/bin/env python3
"""Exercise a real SSH login through CLVPS WebSocket -> Dropbear/PAM."""
import base64
import os
import selectors
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CTL = ROOT / "clvpsctl.py"
PASSWORD = os.environ.get("CLVPS_CI_PASSWORD", "Clvps-CI-Only-Password-927!")
USERNAME = "clvps-ci-user"


def read_exact(sock, count):
    chunks = bytearray()
    while len(chunks) < count:
        part = sock.recv(count - len(chunks))
        if not part:
            raise ConnectionError("WebSocket closed")
        chunks.extend(part)
    return bytes(chunks)


def masked_frame(payload):
    mask = os.urandom(4)
    data = bytes(value ^ mask[i % 4] for i, value in enumerate(payload))
    size = len(data)
    if size < 126:
        header = bytes((0x82, 0x80 | size))
    elif size < 65536:
        header = b"\x82\xfe" + struct.pack("!H", size)
    else:
        header = b"\x82\xff" + struct.pack("!Q", size)
    return header + mask + data


def proxy_mode(port):
    sock = socket.create_connection(("127.0.0.1", int(port)), timeout=5)
    sock.settimeout(30)
    key = base64.b64encode(os.urandom(16)).decode()
    request = (
        "GET /clvps-ws HTTP/1.1\r\nHost: localhost\r\n"
        "Upgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
    )
    sock.sendall(request.encode())
    response = bytearray()
    while b"\r\n\r\n" not in response:
        part = sock.recv(1)
        if not part:
            raise ConnectionError("WebSocket handshake closed")
        response.extend(part)
    if b" 101 " not in response.split(b"\r\n", 1)[0]:
        raise ConnectionError("WebSocket upgrade rejected: " + response.decode(errors="replace"))

    selector = selectors.DefaultSelector()
    selector.register(sys.stdin.fileno(), selectors.EVENT_READ, "stdin")
    selector.register(sock, selectors.EVENT_READ, "socket")
    try:
        while True:
            for selected, _ in selector.select(timeout=30):
                if selected.data == "stdin":
                    data = os.read(sys.stdin.fileno(), 65536)
                    if not data:
                        try:
                            sock.sendall(masked_frame(b"\x03\xe8"))
                        except OSError:
                            pass
                        return
                    sock.sendall(masked_frame(data))
                else:
                    first, second = read_exact(sock, 2)
                    length = second & 0x7f
                    if length == 126:
                        length = struct.unpack("!H", read_exact(sock, 2))[0]
                    elif length == 127:
                        length = struct.unpack("!Q", read_exact(sock, 8))[0]
                    payload = read_exact(sock, length)
                    opcode = first & 0x0f
                    if opcode == 8:
                        return
                    if opcode == 9:
                        sock.sendall(masked_frame(payload))
                    elif opcode in (1, 2, 0):
                        if payload:
                            os.write(sys.stdout.fileno(), payload)
    finally:
        selector.close()
        sock.close()


def ssh_through_websocket(port, command):
    proxy = f"{sys.executable} {str(Path(__file__).resolve())} --proxy {port}"
    args = [
        "sshpass", "-p", PASSWORD, "ssh",
        "-o", f"ProxyCommand={proxy}",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "HostKeyAlgorithms=+ssh-rsa",
        "-o", "PreferredAuthentications=password",
        "-o", "PubkeyAuthentication=no",
        "-o", "ConnectTimeout=8",
        "-o", "LogLevel=ERROR",
        f"{USERNAME}@127.0.0.1", command,
    ]
    return subprocess.run(args, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=20)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--proxy":
        proxy_mode(sys.argv[2])
        return

    bridge_port = int(os.environ.get("CLVPS_WS_TEST_PORT", "18080"))
    process = subprocess.Popen(
        [sys.executable, str(CTL), "ws-server", str(bridge_port), "22222", "127.0.0.1"],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("WebSocket bridge exited before becoming ready")
            try:
                with socket.create_connection(("127.0.0.1", bridge_port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        else:
            raise RuntimeError("WebSocket bridge did not become ready")

        success = ssh_through_websocket(bridge_port, "id -un")
        if success.returncode or success.stdout.strip() != USERNAME:
            raise AssertionError(
                "SSH/PAM login through WebSocket failed: "
                + success.stdout + success.stderr
            )
        subprocess.run(["sudo", "chage", "-E", "2000-01-01", USERNAME], check=True)
        expired = ssh_through_websocket(bridge_port, "true")
        if expired.returncode == 0:
            raise AssertionError("Expired account was accepted through WebSocket -> Dropbear/PAM")
        print("PASS: SSH password authentication succeeded through WebSocket -> Dropbear 2019.78 -> PAM.")
        print("PASS: PAM rejected the expired account through the same WebSocket path.")
    finally:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


if __name__ == "__main__":
    main()
