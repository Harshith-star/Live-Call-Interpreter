"""Offline scheduler fairness and telemetry contract tests; no model download."""
import asyncio

from worker.inference import FairInference


class FakeModels:
    def process(self, pcm, language, target):
        return {'source_text':'hello','translated':'नमस्ते', 'asr_ms':5,'mt_ms':2}


def test_newest_segment_wins_when_backlogged():
    scheduler=FairInference(FakeModels())
    dropped=[]
    published=[]
    async def publish(*args):
        published.append(args)
    scheduler.offer('speaker',{'pcm':b'old', 'source_lang':'en','target_lang':'hi',
        'publish':publish,'on_drop':lambda: dropped.append('old')})
    scheduler.offer('speaker',{'pcm':b'new', 'source_lang':'en','target_lang':'hi',
        'publish':publish,'on_drop':lambda: dropped.append('new')})
    assert scheduler.dropped == 1
    assert dropped == ['old']
    assert scheduler.pending['speaker']['pcm'] == b'new'


def test_fake_model_worker_publishes_translation_and_timing():
    async def main():
        scheduler=FairInference(FakeModels())
        received=[]
        async def publish(source, target, error, details):
            received.append((source,target,error,details))
            scheduler.running=False
        scheduler.offer('room-a:alice',{'pcm':b'pcm','source_lang':'en',
            'target_lang':'hi','publish':publish})
        await asyncio.wait_for(scheduler.run(),timeout=2)
        assert len(received)==1
        source,target,error,details=received[0]
        assert (source,target,error)==('hello','नमस्ते',None)
        assert details['asr_ms']==5 and details['mt_ms']==2
        assert details['queue_ms']>=0
    asyncio.run(main())


def test_uncertain_recognition_is_reported_without_a_caption():
    async def main():
        class Uncertain:
            def process(self, *args):
                return {'source_text':'', 'translated':'', 'status':'uncertain_asr'}
        scheduler = FairInference(Uncertain())
        received = []
        async def publish(source, target, error, details):
            received.append((source, target, error))
            scheduler.running = False
        scheduler.offer('speaker', {'pcm':b'pcm', 'source_lang':'en',
                        'target_lang':'hi', 'publish':publish})
        await asyncio.wait_for(scheduler.run(), timeout=2)
        assert received == [('', '', 'uncertain_asr')]
    asyncio.run(main())
