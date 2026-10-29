import pytest

pytest.importorskip('whisper_normalizer')
from scripts.fair_wer import fair_words


def test_english_number_words_match_digits():
    assert fair_words('between one fifty and two hundred copies', 'en') == \
        fair_words('between 150 and 200 copies', 'en')


def test_english_keeps_bracketed_words_and_comma_boundaries():
    assert fair_words('basic (alkaline) the chemical', 'en') == ['basic', 'alkaline', 'the', 'chemical']
    assert fair_words('By 1976, thirty percent', 'en') == ['by', '1976', '30%']


def test_hindi_spelling_variants_match_and_vowel_signs_survive():
    assert fair_words('हालाँकि मेंडोज़ा धुआँ, १० बजे।', 'hi') == fair_words('हालांकि मेंडोजा धुआं 10 बजे', 'hi')
    assert fair_words('क़िला', 'hi') == fair_words('किला', 'hi') == ['किला']
