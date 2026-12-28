import os
import re
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tests.programs import TWO_SUM

try:
    import curses  # noqa: F401
    import fcntl
    import pty
    import struct
    import termios
except ImportError:
    pty = None

SOURCE = Path(__file__).resolve().parent.parent / "src"


class TerminalTestCase(unittest.TestCase):
    """Runs a program in a terminal of its own."""

    def start(self, *arguments, piped=None):
        command = [sys.executable, *map(str, arguments)]
        self.pid, self.terminal = pty.fork()
        if self.pid == 0:
            os.environ["TERM"] = "xterm"
            os.environ.update(LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8")
            if piped is not None:
                read_end, write_end = os.pipe()
                os.write(write_end, piped)
                os.close(write_end)
                os.dup2(read_end, 0)
            os.execv(sys.executable, command)
        self.addCleanup(self.stop)
        size = struct.pack("HHHH", 30, 100, 0, 0)
        fcntl.ioctl(self.terminal, termios.TIOCSWINSZ, size)
        self.seen = ""

    def stop(self):
        os.close(self.terminal)
        if self.pid:
            os.kill(self.pid, signal.SIGKILL)
            os.waitpid(self.pid, 0)

    def read(self, deadline):
        """Read some output. Returns False when the program has ended."""
        left = max(0, deadline - time.time())
        if not select.select([self.terminal], [], [], left)[0]:
            self.fail(f"No more output after {self.seen[-500:]!r}")
        try:
            data = os.read(self.terminal, 4096)
        except OSError:  # Linux reports the end of the program this way.
            data = b""
        self.seen += data.decode("utf-8", "replace")
        return bool(data)

    def read_until(self, pattern):
        deadline = time.time() + 10
        while not re.search(pattern, self.seen):
            if not self.read(deadline):
                self.fail(f"Ended before {pattern!r}: {self.seen[-500:]!r}")

    def assert_quits(self):
        os.write(self.terminal, b"q")
        # macOS lets the program end only once all its output is read.
        deadline = time.time() + 10
        while self.read(deadline):
            pass
        status = os.waitpid(self.pid, 0)[1]
        self.pid = None
        self.assertEqual(status, 0)


@unittest.skipUnless(pty, "needs a Unix terminal")
class TerminalAppTest(TerminalTestCase):
    def test_steps_to_the_return_value(self):
        self.start(SOURCE / "app.py")
        self.read_until("containing only END")
        os.write(self.terminal, b"def f():\n    return 42\nprint(f())\nEND\n")
        self.read_until("\x1b\\[")  # The full-screen view has started.
        os.write(self.terminal, b"nnn")
        self.read_until("value: 42")
        self.assert_quits()


@unittest.skipUnless(pty, "needs a Unix terminal")
class FullTerminalAppTest(TerminalTestCase):
    def test_pasted_problem(self):
        self.start(SOURCE / "terminal_app.py")
        self.read_until("Paste Python code")
        os.write(self.terminal, TWO_SUM.encode() + b"END\n")
        self.read_until("Paste the LeetCode test case")
        os.write(self.terminal, b"[3,3]\n6\nEND\n")
        self.read_until("twoSum returned \\[0, 1\\]")
        os.write(self.terminal, b"G")
        self.read_until("Return value")
        # Another view, moving around, and back.
        os.write(self.terminal, b"v")
        self.read_until("Objects")
        os.write(self.terminal, b"jkvhjklp")
        self.read_until("Frames and objects")
        self.assert_quits()

    def test_files(self):
        with tempfile.TemporaryDirectory() as folder:
            code, case = Path(folder, "code.py"), Path(folder, "case.txt")
            code.write_text(TWO_SUM, encoding="utf-8")
            case.write_text("[3,3]\n6", encoding="utf-8")
            self.start(SOURCE / "terminal_app.py", code, case)
            self.read_until("twoSum returned \\[0, 1\\]")
            self.assert_quits()

    def test_piped_code_leaves_the_keyboard_working(self):
        self.start(
            SOURCE / "terminal_app.py", piped=b"def f():\n    return 42\nf()\n"
        )
        self.read_until("Step 1 of")
        os.write(self.terminal, b"nnn")
        self.read_until("Return value")
        self.assert_quits()

    def test_bad_input_is_explained(self):
        with tempfile.TemporaryDirectory() as folder:
            code = Path(folder, "code.py")
            code.write_text(TWO_SUM, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SOURCE / "terminal_app.py"), str(code)]
                + ["-i", "nums = [1], tgt = 3"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding="utf-8",
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("takes: nums, target", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
