"""Local configuration read from .env, with a clear error when it is missing."""

from ipaddress import ip_address, ip_network
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from urllib.parse import urlparse

from scenarios import ROOT


HOST_VARIABLES = ("KIOSK_HOST", "KIOSK_DOCKER_HOST", "KIOSK_OPTIONAL_HOST", "KIOSK_MAC_HOST")
MISSING = "copy .env.example to .env"


def isolated_env(**values):
    """Environment without any Kiosk configuration, neither from the shell nor from the local .env."""

    env = {key: value for key, value in os.environ.items() if not key.startswith("KIOSK_")}
    env["KIOSK_ENV_FILE"] = "/nonexistent/.env"
    env.update(values)

    return env


def run(command, env):
    return subprocess.run(command, env=env, capture_output=True, text=True, timeout=10)


class EnvFileTest(unittest.TestCase):
    def test_env_file_is_loaded_and_exported(self):
        with TemporaryDirectory() as folder:
            env_file = Path(folder) / ".env"
            env_file.write_text("# local values\nKIOSK_HOST=kiosk.example.lan\nKIOSK_DOCKER_HOST=docker.example.lan\n")
            script = f'. "{ROOT}/kiosk-env.sh"; bash -c \'printf "%s %s\\n" "$KIOSK_HOST" "$KIOSK_DOCKER_HOST"\''
            result = run(["bash", "-c", script], isolated_env(KIOSK_ENV_FILE=str(env_file)))

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "kiosk.example.lan docker.example.lan\n")

    def test_default_env_file_sits_next_to_the_scripts(self):
        env = isolated_env()
        del env["KIOSK_ENV_FILE"]
        result = run(["bash", "-c", f'. "{ROOT}/kiosk-env.sh"; printf "%s\\n" "$KIOSK_ENV_FILE"'], env)

        self.assertEqual(result.stdout.strip(), f"{ROOT}/.env")

    def test_example_defines_every_setting_with_public_values(self):
        lines = (ROOT / ".env.example").read_text().splitlines()
        settings = dict(line.split("=", 1) for line in lines if re.match(r"^KIOSK_\w+=", line))

        for name in HOST_VARIABLES:
            with self.subTest(name=name):
                self.assertTrue(settings[name].endswith(".example.lan"), settings[name])
        url = urlparse(settings["KIOSK_OMPHALOS_URL"])
        self.assertIn(ip_address(url.hostname), ip_network("192.0.2.0/24"))
        self.assertIn("KIOSK_LOG_ROOT", settings)
        self.assertIn("KIOSK_LOG_REQUIRE_MOUNT", settings)


class MissingSettingTest(unittest.TestCase):
    def test_shell_scripts_name_the_missing_setting_before_acting(self):
        cases = {
            "kiosk-live.sh": "KIOSK_DOCKER_HOST",
            "kiosk-resources.sh": "KIOSK_DOCKER_HOST",
            "all-logs.sh": "KIOSK_HOST",
            "deploy-btop-config.sh": "KIOSK_DOCKER_HOST",
            "kiosk-terminal-mode": "KIOSK_DOCKER_HOST",
            "rsync.sh": "KIOSK_HOST",
        }
        with TemporaryDirectory() as folder:
            trace = Path(folder) / "called"
            for command in ("tmux", "ssh", "scp", "rsync", "install"):
                stub = Path(folder) / command
                stub.write_text(f'#!/bin/sh\necho {command} >> "{trace}"\n')
                stub.chmod(0o700)
            env = isolated_env(PATH=f"{folder}:{os.environ['PATH']}", KIOSK_WINDOW="candidate")
            for script, setting in cases.items():
                with self.subTest(script=script):
                    result = run(["bash", str(ROOT / script), "wayland"], env)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(setting, result.stderr)
                    self.assertIn(MISSING, result.stderr)
                    self.assertFalse(trace.exists(), trace.read_text() if trace.exists() else "")

    def test_python_entry_points_name_the_missing_setting(self):
        cases = {"central-logs.py": "KIOSK_LOG_ROOT", "kiosk-status.py": "KIOSK_OMPHALOS_URL"}
        for script, setting in cases.items():
            with self.subTest(script=script):
                result = run([sys.executable, str(ROOT / script)], isolated_env())
                self.assertEqual(result.returncode, 1)
                self.assertIn(setting, result.stderr)
                self.assertIn(MISSING, result.stderr)

    def test_log_share_must_be_mounted_when_required(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "logs"
            (root / "demo").mkdir(parents=True)
            (root / "demo/app.log").write_text("ligne locale\n")
            output = Path(folder) / "screen.txt"
            env = isolated_env(KIOSK_LOG_ROOT=str(root), KIOSK_LOG_POLL_SECONDS="0.04", KIOSK_LOG_REQUIRE_MOUNT="1")
            with output.open("wb") as display:
                process = subprocess.Popen(["bash", str(ROOT / "central-logs.sh")], env=env, stdout=display)
                try:
                    deadline = time.monotonic() + 4
                    while "Partage de logs indisponible" not in output.read_text() and time.monotonic() < deadline:
                        time.sleep(0.03)
                finally:
                    process.terminate()
                    process.wait(timeout=4)

            self.assertIn(f"Partage de logs indisponible ({root})", output.read_text())
            self.assertNotIn("ligne locale", output.read_text())
