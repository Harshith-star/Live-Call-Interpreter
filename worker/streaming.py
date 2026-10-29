"""Speculative ASR + whole-sentence translation while audio is still arriving.

Drafts are replaceable. A final always wins over a draft. If a speculative
decode included the last voiced frame, reuse it rather than decode again after
endpointing. The full source hypothesis is translated on every revision, so
word order and grammar can change as sentence context becomes available.
"""
import asyncio
import time
from collections import OrderedDict
from .segmentation import Segmenter, FRAME_BYTES


class StreamingSegmenter(Segmenter):
    def __init__(self, vad, *, draft_ms=1400, **kwargs):
        super().__init__(vad, enable_partials=False, **kwargs)
        self.draft_ms = draft_ms
        self.last_draft = None
        self.last_draft_length = 0

    @staticmethod
    def canonical(segment):
        voiced_bytes = len(segment['pcm']) - segment.get('trailing_silence_ms',0)*32
        # Identical voiced audio has an identical recognition input, regardless
        # of how long the endpoint detector waited before declaring it final.
        segment['speech_bytes'] = voiced_bytes
        segment['pcm'] = segment['pcm'][:voiced_bytes] + bytes(160*32)
        return segment

    def push(self, pcm):
        output=[]
        # RTC supplies 20 ms frames, but callers may supply larger chunks.
        for start in range(0,len(pcm),FRAME_BYTES):
            finals=super().push(pcm[start:start+FRAME_BYTES])
            for final in finals:
                output.append(self.canonical(final))
                self.last_draft=None;self.last_draft_length=0
            if not self.active or self.voice_ms < self.min_speech_ms:
                continue
            length=len(self.buffer)
            key=(self.segment_id,length-self.silence_ms*32)
            if self.last_draft and self.last_draft[0] != self.segment_id:
                self.last_draft_length=0
            interval=length-self.last_draft_length>=self.draft_ms*32
            near_end=self.silence_ms>=100
            if key!=self.last_draft and (interval or near_end):
                self.revision+=1
                output.append(self.canonical({'pcm':bytes(self.buffer),'segment_id':self.segment_id,
                    'audio_duration_ms':length//32,'endpoint_wall_ms':int(time.time()*1000),
                    'trailing_silence_ms':self.silence_ms,'is_final':False,'revision':self.revision,
                    'reason':'speculative_endpoint' if near_end else 'streaming_draft'}))
                self.last_draft=key;self.last_draft_length=length
        return output


class StreamingInference:
    def __init__(self, models):
        self.models=models
        self.pending=OrderedDict()
        self.cache={}
        self.trigger=asyncio.Event()
        self.running=True
        self.dropped=0

    def cancel_speaker(self, speaker):
        self.pending.pop(speaker,None);self.cache.pop(speaker,None)

    def offer(self,speaker,job):
        previous=self.pending.get(speaker)
        if previous and previous.get('is_final') and not job.get('is_final'):
            return  # A later sentence's draft cannot evict a finished sentence.
        if previous:
            self.dropped+=1
            if previous.get('is_final') and previous.get('on_drop'):previous['on_drop']()
        job['queued_at_monotonic']=time.perf_counter()
        self.pending[speaker]=job
        self.trigger.set()

    async def run(self):
        while self.running:
            await self.trigger.wait()
            while self.pending:
                # Finish sentences before spending CPU on another preview.
                speaker=next((s for s,j in self.pending.items() if j.get('is_final')),next(iter(self.pending)))
                job=self.pending.pop(speaker)
                if not job.get('valid',lambda:True)():continue
                started=time.perf_counter()
                key=(job.get('segment_id'),job['pcm'],job['source_lang'],job['target_lang'])
                cached=self.cache.get(speaker)
                reused=bool(cached and cached[0]==key)
                try:
                    details=dict(cached[1]) if reused else await asyncio.to_thread(
                        self.models.process,job['pcm'],job['source_lang'],job['target_lang'])
                    if not reused:self.cache[speaker]=(key,dict(details))
                    details['queue_ms']=round((started-job['queued_at_monotonic'])*1000,2)
                    details['reused_draft']=reused
                    details['finalize_ms']=round((time.perf_counter()-started)*1000,2)
                    # Keep the completed result for a final promotion, but do
                    # not send an old preview after a newer revision was queued.
                    newer=self.pending.get(speaker)
                    if not job.get('is_final') and newer:continue
                    if not job.get('valid',lambda:True)():continue
                    await job['publish'](details.get('source_text',''),details.get('translated',''),
                        None if details.get('translated') else details.get('status','empty_asr'),details)
                    if job.get('is_final'):self.cache.pop(speaker,None)
                except Exception:
                    self.cache.pop(speaker,None)
                    await job['publish']('','','translation_unavailable',{'queue_ms':0})
            self.trigger.clear()
