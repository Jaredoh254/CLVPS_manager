#!/usr/bin/env python3
import json, os, secrets, subprocess, sys, uuid, base64, html
from pathlib import Path

CFG = Path("/usr/local/etc/xray/config.json")
DB = Path("/var/lib/clvps/users.tsv")
def run(*cmd):
    return subprocess.check_output(cmd, text=True).strip()
def xray_init():
    CFG.parent.mkdir(parents=True, exist_ok=True)
    try:
        keys = json.loads(run("xray", "x25519"))
        private = keys.get("PrivateKey") or keys.get("privateKey")
        public = keys.get("Password") or keys.get("PublicKey") or keys.get("publicKey")
    except Exception as e:
        raise SystemExit("Could not generate REALITY keys: " + str(e))
    uid = str(uuid.uuid4())
    short = secrets.token_hex(4)
    cfg = {
      "log":{"loglevel":"warning"},
      "inbounds":[
        {"listen":"0.0.0.0","port":443,"protocol":"vless","settings":{"clients":[{"id":uid,"email":"admin@planbnet"}],"decryption":"none"},
         "streamSettings":{"network":"tcp","security":"reality","realitySettings":{"show":False,"dest":"www.microsoft.com:443","serverNames":["www.microsoft.com"],"privateKey":private,"shortIds":[short]}}},
        {"listen":"127.0.0.1","port":10000,"protocol":"vmess","settings":{"clients":[{"id":str(uuid.uuid4()),"alterId":0}],"disableInsecureEncryption":True},
         "streamSettings":{"network":"ws","security":"none","wsSettings":{"path":"/planb-ws"}}}
      ],
      "outbounds":[{"protocol":"freedom","tag":"direct"},{"protocol":"blackhole","tag":"blocked"}]
    }
    CFG.write_text(json.dumps(cfg, indent=2))
    os.chmod(CFG, 0o600)
    meta = {"vless_uuid":uid,"reality_private":private,"reality_public":public,"short_id":short,"server_name":"www.microsoft.com","vmess_uuid":cfg["inbounds"][1]["settings"]["clients"][0]["id"]}
    Path("/etc/clvps/xray-admin.json").write_text(json.dumps(meta, indent=2))
    os.chmod("/etc/clvps/xray-admin.json",0o600)
    print("Xray config initialized. REALITY public key and IDs are stored root-only in /etc/clvps/xray-admin.json.")
def trojan_add(domain, cert, key):
    cfg=json.loads(CFG.read_text())
    if any(i.get("protocol")=="trojan" for i in cfg["inbounds"]):
        raise SystemExit("Trojan inbound already exists.")
    cfg["inbounds"].append({"listen":"0.0.0.0","port":8443,"protocol":"trojan",
      "settings":{"clients":[{"password":secrets.token_urlsafe(24)}]},
      "streamSettings":{"network":"tcp","security":"tls","tlsSettings":{"serverName":domain,"certificates":[{"certificateFile":cert,"keyFile":key}]}}})
    CFG.write_text(json.dumps(cfg,indent=2)); os.chmod(CFG,0o600)
    print("Trojan added on TCP 8443. Its generated password is not exposed by this build; use config inspection as root.")
def ws_server(port):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import socket, threading, hashlib, base64 as b64, struct

    def recv_exact(sock, n):
        chunks=[]
        while n:
            part=sock.recv(n)
            if not part: raise ConnectionError("peer closed")
            chunks.append(part); n-=len(part)
        return b"".join(chunks)

    def read_frame(sock):
        h=recv_exact(sock,2)
        b1,b2=h[0],h[1]
        opcode=b1 & 0x0f
        masked=bool(b2 & 0x80)
        length=b2 & 0x7f
        if length==126: length=struct.unpack("!H",recv_exact(sock,2))[0]
        elif length==127: length=struct.unpack("!Q",recv_exact(sock,8))[0]
        if length > 2**20: raise ValueError("frame too large")
        mask=recv_exact(sock,4) if masked else b""
        data=recv_exact(sock,length)
        if masked: data=bytes(v ^ mask[i%4] for i,v in enumerate(data))
        return opcode,data

    def send_frame(sock, payload, opcode=2):
        n=len(payload)
        if n<126: head=bytes([0x80|opcode,n])
        elif n<65536: head=bytes([0x80|opcode,126])+struct.pack("!H",n)
        else: head=bytes([0x80|opcode,127])+struct.pack("!Q",n)
        sock.sendall(head+payload)

    class H(BaseHTTPRequestHandler):
        protocol_version="HTTP/1.1"
        def do_GET(self):
            if self.headers.get("Upgrade","").lower()!="websocket" or "upgrade" not in self.headers.get("Connection","").lower() or not self.headers.get("Sec-WebSocket-Key"):
                self.send_error(400); return
            accept=b64.b64encode(hashlib.sha1((self.headers["Sec-WebSocket-Key"]+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            self.send_response(101,"Switching Protocols")
            self.send_header("Upgrade","websocket"); self.send_header("Connection","Upgrade")
            self.send_header("Sec-WebSocket-Accept",accept); self.end_headers()
            client=self.connection
            try: upstream=socket.create_connection(("127.0.0.1",22),timeout=10)
            except OSError:
                client.close(); return
            def ws_to_ssh():
                try:
                    while True:
                        op,data=read_frame(client)
                        if op==8: break
                        if op==9: send_frame(client,data,10); continue
                        if op in (1,2,0) and data: upstream.sendall(data)
                except (OSError,ConnectionError,ValueError): pass
                finally:
                    try: upstream.shutdown(socket.SHUT_WR)
                    except OSError: pass
            t=threading.Thread(target=ws_to_ssh,daemon=True); t.start()
            try:
                while True:
                    data=upstream.recv(65536)
                    if not data: break
                    send_frame(client,data,2)
            except OSError: pass
            finally:
                try: client.shutdown(socket.SHUT_RDWR)
                except OSError: pass
                client.close(); upstream.close(); t.join(timeout=1)
        def log_message(self,*a): pass
    HTTPServer(("0.0.0.0",int(port)),H).serve_forever()
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="xray-init": xray_init()
    elif len(sys.argv)>1 and sys.argv[1]=="trojan-add": trojan_add(*sys.argv[2:5])
    elif len(sys.argv)>1 and sys.argv[1]=="ws-server": ws_server(sys.argv[2])
    else: raise SystemExit("Unknown command")
