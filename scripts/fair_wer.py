"""Fair WER: normalize reference and hypothesis the same way, then compare.

English uses Whisper's published EnglishTextNormalizer (number words become
digits, British/American spellings and punctuation are unified), applied per
clause and keeping bracketed words (see english_words). Whisper's
basic normalizer deletes Devanagari vowel signs, so Hindi uses explicit rules:
nukta and chandrabindu are folded (ज़/ज and धुआँ/धुआं are both accepted
spellings), Devanagari digits become ASCII, punctuation is removed. Raw WER
from report_fleurs.words is printed alongside, so nothing is hidden.

    python scripts/fair_wer.py results/repeat2.json results/step1_en_lgraph.json
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

from whisper_normalizer.english import EnglishTextNormalizer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report_fleurs import words, distance

ENGLISH = EnglishTextNormalizer()
HINDI_FOLD = str.maketrans({'़': None, 'ँ': 'ं',
                            **{chr(0x0966 + i): str(i) for i in range(10)}})


def hindi_words(text):
    # NFD splits precomposed nukta letters (क़ U+0958 ...) so the nukta can be dropped.
    text = unicodedata.normalize('NFD', text or '').translate(HINDI_FOLD)
    text = unicodedata.normalize('NFC', text).casefold()
    return ''.join(' ' if unicodedata.category(ch)[0] in 'PS' else ch for ch in text).split()


def english_words(text):
    # Whisper's normalizer deletes bracketed text, which FLEURS uses for spoken
    # words ("basic (alkaline)"), and joins numbers across commas ("1976, thirty"
    # -> "197630"). Keep bracket contents and normalize each clause separately.
    text = re.sub(r'(?<=\d),(?=\d{3})', '', text or '')
    text = re.sub(r'[()\[\]{}]', ' ', text)
    return [w for clause in re.split(r'[,.;:!?"]+', text) for w in ENGLISH(clause).split()]


def fair_words(text, language):
    return english_words(text) if language == 'en' else hindi_words(text)


def score(rows, normalize):
    edits = total = 0
    for row in rows:
        ref = normalize(row['reference'], row['language'])
        edits += distance(ref, normalize(row['source_text'], row['language']))
        total += len(ref)
    return round(100 * edits / total, 1) if total else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('results', nargs='+', help='JSON from scripts/test_streaming_fleurs.py')
    ap.add_argument('--examples', type=int, default=0, help='show N clips whose score changed most')
    args = ap.parse_args()
    raw = lambda text, language: words(text)
    print(f"{'result':28s} {'lang':4s} {'clips':>5s} {'raw WER':>8s} {'fair WER':>9s}")
    for path in args.results:
        rows = json.loads(Path(path).read_text(encoding='utf-8'))['rows']
        for language in ('en', 'hi', 'all'):
            sel = [r for r in rows if language in ('all', r['language'])]
            if not sel:
                continue
            print(f"{Path(path).stem:28s} {language:4s} {len(sel):5d} {score(sel, raw):7.1f}% {score(sel, fair_words):8.1f}%")
        if args.examples:
            def gain(r):
                return (distance(words(r['reference']), words(r['source_text']))
                        - distance(fair_words(r['reference'], r['language']), fair_words(r['source_text'], r['language'])))
            for r in sorted(rows, key=gain, reverse=True)[:args.examples]:
                print(f"  {r['phrase_id']} errors no longer counted: {gain(r)}")
                print(f"    reference : {' '.join(fair_words(r['reference'], r['language']))}")
                print(f"    recognized: {' '.join(fair_words(r['source_text'], r['language']))}")


if __name__ == '__main__':
    main()
