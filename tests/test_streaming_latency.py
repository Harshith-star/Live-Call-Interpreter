import asyncio
from worker.streaming import StreamingSegmenter,StreamingInference
from worker.segmentation import FRAME_BYTES

class Vad:
    def is_speech(self,data,rate):return any(data)

def test_speculative_endpoint_and_final_share_exact_model_input():
    seg=StreamingSegmenter(Vad());out=[]
    for f in [b'\1'*FRAME_BYTES]*100+[bytes(FRAME_BYTES)]*30:out.extend(seg.push(f))
    draft=next(x for x in out if x['reason']=='speculative_endpoint')
    final=out[-1]
    assert final['is_final'] and draft['pcm']==final['pcm']
    assert final['revision']>draft['revision']

def test_resume_after_short_pause_invalidates_speculation():
    seg=StreamingSegmenter(Vad());out=[]
    for f in [b'\1'*FRAME_BYTES]*50+[bytes(FRAME_BYTES)]*8+[b'\2'*FRAME_BYTES]*40+[bytes(FRAME_BYTES)]*30:out.extend(seg.push(f))
    draft=next(x for x in out if x['reason']=='speculative_endpoint')
    assert draft['pcm']!=out[-1]['pcm']
    assert b'\2'*FRAME_BYTES in out[-1]['pcm']

def test_final_reuses_completed_translation_without_second_decode():
    async def run():
        class Models:
            calls=0
            def process(self,*args):
                self.calls+=1
                return {'source_text':'full sentence','translated':'whole translation'}
        models=Models();scheduler=StreamingInference(models);received=[]
        async def publish(source,text,error,timing):
            received.append(timing)
            if len(received)==1:scheduler.offer('speaker',{**job,'is_final':True})
            else:scheduler.running=False
        job={'segment_id':'a','is_final':False,'pcm':b'same audio','source_lang':'en','target_lang':'hi','publish':publish}
        scheduler.offer('speaker',job)
        await asyncio.wait_for(scheduler.run(),2)
        assert models.calls==1 and received[-1]['reused_draft'] is True
    asyncio.run(run())

def test_draft_cannot_evict_waiting_final():
    scheduler=StreamingInference(None)
    scheduler.offer('speaker',{'is_final':True,'segment_id':'a'})
    scheduler.offer('speaker',{'is_final':False,'segment_id':'b'})
    assert scheduler.pending['speaker']['segment_id']=='a'
