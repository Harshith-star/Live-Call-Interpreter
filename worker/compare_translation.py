"""Compare ONE offline translation backend per process, not both weights at once.

Run inside worker container with --engine argos. Optional IndicTrans2 requires its
separate dependencies and gated weights; do not enable on production until benchmarked.
"""
import argparse
import json
import os
import statistics
import time
from pathlib import Path

EXAMPLES=[
 {'direction':'en-hi','source':'Where is the nearest railway station?',
  'reference':'सबसे नज़दीकी रेलवे स्टेशन कहाँ है?'},
 {'direction':'en-hi','source':'Please speak a little more slowly.',
  'reference':'कृपया थोड़ा और धीरे बोलिए।'},
 {'direction':'en-hi','source':'I will call you again tomorrow.',
  'reference':'मैं तुम्हें कल फिर फोन करूंगा।'},
 {'direction':'en-hi','source':'I did not understand the last sentence.',
  'reference':'मुझे आखिरी वाक्य समझ नहीं आया।'},
 {'direction':'hi-en','source':'आप मुझसे कब मिल सकते हैं?',
  'reference':'When can you meet me?'},
 {'direction':'hi-en','source':'मुझे इंटरनेट से जुड़ने में समस्या हो रही है।',
  'reference':'I am having trouble connecting to the internet.'},
 {'direction':'hi-en','source':'कृपया मुझे अपना पता भेज दीजिए।',
  'reference':'Please send me your address.'},
 {'direction':'hi-en','source':'कल हमें जल्दी निकलना होगा।',
  'reference':'We will have to leave early tomorrow.'},
]


def select(engine):
    if engine=='argos':
        from argostranslate.translate import get_installed_languages
        langs={x.code:x for x in get_installed_languages()}
        paths={(s,d):langs[s].get_translation(langs[d]) for s,d in [('hi','en'),('en','hi')]}
        if any(x is None for x in paths.values()):raise RuntimeError('Install offline Argos models first')
        return lambda src,s,d:paths[(s,d)].translate(src)
    if engine=='indictrans2':
        from .indictrans2 import IndicTrans2Translator
        model=IndicTrans2Translator()
        return model.translate
    raise ValueError('Unknown engine')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--engine',choices=['argos','indictrans2'],default='argos')
    parser.add_argument('--input',type=Path,help='JSON array with direction, source, reference')
    parser.add_argument('--out',type=Path,default=Path('translation-comparison.json'))
    args=parser.parse_args()
    samples=json.loads(args.input.read_text(encoding='utf8')) if args.input else EXAMPLES
    translator=select(args.engine)
    results=[]
    for sample in samples:
        lang,dest=sample['direction'].split('-')
        started=time.perf_counter()
        output=translator(sample['source'],lang,dest)
        results.append({**sample,'hypothesis':output,
                        'latency_ms':round((time.perf_counter()-started)*1000,2)})
    from backend.metrics import percentile
    grouped={d:[r['latency_ms'] for r in results if r['direction']==d] for d in ('en-hi','hi-en')}
    report={'engine':args.engine, 'cases':len(results),
        'latency_by_direction':{d:{'p50':percentile(v,.5),'p95':percentile(v,.95)}
                                for d,v in grouped.items() if v},
        'samples':results,
        'quality_note':'Translation quality requires human bilingual review; the reference is displayed, no invented BLEU/COMET score.'}
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('Saved',args.out)
    for d,stats in report['latency_by_direction'].items():print(d,stats)

if __name__=='__main__':main()
