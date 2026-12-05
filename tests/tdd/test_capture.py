"""Anonymization table of the host screenshots: same-length literal replacements."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scenarios import ROOT, load_module


class ReplacementTableTest(unittest.TestCase):
    def setUp(self):
        self.capture = load_module(ROOT / "scripts", "capture")
        self.tmp = TemporaryDirectory()
        self.table = Path(self.tmp.name) / "capture.local.toml"

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, text):
        self.table.write_text(text)
        with patch.object(self.capture, "REPLACEMENTS", self.table):
            return self.capture.load_replacements()

    def test_same_length_table_is_loaded(self):
        table = self.load('[replace]\n"realhost" = "hostname"\n')
        self.assertEqual(table["realhost"], "hostname")

    def test_uneven_replacement_is_refused(self):
        with self.assertRaises(SystemExit) as error:
            self.load('[replace]\n"realhost" = "host"\n')
        self.assertIn("realhost", str(error.exception))

    def test_missing_table_is_refused(self):
        with patch.object(self.capture, "REPLACEMENTS", self.table), self.assertRaises(SystemExit):
            self.capture.load_replacements()

    def test_remote_output_is_anonymized(self):
        reply = type("Reply", (), {"stdout": "[realhost/web] 200\n"})
        with patch.object(self.capture.subprocess, "run", return_value=reply):
            tmux = self.capture.remote_tmux("kiosk", {"realhost": "hostname"})
            self.assertEqual(tmux("capture-pane", "-p"), "[hostname/web] 200")


if __name__ == "__main__":
    unittest.main()
