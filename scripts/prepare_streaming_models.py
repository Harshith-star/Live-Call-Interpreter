"""One-time Vosk model download for the latency experiment; not a live request."""
import argparse
import hashlib
import json
import urllib.request
import zipfile
from pathlib import Path

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--out',default='.deploy/streaming-models');args=ap.parse_args()
    root=Path(args.out).resolve();root.mkdir(parents=True,exist_ok=True);manifest=[]
    for name in ('vosk-model-small-en-us-0.15','vosk-model-small-hi-0.22'):
        url='https://alphacephei.com/vosk/models/'+name+'.zip';archive=root/(name+'.zip')
        if not archive.exists():
            print('Downloading',name,flush=True)
            with urllib.request.urlopen(url,timeout=60) as src,archive.with_suffix('.part').open('wb') as dst:
                while chunk:=src.read(1024*1024):dst.write(chunk)
            archive.with_suffix('.part').replace(archive)
        if not (root/name).exists():
            with zipfile.ZipFile(archive) as zipped:
                for item in zipped.infolist():
                    target=(root/item.filename).resolve()
                    if root not in target.parents:raise ValueError('Unsafe archive path')
                zipped.extractall(root)
        manifest.append({'name':name,'url':url,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'license':'Apache-2.0'})
        print('Ready',name,flush=True)
    (root/'sources.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')

if __name__=='__main__':main()
