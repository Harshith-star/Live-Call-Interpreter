import numpy as np
import pytest
from worker.speech_detection import RecentSpeechVad
from worker.segmentation import FRAME_BYTES, Segmenter


def test_old_speech_in_window_does_not_keep_noise_active():
    detector = RecentSpeechVad(lambda audio: [{'start':0, 'end':100}])
    for _ in range(4):
        result = detector.is_speech(bytes(FRAME_BYTES), 16000)
    assert result is False


def test_recent_speech_is_active_and_history_is_bounded():
    lengths = []
    def analyze(audio):
        lengths.append(len(audio))
        return [{'start':0, 'end':len(audio)}]
    detector = RecentSpeechVad(analyze)
    for _ in range(100):
        result = detector.is_speech(bytes(FRAME_BYTES), 16000)
    assert result is True
    assert len(lengths) == 25
    assert max(lengths) <= 16384


def test_continuous_noise_after_speech_gets_a_pause_endpoint():
    # Mock only the neural classification; continuous nonzero PCM mimics a fan.
    calls = 0
    def analyze(audio):
        nonlocal calls
        calls += 1
        return [{'start':0, 'end':len(audio)}] if calls <= 15 else []
    segmenter = Segmenter(RecentSpeechVad(analyze))
    noise = np.full(320, 600, dtype=np.int16).tobytes()
    output = []
    for _ in range(150):
        output.extend(segmenter.push(noise))
    assert len(output) == 1
    assert output[0]['reason'] == 'endpoint'
    assert output[0]['audio_duration_ms'] < 2000


def test_no_history_crosses_between_speakers():
    first = RecentSpeechVad(lambda audio: [{'start':0, 'end':len(audio)}])
    second = RecentSpeechVad(lambda audio: [])
    for _ in range(4):
        first.is_speech(bytes(FRAME_BYTES), 16000)
    assert first.speaking
    assert not second.speaking and not second.history


def test_wrong_sample_rate_is_rejected():
    with pytest.raises(ValueError):
        RecentSpeechVad(lambda audio: []).is_speech(bytes(FRAME_BYTES), 48000)
