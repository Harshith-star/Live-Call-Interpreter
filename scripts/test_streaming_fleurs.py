"""Wall-clock replay of FLEURS through the real VAD, scheduler, ASR and MT.

This is worker-ready latency, not browser paint. Feed at 20 ms cadence while
inference runs, with one or two simultaneous speech streams. No text oracle,
pre-recorded model timing, or generated speech is used.
"""
import argparse
import asyncio
import hashlib
import json
import time
import wave
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from worker.inference import OfflineModels,FairInference
from worker.segmentation import Segmenter,FRAME_BYTES
from worker.speech_detection import RecentSpeechVad
from worker.streaming import StreamingSegmenter,StreamingInference
from worker.incremental import IncrementalModels,IncrementalSpeech
from scripts.report_fleurs import words,distance
from scripts.analyze_caption_trace import percentile


async def replay(row,root,scheduler,mode,draft_ms):
    path=root/row['file'];assert hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256']
    with wave.open(str(path),'rb') as f:pcm=f.readframes(f.getnframes())
    segmenter=StreamingSegmenter(RecentSpeechVad(),draft_ms=draft_ms) if mode=='streaming' else Segmenter(RecentSpeechVad())
    if mode=='incremental':segmenter=IncrementalSpeech(scheduler.models.speech[row['language']])
    events=[];finished=asyncio.Event();last_emitted=None;max_feed_lag=0;first_partial_ms=None
    start=time.perf_counter();speech_end=start+len(pcm)/32000
    # Pad final partial frame, then leave 1.2s for endpoint detection.
    padded=pcm+bytes((-len(pcm))%FRAME_BYTES)+bytes(32000*12//10)
    for offset in range(0,len(padded),FRAME_BYTES):
        due=start+(offset+FRAME_BYTES)/32000
        await asyncio.sleep(max(0,due-time.perf_counter()))
        max_feed_lag=max(max_feed_lag,time.perf_counter()-due)
        segments=await asyncio.to_thread(segmenter.push,padded[offset:offset+FRAME_BYTES])
        if first_partial_ms is None and getattr(segmenter,'partial',''):
            first_partial_ms=round((time.perf_counter()-start)*1000,2)
        for segment in segments:
            last_emitted=segment['segment_id']
            async def publish(source,text,error,timing,segment=segment):
                events.append({'at_ms':round((time.perf_counter()-start)*1000,2),
                    'source':source,'translation':text,'error':error,'is_final':segment['is_final'],
                    'segment_id':segment['segment_id'],'reason':segment['reason'],**timing})
                if segment['is_final'] and segment['segment_id']==last_emitted:finished.set()
            scheduler.offer(row['phrase_id'],{'pcm':segment['pcm'],'source_lang':row['language'],
                **({'source_text':segment['source_text'],'asr_ms':segment['asr_ms']} if 'source_text' in segment else {}),
                'target_lang':'hi' if row['language']=='en' else 'en','segment_id':segment['segment_id'],
                'is_final':segment['is_final'],'publish':publish})
            if segment['is_final']:finished.clear()
    try:await asyncio.wait_for(finished.wait(),25)
    except asyncio.TimeoutError:pass
    finals=[e for e in events if e['is_final']]
    successful=[e for e in finals if e['translation'] and not e['error']]
    # The last final must exist and succeed; earlier fragments cannot pass it.
    final=finals[-1] if finals and finals[-1]['segment_id']==last_emitted else None
    ok=bool(final and final['translation'] and not final['error'])
    hypothesis=' '.join(e['source'] for e in successful)
    ref=words(row['transcript']);hyp=words(hypothesis)
    result={'phrase_id':row['phrase_id'],'language':row['language'],'mode':mode,'duration_ms':len(pcm)/32,
        'reference':row['transcript'],'source_text':hypothesis,'reference_words':len(ref),'edits':distance(ref,hyp),
        'final_ms_after_end':round(final['at_ms']-len(pcm)/32,2) if ok else None,
        'first_draft_ms_after_end':next((round(e['at_ms']-len(pcm)/32,2) for e in events if not e['is_final'] and e['translation']),None),
        'final_reused_draft':bool(final and final.get('reused_draft')),
        'first_partial_ms_from_start':first_partial_ms,
        'max_feed_lag_ms':round(max_feed_lag*1000,2),'events':events,'status':'ok' if ok else 'missing_or_rejected'}
    scheduler.cancel_speaker(row['phrase_id'])
    print(row['phrase_id'],mode,result['status'],result['final_ms_after_end'],'ms; edits',result['edits'],flush=True)
    return result


async def run(args):
    root=Path(args.fixtures);rows=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    groups=[[r for r in rows if r['language']==lang][:args.per_language] for lang in ('en','hi')]
    models=await asyncio.to_thread(IncrementalModels if args.mode=='incremental' else OfflineModels)
    if not models.ready:raise RuntimeError(models.error)
    scheduler=StreamingInference(models) if args.mode=='streaming' else FairInference(models)
    task=asyncio.create_task(scheduler.run());results=[]
    try:
        for pair in zip(*groups):
            if args.streams==2:batch=await asyncio.gather(*(replay(r,root,scheduler,args.mode,args.draft_ms) for r in pair))
            else:batch=[await replay(r,root,scheduler,args.mode,args.draft_ms) for r in pair]
            results.extend(batch)
            Path(args.out).write_text(json.dumps({'rows':results},ensure_ascii=False,indent=2),encoding='utf-8')
    finally:
        scheduler.running=False;scheduler.trigger.set();await task
    def stats(selected):
        values=[max(0,r['final_ms_after_end']) for r in selected if r['final_ms_after_end'] is not None]
        return {'clips':len(selected),'delivered':len(values),'missing_or_rejected':len(selected)-len(values),
            'p50_ms':round(percentile(values,50),1) if values else None,
            'p95_ms':round(percentile(values,95),1) if values else None,
            'under_3s':sum(v<=3000 for v in values),'reused_drafts':sum(r['final_reused_draft'] for r in selected),
            'wer_pct':round(100*sum(r['edits'] for r in selected)/sum(r['reference_words'] for r in selected),1)}
    summary={'mode':args.mode,'streams':args.streams,'draft_ms':args.draft_ms,'overall':stats(results),
        'by_language':{lang:stats([r for r in results if r['language']==lang]) for lang in ('en','hi')},
        'scope':'Real-time worker replay, no browser/network/paint. Vosk small streaming models for incremental; Whisper small int8 beam 3 for other modes; same Argos MT.',
        'max_feed_lag_ms':max(r['max_feed_lag_ms'] for r in results)}
    Path(args.out).write_text(json.dumps({'summary':summary,'rows':results},ensure_ascii=False,indent=2),encoding='utf-8')
    print('SUMMARY',json.dumps(summary),flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--mode',choices=['baseline','streaming','incremental'],required=True)
    ap.add_argument('--fixtures',default='/fixtures');ap.add_argument('--out',required=True)
    ap.add_argument('--per-language',type=int,default=4);ap.add_argument('--streams',type=int,default=1)
    ap.add_argument('--draft-ms',type=int,default=1400)
    asyncio.run(run(ap.parse_args()))
