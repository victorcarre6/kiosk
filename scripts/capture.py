"""Render SVG captures of the four views on synthetic data into docs/screenshots/."""

import asyncio
import io
from pathlib import Path
from unittest.mock import patch

from rich.console import Console
from rich.style import Style
from rich.text import Text

from kiosk_harness import kiosk
from scenarios import ROOT, ImmediateExecutor, health_responses, load_module


OUTPUT = ROOT / "docs/screenshots"
BASE = "http://omphalos.invalid"
HEALTH_SIZES = ((128, 113), (80, 24))
# one profile per variant gives a varied, reproducible history
HEALTH_STORY = ("nominal", "burst", "recovery", "incident")

CTOP = r'''printf "%s\n" "ctop - ${1:-local} containers (synthetic)" \
  "NAME            CID           CPU     MEM      NET RX/TX" \
  "web             1f2e3d4c5b6a  2.1%   84M      12K / 3K" \
  "api             6a5b4c3d2e1f  0.7%   121M     4K / 9K" \
  "worker          0a1b2c3d4e5f  12.4%  256M     1K / 1K"
exec sleep 300'''
SSH = r'''case "$*" in
    *' true') test -f "$OPTIONAL_FLAG"; exit $? ;;
    *' ctop') exec "$(dirname "$0")/ctop" remote ;;
    *'bash -s --'*) case "$*" in *optional*) export LOG_DELAY=0.6 ;; *) export LOG_DELAY=0.3 ;; esac
        while [ "$1" != "--" ]; do shift; done; shift; exec bash -s -- "$@" ;;
    *'btop -c'*) for word in "$@"; do case "$word" in *.example.lan) host=$word ;; esac; done
        printf "%s\n" "btop - $host (synthetic)" "cpu  ####......  38%" "mem  ######....  61%" \
            "net  rx 1.2 MiB/s  tx 0.3 MiB/s"
        exec sleep 300 ;;
esac
exit 0'''
BTOP = r'''printf "%s\n" "btop - local host (synthetic)" "cpu  ##........  17%" "mem  ####......  42%"
exec sleep 300'''
DOCKER = r'''case "$1" in
    ps) printf "web\n" ;;
    logs) sleep "${LOG_DELAY:-0}"; printf '%s\n' '"GET /health HTTP/1.1" 200 -' '"GET /orders/42 HTTP/1.1" 200 812' \
        '"POST /orders HTTP/1.1" 201 64' '"GET /journal HTTP/1.1" 503 -'; exec sleep 300 ;;
esac'''
LOGS = {
    "shop/api.log": "order 42 accepted\norder 43 rejected: payment declined\n",
    "shop/worker.log": "invoice batch 7 sent (12 documents)\n",
    "backup/nightly.log": "snapshot 2026-01-01 completed in 4 min\n",
}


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


def window_svg(bench, title):
    """Compose the panes of the active tmux window on a grid, borders included."""

    console = Console(record=True, file=io.StringIO(), width=200, color_system="truecolor")
    size = bench.tmux("display-message", "-p", "-t", "kiosk", "#{window_width} #{window_height}")
    width, height = map(int, size.split())
    grid = [[None] * width for _ in range(height)]

    # one cell per character, with its ANSI style
    panes = bench.tmux("list-panes", "-t", "kiosk", "-F",
                       "#{pane_id} #{pane_left} #{pane_top} #{pane_width} #{pane_height}")
    for pane in panes.splitlines():
        pane_id, *geometry = pane.split()
        left, top, pane_width, pane_height = map(int, geometry)
        lines = bench.tmux("capture-pane", "-p", "-e", "-t", pane_id).split("\n")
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


def ready(bench, marker, count):
    """True when every pane shows text and the marker appears count times."""

    panes = bench.tmux("list-panes", "-t", "kiosk", "-F", "#{pane_id}").splitlines()
    screens = [bench.tmux("capture-pane", "-p", "-t", pane) for pane in panes]

    found = sum(screen.count(marker) for screen in screens)

    return all(screen.strip() for screen in screens) and found >= count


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

    # tmux views: isolated bench, doubles and synthetic logs
    with kiosk(ROOT) as bench:
        bench.script(bench.bin / "ctop", CTOP)
        bench.script(bench.bin / "ssh", SSH)
        bench.script(bench.home / ".local/bin/btop", BTOP)
        bench.script(bench.bin / "docker", DOCKER)
        log_root = Path(bench.env["KIOSK_LOG_ROOT"])
        for name, content in LOGS.items():
            (log_root / name).parent.mkdir(parents=True, exist_ok=True)
            (log_root / name).write_text(content)
        Path(bench.env["OPTIONAL_FLAG"]).touch()

        # one stream per host, staggered for a stable log order
        markers = {"live": ("/journal", 3), "resources": ("btop - local host", 1), "logs": ("nightly.log", 1)}
        with bench.client():
            for view, (marker, count) in markers.items():
                bench.ctl("switch", view)
                bench.wait_for(lambda: ready(bench, marker, count))
                write(f"{view}-dark.svg", window_svg(bench, f"Kiosk - {view}"))


if __name__ == "__main__":
    main()
