"""Evaluate presence of any adjudicated event in each held-out 10 s interval."""
import argparse
import json
from pathlib import Path

import pandas as pd

from evaluation.replay_alerts import TYPES, UPDATED
from training.train_gd54 import OUT

COLUMNS = dict(zip(TYPES, ["density_spike", "gathering", "counterflow"]))


def metrics(labels, flags):
    tp = int((labels & flags).sum())
    fp = int((~labels & flags).sum())
    fn = int((labels & ~flags).sum())
    return dict(tp=tp, fp=fp, fn=fn, tn=int((~labels & ~flags).sum()),
                precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None,
                f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None)


def evaluate(df, template, reviews, events):
    if (reviews.sample_id.duplicated().any() or set(reviews.sample_id) != set(template.sample_id)
            or not reviews.reviewer.str.strip().ne("").all()
            or not reviews[list(COLUMNS.values())].isin(["yes", "no"]).all().all()):
        raise ValueError("Require complete adjudicated reviews with no unresolved labels")
    refs = template.set_index("sample_id")
    labels = reviews.set_index("sample_id")
    confirmed = set()
    for e in events.itertuples():
        ref = refs.loc[e.sample_id]
        if (e.camera_id != ref.camera_id or e.event_type not in TYPES or not e.reviewer.strip()
                or not ref.start_tick <= e.start_tick < e.stop_tick <= ref.stop_tick):
            raise ValueError("Invalid event interval or camera")
        confirmed.add((e.sample_id, e.event_type))
    for key, row in labels.iterrows():
        for kind, col in COLUMNS.items():
            if (row[col] == "yes") != ((key, kind) in confirmed):
                raise ValueError("Inconsistent event labels")
    test = df[df.isolated & df.split.eq("test") & df.status.eq("scored")].copy()
    if test.empty:
        raise ValueError("Empty test")
    truth = []
    for row in test.itertuples():
        t = row.start_tick
        mask = (template.camera_id == row.camera_id) & (template.start_tick <= t) & (template.stop_tick >= t+100)
        if mask.sum() != 1:
            raise ValueError("Missing or duplicate review coverage")
        hit = (events.camera_id == row.camera_id) & (events.start_tick < t+100) & (events.stop_tick > t)
        truth.append(bool(hit.any()))
    target = pd.Series(truth, index=test.index)
    return dict(windows=len(test), positive=int(target.sum()), forest=metrics(target, test.flag),
                rules=metrics(target, test.rule_active), union=metrics(target, test.flag | test.rule_active))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", required=True, type=Path)
    parser.add_argument("--events", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    result = evaluate(pd.read_csv(args.out / "comparison.csv"), pd.read_csv(UPDATED / "review_template.csv"),
                      pd.read_csv(args.reviews, keep_default_na=False), pd.read_csv(args.events, keep_default_na=False))
    (args.out / "metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(result)
