from types import SimpleNamespace
import numpy as np
import pytest

from worker.inference import OfflineModels, unreliable_transcript
from worker.model_paths import asr_model_path
from worker.inference import configure_argos_offline


def part(text, **overrides):
    values = dict(text=text, avg_logprob=-0.2, no_speech_prob=0.01,
                  compression_ratio=1.1, tokens=[1, 2, 3])
    return SimpleNamespace(**(values | overrides))


@pytest.mark.parametrize('segment', [
    part('Are you able to see me?', avg_logprob=-1.4),
    part('Thank you.', avg_logprob=-0.7, no_speech_prob=0.95),
    part('आप ' + 'भी '*40),
    part('can you ' * 8),
    part('bad decode', compression_ratio=3.0),
])
def test_unreliable_recognition_never_reaches_translation(segment):
    models = OfflineModels.__new__(OfflineModels)
    models.whisper = SimpleNamespace(transcribe=lambda *a, **k: (iter([segment]), None))
    models.translate = lambda *a: pytest.fail('Unreliable text reached translator')
    result = models.process(np.full(16000, 1000, dtype=np.int16).tobytes(), 'en', 'hi')
    assert result['status'] == 'uncertain_asr'
    assert result['translated'] == ''


def test_reliable_sentence_preserved_and_short_repetition_allowed():
    assert not unreliable_transcript([part('No, no, I can hear you.')])
    models = OfflineModels.__new__(OfflineModels)
    models.whisper = SimpleNamespace(transcribe=lambda *a, **k: (
        iter([part('Are you able to hear me?')]), None))
    received = []
    def translate(text, source, target):
        received.append((text, source, target))
        return 'क्या आप मुझे सुन सकते हैं?'
    models.translate = translate
    result = models.process(np.full(48000, 1000, dtype=np.int16).tobytes(), 'en', 'hi')
    assert received == [('Are you able to hear me?', 'en', 'hi')]
    assert result['source_text'] == 'Are you able to hear me?'
    assert result['translated'] == 'क्या आप मुझे सुन सकते हैं?'


def test_digital_silence_does_not_invent_words():
    models = OfflineModels.__new__(OfflineModels)
    models.whisper = SimpleNamespace(transcribe=lambda *a, **k: pytest.fail('Silence decoded'))
    assert models.process(bytes(32000), 'en', 'hi')['status'] == 'empty_asr'


def test_checkpoint_switch_does_not_reuse_previous_model(monkeypatch):
    monkeypatch.delenv('ASR_MODEL_PATH', raising=False)
    monkeypatch.setenv('ASR_MODEL', 'base')
    base = asr_model_path()
    monkeypatch.setenv('ASR_MODEL', 'small')
    assert asr_model_path() != base
    assert asr_model_path().name == 'asr-small'


def test_packaged_sentence_splitter_does_not_download_metadata(monkeypatch, tmp_path):
    import sys
    calls = []
    pipeline = object()
    def create(**options):
        calls.append(options)
        return pipeline
    monkeypatch.setitem(sys.modules, 'stanza', SimpleNamespace(Pipeline=create))
    splitter = SimpleNamespace(stanza_lang_code='hi',
                               pkg=SimpleNamespace(package_path=tmp_path), stanza_pipeline=None)
    wrapped = SimpleNamespace(underlying=SimpleNamespace(sentencizer=splitter))
    configure_argos_offline(wrapped)
    assert calls[0]['download_method'] is None
    assert calls[0]['dir'] == str(tmp_path / 'stanza')
    assert splitter.stanza_pipeline is pipeline
