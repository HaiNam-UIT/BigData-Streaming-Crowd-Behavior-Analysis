"""Reproduce previously published model outputs. Does not create any human labels."""
import argparse
from collections import defaultdict
from pathlib import Path

from evaluation import manual_alerts as alerts, manual_forecast as forecast
from evaluation.human_review import ROOT, report, rows


def verify():
    runs = ROOT / 'artifacts/runs'
    zones = {(r['camera_id'], int(r['start_tick'])): r for r in rows(runs/'gd51/zones_10s.csv')}
    flows = defaultdict(dict)
    # Attribute each crossing to the event, not the subsequent confirmation.
    for item in rows(runs/'cam07_review/v7/series/lines_10s.csv'):
        if item['line_type'] == 'flow':
            flows[item['camera_id'], int(item['start_tick'])][item['direction']] = item['crossings']
    data = list(forecast.grid(forecast.CAMS))
    for r in data:
        k = r['camera_id'], r['start_tick']
        r.update(person_ticks=zones[k]['person_ticks'], forward=int(float(flows[k]['FORWARD'])),
                 reverse=int(float(flows[k]['REVERSE'])))
    scores, detail = forecast.compare(data, rows(forecast.DEFAULT))
    ref = {(int(x['minutes']), x['target'], x['method']): x
           for x in rows(forecast.DEFAULT.parent/'scores.csv') if x['split']=='test' and x['protocol']=='v7'}
    compared = 0
    for x in scores:
        if x['camera_id'] == 'ALL':
            y = ref[x['minutes'], x['target'], x['method']]
            compared += 1
            if not (abs(x['mae']-float(y['MAE'])) < 1e-5 and abs(x['rmse']-float(y['RMSE'])) < 1e-5):
                raise ValueError(f"Forecast score mismatch {x}")
    if compared != len(ref) or compared != 60 or len(detail) != 7560:
        raise ValueError("Forecast coverage mismatch")
    audit = {(r["camera_id"], int(r["start_tick"])): r for r in rows(ROOT/'docs/gd5-test-windows.csv')}
    labels = list(forecast.grid(forecast.CAMS, 17400))
    for item in labels:
        origin = audit[item["camera_id"], item["start_tick"]]
        item.update({k: origin[k] for k in alerts.FIELDS})
    _, windows = alerts.compare(labels, rows(alerts.DEFAULT))
    skipped = sum(x["target"] is None for x in windows)
    if skipped != 2 or len(windows) != 245:
        raise ValueError("Alert coverage mismatch")
    for row in windows:
        origin = audit[row["camera_id"], row["start_tick"]]
        if row['target'] != {'yes': True, 'no': False, 'uncertain': None}[origin['target']] or any(
                str(row[key]) != origin[key] for key in ['rules', 'forest', 'union']):
            raise ValueError(f"Alert mismatch {row}")
    return dict(scope="Reproduction only. V7 forecast targets and historical AI alert review.",
                human_labels=0, forecast_predictions=len(detail), matched_mae_rmse_pairs=compared,
                absolute_tolerance=1e-5, matched_alert_windows=len(windows), skipped_uncertain=skipped)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output_json', type=Path)
    report(parser.parse_args().output_json, verify())
