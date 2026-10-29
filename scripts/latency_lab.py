"""Offline worker latency lab: endpoint delay, ASR and MT time on FLEURS fixtures.

Runs inside the worker image. No browser, LiveKit or network: this isolates the
worker stages so one setting can be changed at a time. Settings come from the
same environment variables the worker reads (ASR_CPU_THREADS, ASR_BEAM_SIZE...).
"""
import argparse
import json
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_caption_trace import percentile
from report_fleurs import words, distance
from worker.inference import OfflineModels
from worker.segmentation import Segmenter, FRAME_BYTES
from worker.speech_detection import RecentSpeechVad


def read_pcm(path):
    with wave.open(str(path), 'rb') as f:
        assert f.getframerate() == 16000 and f.getnchannels() == 1 and f.getsampwidth() == 2
        return f.readframes(f.getnframes())


def endpoint_delay_ms(pcm):
    """Audio time from clip end until the segmenter emits the final segment."""
    seg = Segmenter(RecentSpeechVad())
    silence = bytes(FRAME_BYTES)
    frames = [pcm[i:i + FRAME_BYTES] for i in range(0, len(pcm) - FRAME_BYTES + 1, FRAME_BYTES)]
    frames += [silence] * 150  # 3 s of trailing silence
    vad_s = 0.0
    for index, frame in enumerate(frames):
        t = time.perf_counter()
        out = seg.push(frame)
        vad_s += time.perf_counter() - t
        if out:
            final = out[-1]
            emitted_ms = (index + 1) * 20
            return emitted_ms - len(pcm) / 32, final, vad_s * 1000 / (index + 1)
    return None, None, vad_s * 1000 / len(frames)


def vad_load(stop, streams):
    """Simulate the live listen() loops: each stream pushes a 20 ms frame every 20 ms."""
    def one():
        seg = Segmenter(RecentSpeechVad())
        rng = np.random.default_rng()
        while not stop.is_set():
            frame = (rng.normal(0, 300, 320)).astype(np.int16).tobytes()
            seg.push(frame)
            time.sleep(0.02)
    threads = [threading.Thread(target=one, daemon=True) for _ in range(streams)]
    for t in threads:
        t.start()
    return threads


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fixtures', default='/tmp/fixtures')
    ap.add_argument('--per-language', type=int, default=8)
    ap.add_argument('--vad-streams', type=int, default=0, help='concurrent simulated audio streams')
    ap.add_argument('--label', default='run')
    ap.add_argument('--out', default='/tmp/latency_lab.jsonl')
    args = ap.parse_args()
    root = Path(args.fixtures)
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    rows = [r for lang in ('en', 'hi') for r in [x for x in manifest if x['language'] == lang][:args.per_language]]
    models = OfflineModels()
    if models.whisper is None:
        raise SystemExit(models.error)
    models.process(read_pcm(root / rows[0]['file']), rows[0]['language'], rows[0]['language'])  # warm
    stop = threading.Event()
    vad_load(stop, args.vad_streams)
    results = []
    for row in rows:
        pcm = read_pcm(root / row['file'])
        delay, segment, vad_frame_ms = endpoint_delay_ms(pcm)
        audio = segment['pcm'] if segment else pcm
        target = 'hi' if row['language'] == 'en' else 'en'
        t = time.perf_counter()
        out = models.process(audio, row['language'], target)
        total = (time.perf_counter() - t) * 1000
        ref, hyp = words(row['transcript']), words(out.get('source_text'))
        results.append({'label': args.label, 'phrase_id': row['phrase_id'], 'audio_ms': row['duration_ms'],
                        'endpoint_delay_ms': delay, 'vad_ms_per_frame': round(vad_frame_ms, 3),
                        'asr_ms': out['asr_ms'], 'mt_ms': out['mt_ms'], 'worker_ms': round(total, 1),
                        'ref_words': len(ref), 'edits': distance(ref, hyp), 'status': out.get('status', 'ok')})
        print(row['phrase_id'], 'endpoint', delay, 'asr', out['asr_ms'], 'mt', out['mt_ms'], flush=True)
    stop.set()
    with open(args.out, 'a', encoding='utf-8') as f:
        for r in results:
            f.write(json.dumps(r) + '\n')

    def p(key, q, sel=results):
        vals = [r[key] for r in sel if r[key] is not None]
        return round(percentile(vals, q), 1) if vals else None
    summary = {'label': args.label, 'clips': len(results), 'vad_streams': args.vad_streams}
    for key in ('endpoint_delay_ms', 'asr_ms', 'mt_ms', 'worker_ms'):
        summary[key] = {'p50': p(key, 50), 'p95': p(key, 95)}
    summary['rtf_p50'] = round(percentile([r['asr_ms'] / r['audio_ms'] for r in results], 50), 3)
    summary['vad_ms_per_frame_p50'] = p('vad_ms_per_frame', 50)
    for lang in ('en', 'hi'):
        sel = [r for r in results if r['phrase_id'].startswith(lang)]
        summary[f'wer_{lang}_pct'] = round(100 * sum(r['edits'] for r in sel) / max(1, sum(r['ref_words'] for r in sel)), 1)
    summary['rejected'] = sum(r['status'] != 'ok' for r in results)
    print('SUMMARY', json.dumps(summary), flush=True)


if __name__ == '__main__':
    main()
