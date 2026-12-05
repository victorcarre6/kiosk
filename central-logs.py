"""Show the active Kiosk logs, including those created after start."""

from dataclasses import dataclass
import os
from pathlib import Path
from queue import Empty, Queue
import stat
import sys
from threading import Thread
import time


READ_SIZE = 256 * 1024
STALL_SECONDS = 5


@dataclass
class Source:
    stream: object
    identity: tuple
    marker: bytes = b""

    def read(self, history=False):
        """Print complete lines and resume after truncation."""
        position = self.stream.tell()
        self.stream.seek(max(0, position - len(self.marker)))
        if self.stream.read(len(self.marker)) != self.marker:
            position = 0
        self.stream.seek(position)
        if history:
            end = self.stream.seek(0, os.SEEK_END)
            self.stream.seek(max(0, end - READ_SIZE))
            if end > READ_SIZE:
                self.stream.readline()

        position = self.stream.tell()
        block = self.stream.read(READ_SIZE)
        last_newline = block.rfind(b"\n")
        if last_newline < 0:
            # an oversized line must not block this file
            self.stream.seek(position)
            if len(block) == READ_SIZE:
                self.stream.seek(position + len(block))
                self.marker = block[-64:]
            return []
        consumed = block[: last_newline + 1]
        self.stream.seek(position + len(consumed))
        self.marker = consumed[-64:]
        lines = consumed.split(b"\n")[:-1]

        return lines[-20:] if history else lines


def files(root):
    """Locate the regular project logs, including the old flat paths."""
    if os.environ.get("KIOSK_LOG_REQUIRE_MOUNT") == "1":
        mounts = {
            entry[1]
            for entry in map(str.split, Path("/proc/mounts").read_text().splitlines())
            if entry[2] != "autofs"
        }
        if not {str(root), str(root.parent)} & mounts:
            raise OSError("partage non monté")

    def fail(error):
        raise error

    for directory, subdirs, names in os.walk(root, onerror=fail):
        subdirs[:] = sorted(name for name in subdirs if not name.startswith("."))
        if Path(directory) == root:
            continue
        for name in sorted(names):
            if name.startswith(".") or not name.endswith(".log"):
                continue
            path = Path(directory) / name
            try:
                if stat.S_ISREG(path.lstat().st_mode):
                    yield path
            except FileNotFoundError:
                continue


def emit_lines(root, path, lines, events):
    tag = path.relative_to(root)
    for raw in lines:
        line = raw.decode("utf-8", errors="replace").expandtabs(4)
        clean_line = "".join(char for char in line if char.isprintable())
        events.put(("line", f"[{tag}] {clean_line}"))


def follow(root, interval, events):
    """Follow new files and reopen the path after rotation."""
    sources = {}
    first_scan = True
    while True:
        try:
            paths = list(files(root))
        except OSError:
            status = f"Partage de logs indisponible ({root})"
        else:
            status = (
                "Journaux disponibles." if paths else f"Aucun journal actif ({root})"
            )
            for path in sources.keys() - set(paths):
                sources.pop(path).stream.close()
            for path in paths:
                stream = None
                try:
                    stream = path.open("rb")
                    info = os.fstat(stream.fileno())
                    identity = (info.st_dev, info.st_ino)
                    current = sources.get(path)
                    if current is None or current.identity != identity:
                        if current is not None:
                            # finish reading the rotated inode before the new file
                            emit_lines(root, path, current.read(), events)
                            current.stream.close()
                        current = Source(stream, identity)
                        sources[path] = current
                        stream = None
                    emit_lines(root, path, current.read(history=first_scan), events)
                except OSError:
                    status = f"Lecture incomplète des journaux ({root})"
                finally:
                    if stream is not None:
                        stream.close()
            first_scan = False

        events.put(("status", status))
        time.sleep(interval)


def main():
    if not os.environ.get("KIOSK_LOG_ROOT"):
        sys.exit("KIOSK_LOG_ROOT is required: copy .env.example to .env")
    root = Path(os.environ["KIOSK_LOG_ROOT"])
    interval = float(os.environ.get("KIOSK_LOG_POLL_SECONDS", "1"))
    # a read stuck on a hard NFS mount does not hold the display
    events = Queue(maxsize=256)
    Thread(target=follow, args=(root, interval, events), daemon=True).start()
    previous_status = None
    while True:
        try:
            kind, message = events.get(timeout=max(STALL_SECONDS, 3 * interval))
        except Empty:
            kind = "status"
            message = f"Partage de logs indisponible ({root}, lecture sans réponse)"
        if kind == "line":
            print(message, flush=True)
        elif message != previous_status:
            print(message, flush=True)
            previous_status = message


if __name__ == "__main__":
    main()
