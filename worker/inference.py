"""Single-CPU inference lane shared fairly across all rooms; no cloud APIs."""
import asyncio
from collections import deque
import logging
import os
import time

import numpy as np
from .model_paths import asr_model_path

LOG = logging.getLogger(__name__)


def configure_argos_offline(translation):
    """Initialize Argos's packaged Stanza tokenizer without a metadata download."""
    underlying = translation
    while hasattr(underlying, 'underlying'):
        underlying = underlying.underlying
    splitter = getattr(underlying, 'sentencizer', None)
    if splitter is not None and hasattr(splitter, 'stanza_lang_code'):
        import stanza
        splitter.stanza_pipeline = stanza.Pipeline(
            lang=splitter.stanza_lang_code,
            dir=str(splitter.pkg.package_path / 'stanza'),
            processors='tokenize', use_gpu=False, logging_level='WARNING',
            download_method=None)


def unreliable_transcript(parts):
    """Reject an entire utterance rather than translate a misleading fragment."""
    for part in parts:
        if (part.avg_logprob < -1.0 or part.compression_ratio > 2.4 or
                (part.no_speech_prob > 0.6 and part.avg_logprob < -0.5)):
            return True
    words = ' '.join(p.text for p in parts).casefold().split()
    words = [w.strip('.,!?।…:;') for w in words]
    # Repeated decoder loops, including short Hindi words, can have high confidence.
    for width in range(1, 5):
        for start in range(len(words) - width * 4 + 1):
            phrase = words[start:start + width]
            if words[start:start + width * 4] == phrase * 4:
                return True
    return any('\ufffd' in p.text for p in parts)


class OfflineModels:
    @property
    def ready(self):
        return self.whisper is not None

    def __init__(self):
        self.error = None
        self.whisper = None
        self.translators = {}
        self.engine = os.environ.get('TRANSLATION_ENGINE', 'argos').lower()
        self.initialize()

    def initialize(self):
        try:
            from faster_whisper import WhisperModel
            from faster_whisper.vad import get_speech_timestamps
            # Load the shared ONNX detector before starting live audio readers.
            get_speech_timestamps(np.zeros(16000, dtype=np.float32))
            model_size = os.environ.get('ASR_MODEL', 'small')
            asr_path = asr_model_path()
            model_source = str(asr_path) if (asr_path / 'model.bin').exists() else model_size
            self.whisper = WhisperModel(model_source, device='cpu', compute_type='int8',
                                        cpu_threads=int(os.environ.get('ASR_CPU_THREADS', '4')), num_workers=1)
            if self.engine == 'argos':
                from argostranslate.translate import get_installed_languages
                # Argos explicitly sets its child logger to INFO during import.
                logging.getLogger('argostranslate.utils').setLevel(logging.WARNING)
                languages = {lang.code: lang for lang in get_installed_languages()}
                for src, dst in [('en', 'hi'), ('hi', 'en')]:
                    if src not in languages or dst not in languages:
                        raise RuntimeError(f'offline translation language missing: {src} / {dst}')
                    translation = languages[src].get_translation(languages[dst])
                    if translation is None:
                        raise RuntimeError(f'offline translation model missing: {src} -> {dst}')
                    configure_argos_offline(translation)
                    self.translators[(src, dst)] = translation
            elif self.engine == 'indictrans2':
                from .indictrans2 import IndicTrans2Translator
                self.translators = IndicTrans2Translator()
            else:
                raise RuntimeError('TRANSLATION_ENGINE must be argos or indictrans2')
            # Load lazy sentence splitters and translation weights before reporting
            # ready. Otherwise the first real utterance can stall for 25 seconds.
            for src, dst, text in [('en', 'hi', 'Hello.'),
                                   ('hi', 'en', 'नमस्ते।')]:
                self.translate(text, src, dst)
        except Exception as exc:
            self.error = f'{type(exc).__name__}: {exc}'
            self.whisper = None
            LOG.error('Offline inference unavailable: %s', self.error)

    def translate(self, text, language, target):
        return (self.translators.translate(text, language, target)
                if self.engine == 'indictrans2' else
                self.translators[(language, target)].translate(text))

    def process(self, pcm: bytes, language: str, target: str):
        if self.whisper is None:
            raise RuntimeError(self.error or 'model not loaded')
        signal = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        begin = time.perf_counter()
        if not len(signal) or np.max(np.abs(signal)) < 0.0001:
            return {'source_text':'','translated':'','asr_ms':0,'mt_ms':0,'status':'empty_asr'}
        token_limit = min(440, max(64, int(len(signal) / 16000 * 24)))
        chunks, _ = self.whisper.transcribe(signal, language=language, task='transcribe',
                                beam_size=max(1,min(5,int(os.environ.get('ASR_BEAM_SIZE','3')))),
                                best_of=1, condition_on_previous_text=False,
                                vad_filter=True, vad_parameters={'min_speech_duration_ms':250,
                                    'min_silence_duration_ms':500, 'speech_pad_ms':250},
                                temperature=0.0, max_new_tokens=token_limit,
                                without_timestamps=True)
        parts = list(chunks)
        asr_ms = (time.perf_counter()-begin)*1000
        if unreliable_transcript(parts) or any(len(p.tokens) >= token_limit for p in parts):
            return {'source_text':'','translated':'','asr_ms':round(asr_ms,2),'mt_ms':0,
                    'status':'uncertain_asr'}
        source_text = ' '.join(part.text.strip() for part in parts).strip()
        if not source_text:
            return {'source_text':'','translated':'','asr_ms':round(asr_ms,2),'mt_ms':0}
        if target == language:
            return {'source_text':source_text,'translated':source_text,'asr_ms':round(asr_ms,2),'mt_ms':0}
        mt_begin = time.perf_counter()
        translated = self.translate(source_text, language, target)
        return {'source_text':source_text,'translated':translated,'asr_ms':round(asr_ms,2),
                'mt_ms':round((time.perf_counter()-mt_begin)*1000,2)}


class FairInference:
    """At most one pending segment per speaker; replace stale work, rotate speakers."""
    def __init__(self, models: OfflineModels):
        self.models = models
        self.pending = {}
        self.ready = deque()
        self.scheduled = set()
        self.trigger = asyncio.Event()
        self.running = True
        self.dropped = 0

    def cancel_speaker(self, speaker_key):
        removed = self.pending.pop(speaker_key, None)
        if removed:
            self.dropped += 1
        # Safe to leave ready marker: no work will be published by a cancelled job.

    def offer(self, speaker_key, job):
        if speaker_key in self.pending:
            self.dropped += 1
            prev = self.pending[speaker_key]
            if prev.get('on_drop'):
                try: prev['on_drop']()
                except Exception: LOG.debug('drop metric not recorded')
        job['queued_at_monotonic'] = time.perf_counter()
        self.pending[speaker_key] = job
        if speaker_key not in self.scheduled:
            self.ready.append(speaker_key)
            self.scheduled.add(speaker_key)
        self.trigger.set()

    async def run(self):
        while self.running:
            await self.trigger.wait()
            while self.ready:
                speaker_key = self.ready.popleft()
                self.scheduled.discard(speaker_key)
                job = self.pending.pop(speaker_key, None)
                if job is None:
                    continue
                try:
                    queue_ms = (time.perf_counter()-job['queued_at_monotonic'])*1000
                    if 'source_text' in job:
                        details = await asyncio.to_thread(self.models.process_text,
                            job['source_text'],job['source_lang'],job['target_lang'],job.get('pcm',b''))
                        details['asr_ms']=job.get('asr_ms',0)
                    else:
                        details = await asyncio.to_thread(
                            self.models.process, job['pcm'], job['source_lang'], job['target_lang'])
                    details['queue_ms'] = round(queue_ms,2)
                    if not job.get('valid', lambda: True)():
                        continue
                    if details['translated']:
                        await job['publish'](details['source_text'], details['translated'], None, details)
                    else:
                        await job['publish']('', '', details.get('status', 'empty_asr'), details)
                except Exception as e:
                    LOG.warning('Caption processing failed: %s', type(e).__name__)
                    await job['publish']('', '', 'translation_unavailable', {'queue_ms':round((time.perf_counter()-job['queued_at_monotonic'])*1000,2)})
            self.trigger.clear()
