import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("clvpsctl", ROOT / "clvpsctl.py")
ctl = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ctl)


class ProtocolAccountLifecycleTests(unittest.TestCase):
    def test_xray_x25519_parser_accepts_current_password_label_formats(self):
        import base64
        private = base64.urlsafe_b64encode(b"p" * 32).decode().rstrip("=")
        public = base64.urlsafe_b64encode(b"q" * 32).decode().rstrip("=")
        for label in ("Password", "Password (PublicKey)"):
            with self.subTest(label=label):
                parsed_private, parsed_public = ctl.parse_x25519_output(
                    f"PrivateKey: {private}\\n{label}: {public}\\nHash32: ignored"
                )
                self.assertEqual(parsed_private, private)
                self.assertEqual(parsed_public, public)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        ctl.CFG = base / "xray" / "config.json"
        ctl.CFG.parent.mkdir(parents=True)
        ctl.PROTOCOL_DB = base / "protocol-users.json"
        ctl.CFG.write_text(json.dumps({
            "inbounds": [
                {"tag": "clvps-vless-reality", "protocol": "vless", "settings": {"clients": []}},
                {"tag": "clvps-vmess-ws", "protocol": "vmess", "settings": {"clients": []}},
                {"tag": "clvps-trojan", "protocol": "trojan", "settings": {"clients": []}}
            ]
        }))
        self.commit = patch.object(
            ctl, "commit_xray_config",
            side_effect=lambda config, label: ctl.CFG.write_text(json.dumps(config))
        )
        self.commit.start()
        self.addCleanup(self.commit.stop)
        self.addCleanup(self.temp.cleanup)

    def read_config(self):
        return json.loads(ctl.CFG.read_text())

    def test_expired_account_is_disabled_but_can_be_renewed(self):
        ctl.protocol_account("create", "vless", "alice", "1")
        db = ctl.load_protocol_db()
        db["vless:alice"]["expires"] = "2000-01-01"
        ctl.save_protocol_db(db)

        ctl.expire_protocol_accounts()

        db = ctl.load_protocol_db()
        self.assertIn("vless:alice", db)
        self.assertTrue(db["vless:alice"]["disabled"])
        clients = self.read_config()["inbounds"][0]["settings"]["clients"]
        self.assertEqual(clients, [])

        ctl.protocol_account("renew", "vless", "alice", "30")

        db = ctl.load_protocol_db()
        self.assertNotIn("disabled", db["vless:alice"])
        clients = self.read_config()["inbounds"][0]["settings"]["clients"]
        self.assertEqual(clients[0]["email"], "alice")

    def test_orphaned_expired_account_is_marked_disabled(self):
        ctl.PROTOCOL_DB.parent.mkdir(parents=True, exist_ok=True)
        ctl.save_protocol_db({
            "vmess:orphan": {
                "expires": "2000-01-01",
                "client": {"email": "orphan", "id": "00000000-0000-4000-8000-000000000001"}
            }
        })

        ctl.expire_protocol_accounts()

        record = ctl.load_protocol_db()["vmess:orphan"]
        self.assertTrue(record["disabled"])
        self.assertEqual(record["client"]["email"], "orphan")
        self.assertEqual(self.read_config()["inbounds"][1]["settings"]["clients"], [])

    def test_expired_orphaned_account_can_be_deleted(self):
        ctl.PROTOCOL_DB.parent.mkdir(parents=True, exist_ok=True)
        ctl.save_protocol_db({
            "trojan:former": {
                "expires": "2000-01-01",
                "disabled": True,
                "client": {"email": "former", "password": "test-secret"}
            }
        })

        ctl.protocol_account("delete", "trojan", "former")

        self.assertNotIn("trojan:former", ctl.load_protocol_db())

    def test_xray_init_preserves_untagged_protocol_inbounds_and_starts_empty(self):
        ctl.META = ctl.CFG.parent / "xray-admin.json"
        ctl.CFG.write_text(json.dumps({
            "inbounds": [
                {"tag": "third-party-vless", "protocol": "vless", "port": 9443,
                 "settings": {"clients": [{"id": "existing"}]}},
                {"tag": "third-party-trojan", "protocol": "trojan", "port": 9443,
                 "settings": {"clients": [{"password": "keep-me"}]}}
            ],
            "outbounds": [{"protocol": "freedom", "tag": "direct"}]
        }))
        import base64
        key = base64.urlsafe_b64encode(b"x" * 32).decode().rstrip("=")
        with patch.object(ctl, "run", return_value=f"Private key: {key}\nPublic key: {key}"), \
             patch.object(ctl.subprocess, "run", return_value=type("Result", (), {"returncode": 0, "stdout": ""})()), \
             patch.object(ctl, "backup_file", return_value=None):
            ctl.xray_init()

        cfg = self.read_config()
        self.assertTrue(any(i.get("tag") == "third-party-vless" for i in cfg["inbounds"]))
        self.assertTrue(any(i.get("tag") == "third-party-trojan" for i in cfg["inbounds"]))
        self.assertEqual(
            next(i for i in cfg["inbounds"] if i.get("tag") == "clvps-vless-reality")["settings"]["clients"], []
        )
        self.assertEqual(
            next(i for i in cfg["inbounds"] if i.get("tag") == "clvps-vmess-ws")["settings"]["clients"], []
        )

    def test_create_records_client_credentials_for_future_renewal(self):
        for protocol in ("vmess", "trojan"):
            ctl.protocol_account("create", protocol, "customer" + protocol, "30")
            record = ctl.load_protocol_db()[protocol + ":customer" + protocol]
            self.assertEqual(record["client"]["email"], "customer" + protocol)
            self.assertIn("id" if protocol == "vmess" else "password", record["client"])


    def test_create_rolls_back_database_when_xray_commit_fails(self):
        with patch.object(ctl, "commit_xray_config", side_effect=SystemExit("restart failed")):
            with self.assertRaises(SystemExit):
                ctl.protocol_account("create", "vless", "rollbackuser", "30")
        self.assertNotIn("vless:rollbackuser", ctl.load_protocol_db())
        self.assertEqual(self.read_config()["inbounds"][0]["settings"]["clients"], [])

    def test_delete_rolls_back_database_when_xray_commit_fails(self):
        ctl.protocol_account("create", "vless", "deleteuser", "30")
        before = ctl.load_protocol_db()
        with patch.object(ctl, "commit_xray_config", side_effect=SystemExit("restart failed")):
            with self.assertRaises(SystemExit):
                ctl.protocol_account("delete", "vless", "deleteuser")
        self.assertEqual(ctl.load_protocol_db(), before)
        self.assertEqual(len(self.read_config()["inbounds"][0]["settings"]["clients"]), 1)

    def test_expiry_rolls_back_database_when_xray_commit_fails(self):
        ctl.protocol_account("create", "vmess", "expiryuser", "30")
        db = ctl.load_protocol_db()
        db["vmess:expiryuser"]["expires"] = "2000-01-01"
        ctl.save_protocol_db(db)
        before = ctl.load_protocol_db()
        with patch.object(ctl, "commit_xray_config", side_effect=SystemExit("restart failed")):
            with self.assertRaises(SystemExit):
                ctl.expire_protocol_accounts()
        self.assertEqual(ctl.load_protocol_db(), before)
        self.assertEqual(len(self.read_config()["inbounds"][1]["settings"]["clients"]), 1)


    def test_create_expire_renew_delete_lifecycle_for_every_protocol(self):
        for protocol, index in (("vless", 0), ("vmess", 1), ("trojan", 2)):
            username = "life" + protocol
            ctl.protocol_account("create", protocol, username, "30")
            record = ctl.load_protocol_db()[protocol + ":" + username]
            self.assertEqual(record["client"]["email"], username)
            secret_field = "password" if protocol == "trojan" else "id"
            self.assertTrue(record["client"].get(secret_field))
            inbound = self.read_config()["inbounds"][index]
            self.assertIn(username, [c["email"] for c in inbound["settings"]["clients"]])

            db = ctl.load_protocol_db()
            db[protocol + ":" + username]["expires"] = "2000-01-01"
            ctl.save_protocol_db(db)
            ctl.expire_protocol_accounts()

            expired = ctl.load_protocol_db()[protocol + ":" + username]
            self.assertTrue(expired["disabled"])
            self.assertNotIn(username, [
                c["email"] for c in self.read_config()["inbounds"][index]["settings"]["clients"]
            ])

            ctl.protocol_account("renew", protocol, username, "30")
            renewed = ctl.load_protocol_db()[protocol + ":" + username]
            self.assertNotIn("disabled", renewed)
            self.assertIn(username, [
                c["email"] for c in self.read_config()["inbounds"][index]["settings"]["clients"]
            ])

            ctl.protocol_account("delete", protocol, username)
            self.assertNotIn(protocol + ":" + username, ctl.load_protocol_db())
            self.assertNotIn(username, [
                c["email"] for c in self.read_config()["inbounds"][index]["settings"]["clients"]
            ])

    def test_xray_init_managed_inbound_transport_and_bind_contract(self):
        ctl.META = ctl.CFG.parent / "xray-admin.json"
        ctl.CFG.write_text(json.dumps({"inbounds": [], "outbounds": [{"protocol": "freedom", "tag": "direct"}]}))
        import base64
        key = base64.urlsafe_b64encode(b"x" * 32).decode().rstrip("=")
        with (
            patch.object(ctl, "run", return_value=f"Private key: {key}\nPublic key: {key}"),
            patch.object(ctl.subprocess, "run", return_value=type("Result", (), {"returncode": 0, "stdout": ""})()),
            patch.object(ctl, "backup_file", return_value=None),
        ):
            ctl.xray_init()
        cfg = self.read_config()
        vless = next(i for i in cfg["inbounds"] if i.get("tag") == "clvps-vless-reality")
        vmess = next(i for i in cfg["inbounds"] if i.get("tag") == "clvps-vmess-ws")
        self.assertEqual((vless["listen"], vless["port"]), ("127.0.0.1", 1443))
        self.assertEqual(vless["protocol"], "vless")
        self.assertEqual(vless["streamSettings"]["security"], "reality")
        self.assertEqual(vless["streamSettings"]["realitySettings"]["serverNames"], ["www.microsoft.com"])
        self.assertEqual((vmess["listen"], vmess["port"]), ("0.0.0.0", 8081))
        self.assertEqual(vmess["streamSettings"]["network"], "ws")
        self.assertEqual(vmess["streamSettings"]["wsSettings"]["path"], "/planb-ws")

    def test_trojan_tls_inbound_is_validated_and_starts_without_default_users(self):
        import tempfile
        cert_dir = Path(self.temp.name)
        cert = cert_dir / "fullchain.pem"
        key = cert_dir / "privkey.pem"
        cert.write_text("test certificate")
        key.write_text("test private key")
        ctl.CFG.write_text(json.dumps({"inbounds": [], "outbounds": [{"protocol": "freedom"}]}))
        with patch.object(
            ctl.subprocess, "run",
            return_value=type("Result", (), {"returncode": 0, "stdout": "configuration ok"})()
        ):
            with patch.object(ctl, "backup_file", return_value=None):
                ctl.trojan_add("trojan.example.com", str(cert), str(key))
        cfg = self.read_config()
        inbound = next(i for i in cfg["inbounds"] if i.get("tag") == "clvps-trojan")
        self.assertEqual((inbound["listen"], inbound["port"]), ("0.0.0.0", 8443))
        self.assertEqual(inbound["protocol"], "trojan")
        self.assertEqual(inbound["streamSettings"]["security"], "tls")
        self.assertEqual(
            inbound["streamSettings"]["tlsSettings"]["certificates"][0]["certificateFile"],
            str(cert)
        )
        self.assertEqual(inbound["settings"]["clients"], [])

    def test_client_info_generates_links_for_all_managed_protocols(self):
        import base64
        import urllib.parse

        vless_id = "00000000-0000-4000-8000-000000000001"
        vmess_id = "00000000-0000-4000-8000-000000000002"
        trojan_password = "test-trojan-password"
        public_key = base64.urlsafe_b64encode(b"p" * 32).decode().rstrip("=")
        short_id = "0123456789abcdef"
        ctl.CFG.write_text(json.dumps({
            "inbounds": [
                {
                    "tag": "clvps-vless-reality", "protocol": "vless", "port": 1443,
                    "listen": "127.0.0.1",
                    "settings": {"clients": [{"email": "alice", "id": vless_id,
                                                "flow": "xtls-rprx-vision"}]},
                    "streamSettings": {"network": "raw", "security": "reality",
                                       "realitySettings": {"serverNames": ["www.microsoft.com"],
                                                           "shortIds": [short_id]}}
                },
                {
                    "tag": "clvps-vmess-ws", "protocol": "vmess", "port": 8081,
                    "listen": "0.0.0.0",
                    "settings": {"clients": [{"email": "bob", "id": vmess_id}]},
                    "streamSettings": {"network": "ws",
                                       "wsSettings": {"path": "/planb-ws"}}
                },
                {
                    "tag": "clvps-trojan", "protocol": "trojan", "port": 8443,
                    "listen": "0.0.0.0",
                    "settings": {"clients": [{"email": "carol", "password": trojan_password}]},
                    "streamSettings": {"network": "raw", "security": "tls",
                                       "tlsSettings": {"serverName": "ssh.example.com"}}
                }
            ]
        }))
        ctl.META = ctl.CFG.parent / "xray-admin.json"
        ctl.META.write_text(json.dumps({"reality_public": public_key}))

        output = io.StringIO()
        with redirect_stdout(output):
            ctl.client_info("203.0.113.10")
        links = output.getvalue()

        self.assertIn(f"vless://{vless_id}@203.0.113.10:443?", links)
        self.assertIn("sni=www.microsoft.com", links)
        self.assertIn("pbk=" + urllib.parse.quote(public_key, safe=""), links)
        self.assertIn("vmess://", links)
        self.assertIn("trojan://test-trojan-password@203.0.113.10:8443?", links)
        self.assertIn("sni=ssh.example.com", links)

if __name__ == "__main__":
    unittest.main()
