"""Controlled local endpoint comparison, not a live two-device benchmark.

Uses generated speech fixtures, with reproducible hum/noise continuing after the
sentence. Reports capture delay separately from model processing; no user audio.
"""
import json
from pathlib import Path
import sys
import time
import wave

import numpy as np
import webrtcvad
from worker.inference import OfflineModels
from worker.segmentation import Segmenter, FRAME_BYTES
from worker.speech_detection import RecentSpeechVad


def collect(pcm, vad, endpoint_ms):
    segmenter = Segmenter(vad, endpoint_ms=endpoint_ms)
    found = []
    start = time.perf_counter()
    for offset in range(0, len(pcm), FRAME_BYTES):
        for segment in segmenter.push(pcm[offset:offset+FRAME_BYTES]):
            segment['emitted_audio_ms'] = (offset + FRAME_BYTES) / 32
            found.append(segment)
    return found, round((time.perf_counter() - start) * 1000, 2)


def main():
    root = Path(sys.argv[1])
    models = OfflineModels()
    if models.whisper is None:
        raise RuntimeError(models.error)
    results = []
    for case in json.loads((root / 'manifest.json').read_text(encoding='utf-8-sig')):
        with wave.open(str(root / (case['id'] + '.wav')), 'rb') as audio:
            speech = np.frombuffer(audio.readframes(audio.getnframes()), dtype=np.int16)
        if not len(speech):
            raise ValueError('Empty speech fixture')
        signal = np.concatenate([np.zeros(3200), speech, np.zeros(16000*9)])
        # TTS WAV files include trailing silence. Reference the final audible
        # sample of the clean fixture, before adding background interference.
        activity = np.flatnonzero(np.abs(speech.astype(np.int32)) > 256)
        if not len(activity):
            raise ValueError('No audible speech in fixture')
        end_ms = (3200 + int(activity[-1]) + 1) / 16
        t = np.arange(len(signal)) / 16000
        backgrounds = {
            'clean': np.zeros(len(signal)),
            'hum': 600*np.sin(2*np.pi*120*t) + 300*np.sin(2*np.pi*240*t),
            'noise': np.random.default_rng(7).normal(0, 300, len(signal)),
        }
        for label, background in backgrounds.items():
            pcm = np.clip(signal + background, -32768, 32767).astype(np.int16).tobytes()
            result = {'id':case['id'], 'background':label, 'expected':case['text']}
            for name, vad, endpoint in [('before', webrtcvad.Vad(2), 650),
                                        ('after', RecentSpeechVad(), 500)]:
                segments, detector_ms = collect(pcm, vad, endpoint)
                rows = []
                for segment in segments:
                    details = models.process(segment['pcm'], case['lang'], 'hi')
                    rows.append({k:v for k,v in details.items()} | {
                        'segment_ms':segment['audio_duration_ms'],
                        'reason':segment['reason'],
                        'capture_after_speech_end_ms':round(segment['emitted_audio_ms']-end_ms, 2),
                    })
                result[name] = {'detector_cpu_ms':detector_ms, 'segments':rows}
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
    (root / 'endpoint-comparison.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    for row in results:
        outputs = row['after']['segments']
        assert len(outputs) == 1, row
        normalize = lambda text: text.strip().casefold().rstrip('.?!')
        assert normalize(outputs[0]['source_text']) == normalize(row['expected']), row
        assert outputs[0]['reason'] == 'endpoint', row
        assert 0 <= outputs[0]['capture_after_speech_end_ms'] <= 1000, row


if __name__ == '__main__':
    main()
