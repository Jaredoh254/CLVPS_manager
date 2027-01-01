import os
import pty
import select
import signal
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SshCredentialInputTests(unittest.TestCase):
    def test_password_input_is_visible_and_value_is_preserved(self):
        pid, master = pty.fork()
        if pid == 0:
            os.execl("/bin/bash", "bash", "-c",
                     'read -r -p "Password: " value; printf "\\nVALUE=%s\\n" "$value"')
        output = b""
        deadline = time.monotonic() + 5
        try:
            os.write(master, b"abc\n")
            while time.monotonic() < deadline:
                ready, _, _ = select.select([master], [], [], 0.2)
                if ready:
                    try:
                        chunk = os.read(master, 4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    output += chunk
                    if b"VALUE=abc" in output:
                        break
            _, status = os.waitpid(pid, os.WNOHANG)
            self.assertIn(b"abc", output)
            self.assertIn(b"VALUE=abc", output)
            self.assertTrue(status == 0 or status is None)
        finally:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass
            os.close(master)

    def test_any_nonempty_password_is_accepted(self):
        result = os.system(
            f'/bin/bash -c \'source "{ROOT / "core.sh"}"; clvps_password_valid "a"\'')
        self.assertEqual(result, 0)

    def test_empty_password_is_rejected(self):
        result = os.system(
            f'/bin/bash -c \'source "{ROOT / "core.sh"}"; clvps_password_valid ""\'')
        self.assertNotEqual(result, 0)

    def test_one_character_username_is_valid(self):
        result = os.system(
            f'/bin/bash -c \'source "{ROOT / "core.sh"}"; clvps_valid_user "a"\'')
        self.assertEqual(result, 0)


if __name__ == "__main__":
    unittest.main()
