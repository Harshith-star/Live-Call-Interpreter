"""Use the bundled neural VAD to recognize pauses before buffering an utterance.

WebRTC VAD can hold a segment open on fan/hum noise that the ASR's later neural
filter rejects. Inspect a bounded recent window every 80 ms instead. No new
download or per-speaker model is needed; only audio history is per speaker.
"""
import numpy as np


class RecentSpeechVad:
    def __init__(self, analyze=None):
        if analyze is None:
            from faster_whisper.vad import get_speech_timestamps, VadOptions
            options = VadOptions(threshold=0.5, min_speech_duration_ms=96,
                                 min_silence_duration_ms=96, speech_pad_ms=0)
            analyze = lambda audio: get_speech_timestamps(audio, options)
        self.analyze = analyze
        self.history = bytearray()
        self.since_check = 0
        self.speaking = False

    def is_speech(self, frame, sample_rate):
        if sample_rate != 16000:
            raise ValueError('Speech detector requires 16 kHz PCM')
        self.history.extend(frame)
        self.history = self.history[-32768:]  # 1.024 seconds, mono PCM16.
        self.since_check += len(frame)
        if self.since_check >= 2560:  # Four 20 ms frames.
            self.since_check = 0
            audio = np.frombuffer(self.history, dtype=np.int16).astype(np.float32) / 32768.0
            regions = self.analyze(audio)
            # An older speech region in the window must not keep silence active.
            self.speaking = bool(regions and regions[-1]['end'] > len(audio) - 1024)
        return self.speaking
