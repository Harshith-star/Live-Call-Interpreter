"""One-time download of second-pass (re-read) models; not a live request.

Records the exact Hugging Face commit of each download in sources.json so a
rerun can be pinned with --revision. Run on a machine with network access:
    python scripts/prepare_rescore_models.py --out models/rescore
"""
import argparse
import json
from pathlib import Path

from huggingface_hub import HfApi, snapshot_download

SOURCES = {
    'whisper-base.en': {'repo': 'Systran/faster-whisper-base.en', 'patterns': None, 'license': 'MIT'},
    'moonshine-base': {'repo': 'UsefulSensors/moonshine', 'license': 'MIT',
                       'patterns': ['onnx/merged/base/float/*']},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='.deploy/rescore-models')
    ap.add_argument('models', nargs='*', default=list(SOURCES))
    args = ap.parse_args()
    root = Path(args.out).resolve()
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / 'sources.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {}
    for name in args.models:
        source = SOURCES[name]
        revision = HfApi().model_info(source['repo']).sha
        print('Downloading', name, 'from', source['repo'], 'at', revision, flush=True)
        snapshot_download(source['repo'], revision=revision, local_dir=root / name,
                          allow_patterns=source['patterns'])
        manifest[name] = {'repo': source['repo'], 'revision': revision, 'license': source['license']}
        print('Ready', name, flush=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
