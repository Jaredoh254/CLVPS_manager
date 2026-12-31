#!/usr/bin/env python3
"""Exercise shared public TCP 443 with real Stunnel and Xray backends."""
import socket, ssl, subprocess, tempfile, threading, time, unittest, shutil
from pathlib import Path


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@unittest.skipUnless(shutil.which('xray'), 'Xray binary is installed in the dedicated runtime CI job')
class Shared443RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(["xray", "x25519"], text=True, capture_output=True, check=True)
        for line in (result.stdout + result.stderr).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                if "".join(ch for ch in key.lower() if ch.isalnum()) == "privatekey":
                    cls.private_key = value.strip()
                    break
        else:
            raise RuntimeError("Could not obtain Xray REALITY private key")

    def wait_port(self, port, process, label):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail(f"{label} exited: {process.stderr.read().decode(errors='replace')}")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    return
            except OSError:
                time.sleep(0.1)
        self.fail(f"{label} did not listen on {port}")

    def test_real_stunnel_and_xray_share_443_by_sni(self):
        ssh_backend, stunnel_port, xray_port, public_port = [free_port() for _ in range(4)]
        stop = threading.Event()
        ready = threading.Event()

        def ssh_server():
            with socket.socket() as server:
                server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                server.bind(("127.0.0.1", ssh_backend))
                server.listen()
                server.settimeout(0.2)
                ready.set()
                while not stop.is_set():
                    try:
                        conn, _ = server.accept()
                    except socket.timeout:
                        continue
                    with conn:
                        conn.sendall(b"SSH-2.0-CLVPS-Shared443-CI\\r\n")

        ssh_thread = threading.Thread(target=ssh_server, daemon=True)
        ssh_thread.start()
        stunnel_proc = xray_proc = haproxy_proc = None
        try:
            self.assertTrue(ready.wait(3))
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                cert, key = root / "server.crt", root / "server.key"
                subprocess.run([
                    "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-keyout", str(key), "-out", str(cert), "-days", "1",
                    "-subj", "/CN=ssh.example.test",
                    "-addext", "subjectAltName=DNS:ssh.example.test"
                ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                stunnel_cfg = root / "stunnel.conf"
                stunnel_cfg.write_text(
                    "foreground = yes\nclient = no\n[ssh-dropbear]\n"
                    f"accept = 127.0.0.1:{stunnel_port}\n"
                    f"connect = 127.0.0.1:{ssh_backend}\n"
                    f"cert = {cert}\nkey = {key}\n"
                )
                stunnel_proc = subprocess.Popen(
                    ["stunnel4", str(stunnel_cfg)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
                )
                self.wait_port(stunnel_port, stunnel_proc, "Stunnel")

                xray_cfg = root / "xray.json"
                xray_cfg.write_text("""{
  "log": {"loglevel": "warning"},
  "inbounds": [{
    "listen": "127.0.0.1",
    "port": %d,
    "protocol": "vless",
    "settings": {"clients": [], "decryption": "none"},
    "streamSettings": {
      "network": "raw",
      "security": "reality",
      "realitySettings": {
        "show": false,
        "dest": "www.microsoft.com:443",
        "xver": 0,
        "serverNames": ["www.microsoft.com"],
        "privateKey": "%s",
        "shortIds": ["0123456789abcdef"]
      }
    }
  }],
  "outbounds": [{"protocol": "freedom", "tag": "direct"}]
}""" % (xray_port, self.private_key))
                checked = subprocess.run(
                    ["xray", "run", "-test", "-c", str(xray_cfg)],
                    text=True, capture_output=True, timeout=20
                )
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                xray_proc = subprocess.Popen(
                    ["xray", "run", "-c", str(xray_cfg)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
                )
                self.wait_port(xray_port, xray_proc, "Xray REALITY")

                haproxy_cfg = root / "haproxy.cfg"
                haproxy_cfg.write_text(f"""
global
    maxconn 64
defaults
    mode tcp
    timeout connect 3s
    timeout client 5s
    timeout server 5s
frontend public_tls
    bind 127.0.0.1:{public_port}
    tcp-request inspect-delay 3s
    acl ssh_tls_sni req.ssl_sni -i ssh.example.test
    acl vless_reality_sni req.ssl_sni -i www.microsoft.com
    tcp-request content reject if {{ req.ssl_hello_type 1 }} !ssh_tls_sni !vless_reality_sni
    tcp-request content accept if {{ req.ssl_hello_type 1 }}
    use_backend ssh_tls if ssh_tls_sni
    use_backend vless_reality if vless_reality_sni
backend ssh_tls
    server stunnel 127.0.0.1:{stunnel_port} check
backend vless_reality
    server xray 127.0.0.1:{xray_port} check
""")
                checked = subprocess.run(
                    ["haproxy", "-c", "-f", str(haproxy_cfg)],
                    text=True, capture_output=True, timeout=10
                )
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                haproxy_proc = subprocess.Popen(
                    ["haproxy", "-db", "-f", str(haproxy_cfg)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
                )
                self.wait_port(public_port, haproxy_proc, "HAProxy")

                context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
                with socket.create_connection(("127.0.0.1", public_port), timeout=3) as raw:
                    with context.wrap_socket(raw, server_hostname="ssh.example.test") as tls:
                        self.assertTrue(tls.recv(128).startswith(b"SSH-2.0-CLVPS-Shared443-CI"))

                # REALITY is not conventional TLS termination. Send a ClientHello
                # carrying the configured REALITY SNI through HAProxy to Xray.
                incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
                client = context.wrap_bio(incoming, outgoing, server_side=False,
                                          server_hostname="www.microsoft.com")
                try:
                    client.do_handshake()
                except ssl.SSLWantReadError:
                    pass
                hello = outgoing.read()
                self.assertTrue(hello, "Could not construct REALITY SNI ClientHello")
                with socket.create_connection(("127.0.0.1", public_port), timeout=3) as raw:
                    raw.settimeout(3)
                    raw.sendall(hello)
                    try:
                        raw.recv(1)
                    except (ConnectionResetError, ssl.SSLError):
                        pass
                self.assertIsNone(xray_proc.poll(), "Xray exited during routed REALITY connection")
                self.assertIsNone(haproxy_proc.poll(), "HAProxy exited during shared 443 test")
        finally:
            for process in (haproxy_proc, stunnel_proc, xray_proc):
                if process and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=4)
            stop.set()
            ssh_thread.join(timeout=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
