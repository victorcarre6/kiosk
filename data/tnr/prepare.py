"""Prepare, validate and freeze the data on the authenticated starting tree."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
import shutil
from statistics import mean
from tempfile import TemporaryDirectory

from scenarios import BASELINE, DATA, full_game, observe


MUTATIONS = {
    "carte-cyber": ("kiosk-status.py", '"Argos Cyber"', '"Activité manquante"'),
    "motif-http": ("kiosk-status.py", 'f"HTTP {code}" if code', '"Sonde" if code'),
    "bearer": ("kiosk-control.py", "bool(TOKEN) and hmac.compare_digest(provided, expected)", "bool(TOKEN)"),
    "probes": ("live-logs.sh", "grep --line-buffered -Eiv", "grep --line-buffered -Ei"),
}


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def verify_source(root):
    for entry in (DATA / "source.sha256").read_text().splitlines():
        expected, filename = entry.split("  ", 1)
        if hashlib.sha256((root / filename).read_bytes()).hexdigest() != expected:
            raise ValueError(f"File {filename} differs from the frozen runtime")


def sample_game(units):
    profiles = defaultdict(list)
    for unit in units:
        profiles[unit["profile"]].append(unit)
    rng = random.Random(28112026)
    return sorted(
        (unit for profile in sorted(profiles) for unit in rng.sample(profiles[profile], 3)),
        key=lambda unit: unit["id"],
    )


def interval(values, rng):
    means = sorted(mean(rng.choices(values, k=len(values))) for _ in range(2000))
    return means[50], means[1949]


def validate(units, sample, full, root):
    profiles = defaultdict(list)
    for unit in units:
        profiles[unit["profile"]].append(unit["id"])
    sample_ids = {unit["id"] for unit in sample}
    if len(sample) != 21 or len(sample_ids) != 21 or any(
        len(sample_ids.intersection(ids)) != 3 for ids in profiles.values()
    ):
        raise ValueError("Couverture hors plan")
    if any(result["metrics"]["contract_score"] != 1 for result in full.values()):
        failed = [key for key, value in full.items() if value["metrics"]["contract_score"] != 1]
        raise ValueError(f"Oracles failing on the starting code: {failed}")

    # interval per profile, without splitting the two sizes of a Health unit
    rng = random.Random(28112027)
    results = {}
    for profile, ids in sorted(profiles.items()):
        results[profile] = {}
        selected = sample_ids.intersection(ids)
        for metric in sorted(full[ids[0]]["metrics"]):
            values = {key: full[key]["metrics"][metric] for key in ids}
            low, high = interval(list(values.values()), rng)
            measured = mean(values[key] for key in sorted(selected))
            if not low <= measured <= high:
                raise ValueError(f"{profile}/{metric}: {measured} hors de [{low}, {high}]")
            results[profile][metric] = {"full": mean(values.values()), "95%": [low, high], "sample": measured}

    # a mutated copy, then an independent measure of both sets
    mutations = {}
    for name, (filename, before, after) in MUTATIONS.items():
        with TemporaryDirectory(prefix="kiosk-mutation-") as directory:
            changed_tree = Path(directory) / "runtime"
            shutil.copytree(root, changed_tree)
            path = changed_tree / filename
            path.chmod(path.stat().st_mode | 0o200)
            content = path.read_text()
            if before not in content:
                raise ValueError(f"Mutation {name} inapplicable")
            path.write_text(content.replace(before, after))
            mutations[name] = {}
            for label, game in (("full", units), ("sample", sample)):
                changed = dict(observe(changed_tree, game))
                changed_count = sum(value["sha256"] != full[key]["sha256"] for key, value in changed.items())
                score = mean(row["metrics"]["contract_score"] for row in changed.values())
                if changed_count == 0 or score >= 1:
                    raise ValueError(f"Mutation {name} invisible dans {label}")
                mutations[name][label] = {"changed": changed_count, "score": score}

    return {"coverage": {profile: len(sample_ids.intersection(ids)) for profile, ids in profiles.items()},
            "intervals": results, "mutations": mutations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("measure", "draw", "validate", "freeze"))
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    options = parser.parse_args()
    root = options.baseline.resolve()
    verify_source(root)
    units = full_game()
    if options.action == "measure":
        save(DATA / "full-metrics.json", dict(observe(root, units)))
    elif options.action == "draw":
        save(DATA / "sample.json", sample_game(units))
    elif options.action == "validate":
        sample = json.loads((DATA / "sample.json").read_text())
        full = json.loads((DATA / "full-metrics.json").read_text())
        save(DATA / "validation.json", validate(units, sample, full, root))
    else:
        sample = json.loads((DATA / "sample.json").read_text())
        full = json.loads((DATA / "full-metrics.json").read_text())
        expected = {unit["id"]: full[unit["id"]] for unit in sample}
        result = dict(observe(root, sample))
        if result != expected:
            raise ValueError("The new measure differs from the frozen full set")
        save(DATA / "reference.json", result)


if __name__ == "__main__":
    main()
