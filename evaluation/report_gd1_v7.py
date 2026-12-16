"""Write a standalone Vietnamese comparison with camera, line and split filters."""
import argparse
import json
from pathlib import Path

import pandas as pd

from evaluation.benchmark_plaza_models import V7_MODELS


def render(directory):
    report = json.loads((directory / "summary.json").read_bytes())
    clips = pd.read_csv(directory / "clips.csv")
    report["clips"] = json.loads(clips.to_json(orient="records"))
    report["photos"] = {
        model: json.loads(pd.read_csv(directory / model / "photos.csv").to_json(orient="records"))
        for model in V7_MODELS
    }
    template = Path(__file__).with_name("gd1_v7.html").read_text(encoding="utf8")
    data = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    (directory / "index.html").write_text(template.replace("__REPORT__", data), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    render(parser.parse_args().out)
