"""Time a local set, alternating the frozen runtime and the current runtime."""

import asyncio
from contextlib import ExitStack
import json
import math
from importlib.metadata import version
import platform
import shutil
from statistics import median, quantiles
import subprocess
import sys
from time import perf_counter

from kiosk_harness import kiosk
from prepare import verify_source
from scenarios import BASELINE, ROOT, health_scenes, load_module


PAIRS = 12
VIEWS = ("live", "resources", "logs", "health")
REFERENCE = ROOT / "lab/tnr-local/latency.json"


def environment():
    return {
        "machine": platform.node(),
        "python": sys.version,
        "textual": version("textual"),
        "tmux": subprocess.check_output([shutil.which("tmux") or "tmux", "-V"], text=True).strip(),
    }


def measurements(bench, health):
    readings = {}
    for view in VIEWS:
        started = perf_counter()
        bench.ctl("switch", view)
        readings[view] = perf_counter() - started

    # the same recovery episode at both sizes, with local responses
    unit = {"profile": "recovery", "variant": 0}
    started = perf_counter()
    for _ in range(20):
        asyncio.run(health_scenes(health, unit))
    readings["health-render"] = (perf_counter() - started) / 20

    return readings


def paired(left, right):
    verify_source(left)
    with ExitStack() as stack:
        sides = []
        for root in (left, right):
            bench = stack.enter_context(kiosk(root))
            bench.tmux("new-session", "-d", "-s", "kiosk", "-n", "bootstrap", "-x", "128", "-y", "113",
                       "exec sleep 300")
            bench.tmux("set-option", "-t", "kiosk", "status", "off")
            health = load_module(root, "kiosk-status")
            measurements(bench, health)
            sides.append((bench, health))

        rows = []
        for index in range(PAIRS):
            order = (0, 1) if index % 2 == 0 else (1, 0)
            result = {}
            for side in order:
                result[side] = measurements(*sides[side])
            rows.append((result[0], result[1]))

    summary = {}
    for metric in rows[0][0]:
        deltas = [candidate[metric] / baseline[metric] - 1 for baseline, candidate in rows]
        summary[metric] = {
            "baseline": median(baseline[metric] for baseline, _ in rows),
            "candidate": median(candidate[metric] for _, candidate in rows),
            "delta": median(deltas),
            "noise": quantiles([abs(value) for value in deltas], n=10, method="inclusive")[-1],
        }

    return summary


def calibrate():
    measured = paired(BASELINE, BASELINE)
    for entry in measured.values():
        # p90 of noise-only deltas, rounded up to the next point plus one point of margin
        entry["tolerance"] = (math.ceil(100 * entry["noise"]) + 1) / 100
    REFERENCE.write_text(json.dumps({"env": environment(), "paths": measured}, indent=2) + "\n")
    print(REFERENCE.read_text(), end="")


def compare():
    reference = json.loads(REFERENCE.read_text())
    if reference["env"] != environment():
        raise AssertionError("Latency reference created on another machine or with another runtime")
    paths = reference["paths"]
    measured = paired(BASELINE, ROOT)
    for metric, reading in measured.items():
        tolerance = paths[metric]["tolerance"]
        historic = reading["candidate"] / paths[metric]["candidate"] - 1
        print(f"{metric}: {reading['baseline'] * 1000:.2f} → {reading['candidate'] * 1000:.2f} ms, "
              f"alternating {reading['delta']:+.1%}, machine {historic:+.1%}, tolerance {tolerance:.0%}", flush=True)
    exceeded = {key for key in measured if measured[key]["delta"] > paths[key]["tolerance"]}
    if exceeded:
        confirmed = paired(BASELINE, ROOT)
        for key in sorted(exceeded):
            print(f"{key}: confirmation run {confirmed[key]['delta']:+.1%}", flush=True)
        exceeded = {key for key in exceeded if confirmed[key]["delta"] > paths[key]["tolerance"]}
    if exceeded:
        raise AssertionError(f"Confirmed regression: {', '.join(sorted(exceeded))}")


if __name__ == "__main__":
    calibrate()
