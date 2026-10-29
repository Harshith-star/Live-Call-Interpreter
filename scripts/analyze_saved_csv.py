"""Analyze exported PS1 latency CSV. Only measures diagnostic estimates, not official rubric."""
import csv
import math
import sys
from collections import defaultdict


def percentile(data, p):
    data=sorted(data)
    if not data: return None
    pos=(len(data)-1)*p
    low=math.floor(pos)
    return round(data[low]+(data[math.ceil(pos)]-data[low])*(pos-low),2)


def main(filepath):
    data=defaultdict(list)
    with open(filepath, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            try:data[r['metric']].append(float(r['value']))
            except (KeyError,ValueError):pass
    print('PS1 stored diagnostics, not official phrase-end benchmark')
    for k,v in sorted(data.items()):
        print(f'{k:36s} count={len(v):4d} p50={percentile(v,.5):10} p95={percentile(v,.95):10} max={max(v):10.2f}')
    print('Missing phrases require separately instrumented input fixture IDs; never infer from delivered captions alone.')


if __name__=='__main__':
    if len(sys.argv)!=2: raise SystemExit('Usage: python scripts/analyze_saved_csv.py exported.csv')
    main(sys.argv[1])
