"""Provisional model-reviewed GD5 scores, separate from adjudicated score_gd54."""
import json
from hashlib import sha256
from itertools import product

import pandas as pd

from evaluation.score_gd54 import COLUMNS, metrics
from spatial.plaza import ROOT, CAMERAS

RUNS = ROOT / "artifacts/runs"
DEST = RUNS / "gd5_test_audit"
REVIEW = ROOT / "docs/gd5-test-review.csv"


def decisions(comparison, template, reviews, events, edits):
    test = comparison.loc[comparison.isolated & comparison.split.eq("test")
                          & comparison.status.eq("scored")].copy()
    keys = ["camera_id", "start_tick"]
    if test.duplicated(keys).any() or set(zip(test.camera_id, test.start_tick)) != {
            (cam, t) for cam in CAMERAS for t in range(17400, 20900, 100)}:
        raise ValueError("Expected all 245 isolated test windows")
    if any(test[k].dtype != bool for k in ("flag", "rule_active")):
        raise ValueError("Invalid prediction flags")
    refs = template.set_index("sample_id")
    labels = reviews.set_index("sample_id")
    replacements = edits.set_index(["sample_id", "start_tick", "field"])
    if not all(df.index.is_unique for df in (refs, labels, replacements)):
        raise ValueError("Duplicate review keys")
    if set(labels.index) != set(refs.index) or len(refs) != 490:
        raise ValueError("Wrong sample set")
    mapping = {}
    for sid, ref in refs.iterrows():
        r = labels.loc[sid]
        if any(r[field] != ref[field] for field in ("camera_id", "zone_id", "start_tick", "stop_tick",
                                                     "video", "start_frame", "stop_frame", "context_frame")):
            raise ValueError(f"Changed review boundaries for {sid}")
        for t in range(ref.start_tick, ref.stop_tick, 100):
            key = (r.camera_id, t)
            if key in mapping or t+100 > r.stop_tick:
                raise ValueError("Invalid sample intervals")
            mapping[key] = sid
    hits = set()
    for e in events.itertuples():
        ref = refs.loc[e.sample_id]
        if (e.camera_id != ref.camera_id or not ref.start_tick <= e.start_tick < e.stop_tick <= ref.stop_tick
                or not e.reviewer.strip() or e.event_type not in COLUMNS):
            raise ValueError("Invalid event")
        hits.add((e.sample_id, COLUMNS[e.event_type]))
    used = set()
    rows = []
    for w in test.itertuples():
        t = w.start_tick
        sid = mapping[w.camera_id, t]
        r = labels.loc[sid]
        if r.priority != "test" or not r.reviewer.strip() or r.zone_id != w.zone_id:
            raise ValueError("Unreviewed test segment")
        vals = {}
        for kind, col in COLUMNS.items():
            label = r[col]
            if label not in ("yes", "no", "uncertain") or ((label == "yes") != ((sid, col) in hits)):
                raise ValueError(f"Inconsistent event for {sid} {kind}")
            if label == "uncertain":
                key = (sid, t, col)
                if key not in replacements.index:
                    raise ValueError(f"Missing review decision {key}")
                change = replacements.loc[key]
                if (change.stop_tick != t+100 or change.decision not in ("yes", "no", "uncertain")
                        or not change.reviewer.strip() or not change.reason.strip()):
                    raise ValueError("Invalid audit decision")
                used.add(key)
                vals[col] = change.decision
            else:
                overlaps = ((events.sample_id == sid) & (events.event_type == kind)
                            & (events.start_tick < t+100) & (events.stop_tick > t))
                vals[col] = "yes" if overlaps.any() else "no"
        target = "yes" if "yes" in vals.values() else "uncertain" if "uncertain" in vals.values() else "no"
        rows.append(dict(sample_id=sid, camera_id=w.camera_id, start_tick=t, stop_tick=t+100,
                         **vals, target=target, rules=w.rule_active, forest=w.flag, union=w.rule_active or w.flag,
                         original_complete=all(r[c] != "uncertain" for c in COLUMNS.values())))
    if used != set(replacements.index):
        raise ValueError("Unmatched review edit")
    return pd.DataFrame(rows).sort_values(keys).reset_index(drop=True)


def summarize(df):
    if not df.target.isin(["yes", "no"]).all():
        raise ValueError("Unresolved label in score")
    labels = df.target.eq("yes")
    return dict(windows=len(df), positive=int(labels.sum()),
                **{col: metrics(labels, df[col]) for col in ("rules", "forest", "union")})


def report(rows):
    mask = rows.target.eq("uncertain")
    valid = rows[~mask]
    scenarios = {}
    if mask.sum() > 10:
        raise ValueError("Too many unresolved windows to enumerate all scenarios")
    for values in product(["no", "yes"], repeat=int(mask.sum())):
        other = rows.copy()
        other.loc[mask, "target"] = list(values)
        scenarios["/".join(values)] = summarize(other)
    return dict(source="Automated model review only, historical reference before manual Task 34", original=summarize(rows[rows.original_complete]),
                complete_segments_only=summarize(rows[~rows.sample_id.isin(rows.loc[mask, "sample_id"])]),
                reviewed=summarize(valid), resolved_segments=int(rows.groupby("sample_id").target.apply(
                    lambda x: not x.eq("uncertain").any()).sum()),
                cameras={cam: summarize(g) for cam, g in valid.groupby("camera_id")},
                uncertain=rows.loc[mask, ["sample_id", "start_tick"]].to_dict("records"),
                scenarios=scenarios)


if __name__ == "__main__":
    dot = RUNS / "dot_review"
    sources = [DEST / "replay/comparison.csv", DEST / "rules/review_template.csv",
               dot / "gd5_reviews.csv", dot / "gd5_events.csv", REVIEW]
    for name in ["windows.csv", "alerts.csv"]:
        if (DEST / "rules" / name).read_bytes() != (RUNS / "gd53_fixed" / name).read_bytes():
            raise ValueError("GD5.3 replay differs from reference")
    rows = decisions(*(pd.read_csv(f, keep_default_na=False) for f in sources))
    result = report(rows)
    result["sha256"] = {f.name: sha256(f.read_bytes()).hexdigest() for f in sources}
    rows.to_csv(DEST / "test_windows.csv", index=False)
    (DEST / "metrics_ai.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(result["reviewed"])
    print(result["uncertain"])
    for k, v in result["scenarios"].items():
        print(k, {col: round(v[col]["f1"], 4) for col in ("rules", "forest", "union")})
