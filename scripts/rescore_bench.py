"""Offline re-read benchmark: time and text for one model on every FLEURS clip.

No streaming, translation or network; one clip at a time. Shows whether a
second-pass model is accurate enough and fast enough before a real-time run.
Score the output with scripts/fair_wer.py.
"""
import argparse
import hashlib
import json
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_caption_trace import percentile
from worker.rescore import Rescorer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', required=True)
    ap.add_argument('--threads', type=int, default=1)
    ap.add_argument('--language', default='en')
    ap.add_argument('--fixtures', default='/fixtures')
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    root = Path(args.fixtures)
    rows = [r for r in json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
            if r['language'] == args.language]
    rescorer = Rescorer(args.model, threads=args.threads)
    results = []
    for row in rows:
        path = root / row['file']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row['sha256']
        with wave.open(str(path), 'rb') as f:
            pcm = f.readframes(f.getnframes())
        # Match the live worker input: voiced audio plus 200 ms of silence.
        text, ms = rescorer.transcribe(pcm + bytes(6400), args.language)
        results.append({'phrase_id': row['phrase_id'], 'language': args.language,
                         'reference': row['transcript'], 'source_text': text,
                         'rescore_ms': ms, 'audio_ms': row['duration_ms']})
        print(row['phrase_id'], ms, 'ms |', text[:70], flush=True)
    times = [r['rescore_ms'] for r in results]
    summary = {'model': args.model, 'threads': args.threads, 'clips': len(results),
               'p50_ms': round(percentile(times, 50), 1), 'p95_ms': round(percentile(times, 95), 1),
               'max_ms': max(times), 'empty': sum(not r['source_text'] for r in results)}
    Path(args.out).write_text(json.dumps({'summary': summary, 'rows': results},
                                         ensure_ascii=False, indent=2), encoding='utf-8')
    print('SUMMARY', json.dumps(summary), flush=True)


if __name__ == '__main__':
    main()
