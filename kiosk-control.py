#!/usr/bin/env python3
import hmac
import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


VIEWS = {"live", "health", "resources", "logs"}
ROOT = Path(__file__).resolve().parent
KIOSKCTL = os.environ.get("KIOSK_CONTROL_COMMAND", str(ROOT / "kioskctl"))
HOST = os.environ.get("KIOSK_CONTROL_HOST", "0.0.0.0")
PORT = int(os.environ.get("KIOSK_CONTROL_PORT", "8765"))
TOKEN = os.environ.get("KIOSK_CONTROL_TOKEN", "")
MAX_REQUEST_BYTES = 1024


def run_kioskctl(arguments):
    command = [KIOSKCTL, *arguments]
    result = subprocess.run(
        command,
        capture_output=True,
        check=True,
        text=True,
        timeout=20,
    )

    return result.stdout.strip()


class Handler(BaseHTTPRequestHandler):
    def _json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        expected = f"Bearer {TOKEN}"
        provided = self.headers.get("Authorization", "")

        return bool(TOKEN) and hmac.compare_digest(provided, expected)

    def _require_authorization(self):
        if self._authorized():
            return True

        self._json({"error": "unauthorized"}, status=401)

        return False

    def do_GET(self):
        if self.path != "/status":
            self._json({"error": "not found"}, status=404)
            return
        if not self._require_authorization():
            return

        try:
            view = run_kioskctl(["status"])
        except (subprocess.SubprocessError, OSError) as exc:
            self._json({"error": str(exc)}, status=502)
            return

        self._json({"view": view})

    def do_POST(self):
        if self.path != "/view":
            self._json({"error": "not found"}, status=404)
            return
        if not self._require_authorization():
            return
        if self.headers.get_content_type() != "application/json":
            self._json({"error": "content type must be application/json"}, status=415)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_REQUEST_BYTES:
                raise ValueError("invalid content length")
            payload = json.loads(self.rfile.read(length))
            view = payload.get("view") if isinstance(payload, dict) else None
        except (ValueError, json.JSONDecodeError):
            self._json({"error": "invalid request"}, status=400)
            return
        if not isinstance(view, str) or view not in VIEWS:
            self._json({"error": "invalid view"}, status=400)
            return

        try:
            active_view = run_kioskctl(["switch", view])
        except (subprocess.SubprocessError, OSError) as exc:
            self._json({"error": str(exc)}, status=502)
            return

        self._json({"view": active_view})

    def log_message(self, message, *args):
        log_content = f"{self.address_string()} - {message % args}"
        print(log_content, flush=True)


def main():
    if not TOKEN:
        raise SystemExit("KIOSK_CONTROL_TOKEN is required")

    server = ThreadingHTTPServer((HOST, PORT), Handler)
    log_content = f"Kiosk control listening on {HOST}:{PORT}"
    print(log_content, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
