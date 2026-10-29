"""One-time download of bounded FLEURS samples to a reproducible local fixture manifest.

Install optional benchmark dependencies first. This is an offline fixture *preparation*
step; it is not called by the live inference service.
"""
import argparse
import hashlib
import json
import wave
import io
import urllib.request
from pathlib import Path

import numpy as np


def pcm16(samples):
    audio = np.asarray(samples, dtype=np.float32)
    return np.clip(audio, -1, 1).astype(np.float32)


def store_wav(path, audio, sample_rate):
    if sample_rate != 16000:
        raise ValueError(f'Expected FLEURS 16 kHz; got {sample_rate} Hz')
    values = (pcm16(audio) * 32767).astype('<i2')
    # Deterministic silence trim; retain 30 ms to avoid cutting final phoneme.
    activity = np.where(np.abs(values) >= 280)[0]
    if len(activity):
        end = min(len(values), int(activity[-1]) + 480)
        values = values[:end]
    with wave.open(str(path), 'wb') as dest:
        dest.setnchannels(1)
        dest.setsampwidth(2)
        dest.setframerate(16000)
        dest.writeframes(values.tobytes())
    return len(values) / 16000


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='benchmark-fixtures')
    parser.add_argument('--per-language', type=int, default=60)
    parser.add_argument('--max-seconds', type=float, default=7.5)
    args=parser.parse_args()
    from datasets import load_dataset, Audio
    import soundfile as sf
    root=Path(args.output)
    root.mkdir(parents=True, exist_ok=True)
    manifest=[]
    for code, config in [('en','en_us'),('hi','hi_in')]:
        print('Streaming FLEURS',config,flush=True)
        count=0
        # Use published Parquet, not executable dataset scripts or TorchCodec.
        api=f'https://huggingface.co/api/datasets/google/fleurs/tree/refs%2Fconvert%2Fparquet/{config}/test'
        with urllib.request.urlopen(api, timeout=60) as response:
            paths=[r['path'] for r in json.load(response) if r['path'].endswith('.parquet')]
        urls=['https://huggingface.co/datasets/google/fleurs/resolve/refs%2Fconvert%2Fparquet/'+p for p in paths]
        dataset=load_dataset('parquet',data_files={'test':urls},split='test',streaming=True).cast_column('audio',Audio(decode=False))
        for index,item in enumerate(dataset):
            if not 12800 <= item['num_samples'] <= args.max_seconds*16000: continue
            payload=item['audio']
            samples,rate=sf.read(io.BytesIO(payload['bytes']),dtype='float32')
            length=len(samples)/rate
            if not 0.8 <= length <= args.max_seconds: continue
            name=f'{code}_{count:03d}.wav'
            f=root/name
            seconds=store_wav(f,samples,rate)
            manifest.append({'phrase_id':f'{code}_{count:03d}', 'language':code, 'file':name,
                 'transcript':item.get('raw_transcription') or item.get('transcription',''),
                 'duration_ms':round(seconds*1000),
                 'sha256':hashlib.sha256(f.read_bytes()).hexdigest()})
            manifest[-1].update(dataset='google/fleurs',config=config,split='test',
                dataset_row_index=index,dataset_id=item['id'],source_transcription=item.get('transcription',''),
                dataset_revision='refs/convert/parquet',original_duration_ms=round(length*1000))
            print(f'{config}: {count+1}/{args.per_language}',flush=True)
            count+=1
            if count==args.per_language:break
        if count<args.per_language:
            raise RuntimeError(f'Found only {count} suitable {code} samples, requested {args.per_language}. '
                'Raise --max-seconds or reduce --per-language (official >=100 total).')
    (root/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Wrote {len(manifest)} local WAV fixtures in {root}. No raw audio included in source release.')


if __name__=='__main__':main()
