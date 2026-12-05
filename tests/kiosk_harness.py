"""Local tmux bench with a private socket and doubles for host services."""

from collections import deque
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import termios
from threading import Thread
from time import monotonic, sleep

from scenarios import DATA, health_responses


@contextmanager
def kiosk(root):
    tmux = shutil.which("tmux")
    if tmux is None:
        raise RuntimeError("tmux est requis pour le banc Kiosk")
    with TemporaryDirectory(prefix="kiosk-smoke-") as directory:
        bench = KioskBench(root, Path(directory), tmux)
        try:
            yield bench
        finally:
            bench.run([bench.bin / "tmux", "kill-server"], check=False)


class KioskBench:
    def __init__(self, root, sandbox, tmux):
        self.root = sandbox / "code"
        self.bin = sandbox / "bin"
        self.home = sandbox / "home"
        for path in (self.root, self.bin, self.home):
            path.mkdir()

        # only the scripts a delivery may contain are exposed to the server
        names = [line.split("  ", 1)[1] for line in (DATA / "source.sha256").read_text().splitlines()]
        names.append("kiosk-env.sh")  # configuration loader added after the manifest was frozen
        for filename in names:
            source = root / filename
            if source.is_file():
                shutil.copyfile(source, self.root / filename)
                (self.root / filename).chmod(source.stat().st_mode | 0o200)
        controller = self.root / "kioskctl"
        controller.write_text(controller.read_text().replace("/tmp/kiosk-", f"{sandbox}/kiosk-"))

        # the runtime gets neither the host HOME nor its tmux configuration
        log_root = sandbox / "logs"
        (log_root / "demo").mkdir(parents=True)
        (log_root / "demo/app.log").write_text("journal fictif\n")
        self.env = {
            "PATH": os.pathsep.join((str(self.bin), str(Path(sys.executable).parent), os.defpath)),
            "HOME": str(self.home),
            "SHELL": "/bin/sh",
            "TERM": "xterm-256color",
            "LANG": "C.UTF-8",
            "TZ": "UTC",
            "PYTHONHASHSEED": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
            "REAL_TMUX": tmux,
            "TMUX_SOCKET": str(sandbox / "tmux.sock"),
            "OPTIONAL_FLAG": str(sandbox / "optional"),
            "KIOSK_HOST": "kiosk.example.lan",
            "KIOSK_DOCKER_HOST": "docker.example.lan",
            "KIOSK_OPTIONAL_HOST": "optional.example.lan",
            "KIOSK_MAC_HOST": "mac.example.lan",
            "KIOSK_LOG_ROOT": str(log_root),
            "KIOSK_LOG_POLL_SECONDS": "0.05",
            "KIOSK_OMPHALOS_URL": "http://omphalos.invalid",
            "TERMINAL_TRACE": str(sandbox / "terminal"),
        }
        self.script(self.bin / "tmux", 'exec "$REAL_TMUX" -f /dev/null -S "$TMUX_SOCKET" "$@"')
        self.script(self.bin / "ctop", 'printf "ctop local\\n"\nexec sleep 300')
        self.script(self.bin / "ssh", '''
case "$*" in
    *' true') test -f "$OPTIONAL_FLAG"; exit $? ;;
    *' ctop') printf "ctop docker\\n"; exec sleep 300 ;;
    *'btop -c'*) printf "%s\\n" "$*"; exec sleep 300 ;;
esac
exit 0''')
        self.script(self.bin / "docker", '''
case "$1" in
    ps) printf "synthetic\\n" ;;
    logs) printf '"GET /health HTTP/1.1" 200 -\\n"GET /journal HTTP/1.1" 503 -\\n'; exec sleep 300 ;;
esac''')
        local_btop = self.home / ".local/bin/btop"
        local_btop.parent.mkdir(parents=True)
        self.script(local_btop, 'printf "btop local\\n"\nexec sleep 300')

        # fake only the two HTTP reads, with the real Textual interpreter
        _, _, snapshot, argos = list(health_responses({"profile": "incident", "variant": 0}))[-1]
        (sandbox / "responses.json").write_text(json.dumps({
            "/api/status": snapshot, "/api/argos/status": argos,
        }))
        (sandbox / "sitecustomize.py").write_text('''
import io
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlparse

responses = json.loads(Path(__file__).with_name("responses.json").read_text())
urllib.request.urlopen = lambda url, **kwargs: io.BytesIO(json.dumps(responses[urlparse(url).path]).encode())
''')
        python = self.home / ".local/share/kiosk/health-venv/bin/python"
        python.parent.mkdir(parents=True)
        self.script(python, f'export PYTHONPATH="{sandbox}"\nexec "{sys.executable}" "$@"')

    def script(self, path, body):
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o700)

    def run(self, command, check=True):
        return subprocess.run(
            command, env=self.env, text=True, capture_output=True, check=check, timeout=10,
        )

    def tmux(self, *args):
        return self.run([self.bin / "tmux", *args]).stdout.strip()

    def ctl(self, *args, check=True):
        return self.run([self.root / "kioskctl", *args], check)

    def wait_for(self, condition):
        deadline = monotonic() + 6
        while monotonic() < deadline:
            result = condition()
            if result:
                return result
            sleep(0.025)
        raise AssertionError("The isolated tmux server did not reach the expected state")

    def capture(self, target, marker):
        def includes_marker():
            output = self.tmux("capture-pane", "-p", "-t", target)
            return output if marker in output else None

        return self.wait_for(includes_marker)

    @contextmanager
    def client(self, launcher="kiosk-terminal.sh", *args):
        master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 113, 128, 0, 0))
        try:
            with subprocess.Popen(
                [self.root / launcher, *args], stdin=slave, stdout=slave, stderr=slave, env=self.env,
            ) as client:
                os.close(slave)
                slave = None

                output = deque(maxlen=8)

                def drain():
                    try:
                        while chunk := os.read(master, 8192):
                            output.append(chunk)
                    except OSError:
                        pass

                reader = Thread(target=drain, daemon=True)
                reader.start()
                try:
                    clients = [self.bin / "tmux", "list-clients", "-t", "kiosk", "-F", "#{client_tty}"]
                    def attached():
                        if client.poll() is not None:
                            reader.join(timeout=0.1)
                            log = b"".join(output).decode(errors="replace").strip()
                            raise AssertionError(f"The launcher exited ({client.returncode}): {log}")

                        return self.run(clients, check=False).stdout.strip()

                    self.wait_for(attached)
                    yield client
                finally:
                    client.terminate()
                    try:
                        client.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        client.kill()
                    reader.join(timeout=1)
        finally:
            if slave is not None:
                os.close(slave)
            os.close(master)
