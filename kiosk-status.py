"""Textual view of Omphalos health and Argos activity."""

import asyncio
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from http.client import HTTPException
from itertools import groupby
import json
import math
import os
from statistics import median
import sys
from time import monotonic, time
from urllib.request import urlopen

from rich.text import Text
from textual import work
from textual.app import App
from textual.widgets import Static


POLL_SECONDS = 5
STALLED_SECONDS = 120
NAS_ID = "nas"
# sRGB variants of the Omphalos dark tokens in src/theme.css
SCREEN = "#050912"
INK = "bold #ebeff4"
MUTED = "#a9b2be"
PANEL = "#151d2b"
HEADER = "#1b273a"
BORDER = "#202938"
BRAND = "bold #8194ff"
PLOT_FILL = "#5065b1"
GOOD = "bold #2ac580"
WARNING = "bold #edb333"
DANGER = "bold #fe6b6b"
GOOD_SURFACE = "#123430"
WARNING_SURFACE = "#353123"
DANGER_SURFACE = "#38242d"
MAX_ISSUES = 8
HISTORY_SIZE = 96
TARGET_HISTORY_SIZE = 12
TARGET_STYLES = {
    "OK": GOOD,
    "En ligne": GOOD,
    "Indisponible": DANGER,
    "Sans contrôle": MUTED,
    "Inconnu": MUTED,
    "Dégradé": WARNING,
}
TARGET_MARKS = {
    "OK": "●",
    "En ligne": "●",
    "Indisponible": "×",
    "Sans contrôle": "○",
    "Inconnu": "○",
    "Dégradé": "!",
}


def fetch(url):
    """Return a JSON object or report an unavailable source."""

    try:
        with urlopen(url, timeout=2) as response:
            raw = response.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                return None
            data = json.loads(raw)
    except (OSError, ValueError, HTTPException):
        return None

    return data if isinstance(data, dict) else None


def duration(seconds):
    if seconds < 60:
        return f"{int(seconds)} s"
    if seconds < 3600:
        return f"{int(seconds // 60)} min"

    return f"{int(seconds // 3600)} h"


def timestamp(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None

    return value if math.isfinite(value) else None


def age(value, now):
    value = timestamp(value)

    return duration(max(0, now - value)) if value is not None else "inconnu"


def iso_date(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def local_time(value):
    date = iso_date(value)
    return date.astimezone().strftime("%d/%m %H:%M") if date is not None else "inconnue"


def one_line(value):
    return "".join(char for char in value if char.isprintable())


def clock_time(value):
    value = timestamp(value)
    if value is None:
        return "inconnue"
    try:
        return datetime.fromtimestamp(value).strftime("%d/%m %H:%M:%S")
    except (ValueError, OverflowError, OSError):
        return "inconnue"


@dataclass
class Transition:
    at: float
    title: str
    detail: str


@dataclass
class Source:
    name: str
    events: deque
    available: bool | None = None
    freshness: str | None = None
    generation: float | None = None
    checked_at: float | None = None
    failed_since: float | None = None
    outage: float | None = None

    def read(self, cache, has_data, now, tick):
        """Update availability and tell whether the received value is new."""

        # a re-read generation does not restore an interrupted observation
        if not isinstance(cache, dict):
            cache = None
        self.freshness = cache.get("freshness") if cache is not None else None
        generation = timestamp(cache.get("generated_at")) if has_data else None
        new = generation is not None and (self.generation is None or generation > self.generation)
        same = generation is not None and generation == self.generation
        available = self.freshness == "fresh" and (new or (same and self.available is True))
        if new:
            self.generation = generation

        # date of the producer attempt or of the local read failure
        self.checked_at = timestamp(cache.get("checked_at")) if cache is not None else now
        event_at = self.checked_at if self.checked_at is not None else now
        if self.available != available:
            if not available:
                self.events.appendleft(Transition(event_at, "Source indisponible", self.name))
                self.failed_since = tick
            elif self.available is False:
                self.events.appendleft(Transition(event_at, "Source rétablie", self.name))
                self.failed_since = None
        self.available = available
        self.outage = tick - self.failed_since if self.failed_since is not None else None

        return new


@dataclass
class Issue:
    priority: int
    kind: str
    target: str
    reason: str
    checked_at: float | None
    observed: float | None = None

    def timing(self, now):
        return f"Âge du dernier contrôle · {age(self.checked_at, now)}"

    def observation(self):
        if self.observed:
            return f"Anomalie observée depuis {duration(self.observed)}"

        return ""


@dataclass
class Target:
    name: str
    state: str
    reason: str = ""
    checked_at: float | None = None
    latency: float | None = None

    samples: deque = field(default_factory=lambda: deque(maxlen=TARGET_HISTORY_SIZE))
    latency_samples: deque = field(default_factory=lambda: deque(maxlen=HISTORY_SIZE))

    def line(self, widths, now):
        # state and measures of the current check
        style = TARGET_STYLES[self.state]
        name = Text(self.name, style=INK)
        state = self.reason or self.state
        if len(widths) == 5:
            state = {
                "Sonde sans réponse": "Sans réponse",
                "Montage inaccessible": "Montage HS",
                "Collecteur indisponible": "Collecteur HS",
                "Sans contrôle": "Non sondé",
            }.get(state, state)
        checked = age(self.checked_at, now) if self.checked_at is not None else "—"
        latency = timestamp(self.latency)
        delay = f"{latency:g} ms" if latency is not None else "—"
        cells = [name, Text(state, style=style), Text(checked, style=MUTED), Text(delay, style=MUTED)]

        # successive states, a blank marks a gap in observation
        if len(widths) == 5:
            slots = widths[-1] - 1
            samples = list(self.samples)[-slots:]
            history = Text(" " * (slots - len(samples)))
            for status in samples:
                mark = TARGET_MARKS.get(status, " ")
                history.append(mark, style=TARGET_STYLES.get(status, MUTED))
            cells.append(history)

        return table_row(cells, widths)


class Activity:
    def __init__(self, name, events):
        self.name = name
        self.events = events
        self.source = Source(f"{name} · progression", events)
        self.history = Source(f"{name} · historique", events)
        self.state = None
        self.changed_at = None
        self.observed = None
        self.signature = ()
        self.last_success = None
        self.recent_runs = []

    def update(self, mode, now, tick):
        """Track progress and history generations separately."""

        # progress
        previous = self.alert() if self.source.available else None
        progress_cache = mode.get("progress")
        state = progress_cache.get("data") if isinstance(progress_cache, dict) else None
        has_state = isinstance(state, dict) and isinstance(state.get("running"), bool)
        refreshed = self.source.read(progress_cache, has_state, now, tick)
        if refreshed:
            self.state = state
        if not self.source.available:
            self.changed_at = None
            self.observed = None
        elif refreshed:
            generation = self.source.generation
            progress = state.get("progress") or {}
            signature = (
                state.get("running"),
                state.get("started_at"),
                progress.get("stage"),
                progress.get("percent"),
                progress.get("completed"),
                progress.get("total"),
                progress.get("failed"),
            )
            if self.changed_at is None or signature != self.signature:
                self.changed_at = generation
                self.signature = signature
            self.observed = generation - self.changed_at
            alert = self.alert()
            if alert and alert != previous:
                self.events.appendleft(Transition(generation, "Incident constaté", f"{self.name} · {alert}"))
            elif previous and not alert:
                self.events.appendleft(
                    Transition(generation, "Reprise constatée", f"{self.name} · {self.status()}")
                )

        # last success
        history_cache = mode.get("history")
        history = history_cache.get("data") if isinstance(history_cache, dict) else None
        has_history = isinstance(history, dict) and isinstance(history.get("runs"), list)
        if self.history.read(history_cache, has_history, now, tick):
            runs = history["runs"][:50]
            self.recent_runs = [run for run in runs if run.get("finished_at")][:3]
            self.last_success = next(
                (
                    run["finished_at"]
                    for run in runs
                    if run.get("status") == "completed" and run.get("finished_at")
                ),
                None,
            )

    def status(self):
        if self.state is None:
            return "État inconnu"
        if self.state.get("running"):
            if self.observed is not None and self.observed >= STALLED_SECONDS:
                return "Progression à l’arrêt"
            return "Collecte en cours"
        if self.state.get("error"):
            return "Collecte en échec"
        if (self.state.get("result") or {}).get("errors"):
            return "Collecte terminée avec erreurs"

        return "Aucune collecte active"

    def alert(self):
        status = self.status()
        if status in ("Progression à l’arrêt", "Collecte en échec", "Collecte terminée avec erreurs"):
            return status

        return None

    def issues(self):
        source = self.source
        if source.available is False:
            reason = "Progression périmée" if source.freshness == "stale" else "API de progression indisponible"
            yield Issue(0, "API", self.name, reason, source.checked_at, source.outage)
        elif alert := self.alert():
            observed = self.observed if alert == "Progression à l’arrêt" else None
            yield Issue(2, "ACTIVITÉ", self.name, alert, source.checked_at, observed)
        if self.history.available is False:
            reason = "Historique périmé" if self.history.freshness == "stale" else "Historique indisponible"
            yield Issue(3, "API", self.name, reason, self.history.checked_at, self.history.outage)

    def lines(self, now, roomy, width):
        # current or retained state
        issue = next(self.issues(), None)
        heading = self.status()
        style = BRAND if self.state and self.state.get("running") else MUTED
        if issue:
            style = DANGER if issue.priority == 0 else WARNING
        rows = [Text(self.name, style=INK)]
        if self.source.available is False:
            heading = issue.reason
        elif self.source.available is None:
            style = WARNING
            heading = "Premier contrôle en attente"
        rows.append(Text(heading, style=style))

        # step and progress
        state = self.state or {}
        progress = state.get("progress") or {}
        percent = timestamp(progress.get("percent"))
        if state.get("running"):
            label = one_line(progress.get("label") or progress.get("stage") or "Collecte")
            counts = []
            if percent is not None:
                counts.append(f"{percent:g} %")
            completed = progress.get("completed")
            total = progress.get("total")
            if completed is not None or total is not None:
                count = completed if completed is not None else "—"
                limit = total if total is not None else "—"
                counts.append(f"{count}/{limit}")
            row = Text("  ·  ".join(counts), style=INK)
            if roomy or not counts:
                if counts:
                    row.append("  ·  ", style=MUTED)
                row.append(label, style=INK)
                rows.append(row)
            else:
                rows.extend([row, Text(label, style=INK)])
            if roomy and percent is not None:
                rows.append(meter(width - 8, max(0, min(100, percent)), 100, style))

        # state and check dates
        generation = self.source.generation
        if self.source.available is False and generation is not None:
            rows.append(Text(f"Dernier état connu · {age(generation, now)}", style=WARNING))
            rows.append(Text(clock_time(generation), style=MUTED))
            if roomy or not state.get("running"):
                rows.append(Text(self.status(), style=MUTED))
        elif self.source.available:
            rows.append(Text(f"Âge du contrôle · {age(self.source.checked_at, now)}", style=MUTED))
        if state.get("running") and self.observed is not None:
            observed = duration(self.observed)
            rows.append(Text(f"Inactivité observée depuis {observed}", style=MUTED))

        # business date and history freshness
        success_label = "Dernière réussite"
        if self.history.available is False and self.last_success:
            success_label = "Dernière réussite connue" if roomy else "Réussite connue"
        if self.history.available and not self.recent_runs and self.last_success is None:
            rows.append(Text("Aucune collecte terminée", style=MUTED))
        elif self.history.available or self.last_success is not None:
            rows.append(Text(f"{success_label} · {local_time(self.last_success)}", style=MUTED))
        if self.history.available is False:
            if self.history.generation is not None:
                history_date = clock_time(self.history.generation)
                rows.append(Text(f"Historique conservé · {history_date}", style=WARNING))
            else:
                rows.append(Text("Historique indisponible", style=WARNING))
        if roomy and self.source.available and state.get("running"):
            started = local_time(state.get("started_at"))
            failures = progress.get("failed")
            if failures is not None:
                rows.append(Text(f"Échecs signalés · {failures}", style=MUTED))
            rows.append(Text(f"Démarrage · {started}", style=MUTED))
        elif roomy and self.source.available and state.get("finished_at"):
            finished = local_time(state["finished_at"])
            rows.append(Text(f"Fin du run · {finished}", style=MUTED))

        return rows, style


    def recent_lines(self, width):
        """Show the finished results provided by the Argos history."""

        # headers and provenance
        widths = (13, width - 39, 10, 12)
        label = "Dernières collectes"
        if self.history.available is False:
            label = "Dernières collectes connues"
        labels = ("Fin", "Résultat", "Nouveaux", "Sources HS")
        show_duration = width >= 58
        if show_duration:
            widths = (13, width - 45, 9, 11, 8)
            labels = (*labels, "Durée")
        headers = [Text(label, style=MUTED) for label in labels]
        rows = [Text(label, style=INK), table_row(headers, widths)]

        # business state and run counters
        statuses = {
            "completed": ("Réussi", GOOD),
            "completed_with_errors": ("Avec erreurs", WARNING),
            "failed": ("Échec", DANGER),
            "interrupted": ("Interrompu", WARNING),
        }
        for run in self.recent_runs:
            label, style = statuses.get(run.get("status"), ("Inconnu", MUTED))
            result = run.get("result") or {}
            new = timestamp(result.get("new"))
            failed = timestamp(result.get("failed_sources"))
            cells = (
                Text(local_time(run["finished_at"]), style=MUTED),
                Text(label, style=style),
                Text(f"{new:g}" if new is not None else "—", style=INK),
                Text(f"{failed:g}" if failed is not None else "—", style=WARNING if failed else MUTED),
            )
            if show_duration:
                started = iso_date(run.get("started_at"))
                finished = iso_date(run["finished_at"])
                elapsed = "—"
                if started is not None and finished is not None:
                    try:
                        seconds = (finished - started).total_seconds()
                    except TypeError:
                        seconds = -1
                    if seconds >= 0:
                        elapsed = duration(seconds)
                cells = (*cells, Text(elapsed, style=MUTED))
            rows.append(table_row(cells, widths))

        return rows

class Monitor:
    def __init__(self, omphalos_url):
        self.omphalos_url = omphalos_url.rstrip("/")
        self.events = deque(maxlen=8)
        self.source = Source("Omphalos · instantané", self.events)
        self.status = None
        modes = {"ia": "Argos IA", "cyber": "Argos Cyber"}
        self.activity = {key: Activity(name, self.events) for key, name in modes.items()}
        self.targets = {}
        self.availability = {kind: deque(maxlen=HISTORY_SIZE) for kind in ("SERVICE", "SOURCE MACHINE")}
        self.latency = {kind: deque(maxlen=HISTORY_SIZE) for kind in self.availability}
        self.observations = {}
        self.snapshot_issues = []

    @property
    def awaiting_snapshot(self):
        return self.status is not None and not self.source.available

    async def poll(self, executor):
        """Offload blocking requests and apply the batch on the UI loop."""

        # independent requests
        urls = [self.omphalos_url + path for path in ("/api/status", "/api/argos/status")]
        loop = asyncio.get_running_loop()
        requests = [loop.run_in_executor(executor, fetch, url) for url in urls]
        snapshot, argos = await asyncio.gather(*requests)

        # batch publication
        now = time()
        tick = monotonic()
        self.update_status(snapshot, now, tick)
        argos = argos or {}
        for key, mode in self.activity.items():
            mode.update(argos.get(key) or {}, now, tick)

    def update_status(self, snapshot, now, tick):
        """Keep the snapshot on failure and suspend local observations."""

        # identify a status response and its generation
        has_data = snapshot is not None and all(
            isinstance(snapshot.get(field), list) for field in ("services", "checks", "machines")
        )
        was_available = self.source.available
        resuming = self.awaiting_snapshot
        refreshed = self.source.read(snapshot, has_data, now, tick)
        if not self.source.available:
            if was_available:
                for samples in self.availability.values():
                    samples.append((None, None))
                for samples in self.latency.values():
                    samples.append((None, None))
                for target in self.targets.values():
                    target.samples.append(None)
                    target.latency_samples.append(None)
            self.observations.clear()
        if not refreshed:
            return
        self.status = snapshot
        generation = self.source.generation

        # join of the catalog and the probes
        services = {service["id"]: service for service in snapshot["services"]}
        checks = {check["id"]: check for check in snapshot["checks"]}
        targets = {}
        for identifier in services.keys() | checks.keys():
            service = services.get(identifier, {})
            name = one_line(service.get("name", identifier))
            check = checks.get(identifier)
            if check is None:
                targets["SERVICE", identifier] = Target(name, "Sans contrôle")
                continue
            state = {"healthy": "OK", "down": "Indisponible", "degraded": "Dégradé"}
            state = state.get(check.get("status"), "Inconnu")
            code = check.get("status_code")
            reason = f"HTTP {code}" if code else "Sonde sans réponse"
            if state not in ("Indisponible", "Dégradé"):
                reason = ""
            targets["SERVICE", identifier] = Target(
                name, state, reason, timestamp(check.get("checked_at")), check.get("latency_ms")
            )

        # machine sources
        for machine in snapshot["machines"]:
            name = one_line(machine.get("name", machine["id"]))
            state = {"online": "En ligne", "offline": "Indisponible"}
            state = state.get(machine.get("status"), "Inconnu")
            error = machine.get("error") or ""
            reason = ""
            if state == "Indisponible":
                reason = "Montage inaccessible" if " is not mounted " in error else "Collecteur indisponible"
            targets["SOURCE MACHINE", machine["id"]] = Target(
                name, state, reason, timestamp(machine.get("checked_at")), machine.get("latency_ms")
            )

        # sampling of new generations
        for key, target in targets.items():
            previous = self.targets.get(key)
            if previous is not None:
                target.samples = previous.samples
                target.latency_samples = previous.latency_samples
            delay = timestamp(target.latency)
            if target.checked_at is None or delay is None or delay < 0:
                target.latency = None
            else:
                target.latency = delay
            if self.source.available:
                target.samples.append(target.state)
                if resuming or previous is None or target.checked_at != previous.checked_at:
                    target.latency_samples.append(target.latency)
        self.targets = targets
        if self.source.available:
            for kind, samples in self.availability.items():
                fleet = self.fleet(kind)
                good = sum(target.state in ("OK", "En ligne") for target in fleet)
                share = 100 * good / len(fleet) if fleet else None
                samples.append((generation, share))
                delays = [target.latency for target in fleet if target.latency is not None]
                self.latency[kind].append((generation, median(delays) if delays else None))

        # transitions and age of anomalies
        findings = []
        observations = {}
        updates = []
        for key, target in targets.items():
            kind, _ = key
            observed = None
            if self.source.available and target.checked_at is not None:
                previous = self.observations.get(key)
                checked, start, state, reason = previous or (target.checked_at, target.checked_at, "", "")
                if target.checked_at > checked:
                    if (target.state, target.reason) != (state, reason):
                        start = target.checked_at
                        if reason and target.state in ("OK", "En ligne"):
                            detail = f"{target.name} · {reason} → {target.state}"
                            updates.append((0, Transition(target.checked_at, "Reprise constatée", detail)))
                if target.reason and (previous is None or (target.checked_at > checked and target.reason != reason)):
                    detail = f"{target.name} · {target.reason}"
                    priority = 1 if target.state == "Indisponible" else 3
                    updates.append((priority, Transition(target.checked_at, "Incident constaté", detail)))
                if previous is None or target.checked_at != checked:
                    if target.checked_at < checked:
                        start = target.checked_at
                    observations[key] = (target.checked_at, start, target.state, target.reason)
                else:
                    observations[key] = previous
                if observations[key][2:] == (target.state, target.reason):
                    observed = target.checked_at - start
            if target.reason:
                priority = 1 if target.state == "Indisponible" else 3
                reason = f"{target.state} · {target.reason}"
                findings.append(Issue(priority, kind, target.name, reason, target.checked_at, observed))
        ordered = sorted(updates, key=lambda item: (item[0], item[1].detail))
        self.events.extendleft(event for _, event in reversed(ordered))
        self.observations = observations
        self.snapshot_issues = findings

    def issues(self):
        current = []
        if self.source.available is False:
            reason = "Instantané périmé" if self.source.freshness == "stale" else "Source de statut indisponible"
            if self.awaiting_snapshot and self.source.freshness == "fresh":
                reason = "Nouvel instantané attendu"
            current.append(Issue(0, "API", "Omphalos", reason, self.source.checked_at, self.source.outage))
        for mode in self.activity.values():
            current.extend(mode.issues())
        snapshot_issues = sorted(self.snapshot_issues, key=lambda issue: (issue.priority, issue.target.casefold()))
        retained = snapshot_issues if self.awaiting_snapshot else []
        if not self.awaiting_snapshot:
            current.extend(snapshot_issues)
        current.sort(key=lambda issue: issue.priority)

        return current, retained

    def source_summary(self, now, roomy):
        if self.status is None:
            label = "Premier instantané en attente" if self.source.available is None else "Aucun instantané"
            return [Text(f"Omphalos · {label}", style=MUTED), Text()]

        if self.awaiting_snapshot:
            label = "Dernier état connu"
            if self.source.freshness == "stale":
                label += " · instantané périmé"
            elif self.source.freshness == "fresh":
                label += " · API rétablie, nouvel instantané attendu"
        else:
            label = "API disponible"
        generated = self.status["generated_at"]
        freshness = f"Âge de l’instantané · {age(generated, now)}"
        if roomy or self.awaiting_snapshot:
            freshness += f"  /  {clock_time(generated)}"

        return [Text(f"Omphalos · {label}", style=MUTED), Text(freshness, style=MUTED)]

    def fleet(self, kind):
        return [target for (group, _), target in self.targets.items() if group == kind]


def meter(width, value, total, style):
    slots = max(1, width)
    filled = round(slots * value / total) if total else 0
    line = Text("█" * filled, style=style)
    line.append("░" * (slots - filled), style=MUTED)

    return line


def panel(rows, width, height, background=PANEL, accent=BORDER):
    """Frame truncated lines in fixed-position cells."""

    result = []
    for index in range(height):
        content = rows[index].copy() if index < len(rows) else Text()
        content.truncate(max(1, width - 4), overflow="ellipsis")
        content.pad_right(max(0, width - 4 - content.cell_len))
        line = Text("▌ ", style=f"{accent} on {background}")
        line.append(content)
        line.append("  ")
        line.stylize(f"on {background}")
        result.append(line)

    return result


def columns(left, right):
    return [Text("  ").join((first, second)) for first, second in zip(left, right)]


def table_row(cells, widths):
    row = Text()
    for cell, width in zip(cells, widths):
        cell.truncate(width - 1, overflow="ellipsis")
        cell.pad_right(width - cell.cell_len)
        row.append(cell)

    return row


def used_percentage(metrics):
    percent = timestamp(metrics.get("usage_percent"))
    if percent is not None:
        return percent
    total = timestamp(metrics.get("total_bytes"))
    used = timestamp(metrics.get("used_bytes"))

    return 100 * used / total if total and used is not None else None


def percentage_cell(value):
    if value is None:
        return Text("—", style=MUTED)
    if value >= 90:
        style = DANGER
    else:
        style = WARNING if value >= 75 else BRAND

    return Text(f"{value:.1f} %", style=style)


def machine_details(machines, width, cached):
    """Detail the measures available in the Omphalos snapshot."""

    # grid of local and remote measures
    widths = (20, 10, 10, 10, 10, 10, 10, width - 84)
    labels = ("Machine", "CPU", "Charge 1m", "RAM", "Swap", "Temp. CPU", "GPU max", "Disque le plus occupé")
    show_capacity = width >= 118
    if show_capacity:
        widths = (20, 8, 10, 20, 8, 10, 8, width - 88)
        labels = (*labels[:3], "RAM · total (Gio)", *labels[4:])
    heading = "Mesures machine · instantané conservé" if cached else "Mesures machine"
    rows = [Text(heading, style=INK)]
    rows.append(table_row([Text(label, style=MUTED) for label in labels], widths))
    limit = 7

    # one line per source, missing values made explicit
    ordered = sorted(machines, key=lambda machine: (
        machine["id"] == NAS_ID, str(machine.get("name", machine["id"])).casefold()
    ))
    visible = ordered[:limit]
    if len(ordered) > limit and ordered[-1]["id"] == NAS_ID:
        visible[-1] = ordered[-1]
    separated = len(visible) > 1 and visible[-1]["id"] == NAS_ID
    for machine in visible:
        if separated and machine["id"] == NAS_ID:
            rows.append(Text())
        name = one_line(machine.get("name", machine["id"]))
        metrics = machine.get("metrics") or {}
        cpu = metrics.get("cpu") or {}
        load = timestamp(cpu.get("load_1m")) if cpu.get("logical_cores") else None
        temperature = timestamp(cpu.get("temperature_c"))
        memory = metrics.get("memory") or {}
        ram = percentage_cell(used_percentage(memory))
        if show_capacity:
            total = timestamp(memory.get("total_bytes"))
            capacity = "—"
            # zero is the value of the mount source, which has no RAM measure
            if total is not None and total > 0:
                gib = total / 2**30
                capacity = "<0.1" if gib < 0.1 else f"{gib:.1f}"
            ram.pad_right(max(0, 9 - ram.cell_len))
            ram.append(capacity, style=MUTED)
        gpu_values = [timestamp(gpu.get("utilization_percent")) for gpu in metrics.get("gpus", [])]
        gpu_max = max((value for value in gpu_values if value is not None), default=None)
        filesystems = [(used_percentage(disk), one_line(disk.get("mountpoint") or "—"))
                       for disk in metrics.get("filesystems", [])]
        disk_max, mount = max((item for item in filesystems if item[0] is not None), default=(None, ""))
        disk = percentage_cell(disk_max)
        if mount:
            disk.append(f"  {mount}", style=MUTED)
        if disk.cell_len + 10 < widths[-1]:
            gauge = Text(" " * 10)
            if disk_max is not None:
                fill = max(0, min(100, disk_max))
                gauge = meter(8, fill, 100, disk.style)
                gauge.append("  ")
            gauge.append(disk)
            disk = gauge
        cells = (
            Text(name, style=INK), percentage_cell(timestamp(cpu.get("usage_percent"))),
            Text(f"{load:.2f}" if load is not None else "—", style=MUTED),
            ram,
            percentage_cell(used_percentage(metrics.get("swap") or {})),
            Text(f"{temperature:.1f} °C" if temperature is not None else "—", style=MUTED),
            percentage_cell(gpu_max), disk,
        )
        rows.append(table_row(cells, widths))
    remaining = len(ordered) - limit
    if remaining > 0:
        rows.append(Text(f"+ {remaining} autres sources machine", style=WARNING))

    return panel(rows, width, len(rows) if separated else len(rows) + 1)


def overview(targets, kind, width, height, cached, roomy, available, now):
    machines = kind == "SOURCE MACHINE"
    title = "Sources machine" if machines else "Services"
    good = "En ligne" if machines else "OK"
    counts = Counter(target.state for target in targets)
    total = len(targets)
    if available:
        score = f"{counts[good]}/{total} {good.lower() if machines else good}"
    else:
        score = "Sans données"
    accent = GOOD if total and counts[good] == total and not cached else WARNING
    rows = [Text(f"{title}  ·  {score}", style=accent)]
    labels = [
        ("Sans contrôle", "sans contrôle", "sans contrôle"),
        ("Indisponible", "hors ligne" if machines else "indisponible", "hors ligne" if machines else "HS"),
        ("Dégradé", "dégradé", "dégrad."),
        ("Inconnu", "inconnu", "inconnu"),
    ]
    parts = []
    for state, label, short in labels:
        count = counts[state]
        if count:
            if not roomy:
                label = short
            elif count > 1 and label in ("indisponible", "dégradé", "inconnu"):
                label += "s"
            parts.append(f"{count} {label}")
    detail = " · ".join(parts)
    if not total and available:
        detail = "Aucune entrée dans l’instantané"
    if cached and not roomy:
        detail = "Dernier état connu"
    rows.append(Text(detail, style=MUTED))
    if roomy:
        # states of the last snapshot, on the same scale as the counters
        bar = Text()
        bar_width = width - 8
        states = ((good, GOOD), ("Dégradé", WARNING), ("Indisponible", DANGER))
        cumulative = 0
        for state, color in states:
            start = round(bar_width * cumulative / total) if total else 0
            cumulative += counts[state]
            end = round(bar_width * cumulative / total) if total else 0
            bar.append("█" * (end - start), style=color)
        bar.append("░" * (bar_width - bar.cell_len), style=MUTED)
        heading = Text(title, style=INK)
        heading.append(f"  ·  {score}", style=accent)
        rows = [heading, bar]
        if cached:
            rows.append(Text("Dernier état connu", style=WARNING))
        elif detail:
            rows.append(Text(detail, style=MUTED))
        else:
            rows.append(Text())
        history_visible = width >= 58
        if history_visible:
            slots = TARGET_HISTORY_SIZE if width >= 61 else 8
            widths = (15, width - 35 - slots, 7, 8, slots + 1)
            headings = ("Cible", "État / motif", "Âge", "Latence", f"{slots} états")
        else:
            names_width = (width - 22) // 2
            widths = (names_width, width - 22 - names_width, 9, 9)
            headings = ("Cible", "État / motif", "Contrôle", "Latence")
        rows.append(table_row([Text(label, style=MUTED) for label in headings], widths))

        # the inventory yields a line to the counter when it overflows
        state_order = {"Indisponible": 0, "Dégradé": 1, "Sans contrôle": 2, "Inconnu": 2}
        ordered = sorted(targets, key=lambda target: (state_order.get(target.state, 3), target.name.casefold()))
        slots = max(0, height - len(rows) - 1)
        if len(ordered) > slots:
            slots -= 1
        rows.extend(target.line(widths, now) for target in ordered[:slots])
        overflow = len(ordered) - slots
        if overflow > 0:
            rows.append(Text(f"+ {overflow} autres entrées", style=WARNING))
        if history_visible:
            legend = Text("● sain   ! dégradé   × hors ligne   ○ inconnu", style=MUTED)
            rows.append(legend)
    return panel(rows, width, height, accent=accent)


def history_chart(title, samples, width, height, cached, scale=(100, "%"), scope=()):
    """Plot the observed generations at the given scale and unit."""

    # chart window and source state
    ceiling, unit = scale
    axis_width = max(6, len(f"{ceiling:g} {unit}") + 1)
    chart_width = width - 4 - axis_width
    chart_height = height - 4 - len(scope)
    values = list(samples)[-chart_width:]
    observed = [(generation, value) for generation, value in values if value is not None]
    count = len(observed)
    noun = "instantanés" if count != 1 else "instantané"
    heading = Text(f"{title} · {count} {noun}", style=INK)
    source = "Dernier état connu" if cached else "En attente d’un instantané"
    if observed:
        generation, value = observed[-1]
        precision = ".0f" if unit == "%" else "g"
        last = f"{value:{precision}} {unit}"
        heading.pad_right(max(1, width - 4 - heading.cell_len - len(last)))
        heading.append(last, style=WARNING if cached else BRAND)
        newest = clock_time(generation)
        oldest = clock_time(observed[0][0])
        source = newest if count == 1 else f"{oldest} → {newest}"
        if cached:
            source = f"Dernier état connu · {newest}"
    rows = [heading, *scope, Text(source, style=MUTED)]

    # horizontal span shared by both plot forms
    occupied = min(chart_width, 3 * len(values))
    intervals = [round(index * occupied / len(values)) for index in range(1, len(values) + 1)]
    widths = [end - start for start, end in zip([0, *intervals], intervals)]
    left_gap = chart_width - occupied
    ticks = {
        chart_height - 1: f"{ceiling:g} {unit}",
        chart_height // 2: f"{ceiling / 2:g} {unit}",
        0: f"0 {unit}",
    }
    # stepped availability, broken at missing measures
    if unit == "%":
        plot = []
        for layer in range(chart_height):
            guide = "·" if layer in ticks else " "
            plot.append([guide] * chart_width)
        x = left_gap
        previous = None
        for (_, value), span in zip(values, widths):
            if value is None:
                for line in plot:
                    line[x:x + span] = [" "] * span
                previous = None
                x += span
                continue
            level = round(value * (chart_height - 1) / ceiling)
            plot[level][x:x + span] = ["─"] * span
            if previous is not None and previous != level:
                descending = previous > level
                plot[previous][x] = "┐" if descending else "┘"
                plot[level][x] = "└" if descending else "┌"
                low, high = sorted((previous, level))
                for cross in range(low + 1, high):
                    plot[cross][x] = "│"
            previous = level
            x += span
    else:
        # latency panels keep their area plot
        steps = chart_height * 8
        levels = [round(value * steps / ceiling) if value is not None else None for _, value in values]
        blocks = " ▁▂▃▄▅▆▇█"

    for layer in reversed(range(chart_height)):
        axis = ticks.get(layer, "").rjust(axis_width - 1) + " "
        line = Text(axis, style=MUTED)
        if unit == "%":
            for drawn, cells in groupby(plot[layer], key=lambda cell: cell not in " ·"):
                line.append("".join(cells), style=BRAND if drawn else MUTED)
        else:
            guide = "·" if layer in ticks else " "
            line.append(guide * left_gap, style=MUTED)
            for level, span in zip(levels, widths):
                if level is None:
                    line.append(" " * span)
                    continue
                fill = max(0, min(8, level - layer * 8))
                if layer == 0:
                    fill = max(1, fill)
                if fill:
                    color = BRAND if level <= (layer + 1) * 8 else PLOT_FILL
                    line.append(blocks[fill] * span, style=color)
                else:
                    line.append(guide * span, style=MUTED)
        rows.append(line)

    # the horizontal axis is the order of snapshots
    axis = "Ancien" + " " * max(1, chart_width - 12) + "Récent"
    rows.extend([Text(" " * axis_width + axis, style=MUTED), Text()])

    return panel(rows, width, height, accent=WARNING if cached else BRAND)


def latency_table(title, targets, width, height, cached, last=None):
    """Compare the last measured checks of each target, in milliseconds."""

    # shared window and series scale of this table
    widths = (18, 7, 7, 4, width - 40)
    plot_width = widths[-1] - 1
    ordered = sorted(targets, key=lambda target: (target is last, target.name.casefold()))
    recent = [(target, list(target.latency_samples)[-plot_width:]) for target in ordered]
    peak = max((value for _, series in recent for value in series if value is not None), default=0)
    ceiling = max(50, math.ceil(peak / 50) * 50)
    state = " · données conservées" if cached else ""
    rows = [Text(f"{title} · ms{state}", style=INK)]
    headers = ("Cible", "P50", "Pic", "n", f"0–{ceiling} ms →")
    rows.append(table_row([Text(text, style=MUTED) for text in headers], widths))

    # one line per target, blanks for missing checks
    capacity = height - len(rows) - 1
    if len(recent) > capacity:
        capacity -= 1
    visible = recent[:capacity]
    if 0 < capacity < len(recent) and recent[-1][0] is last:
        visible[-1] = recent[-1]
    for target, series in visible:
        if len(visible) > 1 and target is last:
            rows.append(Text())
        known = [value for value in series if value is not None]
        cells = [Text(target.name, style=INK)]
        if known:
            cells.extend((Text(f"{median(known):g}", style=MUTED),
                          Text(f"{max(known):g}", style=INK)))
        else:
            cells.extend((Text("—", style=MUTED), Text("—", style=MUTED)))
        cells.append(Text(str(len(known)), style=MUTED))
        ticks = "▁▂▃▄▅▆▇█"
        trace = "".join(ticks[round(7 * value / ceiling)] if value is not None else " " for value in series)
        cells.append(Text(trace.rjust(plot_width), style=BRAND))
        rows.append(table_row(cells, widths))
    overflow = len(recent) - capacity
    if overflow > 0:
        rows.append(Text(f"+ {overflow} cibles", style=WARNING))

    return panel(rows, width, height, accent=WARNING if cached else BORDER)


def issue_lines(issue, now, cached, compact):
    color = MUTED if cached else (DANGER if issue.priority <= 1 else WARNING)
    label = issue.kind
    if cached:
        label += " · DERNIER ÉTAT CONNU"
    title = Text(f"{issue.target}  /  {label}", style=color)
    if compact:
        title = Text(f"{issue.target} · {issue.reason}", style=color)
        if cached:
            title.append(" · conservé", style=MUTED)
    timing = issue.timing(now)
    observation = issue.observation()
    if cached:
        observation = clock_time(issue.checked_at)
    if compact and observation:
        timing = f"{timing}  /  {observation}"
    if compact:
        return [title, Text(timing, style=MUTED)]

    rows = [title, Text(issue.reason, style=INK), Text(timing, style=MUTED)]
    if cached:
        observation = f"Contrôle conservé · {observation}"
    rows.append(Text(observation, style=MUTED))

    return rows


class HealthApp(App):
    ENABLE_COMMAND_PALETTE = False
    CSS = f"""
    Screen {{
        background: {SCREEN};
        overflow: hidden hidden;
    }}
    #dashboard {{ height: 1fr; width: 1fr; }}
    """

    def __init__(self, monitor):
        super().__init__()
        self.monitor = monitor
        self.poll_started = None

    def compose(self):
        yield Static(id="dashboard", markup=False)

    def on_mount(self):
        self.draw_dashboard()
        self.follow()
        self.set_interval(1, self.draw_dashboard)

    def on_resize(self):
        self.draw_dashboard()

    @work
    async def follow(self):
        """One collection at a time, with a pause after each batch."""

        executor = ThreadPoolExecutor(max_workers=2)
        try:
            while True:
                self.poll_started = monotonic()
                await self.monitor.poll(executor)
                self.poll_started = None
                self.draw_dashboard()
                await asyncio.sleep(POLL_SECONDS)
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def draw_dashboard(self):
        if not self.is_mounted:
            return
        dashboard = self.query_one("#dashboard", Static)
        dashboard.update(self.dashboard(time(), self.size.width, self.size.height))

    def dashboard(self, now, width, height):
        monitor = self.monitor
        current, retained = monitor.issues()
        issues = [(issue, False) for issue in current]
        issues.extend((issue, True) for issue in retained)
        services = monitor.fleet("SERVICE")
        machines = monitor.fleet("SOURCE MACHINE")
        incomplete = (
            not monitor.source.available or monitor.awaiting_snapshot or not services or not machines
            or any(target.state in ("Sans contrôle", "Inconnu") for target in services + machines)
            or any(not mode.source.available or not mode.history.available for mode in monitor.activity.values())
        )

        # geometry and fixed position of the summary
        roomy = width >= 100 and height >= 86
        detailed = roomy and height >= 105
        gutter = 2 if roomy else 1
        inner = max(1, width - 2 * gutter)
        left = (inner - 2) // 2
        right = inner - 2 - left
        if monitor.source.available is None:
            title, accent, background = "Premiers contrôles", WARNING, WARNING_SURFACE
        elif current:
            noun = "anomalies" if len(current) > 1 else "anomalie"
            title = f"{len(current)} {noun}"
            if current[0].priority <= 1:
                accent, background = DANGER, DANGER_SURFACE
            else:
                accent, background = WARNING, WARNING_SURFACE
            if incomplete:
                title += "  /  Couverture partielle"
        elif incomplete:
            title, accent, background = "Surveillance partielle", WARNING, WARNING_SURFACE
        else:
            title, accent, background = "Nominal", GOOD, GOOD_SURFACE

        heading = Text(f"Santé  /  {title}", style=accent)
        freshness = monitor.source_summary(now, roomy)
        waiting = Text()
        if self.poll_started is not None and monotonic() - self.poll_started >= POLL_SECONDS:
            waiting = Text("Collecte en cours · réponse attendue", style=WARNING)
        rows = [heading, *freshness, waiting]
        if roomy:
            rows = [Text(), *panel(rows, inner, 4, HEADER, BRAND), Text()]

        # the banner ties target, reason and marker in a few lines
        if issues:
            priority, cached = issues[0]
            detail = issue_lines(priority, now, cached, compact=False)
        else:
            message = "Contrôles incomplets" if incomplete else "Aucune anomalie détectée"
            detail = [Text(message, style=accent)]
        if roomy and issues:
            title = Text("À surveiller  ·  ", style=accent)
            title.append(detail[0])
            summary = detail[1].copy()
            summary.append("    ")
            summary.append(detail[2])
            banner = [title, summary, detail[3]]
        else:
            banner = detail
        rows.extend(panel(banner, inner, 4, background, accent))
        if roomy:
            rows.append(Text())

        # two dedicated histories right under the priority block
        if roomy:
            history_height = min(20, height // 5)
            history = columns(
                history_chart("Services sains", monitor.availability["SERVICE"],
                                   left, history_height, monitor.awaiting_snapshot),
                history_chart("Sources en ligne", monitor.availability["SOURCE MACHINE"],
                                   right, history_height, monitor.awaiting_snapshot),
            )
            rows.extend(history)
            rows.append(Text())

        # fleet and both modes, at a fixed position
        fleet_height = min(14, height // 6) if roomy else 2
        fleet = columns(
            overview(services, "SERVICE", left, fleet_height,
                     monitor.awaiting_snapshot, roomy, monitor.status is not None, now),
            overview(machines, "SOURCE MACHINE", right, fleet_height,
                     monitor.awaiting_snapshot, roomy, monitor.status is not None, now),
        )
        rows.extend(fleet)
        if detailed and machines:
            rows.append(Text())
            rows.extend(machine_details(monitor.status["machines"], inner, monitor.awaiting_snapshot))

        # activity and last collections from the same Argos responses
        activity = []
        for mode, span in zip(monitor.activity.values(), (left, right)):
            content, style = mode.lines(now, roomy, span)
            if roomy:
                content = [*content[:2], Text(), *content[2:]]
            if detailed and mode.recent_runs:
                content.extend(mode.recent_lines(span))
            activity.append((content, span, style))
        activity_height = 8
        if roomy:
            activity_height = min(18, max(len(content) for content, _, _ in activity) + 1)
            rows.extend([Text(), Text("Activité Argos", style=INK)])
        cards = [panel(content, span, activity_height, accent=style) for content, span, style in activity]
        rows.extend(columns(*cards))

        # the secondary list yields its lines to the overflow counter
        height_left = height - len(rows)
        if height_left >= 2:
            secondary = issues[1:]
            row_height = 3 if roomy else 2
            list_width = left if roomy else inner
            padding = 1 if roomy else 0
            list_height = min(27, height_left - padding) if roomy else height_left
            capacity = min(MAX_ISSUES - 1, max(0, (list_height - 2) // row_height))
            overflow = len(secondary) - min(capacity, len(secondary))
            label = "Autres anomalies"
            side = [Text(label, style=INK)]
            for issue, cached in secondary[:capacity]:
                entry = issue_lines(issue, now, cached, compact=not roomy)
                if roomy:
                    checked = age(issue.checked_at, now)
                    timing = Text(f"Contrôle · {checked}", style=MUTED)
                    observation = entry[-1]
                    if list_width >= 60 and not cached and issue.checked_at is not None:
                        checked_at = clock_time(issue.checked_at)
                        timing.append(f" · {checked_at}")
                        if issue.observed:
                            elapsed = duration(issue.observed)
                            observation = Text(f"obs. depuis {elapsed}", style=MUTED)
                    if observation.plain:
                        timing.append(" / ")
                        timing.append(observation)
                    entry = [*entry[:2], timing]
                side.extend(entry)
            if overflow:
                noun = "autres anomalies" if overflow > 1 else "autre anomalie"
                side.append(Text(f"+ {overflow} {noun}", style=WARNING))
            elif not secondary:
                message = "Aucune autre anomalie" if issues else detail[0].plain
                side.append(Text(message, style=MUTED))
            if roomy:
                changes = [Text("Changements observés localement", style=INK)]
                for event in list(monitor.events)[:max(0, (list_height - 2) // 2)]:
                    changes.extend([
                        Text(f"{clock_time(event.at)}  ·  {event.title}", style=INK),
                        Text(event.detail, style=MUTED),
                    ])
                if not monitor.events:
                    changes.append(Text("Aucun changement enregistré", style=MUTED))
                # both cards stop after their useful content
                visible_height = min(list_height, max(len(side), len(changes)) + 1)
                incidents = panel(side, list_width, visible_height)
                journal = panel(changes, right, visible_height)
                rows.extend([Text(), *columns(incidents, journal)])
            else:
                rows.extend(panel(side, list_width, list_height))

        # latencies use the budget left by the critical sections
        free = height - len(rows) - 1
        has_delays = any(value is not None for series in monitor.latency.values() for _, value in series)
        if detailed and width >= 116 and has_delays and free >= 5:
            table_height = min(free, max(len(services), len(machines)) + 3)
            nas = monitor.targets.get(("SOURCE MACHINE", NAS_ID))
            latency_rows = columns(
                latency_table("Latences services", services, left, table_height, monitor.awaiting_snapshot),
                latency_table("Latences machines", machines, right, table_height, monitor.awaiting_snapshot, last=nas),
            )
            rows.append(Text())
            rows.extend(latency_rows)

            graph_height = height - len(rows) - 2
            if graph_height >= 9:
                graphs = []
                groups = (
                    ("Médiane services", "Services mesurés", "SERVICE", services, left),
                    ("Médiane machines", "Machines mesurées", "SOURCE MACHINE", machines, right),
                )
                for label, scope_label, kind, fleet, span in groups:
                    samples = monitor.latency[kind]
                    peak = max((value for _, value in samples if value is not None), default=0)
                    scale = (max(50, math.ceil(peak / 50) * 50), "ms")
                    measured = [target for target in fleet if target.latency is not None]
                    group_nas = kind == "SOURCE MACHINE" and len(measured) > 1 and any(
                        target is nas for target in measured
                    )
                    names = sorted((target.name for target in measured if not group_nas or target is not nas),
                                   key=str.casefold)
                    scope_text = Text(f"{scope_label} · {', '.join(names) if names else 'en attente'}",
                                      style=MUTED)
                    scope = list(scope_text.wrap(self.console, span - 4, overflow="fold"))
                    suffix = f"  /  {nas.name}" if group_nas else ""
                    if group_nas and len(scope) == 1:
                        scope.append(Text(f"  {nas.name}", style=MUTED))
                    elif len(scope) > 1:
                        if len(scope) > 2 or scope[1].cell_len + len(suffix) > span - 4:
                            suffix = f"…{suffix}"
                            scope[1].truncate(span - 4 - len(suffix))
                        scope[1].append(suffix)
                    scope = (scope + [Text()])[:2]
                    graphs.append(history_chart(label, samples, span, graph_height,
                                                monitor.awaiting_snapshot, scale, scope))
                rows.append(Text())
                rows.extend(columns(*graphs))

        # margins and truncation in terminal cells
        for row in rows:
            row.truncate(inner, overflow="ellipsis")
            row.pad_left(gutter)

        return Text("\n", no_wrap=True, overflow="crop").join(rows[:height])


def main():
    if not os.environ.get("KIOSK_OMPHALOS_URL"):
        sys.exit("KIOSK_OMPHALOS_URL is required: copy .env.example to .env")
    monitor = Monitor(os.environ["KIOSK_OMPHALOS_URL"])
    HealthApp(monitor).run(mouse=False)


if __name__ == "__main__":
    main()
