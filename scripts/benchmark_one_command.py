"""One-step reproducible FLEURS fixture preparation + real browser caption benchmark."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path('/app')
FIXTURES = ROOT / 'benchmark-fixtures'
RESULTS = ROOT / 'results'


def run(command):
    print('\n>', ' '.join(map(str, command)), flush=True)
    subprocess.run(list(map(str, command)), check=True, cwd=ROOT)


def main():
    RESULTS.mkdir(parents=True, exist_ok=True)
    manifest = FIXTURES / 'manifest.json'
    samples = []
    if manifest.exists():
        samples = json.loads(manifest.read_text(encoding='utf-8'))
    if len(samples) < 100 or {r['language'] for r in samples} != {'en', 'hi'}:
        print('Downloading and preparing 120 actual FLEURS audio phrases (one-time).', flush=True)
        run([sys.executable, 'scripts/prepare_fleurs.py', '--per-language', '60', '--max-seconds', '7.5'])
    else:
        print(f'Reusing {len(samples)} cached speech fixtures.', flush=True)
    url = os.environ['BENCH_URL'].rstrip('/')
    print('Testing two concurrent rooms; each language has 60 fixtures.', flush=True)
    run([sys.executable, 'scripts/bench_browser.py', '--url', url,
         '--calls', '2', '--fixtures', FIXTURES,
         '--out', RESULTS/'browser_trace.jsonl'])
    print('\nSaved raw trace, summary, and sources in ./results and ./benchmark-fixtures.', flush=True)


if __name__ == '__main__':
    main()
