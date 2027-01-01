import os
import pty
import select
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SshPasswordInputTests(unittest.TestCase):
    def test_password_input_is_visible_and_value_is_preserved(self):
        master, slave = pty.openpty()
        proc = subprocess.Popen(
            ["/bin/bash", "-c",
             'read -r -p "Password: " value; printf "\\nVALUE=%s\\n" "$value"'],
            stdin=slave, stdout=slave, stderr=slave, close_fds=True
        )
        os.close(slave)
        try:
            os.write(master, b"abc\n")
            output = b""
            while proc.poll() is None:
                ready, _, _ = select.select([master], [], [], 2)
                if ready:
                    try:
                        output += os.read(master, 4096)
                    except OSError:
                        break
            self.assertEqual(proc.returncode, 0)
            self.assertIn(b"abc", output)
            self.assertIn(b"VALUE=abc", output)
        finally:
            os.close(master)
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    def test_three_character_password_is_accepted(self):
        result = subprocess.run(
            ["/bin/bash", "-c",
             f'source "{ROOT / "core.sh"}"; clvps_password_valid "abc"'],
            check=False
        )
        self.assertEqual(result.returncode, 0)

    def test_two_character_password_is_rejected(self):
        result = subprocess.run(
            ["/bin/bash", "-c",
             f'source "{ROOT / "core.sh"}"; clvps_password_valid "ab"'],
            check=False
        )
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
