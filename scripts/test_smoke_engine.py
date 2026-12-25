"""Regression tests for Linux listener verification on GitHub runners."""
import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

assert_loopback = runpy.run_path(str(Path(__file__).with_name("smoke-engine.py")))["assert_loopback"]
LOCAL = "LISTEN 0 2048 127.0.0.1:58941 0.0.0.0:*\n"


class ListenerTest(unittest.TestCase):
    def check_output(self, output, code=0):
        result = subprocess.CompletedProcess([], code, output, "")
        with patch.object(sys, "platform", "linux"), patch.object(subprocess, "run", return_value=result):
            assert_loopback(58941)

    def test_wildcard_peer(self):
        self.check_output(LOCAL)

    def test_invalid_or_additional_listeners(self):
        for host in ["0.0.0.0", "[::]", "*", "10.0.0.1", "127.0.0.10"]:
            with self.subTest(host=host), self.assertRaises(SystemExit):
                self.check_output(LOCAL + LOCAL.replace("127.0.0.1", host))
        for output in ["", "bad row", LOCAL.replace("58941", "58942")]:
            with self.subTest(output=output), self.assertRaises(SystemExit):
                self.check_output(output)
        with self.assertRaises(SystemExit):
            self.check_output(LOCAL, 1)


if __name__ == "__main__":
    unittest.main()
