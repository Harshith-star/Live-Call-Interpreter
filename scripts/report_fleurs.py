"""Report every FLEURS row, including missing captions; no translation-quality claim."""
import json
import unicodedata
import sys
from pathlib import Path
from analyze_caption_trace import summarize


def words(text):
    text=unicodedata.normalize('NFC',text or '').casefold()
    return ''.join(' ' if unicodedata.category(ch).startswith('P') else ch for ch in text).split()


def distance(a,b):
    previous=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        current=[i]
        for j,y in enumerate(b,1):
            current.append(min(current[-1]+1,previous[j]+1,previous[j-1]+(x!=y)))
        previous=current
    return previous[-1]


def stats(rows):
    result=summarize(rows)
    total=errors=exact=0
    for row in rows:
        reference=words(row.get('reference_transcript'))
        hypothesis=words(row.get('source_text'))
        total+=len(reference);errors+=distance(reference,hypothesis)
        exact+=int(bool(reference) and reference==hypothesis)
    result.update(reference_words=total,word_edits=errors,wer_pct=round(100*errors/total,2) if total else None,
        exact_transcripts=exact,wer_includes_missing_as_deletions=True)
    return result


def main():
    path=Path(sys.argv[1]);rows=[json.loads(s) for s in path.read_text(encoding='utf-8').splitlines() if s.strip()]
    result={'overall':stats(rows),'by_direction':{d:stats([r for r in rows if r.get('direction')==d]) for d in ['en-hi','hi-en']},
        'dataset':'google/fleurs test split; first 60 eligible rows per language (0.8–7.5 seconds)',
        'limitations':['WER measures speech recognition, not translation accuracy.',
            'Local Chromium benchmark; no physical phone or weak-4G shaping.',
            'Final-caption latency excludes login and bot verification; timed from fixture end to remote DOM paint.',
            'A missing caption remains in coverage and WER; percentiles describe delivered captions only.']}
    path.with_name(path.stem+'_results.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
