"""Verify each local run all the way to the first browser paint."""
import argparse
import json
from pathlib import Path

from evaluation.report_gd62 import audit, matrix


def run(root):
    runs = []
    for folder in sorted(root.glob("gd3bench-full-*")):
        info = json.loads((folder / "trial.json").read_bytes())
        delivery = json.loads((folder / "delivery.verified.json").read_bytes())
        if delivery["records"] != info["ticks"] * info["cameras"] or delivery["missing_events"]:
            raise ValueError("Incomplete delivery")
        row = audit(folder)
        row["trigger_seconds"] = info["trigger_seconds"]
        runs.append(row)
        print(row["session"], row["fps"], row["live"]["e2e_ms"], flush=True)
    if not runs:
        raise ValueError("No complete runs")
    if len(runs) == 3:
        matrix(runs)
    with (root / "report.json").open("x", encoding="utf8") as f:
        json.dump(runs, f, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    run(parser.parse_args().root)
