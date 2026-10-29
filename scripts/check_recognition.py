"""Local synthetic-speech smoke check; not a real microphone accuracy benchmark.

Input: manifest.json [{id, text, lang}] and mono PCM16 16kHz <id>.wav.
Runs the same VAD, endpointing, recognition and translation as the live worker.
"""
import json
import logging
from pathlib import Path
import sys
import wave

from worker.speech_detection import RecentSpeechVad
from worker.inference import OfflineModels
from worker.segmentation import Segmenter, FRAME_BYTES


def main():
    logging.getLogger('argostranslate').setLevel(logging.WARNING)
    root = Path(sys.argv[1])
    models = OfflineModels()
    if models.whisper is None:
        raise RuntimeError(models.error)
    results = []
    for case in json.loads((root / 'manifest.json').read_text(encoding='utf-8-sig')):
        with wave.open(str(root / (case['id'] + '.wav')), 'rb') as audio:
            assert (audio.getframerate(), audio.getsampwidth(), audio.getnchannels()) == (16000, 2, 1)
            if audio.getnframes() == 0:
                raise ValueError(f"Empty speech fixture: {case['id']}")
            pcm = bytes(6400) + audio.readframes(audio.getnframes()) + bytes(32000)
        segmenter = Segmenter(RecentSpeechVad())
        segments = []
        for i in range(0, len(pcm), FRAME_BYTES):
            segments.extend(segmenter.push(pcm[i:i+FRAME_BYTES]))
        rows = [models.process(s['pcm'], case['lang'], 'hi' if case['lang'] == 'en' else 'en') for s in segments]
        if not rows or not any(r.get('translated') for r in rows):
            raise AssertionError(f"No caption produced: {case['id']}")
        result = {'id':case['id'], 'expected':case['text'], 'segments':len(segments), 'results':rows}
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    (root / 'results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
