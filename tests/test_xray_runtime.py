#!/usr/bin/env python3
"""Validate and start all managed Xray inbound types using a real Xray binary."""
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
import uuid
from pathlib import Path


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@unittest.skipUnless(shutil.which("xray"), "Xray binary not installed; runtime test runs in dedicated CI job")
class XrayRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(["xray", "x25519"], text=True, capture_output=True, check=True)
        values = {}
        for line in (result.stdout + result.stderr).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                normalized = "".join(ch for ch in key.lower() if ch.isalnum())
                values[normalized] = value.strip()
        cls.private_key = values.get("privatekey")
        cls.public_key = values.get("publickey")
        if not cls.private_key or not cls.public_key:
            raise RuntimeError("Could not parse xray x25519 output: " + result.stdout + result.stderr)

    def test_managed_vless_vmess_trojan_inbounds_validate_and_start(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cert, key = root / "server.crt", root / "server.key"
            subprocess.run([
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(key), "-out", str(cert), "-days", "1",
                "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ports = [free_port() for _ in range(3)]
            config = {
                "log": {"loglevel": "warning"},
                "inbounds": [
                    {
                        "tag": "clvps-vless-reality", "listen": "127.0.0.1", "port": ports[0],
                        "protocol": "vless",
                        "settings": {"clients": [{"id": str(uuid.uuid4()), "flow": "xtls-rprx-vision"}],
                                     "decryption": "none"},
                        "streamSettings": {
                            "network": "raw", "security": "reality",
                            "realitySettings": {
                                "show": False, "dest": "localhost:443", "xver": 0,
                                "serverNames": ["localhost"], "privateKey": self.private_key,
                                "shortIds": ["0123456789abcdef"]
                            }
                        }
                    },
                    {
                        "tag": "clvps-vmess-ws", "listen": "127.0.0.1", "port": ports[1],
                        "protocol": "vmess",
                        "settings": {"clients": [{"id": str(uuid.uuid4()), "alterId": 0}]},
                        "streamSettings": {"network": "ws", "security": "none",
                                           "wsSettings": {"path": "/planb-ws"}}
                    },
                    {
                        "tag": "clvps-trojan", "listen": "127.0.0.1", "port": ports[2],
                        "protocol": "trojan",
                        "settings": {"clients": [{"password": "ci-only-test-password"}]},
                        "streamSettings": {
                            "network": "raw", "security": "tls",
                            "tlsSettings": {"serverName": "localhost",
                                            "certificates": [{"certificateFile": str(cert),
                                                              "keyFile": str(key)}]}
                        }
                    }
                ],
                "outbounds": [{"protocol": "freedom", "tag": "direct"}]
            }
            config_path = root / "config.json"
            config_path.write_text(json.dumps(config))
            checked = subprocess.run(["xray", "run", "-test", "-c", str(config_path)],
                                     text=True, capture_output=True, timeout=20)
            self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

            process = subprocess.Popen(["xray", "run", "-c", str(config_path)],
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            try:
                for port in ports:
                    deadline = time.monotonic() + 8
                    while time.monotonic() < deadline:
                        if process.poll() is not None:
                            output = process.stdout.read().decode(errors="replace")
                            self.fail("Xray exited during startup: " + output)
                        try:
                            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                                break
                        except OSError:
                            time.sleep(0.1)
                    else:
                        self.fail(f"Xray did not open managed inbound port {port}")
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
