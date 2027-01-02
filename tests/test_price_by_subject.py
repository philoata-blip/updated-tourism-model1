#!/usr/bin/env python3
"""One fault family from the 1 Jan six-language run: a figure was judged by the
reply around it instead of by the item it belongs to.

1. Arabic biblio price (val2-ar-biblio-price-1). The model answered the question
   asked - 450 EGP for the Alexandria library and Qaitbay fort - and added the
   full-day Alexandria tour from Cairo at its real 1200. The guard did not
   recognise the tour's Arabic name as written in the reply, so 1200 was
   attributed to the four other items the same sentence mentioned and the whole
   reply, correct answer included, was replaced by a handoff.

2. German guide price (val2-de-guide-price-1). The question asked the price of a
   private guide. The FACTS block carried the guide row at 350 EGP, and also the
   tax answer, because the Italian VAT key 'iva' was matched as a fragment inside
   the German item name "Privatführer". The model answered with the tax line,
   which carries a registration number and no price at all.

Both are the same fault: a match on a piece of a word, or on the whole reply,
instead of on the item the figure belongs to.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from price_guard import check as guard_check, names_item   # noqa: E402
from pricing import Catalogue                              # noqa: E402
from retrieve import retrieve                              # noqa: E402

CAT = Catalogue()

BIBLIO_REPLY = (
    'سعر جولة **مكتبة الإسكندرية وقلعة قايتباي** هو **450 جنيه مصري للفرد** '
    '(الأطفال أقل من 12 سنة نصف السعر)، وتستغرق حوالي 4 ساعات، وتشمل التذاكر والمرشد السياحي.\n\n'
    'ملحوظة: الجولات بتبدأ من المدينة اللي فيها الموقع نفسه، مش من مدينة العميل. '
    'لو حابب تبدأ من مكان تاني أقدر أرتب استقبال من المطار أو سيارة خاصة، وفيه جولة إسكندرية '
    'يوم كامل من القاهرة (بـ 1200 جنيه مصري للفرد، وتشمل الانتقالات والغداء والمياه).'
)


class ArabicSecondItemPrice(unittest.TestCase):
    def test_the_tour_named_in_arabic_is_recognised(self):
        sentence = ('وفيه جولة إسكندرية يوم كامل من القاهرة '
                    '(بـ 1200 جنيه مصري للفرد، وتشمل الانتقالات والغداء والمياه).')
        self.assertIn('alexfull', names_item(sentence, CAT))

    def test_a_correct_answer_with_a_second_items_price_is_sent(self):
        verdict = guard_check(BIBLIO_REPLY, {'lang': 'ar', 'has_facts': True}, CAT)
        self.assertTrue(verdict['ok'], verdict['blocked'])
        self.assertIsNone(verdict['safe_reply'])

    def test_a_figure_that_is_no_items_price_is_still_blocked(self):
        verdict = guard_check(BIBLIO_REPLY.replace('1200', '1300'),
                              {'lang': 'ar', 'has_facts': True}, CAT)
        self.assertFalse(verdict['ok'])


class GermanGuidePrice(unittest.TestCase):
    def test_the_price_question_carries_the_guide_row(self):
        out = retrieve('Was verlangen Sie für „Privatführer“?', 'de', CAT)
        self.assertIn('guide', out['items'])
        self.assertIn('350 EGP', out['text'])

    def test_the_tax_line_does_not_answer_a_price_question(self):
        out = retrieve('Was verlangen Sie für „Privatführer“?', 'de', CAT)
        self.assertNotIn('taxes', out['topics'])

    def test_a_short_key_does_not_match_inside_a_word(self):
        out = retrieve('Was verlangen Sie für Privatführer?', 'de', CAT)
        self.assertNotIn('taxes', out['topics'])


class RealTaxQuestionsStillWork(unittest.TestCase):
    def test_german(self):
        self.assertIn('taxes', retrieve('Sind die Preise inkl. MwSt?', 'de', CAT)['topics'])

    def test_english(self):
        self.assertIn('taxes',
                      retrieve('Is VAT added on top of the price?', 'en', CAT)['topics'])

    def test_italian(self):
        self.assertIn('taxes', retrieve("L'IVA è inclusa?", 'it', CAT)['topics'])

    def test_arabic(self):
        self.assertIn('taxes',
                      retrieve('هل الأسعار شاملة الضريبة؟', 'ar', CAT)['topics'])


class PluralsStillMatch(unittest.TestCase):
    def test_hotels_topic_still_answers_a_plural_question(self):
        self.assertIn('hotels',
                      retrieve('Will you collect us from our hotels?', 'en', CAT)['topics'])


if __name__ == '__main__':
    unittest.main()
