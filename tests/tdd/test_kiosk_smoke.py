from pathlib import Path
import unittest

from kiosk_harness import kiosk
from scenarios import ROOT


class KioskSmokeTest(unittest.TestCase):
    def test_legacy_launch_and_switches_keep_the_attached_client(self):
        with kiosk(ROOT) as bench, bench.client():
            client = bench.tmux("list-clients", "-t", "kiosk", "-F", "#{client_tty} #{session_id}")
            self.assertEqual(bench.ctl("status").stdout.strip(), "live")
            self.assertEqual(bench.tmux("show-options", "-v", "-t", "kiosk", "status"), "off")
            heights = bench.tmux("list-panes", "-t", "kiosk:live", "-F", "#{pane_height}").splitlines()
            self.assertEqual(heights[:2], ["10", "16"])
            self.assertEqual(len(heights), 3)
            logs = bench.capture("kiosk:live.2", "/journal")
            self.assertNotIn("/health", logs)

            Path(bench.env["OPTIONAL_FLAG"]).touch()
            self.assertEqual(bench.ctl("switch", "live").stdout.strip(), "live")
            heights = bench.tmux("list-panes", "-t", "kiosk:live", "-F", "#{pane_height}").splitlines()
            self.assertEqual(heights[:3], ["10", "16", "20"])
            self.assertEqual(len(heights), 4)

            for view in ("resources", "logs", "health"):
                with self.subTest(view=view):
                    self.assertEqual(bench.ctl("switch", view).stdout.strip(), view)
                    self.assertEqual(bench.ctl("status").stdout.strip(), view)
                    self.assertEqual(bench.tmux("list-clients", "-t", "kiosk", "-F", "#{client_tty} #{session_id}"), client)
                    self.assertEqual(bench.tmux("list-windows", "-t", "kiosk", "-F", "#{window_name}"), view)
                    layout = bench.tmux("list-panes", "-t", "kiosk", "-F",
                                        "#{pane_left} #{pane_top} #{pane_width} #{pane_height} #{pane_start_command}")
                    if view == "resources":
                        self.assert_resources_layout(layout)
                    else:
                        self.assertEqual(len(layout.splitlines()), 1)
                        self.assertIn("128 113", layout)
                    if view == "logs":
                        bench.capture("kiosk", "journal fictif")
                    if view == "health":
                        health = bench.capture("kiosk", "HTTP 503")
                        self.assertIn("Argos IA", health)
                        self.assertIn("Argos Cyber", health)

            active = bench.tmux("list-windows", "-t", "kiosk", "-F", "#{window_id} #{window_name}")
            bench.script(bench.root / "kiosk-logs.sh",
                         'tmux new-window -d -t "$KIOSK_SESSION:" -n "$KIOSK_WINDOW" "sleep 20"\nexit 1')
            self.assertEqual(bench.ctl("switch", "logs", check=False).returncode, 1)
            self.assertEqual(bench.ctl("status").stdout.strip(), "health")
            self.assertEqual(bench.tmux("list-windows", "-t", "kiosk", "-F", "#{window_id} #{window_name}"), active)
            self.assertEqual(bench.tmux("list-clients", "-t", "kiosk", "-F", "#{client_tty} #{session_id}"), client)

    def assert_resources_layout(self, layout):
        rows = [line.split(maxsplit=4) for line in layout.splitlines()]
        self.assertEqual(len(rows), 4)
        rows.sort(key=lambda row: (int(row[1]), int(row[0])))
        self.assertEqual([(left == "0", top == "0") for left, top, *_ in rows],
                         [(True, True), (False, True), (True, False), (False, False)])
        for (_, _, width, height, command), target in zip(rows, ("optional.example.lan", "mac.example.lan", "~/.local/bin/btop", "docker.example.lan")):
            self.assertGreaterEqual(int(width), 60)
            self.assertGreaterEqual(int(height), 48)
            self.assertIn(target, command)

    def test_bootstrap_accepts_each_explicit_view(self):
        for view in ("live", "resources", "logs", "health"):
            with self.subTest(view=view), kiosk(ROOT) as bench, bench.client("kiosk.sh", view):
                self.assertEqual(bench.ctl("status").stdout.strip(), view)
                self.assertEqual(bench.tmux("list-windows", "-t", "kiosk", "-F", "#{window_name}"), view)

    def test_wayland_startup_and_legacy_fallback(self):
        for cage_fails in (False, True):
            with self.subTest(cage_fails=cage_fails), kiosk(ROOT) as bench:
                mode = bench.home / ".config/kiosk/terminal-mode"
                trace = Path(bench.env["TERMINAL_TRACE"])
                mode.parent.mkdir(parents=True)
                mode.write_text("wayland\n")
                command = "exit 1" if cage_fails else 'shift; exec "$@"'
                bench.script(bench.bin / "cage", 'echo cage >> "$TERMINAL_TRACE"\n' + command)
                bench.script(bench.bin / "wlr-randr", 'echo "$*" >> "$TERMINAL_TRACE"')
                bench.script(bench.bin / "foot", 'echo foot >> "$TERMINAL_TRACE"\nshift; exec "$@"')
                with bench.client():
                    self.assertEqual(bench.ctl("status").stdout.strip(), "live")
                    expected = ["cage"] if cage_fails else ["cage", "--output VGA-1 --transform 270", "foot"]
                    self.assertEqual(trace.read_text().splitlines(), expected)
                    self.assertEqual(mode.read_text().strip(), "legacy" if cage_fails else "wayland")
