"""FLEURS decoding comparison; processing latency only, not remote-screen latency."""
import argparse
import hashlib
import json
import os
import sys
import wave
from pathlib import Path
from worker.inference import OfflineModels

sys.path.insert(0,str(Path(__file__).resolve().parent))
from report_fleurs import words, distance
from analyze_caption_trace import percentile


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--fixtures',default='/fixtures')
    parser.add_argument('--output',default='/results/fleurs_decoding_comparison.json')
    parser.add_argument('--per-language',type=int,default=10)
    args=parser.parse_args();root=Path(args.fixtures)
    all_rows=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    rows=[r for lang in ('en','hi') for r in [x for x in all_rows if x['language']==lang][:args.per_language]]
    model=OfflineModels()
    if model.whisper is None:raise RuntimeError(model.error)
    results=[]
    for row in rows:
        path=root/row['file']
        assert hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256']
        with wave.open(str(path),'rb') as f:pcm=f.readframes(f.getnframes())
        # Alternate order to reduce warm/cold-order bias. Same-language target
        # isolates recognition from translation caches.
        beams=[3,2,1] if len(results)%2==0 else [1,2,3]
        for beam in beams:
            os.environ['ASR_BEAM_SIZE']=str(beam)
            output=model.process(pcm,row['language'],row['language'])
            ref=words(row['transcript']);hyp=words(output.get('source_text'))
            result={'phrase_id':row['phrase_id'],'language':row['language'],'beam':beam,
                'reference':row['transcript'],'reference_words':len(ref),'edits':distance(ref,hyp),**output}
            results.append(result)
            print(row['phrase_id'],beam,output['asr_ms'],result['edits'],flush=True)
    summary={}
    for beam in (3,2,1):
        selected=[r for r in results if r['beam']==beam]
        summary[beam]={'count':len(selected),'asr_p50_ms':round(percentile([r['asr_ms'] for r in selected],50),1),
            'asr_p95_ms':round(percentile([r['asr_ms'] for r in selected],95),1),
            'wer_pct':round(100*sum(r['edits'] for r in selected)/sum(r['reference_words'] for r in selected),2)}
    Path(args.output).write_text(json.dumps({'summary':summary,'rows':results,
        'scope':'First 10 FLEURS test clips per language; no endpoint, queue, network, translation or browser paint included.'},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary),flush=True)


if __name__=='__main__':main()
