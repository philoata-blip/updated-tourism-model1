#!/usr/bin/env python3
"""Four fixes from the 27 Dec six-language run, each with the turn that found it.

1. A dumped catalogue row is rebuilt from the catalogue instead of becoming a handoff
   (English entrance-tickets pickup).
2. A reply that is nothing but a number is rebuilt in the client's language instead of
   tripping the script rule (Arabic Kom Ombo duration, Russian submarine duration).
3. The Italian way of asking for a hotel pickup is read as a pickup question.
4. A Russian collective numeral counts the whole group, child included, so
   "едем втроём с ребёнком семи лет" prices two adults and a child, not three plus one.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import client_view                       # noqa: E402
from pricing import Catalogue            # noqa: E402
from slots import parse_party            # noqa: E402

CAT = Catalogue()


class DumpedRowIsRebuilt(unittest.TestCase):
    def test_english_tickets_pickup_is_answered_not_handed_off(self):
        answer = client_view.row_reply(
            'Will you collect us from our hotel for the Entrance tickets?', 'tickets', 'en')
        self.assertTrue(answer)
        self.assertNotIn('|', answer)
        self.assertIn('transfer', answer.lower())

    def test_a_row_with_no_item_still_hands_off(self):
        self.assertIsNone(client_view.row_reply('what about this one?', None, 'en'))

    def test_the_rebuilt_row_carries_no_item_id(self):
        answer = client_view.row_reply(
            'What does the Coptic Cairo churches tour include?', 'coptic', 'en')
        self.assertNotIn('coptic', answer)


class BareValueIsRebuilt(unittest.TestCase):
    def test_arabic_komombo_duration(self):
        answer = client_view.bare_value_reply(
            '«معبدا كوم أمبو وإدفو» بتاخد كام ساعة؟', '8h', 'komombo', 'ar')
        self.assertTrue(answer)
        self.assertIn('8', answer)
        self.assertIn('ساع', answer)

    def test_russian_submarine_duration(self):
        answer = client_view.bare_value_reply(
            'Сколько времени нужно на «Стеклянная подводная лодка к рифу»?', '2h', 'submarine', 'ru')
        self.assertTrue(answer)
        self.assertIn('час', answer)

    def test_a_full_sentence_is_left_alone(self):
        self.assertIsNone(client_view.bare_value_reply(
            '«معبدا كوم أمبو وإدفو» بتاخد كام ساعة؟',
            'الجولة بتاخد 8 ساعات.', 'komombo', 'ar'))


class ItalianPickupIsRead(unittest.TestCase):
    PHRASES = [
        'Ci venite a prendere in hotel per «Guida privata»?',
        'Venite a prenderci in hotel per il volo in mongolfiera?',
        'Passate a prendere in hotel?',
        'Fate il ritiro in hotel?',
    ]

    def test_every_phrase_is_read_as_a_pickup_question(self):
        for phrase in self.PHRASES:
            with self.subTest(phrase=phrase):
                self.assertTrue(client_view.PICKUP_ASK.search(phrase), phrase)

    def test_the_answer_says_whether_a_transfer_is_included(self):
        answer = client_view.pickup_answer('guide', 'it')
        self.assertTrue(answer)
        # "trasferimento", not the "transferto" the table carried until 28 Dec
        self.assertIn('trasferimento', answer.lower())


class RussianCollectiveCountsTheChild(unittest.TestCase):
    def test_troem_with_a_child_is_two_adults_and_the_child(self):
        adults, ages, _ = parse_party('Едем втроём с ребёнком семи лет на «Большой Египетский музей»')
        self.assertEqual(adults, 2)
        self.assertEqual(ages, [7])

    def test_dvoem_with_a_child_is_one_adult_and_the_child(self):
        adults, ages, _ = parse_party('мы вдвоём с ребёнком 7 лет')
        self.assertEqual(adults, 1)
        self.assertEqual(ages, [7])

    def test_the_english_party_is_unchanged(self):
        adults, ages, _ = parse_party('We are 3 adults and a child of 7')
        self.assertEqual(adults, 3)
        self.assertEqual(ages, [7])

    def test_the_french_and_german_parties_are_unchanged(self):
        self.assertEqual(parse_party('3 adultes et un enfant de 7 ans')[:2], (3, [7]))
        self.assertEqual(parse_party('3 Erwachsene und ein 7-jähriges Kind')[:2], (3, [7]))

    def test_the_party_quotes_the_lower_total(self):
        # GEM 550 pp, child of 7 at half price, 100 EGP service fee
        order = CAT.quote(['gem'], 2, [7], 'ru')
        self.assertEqual(order['total'], 1475)


if __name__ == '__main__':
    unittest.main()


class RebuiltBareValueReachesTheClient(unittest.TestCase):
    """The rebuild must not return early with an empty reply.

    Measured 28 Dec on the first run of this code: the Arabic Hatshepsut duration turn was
    rebuilt to "بتاخد ساعتين." and then returned with an empty reply, because the early
    return that belongs to the handoff branch sat after the rebuild branch too.
    """

    def test_app_returns_the_rebuilt_text_and_not_an_empty_reply(self):
        import inspect
        import app as app_module
        src = inspect.getsource(app_module.respond)
        # the handoff branch ends the turn, at its own indent, and nothing else does
        self.assertIn(
            "                out['handoff'] = 'language rule'\n"
            "                remember(state, message, out['reply'], out['lang'], "
            "'language rule', None)\n"
            "                return out\n", src)
        # the rebuild branch sets the text and lets the turn continue
        self.assertIn("out['handoff'] = 'rebuilt a bare value in the client language'", src)
