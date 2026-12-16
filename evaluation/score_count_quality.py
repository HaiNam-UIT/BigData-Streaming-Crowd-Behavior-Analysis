"""Score reviewed segments only. A decision at tick t belongs to the bin ending at t."""
import argparse
import json

import pandas as pd

from evaluation.replay_count_quality import FIXED, OUT


def score(tasks, labels, windows):
    keys = ["sample_id", "camera_id", "start_tick", "stop_tick"]
    if not labels.sample_id.is_unique or not tasks.sample_id.is_unique:
        raise ValueError("Duplicate review IDs")
    reviewed = labels.merge(tasks[keys], on=keys, validate="one_to_one")
    if len(reviewed) != len(labels):
        raise ValueError("Unknown sample or changed interval")
    bins = {cam: g.sort_values("start_tick") for cam, g in windows.groupby("camera_id")}
    tp = fp = fn = tn = extra = no_data = unsure = 0
    delays = []
    for r in reviewed.astype(object).fillna("").itertuples():
        pair = (str(r.occlusion).strip().lower(), str(r.undercount).strip().lower())
        if set(pair) - {"yes", "no", "unsure", ""}:
            raise ValueError(f"Invalid label for {r.sample_id}")
        if "" in pair or not str(r.reviewer).strip():
            continue
        if "unsure" in pair:
            unsure += 1
            continue
        group = bins[r.camera_id]
        part = group[group.start_tick.between(r.start_tick, r.stop_tick-100)]
        if list(part.start_tick) != list(range(r.start_tick, r.stop_tick, 100)):
            raise ValueError(f"Missing decisions for {r.sample_id}")
        if (part.status == "NO_DATA").any():
            no_data += 1
            continue
        positive = pair == ("yes", "yes")
        predicted = bool(part.active.any())
        if positive:
            if predicted:
                tp += 1
                extra += int(not part.baseline_active.astype("string").fillna("").str.strip().ne("").any())
            else:
                fn += 1
            if str(r.onset_tick).strip():
                onset = float(r.onset_tick)
                if not onset.is_integer() or not r.start_tick <= onset < r.stop_tick:
                    raise ValueError(f"Invalid onset for {r.sample_id}")
                opened = part.loc[part.opened, "start_tick"] + 100
                after = opened[opened >= onset]
                if len(after):
                    delays.append((int(after.iloc[0]) - int(onset))/10)
        elif predicted:
            fp += 1
        else:
            tn += 1
    scored = tp + fp + fn + tn
    return dict(total=len(tasks), scored=scored, unreviewed=len(tasks)-scored-no_data-unsure,
                excluded_unsure=unsure, excluded_no_data=no_data,
                tp=tp if scored else None, fp=fp if scored else None,
                fn=fn if scored else None, tn=tn if scored else None,
                tp_without_other_alerts=extra if scored else None,
                precision=tp/(tp+fp) if tp+fp else None, recall=tp/(tp+fn) if tp+fn else None,
                false_positive_rate=fp/(fp+tn) if fp+tn else None, matched_delays_s=delays)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("labels", help="Completed copy of blind_template.csv")
    args = parser.parse_args()
    result = score(pd.read_csv(FIXED / "review_template.csv"), pd.read_csv(args.labels),
                   pd.read_csv(OUT / "windows.csv"))
    print(json.dumps(result, indent=2))
