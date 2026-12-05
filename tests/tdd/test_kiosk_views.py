import asyncio
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("kiosk_status", ROOT / "kiosk-status.py")
STATUS = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = STATUS
SPEC.loader.exec_module(STATUS)


class HealthTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.monitor = STATUS.Monitor("http://omphalos/")
        self.app = STATUS.HealthApp(self.monitor)
        self.executor = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(self.executor.shutdown)
        self.responses = {
            "http://omphalos/api/status": self.snapshot(),
            ("ia", "progress"): {"running": False},
            ("cyber", "progress"): {"running": False},
        }
        history = {
            "runs": [
                {"id": 2, "status": "failed", "finished_at": "2026-11-25T10:12:00+00:00"},
                {"id": 1, "status": "completed", "finished_at": "2026-11-25T09:12:00+00:00"},
            ]
        }
        for mode in ("ia", "cyber"):
            self.responses[mode, "history"] = history

    def fetch(self, url, now):
        if url == "http://omphalos/api/status":
            return self.responses.get(url)
        self.assertEqual(url, "http://omphalos/api/argos/status")
        if url in self.responses:
            return self.responses[url]
        argos = {}
        for mode in ("ia", "cyber"):
            argos[mode] = {}
            for part in ("progress", "history"):
                payload = self.responses.get((mode, part))
                if payload is not None and "freshness" in payload:
                    argos[mode][part] = payload
                else:
                    generation = now - 1 if payload is not None else None
                    argos[mode][part] = self.cache(payload, generation, now - 1)

        return argos

    def cache(self, data, generation, checked=None, freshness=None, error=None):
        return {
            "data": data,
            "generated_at": generation,
            "checked_at": generation if checked is None else checked,
            "freshness": freshness or ("fresh" if data is not None else "unavailable"),
            "error": error,
        }

    def snapshot(self, checked=100, code=200, extra=0):
        snapshot = {
            "services": [{"id": "argos", "name": "Argos", "url": "http://argos/"}],
            "checks": [{
                "id": "argos",
                "status": "healthy" if code == 200 else "down",
                "status_code": code,
                "latency_ms": 81,
                "checked_at": checked,
            }],
            "machines": [{"id": "aster", "name": "Aster", "status": "online",
                          "checked_at": checked}],
            "generated_at": checked + 2,
            "checked_at": checked + 2,
            "freshness": "fresh",
            "error": None,
        }
        if code == 503:
            snapshot["machines"][0].update(status="offline", checked_at=checked)
        for index in range(extra):
            snapshot["checks"].insert(0, {
                "id": f"Service {index + 1}",
                "status": "degraded",
                "status_code": 401,
                "checked_at": checked,
            })

        return snapshot

    def running(self, started_at="first"):
        return {
            "running": True,
            "started_at": started_at,
            "progress": {"stage": "fetch", "label": "Collecte RSS", "percent": 62,
                         "completed": 31, "total": 50},
        }

    async def collect(self, pilot, now):
        with (
            patch.object(STATUS, "time", return_value=now),
            patch.object(STATUS, "monotonic", return_value=now),
            patch.object(STATUS, "fetch", lambda url: self.fetch(url, now)),
        ):
            await self.monitor.poll(self.executor)
            self.app.draw_dashboard()
            await pilot.pause()

        return self.screen()

    def screen(self):
        strips = self.app.screen._compositor.render_strips()
        return "\n".join(strip.text.rstrip() for strip in strips)

    async def test_nominal_and_http_503_at_target_size(self):
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                await pilot.pause()
                self.assertIn("Premiers contrôles", self.screen())
                first = await self.collect(pilot, 104)
                self.assertIn("Santé  /  Nominal", first)

                nominal = await self.collect(pilot, 105)
                self.assertIn("Santé  /  Nominal", nominal)
                self.assertIn("Aucune anomalie détectée", nominal)
                self.assertIn("Dernière réussite · 25/11", nominal)
                self.assertIn("Argos Cyber", nominal)
                self.assertIn("État / motif", nominal)
                self.assertIn("Latence", nominal)
                self.assertRegex(nominal, r"Argos\s+OK\s+5 s\s+81 ms")

                status = "http://omphalos/api/status"
                self.responses[status] = self.snapshot(checked=110, code=503)
                degraded = await self.collect(pilot, 113)
                self.assertLess(degraded.index("HTTP 503"), degraded.index("Activité Argos"))
                self.assertIn("Aster  /  SOURCE MACHINE", degraded)
                self.assertIn("Âge du dernier contrôle · 3 s", degraded)
                self.assertIn("À surveiller  ·  Argos", degraded)
                start = degraded[:degraded.index("À surveiller")].count("\n")
                end = degraded[:degraded.index("Services sains")].count("\n")
                self.assertLessEqual(end - start, 5)
                self.assertIn("Âge de l’instantané · 1 s", degraded)
                cached = await self.collect(pilot, 140)
                self.assertNotIn("observée depuis", cached)

                self.responses[status] = self.snapshot(checked=142, code=503)
                fresh = await self.collect(pilot, 145)
                self.assertIn("observée depuis 32 s", fresh)

    async def test_availability_chart_distinguishes_zero_cache_and_source_loss(self):
        status = "http://omphalos/api/status"
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                await self.collect(pilot, 104)
                repeated = await self.collect(pilot, 105)
                self.assertIn("Services sains · 1 instantané", repeated)
                self.assertIn("Sources en ligne · 1 instantané", repeated)

                snapshot = self.responses.pop(status)
                await self.collect(pilot, 110)
                lost = await self.collect(pilot, 115)
                self.assertIn("Dernier état connu", lost)
                self.responses[status] = snapshot
                await self.collect(pilot, 120)
                self.assertEqual(list(self.monitor.availability["SERVICE"]), [(102, 100), (None, None)])

                self.responses[status] = self.snapshot(checked=125, code=503)
                incident = await self.collect(pilot, 128)
                self.assertIn("Services sains · 2 instantanés", incident)
                self.assertIn("Sources en ligne · 2 instantanés", incident)
                charts = incident[:incident.index("Activité Argos")]
                self.assertIn("───   ···", charts)
                self.assertIn("···   ───", charts)
                self.assertNotIn("│", charts)
                self.assertIn("100 %", incident)
                self.assertIn("Récent", incident)
                self.assertIn("12 états", incident)
                self.assertIn("● ×", incident)
                target = self.monitor.targets[("SERVICE", "argos")]
                self.assertEqual(list(target.samples), ["OK", None, "Indisponible"])
                self.assertIn(f"{STATUS.clock_time(102)} → {STATUS.clock_time(127)}", incident)
                self.assertEqual(list(self.monitor.availability["SOURCE MACHINE"]), [(102, 100), (None, None), (127, 0)])

    async def test_status_cache_dates_and_samples_survive_stale_start_and_recovery(self):
        status = "http://omphalos/api/status"
        first = self.snapshot(code=503)
        self.responses[status] = {**first, "checked_at": 118.5, "freshness": "stale", "error": "timeout"}
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                stale = await self.collect(pilot, 120)
                self.assertIn("Dernier état connu · instantané périmé", stale)
                self.assertIn("Âge de l’instantané · 18 s", stale)
                self.assertIn("Âge du dernier contrôle · 1 s", stale)
                self.assertIn(f"Contrôle conservé · {STATUS.clock_time(100)}", stale)
                series = self.monitor.availability["SERVICE"]
                self.assertEqual(list(series), [])

                self.responses[status] = self.snapshot(checked=122)
                await self.collect(pilot, 129)
                self.responses[status] |= {"checked_at": 132.5, "freshness": "stale", "error": "timeout"}
                await self.collect(pilot, 135)
                await self.collect(pilot, 140)
                self.assertEqual(list(series), [(124, 100), (None, None)])

                self.responses[status] = self.snapshot(checked=146, code=503)
                await self.collect(pilot, 152)
                self.assertEqual(list(series), [(124, 100), (None, None), (148, 0)])
                issue = next(issue for issue in self.monitor.issues()[0] if issue.kind == "SERVICE")
                self.assertEqual(issue.checked_at, 146)
                self.assertEqual(issue.observed, 0)

    def test_target_history_uses_twelve_or_eight_cells_without_clipping_the_reason(self):
        target = STATUS.Target("Unsloth Studio", "Indisponible", "Collecteur indisponible", 100, 1000)
        target.samples.extend(["Indisponible", *["OK"] * 10, None, "Indisponible"])

        for width, slots in ((61, 12), (58, 8)):
            with self.subTest(width=width):
                rows = STATUS.overview([target], "SOURCE MACHINE", width, 14, False, True, True, 159)
                self.assertIn(f"{slots} états", rows[3].plain)
                history = "●" * (slots - 2) + " ×"
                line = " ".join(rows[4].plain.split())
                self.assertEqual(line, f"▌ Unsloth Studio Collecteur HS 59 s 1000 ms {history}")

    def test_graph_width_grows_until_window_is_full(self):
        occupied = []
        for count in (15, 16, 17, 18, 49, 50, 96):
            samples = [(100 + index, 100) for index in range(count)]
            rows = STATUS.history_chart("Services sains", samples, 59, 15, False)
            scale = next(row.plain for row in rows if "100 % ─" in row.plain or "100 % ·" in row.plain)
            occupied.append(scale.count("─"))
        self.assertEqual(occupied, [45, 48, 49, 49, 49, 49, 49])

    def test_availability_curve_connects_consecutive_points(self):
        samples = [(100, 100), (110, 25), (120, 75)]
        rows = STATUS.history_chart("Services sains", samples, 59, 15, False)
        render = "\n".join(row.plain for row in rows)
        self.assertIn("┐", render)
        self.assertIn("└", render)
        self.assertIn("┘", render)
        self.assertIn("┌", render)
        self.assertIn("│", render)
        self.assertNotIn("█", render)

    async def test_overflow_keeps_both_modes_visible(self):
        self.responses["http://omphalos/api/status"] = self.snapshot(code=503, extra=35)
        self.responses[("ia", "progress")] = self.running()
        self.responses[("cyber", "progress")] = self.running()

        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                await self.collect(pilot, 105)
                large = await self.collect(pilot, 110)
                for width, render in ((128, large), (80, None)):
                    if render is None:
                        await pilot.resize_terminal(width, 24)
                        render = await self.collect(pilot, 115)
                    with self.subTest(width=width):
                        self.assertLess(render.index("HTTP 503"), render.index("HTTP 401"))
                        count = 29 if width == 128 else 34
                        self.assertIn(f"+ {count} autres anomalies", render)
                        self.assertIn("Argos IA", render)
                        self.assertIn("Argos Cyber", render)
                        self.assertEqual(render.count("Collecte RSS"), 2)
                        self.assertEqual(render.count("62 %  ·  31/50"), 2)
                        self.assertEqual(render.count("Dernière réussite"), 2)
                        if width == 128:
                            self.assertLess(render.index("Services sains"), render.index("Activité Argos"))
                            self.assertLess(render.index("Récent"), render.index("Autres anomalies"))
                            self.assertEqual(render.count("Récent"), 2)
                            self.assertIn("Latences services", render)
                            self.assertRegex(render, r"\+ [1-9][0-9]* cibles")
                            self.assertIn(f"Contrôle · 10 s · {STATUS.clock_time(100)}", render)
                        else:
                            self.assertNotIn(f"Contrôle · 15 s · {STATUS.clock_time(100)}", render)

    async def test_sparse_incident_cards_release_unused_height(self):
        status = "http://omphalos/api/status"
        self.responses[status] = self.snapshot(code=503)
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                await self.collect(pilot, 105)
                sparse = await self.collect(pilot, 110)
                self.responses[status] = self.snapshot(checked=115, code=503, extra=35)
                crowded = await self.collect(pilot, 118)
                self.assertIn(f"Contrôle · 3 s · {STATUS.clock_time(115)} / obs. depuis 15 s", crowded)
                self.assertIn(f"Âge de l’instantané · 1 s  /  {STATUS.clock_time(117)}", crowded)
                self.responses.pop(status)
                retained = await self.collect(pilot, 121)
                self.assertIn(f"Contrôle conservé · {STATUS.clock_time(115)}", retained)

        start = sparse[:sparse.index("Autres anomalies")].count("\n")
        self.assertEqual(start, crowded[:crowded.index("Autres anomalies")].count("\n"))
        sparse_limit = sparse[:sparse.index("Latences services")].count("\n")
        crowded_limit = crowded[:crowded.index("Latences services")].count("\n")
        sparse_rows = sparse.splitlines()[start:sparse_limit]
        crowded_rows = crowded.splitlines()[start:crowded_limit]
        self.assertLess(sum("▌" in row for row in sparse_rows), 12)
        self.assertGreater(sum("▌" in row for row in crowded_rows), 20)
        self.assertIn("+ 29 autres anomalies", crowded)

    async def test_latency_uses_remaining_portrait_rows_without_replaying_cached_checks(self):
        status = "http://omphalos/api/status"
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                first = self.snapshot()
                first["machines"][0]["latency_ms"] = 0
                self.responses[status] = first
                await self.collect(pilot, 105)
                self.responses[status] = {**first, "generated_at": 109}
                await self.collect(pilot, 112)
                service = ("SERVICE", "argos")
                self.assertEqual(list(self.monitor.targets[service].latency_samples), [81])

                self.responses.pop(status)
                await self.collect(pilot, 115)
                next_snapshot = self.snapshot(checked=118, code=503)
                next_snapshot["checks"][0]["latency_ms"] = 180
                next_snapshot["machines"][0]["latency_ms"] = 20
                self.responses[status] = next_snapshot
                recovered = await self.collect(pilot, 121)
                self.assertEqual(list(self.monitor.targets[service].latency_samples), [81, None, 180])
                self.assertIn((102, 0), self.monitor.latency["SOURCE MACHINE"])
                self.assertRegex(recovered, r"Argos\s+130\.5\s+180\s+2\s+[▁-█] [▁-█]")
                self.assertIn("Médiane services", recovered)
                self.assertIn("Médiane machines", recovered)
                self.assertIn("Services mesurés · Argos", recovered)
                self.assertIn("Machines mesurées · Aster", recovered)
                self.assertIn("200 ms", recovered)
                lines = recovered.splitlines()
                content = [index for index, line in enumerate(lines) if line.strip(" ▌")]
                self.assertGreaterEqual(content[-1], 109)

                await pilot.resize_terminal(80, 24)
                compact = await self.collect(pilot, 125)
                self.assertIn("Argos Cyber", compact)
                self.assertNotIn("Latences services", compact)

    async def test_portrait_details_show_producer_metrics_and_known_argos_history(self):
        status = "http://omphalos/api/status"
        history = ("ia", "history")
        snapshot = self.snapshot()
        snapshot["machines"][0]["metrics"] = {
            "cpu": {"logical_cores": 8, "usage_percent": 37.5, "load_1m": 0.12, "temperature_c": 54},
            "memory": {"total_bytes": 64 * 2**30, "used_bytes": 48 * 2**30},
            "filesystems": [
                {"mountpoint": "/", "usage_percent": 17},
                {"mountpoint": "/data", "usage_percent": 91.5},
            ],
        }
        snapshot["machines"].extend([
            {"id": "empty", "metrics": {"filesystems": [{"mountpoint": "/empty", "usage_percent": 0}],
                                        "memory": {"total_bytes": 0, "used_bytes": 0}}},
            {"id": "unknown", "metrics": {"filesystems": [{"mountpoint": "/unknown"}],
                                          "memory": {"total_bytes": 32 * 2**30}}},
        ])
        self.responses[status] = snapshot
        run = self.responses[history]["runs"][0] | {
            "status": "completed_with_errors",
            "started_at": "2026-11-25T11:00:00+01:00",
            "result": {"new": 18, "failed_sources": 2},
        }
        inverted = {**run, "status": "interrupted", "started_at": "2026-11-25T10:14:00Z"}
        self.responses[history] = {"runs": [run, inverted]}
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                await self.collect(pilot, 105)
                details = await self.collect(pilot, 110)
                self.assertIn("Mesures machine", details)
                self.assertIn("37.5 %", details)
                self.assertIn("RAM · total (Gio)", details)
                self.assertRegex(details, r"75\.0 %\s+64\.0")
                unknown = next(row for row in details.splitlines() if row.lstrip(" ▌").startswith("unknown"))
                self.assertRegex(unknown, r"—\s+32\.0")
                empty = next(row for row in details.splitlines() if row.lstrip(" ▌").startswith("empty"))
                self.assertRegex(empty, r"empty\s+(?:—\s+){7}░{8}  0\.0 %  /empty")
                self.assertIn("███████░  91.5 %  /data", details)
                self.assertIn("░░░░░░░░  0.0 %  /empty", details)
                self.assertNotIn("/unknown", details)
                self.assertIn("Sources HS", details)
                rows = details.splitlines()
                result = next(row for row in rows if "Avec erreurs" in row)
                self.assertRegex(result, r"Avec erreurs\s+18\s+2\s+12 min")
                self.assertEqual(details.count("Durée"), 2)
                self.assertRegex(details, r"Interrompu\s+18\s+2\s+—")
                self.assertRegex(details, r"Échec\s+—\s+—\s+—")
                self.responses.pop(status)
                self.responses.pop(history)
                retained = await self.collect(pilot, 116)
                self.assertIn("Mesures machine · instantané conservé", retained)
                self.assertIn("Dernières collectes connues", retained)

    async def test_nas_follows_machines_in_measurements_and_latency_scope(self):
        snapshot = self.snapshot()
        snapshot["machines"] = [
            {"id": name.lower(), "name": name, "status": "online", "checked_at": 100, "latency_ms": 7}
            for name in ("Aster", "NAS", "Watchtower")
        ]
        self.responses["http://omphalos/api/status"] = snapshot

        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                await self.collect(pilot, 105)
                screen = await self.collect(pilot, 110)

        lines = screen.splitlines()
        metrics = next(index for index, line in enumerate(lines) if "Mesures machine" in line)
        latency = next(index for index, line in enumerate(lines) if "Latences machines" in line)
        measurements = [line.strip(" ▌") for line in lines[metrics + 2:metrics + 6]]
        latencies = [line[65:].strip(" ▌") for line in lines[latency + 2:latency + 6]]
        for rows in (measurements, latencies):
            self.assertEqual([row.split()[0] if row else "" for row in rows], ["Aster", "Watchtower", "", "NAS"])
        scope = next(index for index, line in enumerate(lines) if "Machines mesurées" in line)
        self.assertIn("Machines mesurées · Aster, Watchtower", lines[scope])
        self.assertEqual(lines[scope + 1][65:].strip(" ▌"), "NAS")

    async def test_stalled_run_and_recovery_restart_observation(self):
        status = "http://omphalos/api/status"
        refresh = ("ia", "progress")
        snapshot = self.snapshot(code=503)
        self.responses[status] = snapshot
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                await self.collect(pilot, 105)
                self.responses[refresh] = self.running()
                await self.collect(pilot, 110)
                before_threshold = await self.collect(pilot, 229)
                self.assertNotIn("Progression à l’arrêt", before_threshold)
                stalled = await self.collect(pilot, 230)
                self.assertIn("Argos IA  /  ACTIVITÉ", stalled)
                self.assertIn("Inactivité observée depuis 2 min", stalled)

                self.responses.pop(status)
                self.responses["http://omphalos/api/argos/status"] = None
                lost = await self.collect(pilot, 236)
                self.assertIn("Source de statut indisponible", lost)
                self.assertIn("API de progression indisponible", lost)
                self.assertIn("Dernier état connu · 7 s", lost)
                snapshot_date = STATUS.clock_time(snapshot["generated_at"])
                self.assertIn(f"Âge de l’instantané · 2 min  /  {snapshot_date}", lost)
                self.assertIn(STATUS.clock_time(229), lost)
                self.assertIn("Argos  /  SERVICE · DERNIER ÉTAT CONNU", lost)
                self.assertIn(f"Contrôle conservé · {STATUS.clock_time(100)}", lost)
                active = lost.split("Changements observés localement", 1)[0]
                self.assertNotIn("Progression à l’arrêt", active)

                await pilot.resize_terminal(80, 24)
                compact = await self.collect(pilot, 237)
                self.assertIn("Dernier état connu · 8 s", compact)
                self.assertIn(STATUS.clock_time(229), compact)
                self.assertIn(snapshot_date, compact)
                self.assertIn("Argos Cyber", compact)
                await pilot.resize_terminal(128, 113)

                self.responses[status] = snapshot
                self.responses.pop("http://omphalos/api/argos/status")
                self.responses[refresh] = self.running()
                received = await self.collect(pilot, 242)
                self.assertIn("API rétablie, nouvel instantané attendu", received)
                self.assertIn("Inactivité observée depuis 0 s", received)

                self.responses[status] = self.snapshot(checked=245, code=503)
                recovered = await self.collect(pilot, 249)
                self.assertNotIn("DERNIER ÉTAT CONNU", recovered)
                self.assertIn("Âge du dernier contrôle · 4 s", recovered)
                self.assertIn("Argos Cyber", recovered)

                self.responses[status] = self.snapshot(checked=360)
                self.responses[refresh] = self.running("second")
                new_run = await self.collect(pilot, 364)
                self.assertIn("Nominal", new_run)
                self.assertIn("Inactivité observée depuis 0 s", new_run)
                self.assertIn("Reprise constatée", new_run)
                self.assertIn("Argos · HTTP 503 → OK", new_run)
                self.assertIn("Aster · Collecteur indisponible → En ligne", new_run)

    async def test_coverage_and_activity_stay_in_place(self):
        status = "http://omphalos/api/status"
        snapshot = self.snapshot()
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(80, 24)) as pilot:
                await pilot.pause()
                self.assertIn("Premiers contrôles", self.screen())
                await self.collect(pilot, 104)
                nominal = await self.collect(pilot, 105)
                self.assertIn("Santé  /  Nominal", nominal)

                missing = {"id": "exports", "name": "Exports", "url": "http://exports"}
                self.responses[status] = {
                    **snapshot,
                    "generated_at": 108,
                    "services": [*snapshot["services"], missing],
                }
                partial = await self.collect(pilot, 110)
                self.assertIn("Surveillance partielle", partial)
                self.assertIn("1/2 OK", partial)
                self.assertIn("1 sans contrôle", partial)
                self.assertIn("1/1 en ligne", partial)

                self.responses[status] = self.snapshot(checked=114, code=503, extra=35)
                crowded = await self.collect(pilot, 120)
                self.assertIn("HTTP 503", crowded)
                self.assertIn("Âge du dernier contrôle · 6 s", crowded)
                self.assertIn("Âge de l’instantané · 4 s", crowded)

                for mode in ("Argos IA", "Argos Cyber"):
                    positions = [
                        next(index for index, row in enumerate(screen.splitlines()) if mode in row)
                        for screen in (nominal, partial, crowded)
                    ]
                    self.assertEqual(positions, [positions[0]] * 3)

                await pilot.resize_terminal(128, 113)
                self.responses[status] = {**self.responses[status], "generated_at": 121}
                await self.collect(pilot, 122)
                self.assertEqual(
                    sum(event.detail == "Argos · HTTP 503" for event in self.monitor.events), 1
                )

    async def test_cyber_history_loss_preserves_only_the_last_known_success(self):
        history = ("cyber", "history")
        refresh = ("cyber", "progress")
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                await self.collect(pilot, 104)
                self.responses[refresh] = self.running()
                await self.collect(pilot, 105)
                self.responses.pop(history)
                before_threshold = await self.collect(pilot, 224)
                self.assertNotIn("Progression à l’arrêt", before_threshold)
                self.assertIn("Historique conservé", before_threshold)
                self.assertIn("Dernière réussite connue · 25/11", before_threshold)
                self.assertIn(f"Historique conservé · {STATUS.clock_time(104)}", before_threshold)

                await pilot.resize_terminal(80, 24)
                stalled = await self.collect(pilot, 225)
                self.assertIn("Progression à l’arrêt", stalled)
                self.assertIn("Inactivité observée depuis 2 min", stalled)
                self.assertIn("Réussite connue · 25/11", stalled)

                state = self.running()
                state["progress"]["percent"] = 64
                self.responses[refresh] = state
                self.responses[history] = {"runs": []}
                await pilot.resize_terminal(128, 113)
                resumed = await self.collect(pilot, 230)
                self.assertIn("64 %", resumed)
                self.assertIn("Argos Cyber · Collecte en cours", resumed)
                self.assertIn("Reprise constatée", resumed)
                self.assertIn("Source rétablie", resumed)

    async def test_argos_partial_caches_keep_zero_dates_and_fourth_run(self):
        ready = ("ia", "progress")
        history = ("ia", "history")
        cyber = ("cyber", "progress")
        state = self.running()
        state["progress"].update(percent=0, completed=0, total=0, failed=0)
        runs = [
            {"id": index, "status": "failed", "finished_at": "2026-11-25T10:12:00+00:00",
             "result": {"new": 0, "failed_sources": 0}}
            for index in (4, 3, 2)
        ]
        success = "2026-11-24T10:12:00+00:00"
        runs.append({"id": 1, "status": "completed", "finished_at": success})
        self.responses[ready] = self.cache(state, 100.25)
        self.responses[history] = self.cache({"runs": runs}, 91.5, 102.25, "stale", "timeout")
        self.responses[cyber] = self.cache(None, None, 101.25)
        self.responses["cyber", "history"] = {"runs": []}
        with patch.object(self.app, "follow"):
            async with self.app.run_test(size=(128, 113)) as pilot:
                first = await self.collect(pilot, 104)
                self.assertIn("0 %  ·  0/0", first)
                self.assertIn("Échecs signalés · 0", first)
                self.assertRegex(first, r"Échec\s+0\s+0\s+—")
                self.assertIn("Dernière réussite connue · 24/11", first)
                self.assertIn(f"Historique conservé · {STATUS.clock_time(91.5)}", first)
                self.assertIn("API de progression indisponible", first)
                self.assertIn("Aucune collecte terminée", first)
                ia = self.monitor.activity["ia"]
                self.assertEqual(len(ia.recent_runs), 3)
                self.assertEqual(ia.last_success, success)
                self.assertEqual(ia.history.checked_at, 102.25)
                self.assertIsNone(self.monitor.activity["cyber"].state)

                for now in (106, 108):
                    await self.collect(pilot, now)
                self.assertEqual(ia.observed, 0)
                self.responses[ready] = self.cache(state, 105.75)
                await self.collect(pilot, 110)
                self.assertEqual(ia.observed, 5.5)

                self.responses[ready] = self.cache(state, 105.75, 111.5, "stale", "timeout")
                await pilot.resize_terminal(80, 24)
                lost = await self.collect(pilot, 112)
                self.assertIn("Progression périmée", lost)
                self.assertIn("Dernier état connu · 6 s", lost)
                for mode in ("Argos IA", "Argos Cyber"):
                    self.assertIn(mode, lost)
                self.assertIsNone(ia.observed)

                state["progress"].update(completed=None, total=10)
                self.responses[ready] = self.cache(state, 115.5)
                self.responses[history] = {"runs": []}
                recovered = await self.collect(pilot, 117)
                self.assertIn("—/10", recovered)
                self.assertNotIn("0/10", recovered)
                self.assertEqual(ia.observed, 0)
                self.assertIsNone(ia.last_success)
                self.assertEqual(ia.recent_runs, [])

    async def test_slow_requests_leave_the_display_responsive(self):
        entered, release = Event(), Event()
        calls = []

        def fetch(url):
            calls.append(url)
            entered.set()
            release.wait(3)
            return self.fetch(url, time.time())

        with patch.object(STATUS, "fetch", fetch), patch.object(STATUS, "POLL_SECONDS", 0.05):
            async with self.app.run_test(size=(128, 113)) as pilot:
                try:
                    for _ in range(100):
                        if entered.is_set():
                            break
                        await asyncio.sleep(0.01)
                    self.assertTrue(entered.is_set())
                    await pilot.resize_terminal(78, 24)
                    await pilot.pause(1.1)
                    screen = self.screen()
                    self.assertIn("Collecte en cours · réponse attendue", screen)
                    self.assertIn("Argos Cyber", screen)
                    self.assertCountEqual(calls, ["http://omphalos/api/status", "http://omphalos/api/argos/status"])
                finally:
                    release.set()


class HealthBuilderTest(unittest.TestCase):
    def test_missing_textual_fails_before_creating_window(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            python = root / "python3"
            python.write_text("#!/bin/sh\nexit 1\n")
            python.chmod(0o755)
            tmux = root / "tmux"
            tmux.write_text("#!/bin/sh\ntouch \"$KIOSK_TMUX_CALLED\"\n")
            tmux.chmod(0o755)
            env = {
                **os.environ,
                "HOME": folder,
                "PATH": f"{folder}:{os.environ['PATH']}",
                "KIOSK_WINDOW": "candidate",
                "KIOSK_TMUX_CALLED": str(root / "called"),
            }
            result = subprocess.run(
                ["bash", ROOT / "kiosk-health.sh"], env=env, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("Textual indisponible", result.stderr)
            self.assertFalse((root / "called").exists())


    def test_broken_entry_point_fails_before_creating_window(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            builder = root / "kiosk-health.sh"
            shutil.copy(ROOT / builder.name, builder)
            (root / "kiosk-status.py").write_text("def broken syntax")
            tmux = root / "tmux"
            tmux.write_text("#!/bin/sh\ntouch \"$KIOSK_TMUX_CALLED\"\n")
            tmux.chmod(0o755)
            env = {
                **os.environ,
                "HOME": folder,
                "PATH": f"{folder}:{Path(sys.executable).parent}:{os.environ['PATH']}",
                "KIOSK_WINDOW": "candidate",
                "KIOSK_TMUX_CALLED": str(root / "called"),
            }
            result = subprocess.run(["bash", builder], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("chargement du point d’entrée impossible", result.stderr)
            self.assertFalse((root / "called").exists())


class LogsTest(unittest.TestCase):
    def test_discovers_new_project_follows_rotation_and_reports_share_state(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "logs"
            output = base / "screen.txt"
            env = {
                **os.environ,
                "KIOSK_LOG_ROOT": str(root),
                "KIOSK_LOG_POLL_SECONDS": "0.04",
                "KIOSK_ENV_FILE": "/nonexistent/.env",
            }
            with output.open("wb") as display:
                process = subprocess.Popen(
                    ["bash", str(ROOT / "central-logs.sh")], env=env, stdout=display
                )
                try:
                    self.wait_for(output, "Partage de logs indisponible")
                    root.mkdir()
                    self.wait_for(output, "Aucun journal actif")
                    first = root / "argos" / "api.log"
                    first.parent.mkdir()
                    first.write_text("avant\n")
                    self.wait_for(output, "[argos/api.log] avant")

                    new = root / "omphalos" / "machine" / "app.log"
                    new.parent.mkdir(parents=True)
                    new.write_text("nouvelle source\n")
                    self.wait_for(output, "[omphalos/machine/app.log] nouvelle source")

                    first.rename(first.with_suffix(".log.1"))
                    first.write_text("après rotation\n")
                    self.wait_for(output, "[argos/api.log] après rotation")
                    captured = output.read_text()
                    self.assertEqual(captured.count("[argos/api.log] avant"), 1)
                    self.assertNotIn("api.log.1]", captured)

                    first.write_text("après troncature avec une ligne plus longue\n")
                    self.wait_for(output, "[argos/api.log] après troncature")
                    root.rename(base / "unmounted")
                    self.wait_for(output, "Partage de logs indisponible", count=2)
                finally:
                    process.terminate()
                    process.wait(timeout=4)

    def wait_for(self, output, message, count=1):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            if output.read_text().count(message) >= count:
                return
            time.sleep(0.03)
        self.fail(f"{message!r} absent du rendu : {output.read_text()!r}")

    def test_blocking_scan_keeps_the_display_responsive(self):
        code = """
import runpy
import sys
from threading import Event

main = runpy.run_path(sys.argv[1])["main"]
main.__globals__["files"] = lambda root: Event().wait()
main.__globals__["STALL_SECONDS"] = 0.1
main()
"""
        with TemporaryDirectory() as directory:
            screen = Path(directory) / "screen.txt"
            env = {**os.environ, "KIOSK_LOG_ROOT": directory, "KIOSK_LOG_POLL_SECONDS": "0.05"}
            with screen.open("wb") as display:
                proc = subprocess.Popen(
                    [sys.executable, "-c", code, str(ROOT / "central-logs.py")],
                    env=env,
                    stdout=display,
                )
                try:
                    self.wait_for(screen, "lecture sans réponse")
                finally:
                    proc.terminate()
                    proc.wait(timeout=4)

    def test_live_filters_only_successful_probes(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            shutil.copy(ROOT / "live-logs.sh", folder)
            lines = [
                '"GET /health HTTP/1.1" 200 -',
                '"HEAD /ready?service=x HTTP/1.1" 204 -',
                '"GET /health HTTP/1.1" 503 -',
                '"GET /healthz HTTP/1.1" 401 -',
                '"GET /health HTTP/1.1" statut inconnu',
                '"GET /health/report HTTP/1.1" 200 -',
                '"GET /collection HTTP/1.1" 500 -',
            ]
            source = folder / "all-logs.sh"
            source.write_text("#!/bin/sh\ncat <<'EOF'\n" + "\n".join(lines) + "\nEOF\n")
            source.chmod(0o755)

            result = subprocess.run(
                ["bash", folder / "live-logs.sh"],
                capture_output=True,
                text=True,
                check=True,
            )

        self.assertEqual(result.stdout.splitlines(), lines[2:])


if __name__ == "__main__":
    unittest.main()
