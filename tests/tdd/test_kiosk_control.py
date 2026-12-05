import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

MODULE_PATH = Path(__file__).resolve().parents[2] / "kiosk-control.py"
SPEC = importlib.util.spec_from_file_location("kiosk_control", MODULE_PATH)
kiosk_control = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kiosk_control)


class KioskControlTests(unittest.TestCase):
    def test_metrics_view_is_removed(self):
        self.assertNotIn("metrics", kiosk_control.VIEWS)

    def test_run_kioskctl_uses_argument_list(self):
        completed = subprocess.CompletedProcess([], 0, stdout="health\n")

        with patch.object(
            kiosk_control.subprocess,
            "run",
            return_value=completed,
        ) as run:
            result = kiosk_control.run_kioskctl(["switch", "health"])

        self.assertEqual(result, "health")
        self.assertEqual(
            run.call_args.args[0],
            [kiosk_control.KIOSKCTL, "switch", "health"],
        )
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_invalid_json_views_return_400(self):
        for body in (
            b"{",
            b'{"view":[]}',
            b'{"view":{}}',
            b'{"view":null}',
            b'{"view":1}',
            b'{"view":true}',
            b'{"view":"metrics"}',
        ):
            with self.subTest(body=body):
                handler = kiosk_control.Handler.__new__(kiosk_control.Handler)
                handler.path = "/view"
                handler.headers = Message()
                handler.headers["Content-Type"] = "application/json"
                handler.headers["Content-Length"] = str(len(body))
                handler.rfile = io.BytesIO(body)
                handler._json = Mock()
                with (
                    patch.object(handler, "_require_authorization", return_value=True),
                    patch.object(kiosk_control, "run_kioskctl") as run,
                ):
                    handler.do_POST()
                handler._json.assert_called_once_with(
                    {"error": "invalid request" if body == b"{" else "invalid view"},
                    status=400,
                )
                run.assert_not_called()

    def test_builder_failure_keeps_the_previous_view(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / "kioskctl"
            original = MODULE_PATH.with_name("kioskctl").read_text()
            # Only relocate the runtime lock to isolate the shell test.
            script.write_text(original.replace("/tmp/kiosk-", f"{root}/kiosk-"))
            for name, body in {
                "tmux": 'printf "%s\\n" "$*" >> "$TMUX_CALLS"\n'
                'if [ "$1" = show-environment ]; then echo KIOSK_VIEW=live; fi\n',
                "kiosk-font-size": "exit 0\n",
                "kiosk-health.sh": "exit 1\n",
            }.items():
                command = root / name
                command.write_text("#!/bin/bash\n" + body)
                command.chmod(0o755)
            calls = root / "calls"
            env = {
                **os.environ,
                "PATH": f"{root}:{os.environ['PATH']}",
                "TMUX_CALLS": str(calls),
            }
            failed = subprocess.run(["bash", str(script), "switch", "health"], env=env)
            status = subprocess.check_output(
                ["bash", str(script), "status"], env=env, text=True
            )
            self.assertEqual(failed.returncode, 1)
            self.assertEqual(status.strip(), "live")
            trace = calls.read_text()
            self.assertIn("kill-window -t kiosk:next-", trace)
            self.assertNotIn("select-window", trace)
            self.assertNotIn("set-environment", trace)


if __name__ == "__main__":
    unittest.main()
