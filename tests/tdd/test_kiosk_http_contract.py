import json
import subprocess
import unittest
from unittest.mock import call, patch

from scenarios import ROOT, http_request, load_module


CONTROL = load_module(ROOT, "kiosk-control")


class HTTPContractTest(unittest.TestCase):
    def test_status_and_each_view_are_returned_as_json(self):
        for method, path, argument in (
            ("GET", "/status", ["status"]),
            *(("POST", "/view", ["switch", view]) for view in ("live", "resources", "logs", "health")),
        ):
            with self.subTest(method=method, argument=argument):
                expected_view = argument[-1] if method == "POST" else "live"
                body = json.dumps({"view": expected_view}).encode() if method == "POST" else b""
                response = http_request(
                    CONTROL, method, path, body, "synthetic-token", lambda args: expected_view,
                )
                code, payload, headers, calls = response
                self.assertEqual((code, payload, calls), (200, {"view": expected_view}, [call(argument)]))
                self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertEqual(int(headers["Content-Length"]), len(json.dumps(payload).encode()))

    def test_rejected_requests_never_call_kioskctl(self):
        body = b'{"view":"health"}'
        for method, path, data, token, headers, expected in (
            ("GET", "/unknown", b"", None, {}, 404),
            ("POST", "/unknown", body, None, {}, 404),
            ("GET", "/status", b"", None, {}, 401),
            ("POST", "/view", body, "wrong-token", {}, 401),
            ("POST", "/view", body, "synthetic-token", {"Content-Type": "text/plain"}, 415),
            ("POST", "/view", b"", "synthetic-token", {}, 400),
            ("POST", "/view", body, "synthetic-token", {"Content-Length": "abc"}, 400),
            ("POST", "/view", body, "synthetic-token", {"Content-Length": "1025"}, 400),
        ):
            with self.subTest(path=path, expected=expected, headers=headers):
                code, payload, _, calls = http_request(CONTROL, method, path, data, token, None, headers)
                self.assertEqual(code, expected)
                self.assertIn("error", payload)
                self.assertEqual(calls, [])

    def test_kioskctl_errors_are_exposed_as_bad_gateway(self):
        for method, path in (("GET", "/status"), ("POST", "/view")):
            for failure in (OSError("builder inaccessible"), subprocess.TimeoutExpired("kioskctl", 20)):
                with self.subTest(method=method, failure=failure):
                    code, payload, _, _ = http_request(
                        CONTROL, method, path, b'{"view":"live"}', "synthetic-token", failure,
                    )
                    self.assertEqual((code, payload), (502, {"error": str(failure)}))

    def test_service_requires_token_and_closes_the_server(self):
        with patch.object(CONTROL, "TOKEN", ""), patch.object(CONTROL, "ThreadingHTTPServer") as server:
            with self.assertRaisesRegex(SystemExit, "KIOSK_CONTROL_TOKEN is required"):
                CONTROL.main()
            server.assert_not_called()
        with (
            patch.object(CONTROL, "TOKEN", "synthetic-token"),
            patch.object(CONTROL, "HOST", "127.0.0.1"),
            patch.object(CONTROL, "PORT", 9876),
            patch.object(CONTROL, "ThreadingHTTPServer") as server,
            patch("builtins.print"),
        ):
            server.return_value.serve_forever.side_effect = KeyboardInterrupt
            CONTROL.main()
            server.assert_called_once_with(("127.0.0.1", 9876), CONTROL.Handler)
            server.return_value.server_close.assert_called_once_with()
