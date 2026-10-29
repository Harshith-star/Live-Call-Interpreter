"""Second-pass recognition of one finished sentence.

Vosk streams text while the person speaks. At the pause, a stronger model
re-reads only that sentence's audio and its text is translated instead. The
caller keeps the Vosk text when the re-read is empty or looks like a decoder
loop. Models load from local files; nothing is downloaded at run time.
"""
import os
import time
from pathlib import Path

import numpy as np

MODELS = ('whisper-base.en', 'moonshine-base')


def repeated_loop(text):
    """True for decoder loops such as 'the the the the' or 'a b a b a b a b'."""
    words = text.casefold().split()
    for width in range(1, 5):
        for start in range(len(words) - width * 4 + 1):
            if words[start:start + width * 4] == words[start:start + width] * 4:
                return True
    return False


class Rescorer:
    def __init__(self, name, threads=None, root=None):
        if name not in MODELS:
            raise ValueError(f'unknown rescore model {name!r}; choose one of {MODELS}')
        self.name = name
        threads = int(threads or os.environ.get('RESCORE_THREADS', '1'))
        root = Path(root or os.environ.get('RESCORE_MODEL_ROOT', '/models/rescore')) / name
        if name == 'whisper-base.en':
            from faster_whisper import WhisperModel
            self.whisper = WhisperModel(str(root), device='cpu', compute_type='int8',
                                        cpu_threads=threads, num_workers=1)
        else:
            import onnxruntime
            from moonshine_onnx import MoonshineOnnxModel, load_tokenizer
            folder = root / 'onnx' / 'merged' / 'base' / 'float'
            self.moonshine = MoonshineOnnxModel(models_dir=str(folder), model_name='base')
            # The package builds sessions with default (all-core) threading; rebuild
            # them with a fixed thread count so live Vosk decoding keeps CPU.
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = threads
            options.inter_op_num_threads = 1
            self.moonshine.encoder = onnxruntime.InferenceSession(str(folder / 'encoder_model.onnx'), options)
            self.moonshine.decoder = onnxruntime.InferenceSession(str(folder / 'decoder_model_merged.onnx'), options)
            self.tokenizer = load_tokenizer()
        # Warm up before the first real sentence; pure silence would skip the model.
        noise = np.random.default_rng(0).normal(0, 300, 16000).astype(np.int16)
        self.transcribe(noise.tobytes())

    def transcribe(self, pcm, language='en'):
        """Return (text, milliseconds) for 16 kHz mono int16 PCM."""
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        begin = time.perf_counter()
        if len(audio) < 1600 or np.max(np.abs(audio)) < 0.0001:
            return '', 0.0
        seconds = len(audio) / 16000
        if self.name == 'whisper-base.en':
            parts, _ = self.whisper.transcribe(
                audio, language=language, task='transcribe', beam_size=1, best_of=1,
                temperature=0.0, condition_on_previous_text=False, vad_filter=False,
                without_timestamps=True, max_new_tokens=min(440, max(32, int(seconds * 24))))
            text = ' '.join(p.text.strip() for p in parts).strip()
        else:
            tokens = self.moonshine.generate(audio[None, :], max_len=int(seconds * 7) + 10)
            text = self.tokenizer.decode_batch(tokens)[0].strip()
        elapsed = (time.perf_counter() - begin) * 1000
        return ('' if repeated_loop(text) else text), round(elapsed, 2)
