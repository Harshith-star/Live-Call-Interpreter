from worker.segmentation import Segmenter, FRAME_BYTES


class FakeVad:
    def is_speech(self, data, sample_rate):
        return any(data)


def frame(speaking):
    return bytes([1]*FRAME_BYTES) if speaking else bytes(FRAME_BYTES)


def test_short_noise_skipped():
    seg=Segmenter(FakeVad())
    received=[]
    for f in [frame(True)]*4+[frame(False)]*40:
        received+=seg.push(f)
    assert received==[]


def test_utterance_end_and_bound():
    seg=Segmenter(FakeVad())
    items=[]
    for f in [frame(True)]*30+[frame(False)]*40:
        items+=seg.push(f)
    assert len(items)==1
    assert len(items[0]['pcm'])<=16000*2*3
    assert items[0]['audio_duration_ms']>=600


def test_bounded_long_speech():
    seg=Segmenter(FakeVad(), max_segment_ms=1000)
    items=[]
    for f in [frame(True)]*140:
        items+=seg.push(f)
    assert len(items)>=2
    assert all(item['audio_duration_ms']<=1000 for item in items)


def test_sentence_survives_brief_pause_and_old_2600ms_limit():
    seg = Segmenter(FakeVad())
    # "Are you able ... to hear me?" must reach ASR as one utterance.
    audio = [frame(True)]*80 + [frame(False)]*15 + [frame(True)]*90
    items = []
    for f in audio:
        items += seg.push(f)
    assert items == []
    for f in [frame(False)]*40:
        items += seg.push(f)
    assert len(items) == 1
    assert items[0]['reason'] == 'endpoint'
    assert items[0]['audio_duration_ms'] > 3700
