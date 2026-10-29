"""Validate E2E caption results from calibrated client trace JSONL.

Each line must contain {phrase_id, direction, phrase_end_ms, rendered_ms}.
Use rendered_ms=null for failures/timeouts. Times must use a synchronized or
calibrated clock; endpoint/server emission times are NOT valid substitutes.
"""
import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path


def percentile(values, pct):
    if not values:
        return None
    data = sorted(values)
    position = (len(data) - 1) * pct / 100
    low = math.floor(position)
    high = math.ceil(position)
    return data[low] + (data[high] - data[low]) * (position - low)


def summarize(rows):
    delivered = []
    missing = 0
    invalid = 0
    for row in rows:
        ended = row.get('phrase_end_ms')
        rendered = row.get('rendered_ms')
        if rendered is None:
            missing += 1
        elif not isinstance(ended, (int,float)) or not isinstance(rendered,(int,float)) or rendered < ended:
            invalid += 1
        else:
            delivered.append(rendered-ended)
    return {
        'submitted': len(rows), 'rendered': len(delivered),
        'missing': missing, 'invalid': invalid,
        'coverage_pct': round(100*len(delivered)/len(rows),2) if rows else 0,
        'p50_ms': round(percentile(delivered,50),1) if delivered else None,
        'p95_ms': round(percentile(delivered,95),1) if delivered else None,
        'max_ms': round(max(delivered),1) if delivered else None,
        'caption_p95_pass_candidate': bool(len(rows)>=100 and missing==0 and invalid==0 and percentile(delivered,95)<=3000),
        'WARNING': 'Candidate only; must confirm trace clock calibration, both directions, two simultaneous calls and 4G shaping.'
    }


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('file',type=Path,help='calibrated phrase-to-render trace JSONL')
    a=parser.parse_args()
    rows=[json.loads(s) for s in a.file.read_text().splitlines() if s.strip()]
    ids=[r.get('phrase_id') for r in rows]
    if None in ids or len(set(ids))!=len(ids):
        raise SystemExit('Every row needs a unique phrase_id; no duplicates')
    groups=defaultdict(list)
    for row in rows: groups[row.get('direction','unknown')].append(row)
    print(json.dumps({'overall':summarize(rows),'by_direction':{key:summarize(group) for key,group in groups.items()}},indent=2))


if __name__=='__main__':
    main()
