from worker.incremental import IncrementalModels
from worker.rescore import repeated_loop


class Translator:
    def translate(self, text):
        return 'T:' + text


class FakeRescorer:
    def __init__(self, text):
        self.text, self.calls = text, []

    def transcribe(self, pcm, language):
        self.calls.append((len(pcm), language))
        return self.text, 12.5


def models(rescorer=None):
    m = object.__new__(IncrementalModels)  # skip loading real Vosk/Argos models
    m.translators = {('en', 'hi'): Translator()}
    m.rescorers = {'en': rescorer} if rescorer else {}
    return m


def test_rescored_text_replaces_vosk_text_before_translation():
    rescorer = FakeRescorer('cabbage juice')
    out = models(rescorer).process_text('chemistry is', 'en', 'hi', b'\1' * 3200)
    assert out['source_text'] == 'cabbage juice' and out['translated'] == 'T:cabbage juice'
    assert out['vosk_text'] == 'chemistry is' and out['rescore_ms'] == 12.5
    assert rescorer.calls == [(3200, 'en')]


def test_empty_rescore_keeps_vosk_text():
    out = models(FakeRescorer('')).process_text('chemistry is', 'en', 'hi', b'\1' * 3200)
    assert out['source_text'] == 'chemistry is' and out['status'] == 'ok'


def test_no_rescorer_or_no_audio_skips_second_pass():
    rescorer = FakeRescorer('x')
    assert models().process_text('hello', 'en', 'hi', b'\1' * 3200)['source_text'] == 'hello'
    assert models(rescorer).process_text('hello', 'en', 'hi')['source_text'] == 'hello'
    assert rescorer.calls == []


class FakeRecognizer:
    def AcceptWaveform(self, frame): return False
    def PartialResult(self): return '{"partial": ""}'
    def FinalResult(self): return '{"text": "words"}'
    def Reset(self): pass


class LateVad:
    """Reports speech only from frame 30 on, like a detector that confirms late."""
    def __init__(self): self.n = 0
    def is_speech(self, frame, rate):
        self.n += 1
        return 30 <= self.n < 100


def test_reread_audio_includes_speech_before_late_detection():
    from worker.incremental import IncrementalSpeech
    from worker.segmentation import Segmenter, FRAME_BYTES
    speech = object.__new__(IncrementalSpeech)
    speech.recognizer, speech.segmenter = FakeRecognizer(), Segmenter(LateVad())
    speech.committed, speech.partial, speech.asr_ms = [], '', 0
    speech.history, speech.lead_bytes = bytearray(), 1500 * 32
    # Frames carry their index so the first kept frame can be identified.
    frames = [bytes([i % 250 + 1]) * FRAME_BYTES for i in range(100)] + [bytes(FRAME_BYTES)] * 40
    out = [s for f in frames for s in speech.push(f)]
    assert len(out) == 1
    first = out[0]['pcm'][0]
    # Detector fired at frame 30 (index 29); preroll alone starts at index 20,
    # the 1.5 s lead reaches back to index 0.
    assert first == 1
    assert out[0]['source_text'] == 'words'


def test_decoder_loops_are_detected():
    assert repeated_loop('yes yes yes yes')
    assert repeated_loop('go to the go to the go to the go to the')
    assert not repeated_loop('many people do not think about them as dinosaurs')
