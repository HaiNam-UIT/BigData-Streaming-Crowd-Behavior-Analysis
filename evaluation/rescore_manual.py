"""Reproduce the Plaza manual review tables using only Python 3.11+ and exported CSV.

Example: python rescore_manual.py inputs new_results
Add --reference rules to reproduce the submission's non-independent score.
Both modes leave all recorded annotations intact.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
from fractions import Fraction
import math
from pathlib import Path
import statistics

CAMS = tuple(f'CAM{i:02d}' for i in range(1, 8))
MODELS = ('last_10s', 'mean_60s', 'ewma_60s', 'moving_average', 'arima',
          'lightgbm', 'gru', 'ensemble', 'equal4', 'gru_lightgbm')
FIELDS = ('density_spike', 'gathering', 'counterflow')
TARGETS = ('mean_occupancy', 'flow_crossings')


def require(test, why):
    if not test:
        raise ValueError(why)


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    require(rows and all(None not in r and None not in r.values() for r in rows), path)
    return rows


def write(path, rows):
    with path.open('x', encoding='utf-8-sig', newline='') as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def seconds(tick):
    return f'{tick//600:02d}:{tick//10%60:02d}'


def integer(x):
    require(x.strip().isascii() and x.strip().isdigit(), f'Invalid count {x}')
    return int(x)


def expand(row):
    changes = [tuple(integer(x) for x in pair.split(':')) for pair in row['entry'].split(',')]
    times = [t for t, n in changes]
    require(times == sorted(set(times)) and times[0] == 0 and times[-1] < 100, 'Invalid change points')
    frames = [n for (start, n), end in zip(changes, times[1:] + [100]) for _ in range(end - start)]
    require(len(frames) == 100 and sum(frames) == integer(row['person_ticks']), 'Count integral')
    return frames


def load_grid(root):
    cameras = read(root/'cameras.csv')
    info = {r['camera_id']: (Fraction(r['area_m2']), int(r['frame_offset'])) for r in cameras}
    require(len(cameras) == 7 and set(info) == set(CAMS) and all(a > 0 for a, _ in info.values()), 'Cameras')
    counts, alerts = {}, {}
    for cam in CAMS:
        names = set()
        for mode, start in [('forecast', 14900), ('alerts', 17400)]:
            records = read(root/'labels'/f'{mode}_{cam}.csv')
            require(sorted(int(r['start_tick']) for r in records) == list(range(start, 20900, 100)), cam)
            for r in records:
                t = int(r['start_tick'])
                frame = t + info[cam][1]
                require(r['camera_id'] == cam and int(r['stop_tick']) == t + 100 and
                        (int(r['start_frame']), int(r['stop_frame'])) == (frame, frame+100), 'Frame offset')
                names.add(r['reviewer'].strip().casefold())
                require(r['reviewer'].strip() and r['guideline_version'] == '1.0' and
                        date.fromisoformat(r['date_yyyy_mm_dd']) <= date.today(), 'Metadata')
                if mode == 'forecast':
                    frames = expand(r)
                    counts[cam, t] = (sum(frames), integer(r['forward']), integer(r['reverse']),
                                      sum(n >= 3 for n in frames))
                else:
                    require(all(r[f] in ('yes', 'no', 'uncertain') for f in FIELDS), 'Unconfirmed alert')
                    alerts[cam, t] = r
        require(len(names) == 1, 'Check review provenance for '+cam)
    return info, counts, alerts


def forecast(root, counts, out):
    errors, detail = defaultdict(list), []
    wanted = {(cam, t, m, target) for cam in CAMS for m in (1, 3, 5)
              for t in range(17400, 20901-600*m, 100) for target in TARGETS}
    for row in read(root/'predictions.csv'):
        c, t, m = row['camera_id'], int(row['target_start_tick']), int(row['minutes'])
        target = row['target']
        stop = t + m * 600
        require((c, t, m, target) in wanted and row['protocol'] == 'v7' and row['split'] == 'test'
                and int(row['history_start_tick']) == t-600 and int(row['target_stop_tick']) == stop, 'Test key')
        wanted.remove((c, t, m, target))
        seq = [counts[c, k] for k in range(t, stop, 100)]
        actual = (sum(v[0] for v in seq)/(stop-t) if target == TARGETS[0] else sum(v[1]+v[2] for v in seq))
        for model in MODELS:
            value = float(row[model])
            require(math.isfinite(value), 'Non-finite forecast')
            for group in (c, 'ALL'):
                errors[group, m, target, model].append(value-actual)
            detail.append(dict(camera_id=c, start_tick=t, stop_tick=stop, minutes=m, target=target,
                               method=model, manual=actual, prediction=value, error=value-actual))
    require(not wanted, 'Incomplete test grid')
    scores = []
    for (cam, m, target, model), e in sorted(errors.items()):
        scores.append(dict(camera_id=cam, minutes=m, target=target, method=model, n=len(e),
                           mae=statistics.mean(map(abs, e)), rmse=math.sqrt(statistics.mean(x*x for x in e)),
                           bias=statistics.mean(e)))
    comparison = []
    for pre in read(root/'selected.csv'):
        m, target = int(pre['minutes']), pre['target']
        pool = {r['method']:r for r in scores if r['camera_id']=='ALL' and r['minutes']==m and r['target']==target}
        sel = pool[pre['selected']]
        exploratory = min(pool.values(), key=lambda row: row['mae'])
        require(pre['protocol']=='v7' and int(pre['samples'])==sel['n'], 'Selection scope')
        comparison.append(dict(target=target, minutes=m, n=sel['n'], selected_on_validation=sel['method'],
            v7_reference_mae=pre['test_mae'], manual_mae=sel['mae'], manual_rmse=sel['rmse'],
            baseline_mean60_mae=pool['mean_60s']['mae'], gru_mae=pool['gru']['mae'],
            exploratory_lowest_mae_method=exploratory['method'], exploratory_mae=exploratory['mae']))
    require(len(comparison)==len({(r['minutes'],r['target']) for r in comparison})==6,'Selection keys')
    write(out/'33_forecast_scores.csv', scores)
    write(out/'33_forecast_errors.csv', sorted(detail,key=lambda r:(r['camera_id'],r['start_tick'],r['minutes'],r['target'],r['method'])))
    write(out/'33_validation_vs_manual.csv', comparison)


def reference_rows(info, counts, labels):
    """One set of tests for the review interface and the rule-based reference."""
    for (cam,t), row in sorted(labels.items()):
        current = counts[cam,t]
        past = [counts[cam,t-j*100] for j in range(1,7)]
        previous = Fraction(sum(x[0] for x in past),600)
        now = Fraction(current[0],100)
        gain = now - previous
        threshold = max(1, previous/2, info[cam][0]/25)
        f, r = sum(x[1] for x in past), sum(x[2] for x in past)
        old, new = (current[1], current[2]) if f > r else (current[2], current[1])
        reverse = f+r>=6 and 4*max(f,r)>=3*(f+r) and new>=2 and new>old
        # This is a necessary count condition only. CSV cannot prove spatial proximity.
        possible = min(past[0][3], current[3])>=70
        flags = []
        for field, test in [('density_spike',gain>=threshold), ('counterflow',reverse)]:
            if row[field]!='uncertain' and (row[field]=='yes')!=test:
                flags.append(field)
        if row['gathering']=='yes' and not possible:
            flags.append('gathering')
        details = dict(camera_id=cam,start_tick=t,time_start=seconds(t),time_stop=seconds(t+100),
            task33_slot=(t-14900)//100+1,task34_slot=(t-17400)//100+1,
            **{k:row[k] for k in FIELDS}, mean_prev60=float(previous),mean_now=float(now),
            gain=float(gain),required_gain=float(threshold),density_threshold=int(gain>=threshold),
            forward_prev60=f,reverse_prev60=r,forward=current[1],reverse=current[2],counterflow_threshold=int(reverse),
            frames_ge3_prev=past[0][3],frames_ge3_now=current[3],gathering_count_possible=int(possible),
            review='|'.join(flags))
        yield (cam,t), details


def audit(info, counts, labels, out):
    results, marked = [], set()
    for key, row in reference_rows(info, counts, labels):
        results.append(row)
        if row['review']:
            marked.add(key)
    write(out/'34_consistency.csv',results)
    return marked


def rule_reference(info, counts, labels, out):
    """Only the two numeric criteria can be fully derived from counts."""
    targets, checks = {}, []
    for key, row in reference_rows(info, counts, labels):
        require(all(row[k] in ('yes','no') for k in FIELDS),
                'Rules mode requires resolved labels. Use recorded mode for uncertain cases.')
        row['density_spike'] = 'yes' if row.pop('density_threshold') else 'no'
        row['counterflow'] = 'yes' if row.pop('counterflow_threshold') else 'no'
        # Enough people does not establish that they stood within 1.5 metres.
        if not row['gathering_count_possible']:
            row['gathering'] = 'no'
        row.pop('review')
        targets[key] = {k: row[k] for k in FIELDS}
        checks.append(row)
    write(out/'34_consistency.csv', checks)
    return targets


def alerts(root, labels, marked, out, *, normalized=False):
    predictions = read(root/'alert_flags.csv')
    index = {(r['camera_id'],int(r['start_tick'])):r for r in predictions}
    require(labels.keys()==index.keys() and len(predictions)==len(index),'Alert keys')
    windows = []
    for (cam,t), row in sorted(labels.items()):
        pred = index[cam,t]
        require(pred['isolated']=='True' and pred['status']=='scored' and pred['split']=='test' and
                {pred['rule_active'],pred['flag']} <= {'True','False'},'Alert scope')
        a, b = pred['rule_active']=='True', pred['flag']=='True'
        values = [row[k] for k in FIELDS]
        target = True if 'yes' in values else None if 'uncertain' in values else False
        window = dict(camera_id=cam,start_tick=t,target=target,rules=a,forest=b,union=a or b)
        if not normalized:
            window['check_video'] = (cam,t) in marked
        windows.append(window)
    scores = []
    scopes = ('rule_normalized_not_independent',) if normalized else ('as_recorded','excluding_flagged')
    for subset in scopes:
        for c in ('ALL',*CAMS):
            keep = [w for w in windows if (c=='ALL' or w['camera_id']==c) and w['target'] is not None
                    and (subset!='excluding_flagged' or not w['check_video'])]
            for method in ('rules','forest','union'):
                matrix=Counter((w['target'],w[method]) for w in keep)
                tp,fp,fn,tn=[matrix[k] for k in [(True,True),(False,True),(True,False),(False,False)]]
                scores.append(dict(scope=subset,camera_id=c,method=method,n=len(keep),tp=tp,fp=fp,fn=fn,tn=tn,
                    precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn) if tp+fn else None,
                    f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None))
    write(out/'34_alert_windows.csv',windows)
    write(out/'34_alert_scores.csv',scores)


def evaluate(root,out, *, reference='recorded'):
    require(reference in ('recorded','rules'), 'Unknown reference')
    info, counts, labels = load_grid(root)
    out.mkdir(exist_ok=False)
    forecast(root,counts,out)
    if reference == 'rules':
        targets = rule_reference(info,counts,labels,out)
        alerts(root,targets,set(),out,normalized=True)
        return len(targets)
    marked=audit(info,counts,labels,out)
    alerts(root,labels,marked,out)
    return len(marked)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputs',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--reference', choices=('recorded','rules'), default='recorded',
                        help='Use recorded labels (default) or the non-independent submission reference.')
    args=parser.parse_args()
    description = 'Reference windows scored' if args.reference=='rules' else 'Windows requiring review'
    print(description, evaluate(args.inputs,args.output,reference=args.reference))
