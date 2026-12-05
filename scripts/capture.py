"""Render SVG captures of the views into docs/screenshots/.

Health is rendered on synthetic data. With --host, Live, Resources and Logs
are captured from the running kiosk over SSH, after the replacements of
capture.local.toml (git-ignored) have been applied to the pane text.
"""

import asyncio
import io
import os
import shlex
import subprocess
import sys
import time
import tomllib
from unittest.mock import patch

from rich.console import Console
from rich.style import Style
from rich.text import Text

from scenarios import ROOT, ImmediateExecutor, health_responses, load_module


OUTPUT = ROOT / "docs/screenshots"
BASE = "http://omphalos.invalid"
HEALTH_SIZES = ((128, 113), (80, 24))
# one profile per variant gives a varied, reproducible history
HEALTH_STORY = ("nominal", "burst", "recovery", "incident")
HOST_VIEWS = ("live", "resources", "logs")
REMOTE_CTL = "~/scripts/kiosk/kioskctl"  # install directory of rsync.sh
SETTLE_SECONDS = 6  # ctop, btop and log streams draw their first screen
REPLACEMENTS = ROOT / "capture.local.toml"


async def health_svg(width, height):
    """Render the Health view in Textual after a frozen synthetic history."""

    module = load_module(ROOT, "kiosk-status")
    monitor = module.Monitor(BASE)
    app = module.HealthApp(monitor)

    # probe history, clock frozen at each collection
    with ImmediateExecutor() as executor:
        for variant, profile in enumerate(HEALTH_STORY):
            for _, now, snapshot, argos in health_responses({"profile": profile, "variant": variant}):
                replies = {BASE + "/api/status": snapshot, BASE + "/api/argos/status": argos}
                with (
                    patch.object(module, "fetch", replies.__getitem__),
                    patch.object(module, "time", return_value=now),
                    patch.object(module, "monotonic", return_value=now),
                ):
                    await monitor.poll(executor)

    # render without background collection
    with (
        patch.object(app, "follow"),
        patch.object(module, "time", return_value=now),
        patch.object(module, "monotonic", return_value=now),
    ):
        async with app.run_test(size=(width, height)) as pilot:
            app.draw_dashboard()
            await pilot.pause()
            svg = app.export_screenshot(title=f"Kiosk - health {width}x{height}")

    return svg


def window_svg(tmux, title):
    """Compose the panes of the active tmux window on a grid, borders included."""

    console = Console(record=True, file=io.StringIO(), width=200, color_system="truecolor")
    size = tmux("display-message", "-p", "-t", "kiosk", "#{window_width} #{window_height}")
    width, height = map(int, size.split())
    grid = [[None] * width for _ in range(height)]

    # one cell per character, with its ANSI style
    panes = tmux("list-panes", "-t", "kiosk", "-F",
                       "#{pane_id} #{pane_left} #{pane_top} #{pane_width} #{pane_height}")
    for pane in panes.splitlines():
        pane_id, *geometry = pane.split()
        left, top, pane_width, pane_height = map(int, geometry)
        lines = tmux("capture-pane", "-p", "-e", "-t", pane_id).split("\n")
        lines += [""] * (pane_height - len(lines))  # tmux omits trailing empty lines
        for row, line in enumerate(lines[:pane_height]):
            text = Text.from_ansi(line)
            for column in range(min(len(text.plain), pane_width)):
                style = text.get_style_at_offset(console, column)
                grid[top + row][left + column] = (text.plain[column], style)
            for column in range(len(text.plain), pane_width):
                grid[top + row][left + column] = (" ", Style())

    # free cells are tmux borders
    border = Style(color="bright_black")
    for y in range(height):
        for x in range(width):
            if grid[y][x] is None:
                vertical = 0 < x < width - 1 and grid[y][x - 1] is not None and grid[y][x + 1] is not None
                grid[y][x] = ("│" if vertical else "─", border)

    # one run per style, for a compact SVG
    rows = []
    for cells in grid:
        row = Text(no_wrap=True)
        run, run_style = "", cells[0][1]
        for char, style in cells:
            if style != run_style:
                row.append(run, run_style)
                run, run_style = "", style
            run += char
        row.append(run, run_style)
        rows.append(row)

    console.width = width
    for row in rows:
        console.print(row)

    return console.export_svg(title=title)


def load_replacements():
    """Read the same-length text replacements that anonymize the host captures."""

    if not REPLACEMENTS.exists():
        sys.exit(f"{REPLACEMENTS.name} is missing: list the replacements under [replace]")
    table = tomllib.loads(REPLACEMENTS.read_text())["replace"]

    # same length keeps ctop columns and btop boxes aligned
    uneven = [old for old, new in table.items() if len(old) != len(new)]
    if uneven:
        sys.exit(f"replacements must keep the length: {', '.join(uneven)}")

    return table


def remote_tmux(host, table):
    """Run tmux on the kiosk host and anonymize what it prints."""

    def tmux(*args):
        command = shlex.join(["tmux", *args])
        output = subprocess.run(["ssh", "-T", host, command], capture_output=True, text=True, check=True).stdout
        for old, new in table.items():
            output = output.replace(old, new)

        return output.strip()

    return tmux


def capture_host(host):
    """Capture the tmux views of the running kiosk, then restore the view on screen."""

    table = load_replacements()
    tmux = remote_tmux(host, table)

    def ctl(*args):
        command = f"{REMOTE_CTL} {shlex.join(args)}"
        return subprocess.run(["ssh", "-T", host, command], capture_output=True, text=True, check=True).stdout.strip()

    shown = ctl("status")

    # one view at a time, the screen ends on the view shown before
    try:
        for view in HOST_VIEWS:
            ctl("switch", view)
            time.sleep(SETTLE_SECONDS)
            write(f"{view}-dark.svg", window_svg(tmux, f"Kiosk - {view}"))
    finally:
        if shown in HOST_VIEWS + ("health",):
            ctl("switch", shown)


def write(name, svg):
    path = OUTPUT / name
    path.write_text(svg)

    # logging
    log_content = f"{path.relative_to(ROOT)} ({len(svg)} bytes)"
    print(log_content)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)

    # health: Textual SVG export at both reference sizes
    for (width, height), name in zip(HEALTH_SIZES, ("health", "health-compact")):
        write(f"{name}-dark.svg", asyncio.run(health_svg(width, height)))

    # tmux views: real captures from the kiosk host, anonymized
    if "--host" in sys.argv[1:]:
        capture_host(os.environ.get("KIOSK_HOST") or sys.exit("KIOSK_HOST is not set: copy .env.example to .env"))

if __name__ == "__main__":
    main()
