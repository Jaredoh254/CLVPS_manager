import os
import pty
import select
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SshPasswordInputTests(unittest.TestCase):
    def test_password_is_masked_and_value_is_preserved(self):
        master, slave = pty.openpty()
        proc = subprocess.Popen(
            ["/bin/bash", "-c",
             f'source "{ROOT / "core.sh"}"; clvps_read_password; printf "VALUE=%s\\n" "$REPLY"'],
            stdin=slave, stdout=slave, stderr=slave, close_fds=True
        )
        os.close(slave)
        try:
            os.write(master, b"Secret123\n")
            output = b""
            while proc.poll() is None:
                ready, _, _ = select.select([master], [], [], 2)
                if ready:
                    try:
                        output += os.read(master, 4096)
                    except OSError:
                        break
            self.assertEqual(proc.returncode, 0)
            self.assertIn(b"*********", output)
            self.assertIn(b"VALUE=Secret123", output)
            self.assertNotIn(b"Secret123\r", output)
        finally:
            os.close(master)
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    def test_eight_character_minimum(self):
        result = subprocess.run(
            ["/bin/bash", "-c",
             f'source "{ROOT / "core.sh"}"; clvps_password_valid "12345678"'],
            check=False
        )
        self.assertEqual(result.returncode, 0)

    def test_seven_characters_are_rejected(self):
        result = subprocess.run(
            ["/bin/bash", "-c",
             f'source "{ROOT / "core.sh"}"; clvps_password_valid "1234567"'],
            check=False
        )
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
