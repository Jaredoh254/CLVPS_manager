#!/usr/bin/env python3
"""Exercise the shared TLS 443 SNI routing contract with a real HAProxy process."""
import socket, ssl, subprocess, tempfile, threading, time, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
TLS_SCRIPT=(ROOT/"tls.sh").read_text()
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0)); return s.getsockname()[1]
def backend(port, marker, stop):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(("127.0.0.1",port)); s.listen(); s.settimeout(.2)
        while not stop.is_set():
            try: c,_=s.accept()
            except socket.timeout: continue
            with c: c.sendall(marker)
def hello(host):
    incoming,outgoing=ssl.MemoryBIO(),ssl.MemoryBIO()
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
    client=ctx.wrap_bio(incoming,outgoing,server_side=False,server_hostname=host)
    try: client.do_handshake()
    except ssl.SSLWantReadError: pass
    return outgoing.read()
class SharedPortRoutingTests(unittest.TestCase):
    def test_tls_script_has_expected_443_routes(self):
        for value in ("bind 0.0.0.0:443","acl ssh_tls_sni req.ssl_sni -i $domain",
          "acl vless_reality_sni req.ssl_sni -i www.microsoft.com",
          "use_backend clvps_ssh_tls_stunnel if ssh_tls_sni",
          "use_backend clvps_vless_reality_xray if vless_reality_sni",
          "server stunnel 127.0.0.1:2443 check","server xray 127.0.0.1:1443 check",
          "accept = 127.0.0.1:2443","connect = 127.0.0.1:2222"):
            self.assertIn(value,TLS_SCRIPT)
    @unittest.skipUnless(subprocess.run(["bash","-lc","command -v haproxy"],stdout=subprocess.DEVNULL).returncode==0,"HAProxy missing")
    def test_haproxy_routes_ssh_and_reality_sni_and_rejects_unknown(self):
        a,b,front=free_port(),free_port(),free_port(); stop=threading.Event()
        threads=[threading.Thread(target=backend,args=(a,b"SSH_BACKEND",stop),daemon=True),
                 threading.Thread(target=backend,args=(b,b"VLESS_BACKEND",stop),daemon=True)]
        for t in threads:t.start()
        cfg=f"""
global
    maxconn 64
defaults
    mode tcp
    timeout connect 2s
    timeout client 3s
    timeout server 3s
frontend public_tls
    bind 127.0.0.1:{front}
    tcp-request inspect-delay 2s
    acl ssh_tls_sni req.ssl_sni -i ssh.example.test
    acl vless_reality_sni req.ssl_sni -i www.microsoft.com
    tcp-request content reject if {{ req.ssl_hello_type 1 }} !ssh_tls_sni !vless_reality_sni
    tcp-request content accept if {{ req.ssl_hello_type 1 }}
    use_backend ssh_tls if ssh_tls_sni
    use_backend vless if vless_reality_sni
backend ssh_tls
    server stunnel 127.0.0.1:{a} check
backend vless
    server xray 127.0.0.1:{b} check
"""
        proc=None
        try:
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/"haproxy.cfg"; p.write_text(cfg)
                check=subprocess.run(["haproxy","-c","-f",str(p)],capture_output=True,text=True,timeout=10)
                self.assertEqual(check.returncode,0,check.stdout+check.stderr)
                proc=subprocess.Popen(["haproxy","-db","-f",str(p)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    if proc.poll() is not None:self.fail(proc.stderr.read().decode(errors="replace"))
                    try:
                        with socket.create_connection(("127.0.0.1",front),timeout=.1):break
                    except OSError:time.sleep(.05)
                else:self.fail("HAProxy listener did not start")
                def route(sni):
                    with socket.create_connection(("127.0.0.1",front),timeout=2) as c:
                        c.settimeout(3);c.sendall(hello(sni))
                        try:return c.recv(64)
                        except (ConnectionResetError,socket.timeout):return b""
                self.assertEqual(route("ssh.example.test"),b"SSH_BACKEND")
                self.assertEqual(route("www.microsoft.com"),b"VLESS_BACKEND")
                self.assertEqual(route("unknown.example.test"),b"")
        finally:
            if proc and proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)
            stop.set()
            for t in threads:t.join(timeout=1)

    @unittest.skipUnless(
        subprocess.run(["bash", "-lc", "command -v haproxy && command -v stunnel4"],
                       stdout=subprocess.DEVNULL).returncode == 0,
        "HAProxy and Stunnel are required"
    )
    def test_stunnel_real_tls_termination_and_haproxy_passthrough(self):
        ssh_backend, vless_backend, stunnel_port, front = [free_port() for _ in range(4)]
        stop = threading.Event()
        threads = [
            threading.Thread(target=backend, args=(ssh_backend, b"SSH_TLS_OK", stop), daemon=True),
            threading.Thread(target=backend, args=(vless_backend, b"VLESS_PASSTHROUGH_OK", stop), daemon=True),
        ]
        for thread in threads:
            thread.start()
        haproxy_proc = stunnel_proc = None
        try:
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
                    "foreground = yes\\nclient = no\\n"
                    f"accept = 127.0.0.1:{stunnel_port}\\n"
                    f"connect = 127.0.0.1:{ssh_backend}\\n"
                    f"cert = {cert}\\nkey = {key}\\n"
                )
                checked = subprocess.run(["stunnel4", "-test", str(stunnel_cfg)],
                                         capture_output=True, text=True, timeout=10)
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                stunnel_proc = subprocess.Popen(["stunnel4", str(stunnel_cfg)],
                                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    if stunnel_proc.poll() is not None:
                        self.fail(stunnel_proc.stderr.read().decode(errors="replace"))
                    try:
                        with socket.create_connection(("127.0.0.1", stunnel_port), timeout=.1):
                            break
                    except OSError:
                        time.sleep(.05)
                else:
                    self.fail("Stunnel listener did not start")

                cfg = f"""
global
    maxconn 64
defaults
    mode tcp
    timeout connect 3s
    timeout client 5s
    timeout server 5s
frontend public_tls
    bind 127.0.0.1:{front}
    tcp-request inspect-delay 3s
    acl ssh_tls_sni req.ssl_sni -i ssh.example.test
    acl vless_reality_sni req.ssl_sni -i www.microsoft.com
    tcp-request content reject if {{ req.ssl_hello_type 1 }} !ssh_tls_sni !vless_reality_sni
    tcp-request content accept if {{ req.ssl_hello_type 1 }}
    use_backend ssh_tls if ssh_tls_sni
    use_backend vless if vless_reality_sni
backend ssh_tls
    server stunnel 127.0.0.1:{stunnel_port}
backend vless
    server xray 127.0.0.1:{vless_backend}
"""
                haproxy_cfg = root / "haproxy.cfg"
                haproxy_cfg.write_text(cfg)
                checked = subprocess.run(["haproxy", "-c", "-f", str(haproxy_cfg)],
                                         capture_output=True, text=True, timeout=10)
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                haproxy_proc = subprocess.Popen(["haproxy", "-db", "-f", str(haproxy_cfg)],
                                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    if haproxy_proc.poll() is not None:
                        self.fail(haproxy_proc.stderr.read().decode(errors="replace"))
                    try:
                        with socket.create_connection(("127.0.0.1", front), timeout=.1):
                            break
                    except OSError:
                        time.sleep(.05)
                else:
                    self.fail("HAProxy listener did not start")

                context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
                with socket.create_connection(("127.0.0.1", front), timeout=3) as raw:
                    with context.wrap_socket(raw, server_hostname="ssh.example.test") as tls:
                        self.assertEqual(tls.recv(64), b"SSH_TLS_OK")
                with socket.create_connection(("127.0.0.1", front), timeout=3) as raw:
                    raw.settimeout(3)
                    raw.sendall(hello("www.microsoft.com"))
                    self.assertEqual(raw.recv(64), b"VLESS_PASSTHROUGH_OK")
        finally:
            for process in (haproxy_proc, stunnel_proc):
                if process and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=3)
            stop.set()
            for thread in threads:
                thread.join(timeout=1)

if __name__=="__main__":unittest.main()
