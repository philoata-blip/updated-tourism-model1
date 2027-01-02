#!/usr/bin/env python3
"""Two more of the same family, both found by the 2 Jan six-language run.

1. A duration is not a price. The Italian package question was answered "6 giorni ...
   sono 144 ore in totale" - correct - and the guard read 144 as money because "ore"
   was missing from its unit list, so the reply became a handoff. The unit list is now
   the six languages it claims to cover.

2. A bare price carries no language. The Russian seafood-walk question was answered
   "600 EGP pp": right number, Latin script, so the script rule handed the client off.
   A reply that is nothing but a price is rebuilt from the catalogue in the client's
   language, and only when the number is that item's own price.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from client_view import bare_price_reply                       # noqa: E402
from price_guard import check as guard_check                   # noqa: E402
from pricing import Catalogue                                  # noqa: E402

CAT = Catalogue()

RU_QUESTION = 'Назовите цену за человека на «Прогулка по набережной с морепродуктами».'

ITALIAN_PACKAGE_REPLY = (
    'Il pacchetto «6 giorni Il Cairo e Hurghada» (*pkg_redsea_cairo*) ha una durata di '
    '**6 giorni** (6d). \n\nSe intendi la durata in ore, considerando l\'intera durata del '
    'pacchetto, sono **144 ore** in totale (6 giorni × 24 ore).'
)


class ADurationIsNotAPrice(unittest.TestCase):
    def test_the_italian_package_answer_is_sent(self):
        verdict = guard_check(ITALIAN_PACKAGE_REPLY,
                              {'lang': 'it', 'has_facts': True,
                               'subject_items': ['pkg_redsea_cairo']}, CAT)
        self.assertTrue(verdict['ok'], verdict['blocked'])

    def test_the_same_number_as_money_is_still_blocked(self):
        verdict = guard_check('Il pacchetto costa 144 EGP a persona.',
                              {'lang': 'it', 'has_facts': True,
                               'subject_items': ['pkg_redsea_cairo']}, CAT)
        self.assertFalse(verdict['ok'])

    def test_duration_units_in_every_language(self):
        for sentence in ('It takes 4 ore in totale.', 'Il faut 4 heures au total.',
                         'Es dauert 4 Stunden insgesamt.', 'Это займёт 4 часа всего.',
                         'The whole day is 4 hours.'):
            verdict = guard_check(sentence, {'lang': 'en', 'has_facts': True}, CAT)
            self.assertTrue(verdict['ok'], (sentence, verdict['blocked']))


class ABarePriceIsRebuilt(unittest.TestCase):
    def test_russian_bare_price_comes_back_in_russian(self):
        answer = bare_price_reply(RU_QUESTION, '600 EGP pp', 'alexfood', 'ru')
        self.assertTrue(answer)
        self.assertIn('600', answer)
        self.assertRegex(answer, '[А-Яа-я]')

    def test_a_number_that_is_not_the_items_price_is_not_reused(self):
        self.assertIsNone(bare_price_reply(RU_QUESTION, '700 EGP pp', 'alexfood', 'ru'))

    def test_a_duration_question_does_not_get_a_price(self):
        self.assertIsNone(bare_price_reply('Сколько времени?', '600 EGP pp', 'alexfood', 'ru'))

    def test_arabic_and_italian(self):
        self.assertTrue(bare_price_reply('بكام جولة الأكل البحري؟', '600 جنيه للفرد',
                                        'alexfood', 'ar'))
        self.assertTrue(bare_price_reply('Quanto costa la passeggiata?',
                                        '600 EGP a persona', 'alexfood', 'it'))

    def test_a_real_sentence_is_left_alone(self):
        self.assertIsNone(bare_price_reply(RU_QUESTION,
                                          'Прогулка стоит 600 EGP с человека.', 'alexfood', 'ru'))


if __name__ == '__main__':
    unittest.main()
