"""20-ms WebRTC VAD utterance endpointing; int16 mono 16 kHz PCM only."""
from collections import deque
import time
import uuid

SAMPLE_RATE = 16000
FRAME_MS = 20
FRAME_BYTES = 640  # 16000 * .020 * int16


class Segmenter:
    def __init__(self, vad, *, min_speech_ms=250, endpoint_ms=500, max_segment_ms=8000, enable_partials=False, partial_ms=1400):
        self.vad = vad
        self.min_speech_ms = min_speech_ms
        self.endpoint_ms = endpoint_ms
        self.max_segment_ms = max_segment_ms
        self.enable_partials = enable_partials
        self.partial_ms = partial_ms
        self.last_partial_at_ms = 0
        self.segment_id = None
        self.revision = 0
        self.preroll = deque(maxlen=10)
        self.buffer = bytearray()
        self.active = False
        self.silence_ms = 0
        self.voice_ms = 0
        self.pending = bytearray()

    def push(self, pcm: bytes):
        self.pending.extend(pcm)
        segments = []
        while len(self.pending) >= FRAME_BYTES:
            frame = bytes(self.pending[:FRAME_BYTES])
            del self.pending[:FRAME_BYTES]
            try:
                speech = self.vad.is_speech(frame, SAMPLE_RATE)
            except Exception:
                continue
            if not self.active:
                self.preroll.append(frame)
                if speech:
                    self.active = True
                    self.segment_id = uuid.uuid4().hex
                    self.revision = 0
                    self.last_partial_at_ms = 0
                    self.buffer = bytearray(b''.join(self.preroll))
                    self.preroll.clear()
                    self.voice_ms = FRAME_MS
                    self.silence_ms = 0
                continue
            self.buffer.extend(frame)
            if speech:
                self.voice_ms += FRAME_MS
                self.silence_ms = 0
            else:
                self.silence_ms += FRAME_MS
            duration_ms = len(self.buffer) * 1000 / (SAMPLE_RATE * 2)
            if self.silence_ms >= self.endpoint_ms or duration_ms >= self.max_segment_ms:
                if self.voice_ms >= self.min_speech_ms:
                    self.revision += 1
                    segments.append({'pcm': bytes(self.buffer), 'segment_id': self.segment_id,
                                     'audio_duration_ms': int(duration_ms),
                                     'endpoint_wall_ms': int(time.time() * 1000),
                                     'trailing_silence_ms':self.silence_ms,
                                     'is_final':True,'revision':self.revision,
                                     'reason':'endpoint' if self.silence_ms >= self.endpoint_ms else 'max_duration'})
                self.buffer = bytearray()
                self.active = False
                self.voice_ms = 0
                self.silence_ms = 0
                self.segment_id = None
                self.revision = 0
            elif (self.enable_partials and self.voice_ms >= self.min_speech_ms and
                  duration_ms-self.last_partial_at_ms >= self.partial_ms and self.silence_ms <= 100):
                # Interim text can be revised; don't clear audio buffer until
                # final endpoint. Opt-in because additional CPU ASR costs latency.
                self.revision += 1
                segments.append({'pcm':bytes(self.buffer), 'segment_id':self.segment_id,
                     'audio_duration_ms':int(duration_ms),
                     'endpoint_wall_ms':int(time.time()*1000),
                     'trailing_silence_ms':0, 'reason':'interim',
                     'is_final':False,'revision':self.revision})
                self.last_partial_at_ms=duration_ms
        return segments
