"""Reproducible Kiosk scenarios, independent of real installations."""

import asyncio
from concurrent.futures import Executor, Future
from email.message import Message
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch


DATA = Path(__file__).resolve().parent
ROOT = DATA.parents[1]
BASELINE = ROOT / "lab/tnr-local/baseline"
SIZES = ((128, 113), (80, 24))
SERVICE_PROFILES = ("nominal", "incident", "burst", "recovery")


def load_module(root, filename):
    spec = importlib.util.spec_from_file_location(filename, root / (filename + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    return module


def full_game():
    # a unit carries its inputs and its oracle, with no external collection
    units = []
    for index in range(6):
        view = ("live", "resources", "logs", "health")[index % 4]
        for profile in SERVICE_PROFILES:
            units.append({"id": f"{profile}-{index}", "profile": profile, "variant": index})
        units.append({
            "id": f"http-ok-{index}", "profile": "http-ok",
            "request": {"view": view}, "token": "synthetic-token", "expected": [200, {"view": view}],
        })
        units.append({
            "id": f"http-refused-{index}", "profile": "http-refused",
            "request": {"view": view}, "token": f"invalid-{index}",
            "expected": [401, {"error": "unauthorized"}],
        })
        route = ("health", "healthz", "ready", "readyz", "live", "metrics")[index]
        kept = f'"GET /{route} HTTP/1.1" 503 -'
        units.append({
            "id": f"live-{index}", "profile": "live",
            "lines": [f'"GET /{route}?probe={index} HTTP/1.1" 204 -', kept],
            "expected": [kept],
        })

    return units


def health_responses(unit):
    # each state is delivered as a batch of two synthetic responses
    profile = unit["profile"]
    variant = unit["variant"]
    start = 1733040000 + 60 * variant
    states = {
        "nominal": ("healthy", "healthy"),
        "incident": ("healthy", "down"),
        "burst": ("healthy", "burst"),
        "recovery": ("healthy", "lost", "repeated", "healthy"),
    }
    previous = None
    for step, state in enumerate(states[profile]):
        tick = start + step * 6
        count = 14 + variant if state == "burst" else 2
        services = [{"id": f"svc-{i:02}", "name": f"Service test {i:02}"} for i in range(count)]
        checks = []
        for index, service in enumerate(services):
            failed = state in ("down", "burst") and (index == 0 or state == "burst")
            checks.append({
                "id": service["id"], "status": "down" if failed else "healthy",
                "status_code": 503 if failed else 200, "latency_ms": 28 + index + variant,
                "checked_at": tick,
            })
        snapshot = {
            "services": services, "checks": checks,
            "machines": [{"id": "node", "name": "Nœud fictif", "status": "online",
                          "checked_at": tick, "latency_ms": 11 + variant}],
            "freshness": "fresh", "generated_at": tick + 1, "checked_at": tick + 1,
        }
        if state == "lost":
            snapshot = None
        elif state == "repeated":
            snapshot = previous
        if snapshot is not None:
            previous = snapshot
        cache = {"freshness": "fresh", "generated_at": tick + 1, "checked_at": tick + 1}
        argos = {
            mode: {
                "progress": dict(cache, data={"running": False}),
                "history": dict(cache, data={"runs": [
                    {"status": "completed", "finished_at": "2024-11-30T10:00:00+00:00"},
                ]}),
            }
            for mode in ("ia", "cyber")
        }
        yield state, tick + 3, snapshot, argos


class ImmediateExecutor(Executor):
    def submit(self, fn, *args, **kwargs):
        future = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except Exception as error:
            future.set_exception(error)

        return future


async def health_scenes(module, unit):
    base = "http://omphalos.invalid"
    monitor = module.Monitor(base)
    app = module.HealthApp(monitor)
    scenes = []
    checks = []
    with ImmediateExecutor() as executor:
        for state, now, snapshot, argos in health_responses(unit):
            replies = {base + "/api/status": snapshot, base + "/api/argos/status": argos}
            with (
                patch.object(module, "fetch", replies.__getitem__),
                patch.object(module, "time", return_value=now),
                patch.object(module, "monotonic", return_value=now),
            ):
                await monitor.poll(executor)
            for width, height in SIZES:
                result = app.dashboard(now, width, height)
                scenes.append([
                    result.plain, str(result.style),
                    [(span.start, span.end, str(span.style)) for span in result.spans],
                ])
                checks.extend(label in result.plain for label in ("Argos IA", "Argos Cyber"))
                if state in ("lost", "repeated"):
                    checks.append("Dernier état connu" in result.plain)
                elif state in ("down", "burst"):
                    checks.append("HTTP 503" in result.plain)
                else:
                    checks.append("Santé  /  Nominal" in result.plain)

    return scenes, checks


def http_request(module, method, path, body, token, command, headers=None):
    # the real handler writes its status, headers and body to local streams
    handler = module.Handler.__new__(module.Handler)
    handler.path = path
    handler.headers = Message()
    defaults = {"Content-Type": "application/json", "Content-Length": str(len(body))}
    if token is not None:
        defaults["Authorization"] = f"Bearer {token}"
    defaults.update(headers or {})
    for name, value in defaults.items():
        handler.headers[name] = value
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    response_headers = {}
    with (
        patch.object(module, "TOKEN", "synthetic-token"),
        patch.object(module, "run_kioskctl", side_effect=command) as run,
        patch.object(handler, "send_response") as status,
        patch.object(handler, "send_header", side_effect=response_headers.__setitem__),
        patch.object(handler, "end_headers"),
    ):
        getattr(handler, "do_" + method)()

    return status.call_args.args[0], json.loads(handler.wfile.getvalue()), response_headers, run.call_args_list


def live_lines(root, lines):
    with TemporaryDirectory(prefix="kiosk-live-") as directory:
        folder = Path(directory)
        shutil.copy2(root / "live-logs.sh", folder)
        source = folder / "all-logs.sh"
        source.write_text("#!/bin/sh\ncat <<'FIXTURE'\n" + "\n".join(lines) + "\nFIXTURE\n")
        source.chmod(0o700)
        result = subprocess.run(
            [folder / "live-logs.sh"], capture_output=True, text=True, check=True, timeout=5,
        )

    return result.stdout.splitlines()


def observe(root, units):
    health = load_module(root, "kiosk-status")
    control = load_module(root, "kiosk-control")
    for unit in units:
        profile = unit["profile"]
        metrics = {}
        if profile in SERVICE_PROFILES:
            output, checks = asyncio.run(health_scenes(health, unit))
            last_frames = output[-len(SIZES):]
            metrics["last_nonempty_lines"] = sum(
                bool(line.strip()) for frame in last_frames for line in frame[0].splitlines()
            )
        elif profile.startswith("http-"):
            body = json.dumps(unit["request"]).encode()
            code, response, headers, calls = http_request(
                control, "POST", "/view", body, unit["token"], lambda args: args[1],
            )
            output = [code, response, headers, [call.args[0] for call in calls]]
            checks = [[code, response] == unit["expected"]]
        else:
            output = live_lines(root, unit["lines"])
            checks = [output == unit["expected"]]
        metrics["contract_score"] = sum(checks) / len(checks)
        payload = json.dumps(output, ensure_ascii=False, sort_keys=True).encode()
        yield unit["id"], {"sha256": hashlib.sha256(payload).hexdigest(), "metrics": metrics}
