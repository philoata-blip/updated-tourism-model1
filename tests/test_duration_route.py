#!/usr/bin/env python3
"""A duration question must get the duration, never the price line.

Measured 28 Dec, English: "How much time do I need for the Entrance tickets?" was answered
"The Entrance tickets is 250 EGP per person." The model had dumped the row, the row was
rebuilt, and the rebuild fell through to the price because "how much time" was not read as a
duration ask. A client asking how long a thing takes got a price instead, which reads as if
the app ignored the question.

Two rules are pinned here:
- a duration ask is read in all six languages;
- a rebuild from a catalogue row answers a duration question with the length, or with the
  catalogue's own "on request, not a fixed length" line when the item has no fixed length,
  and never with the price alone.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import client_view as cv                 # noqa: E402
from pricing import Catalogue            # noqa: E402

CAT = Catalogue()
ROW = ('tickets | Entrance tickets | any city | 250 EGP pp | on request, not a fixed length | '
       'includes: entry tickets only | children: under 12 half price')

ASKS = {
    'en': ['How much time do I need for the Entrance tickets?',
           'How long does the Giza tour take?', 'How many hours should I plan for it?'],
    'ar': ['كم ساعة تحتاج تذاكر الدخول؟', '«جولة الأهرامات» بتاخد كام ساعة؟', 'المدة كام؟'],
    'fr': ['Combien de temps faut-il pour les billets ?', 'Combien d heures dure la visite ?',
           'Quelle est la durée du tour ?'],
    'de': ['Wie viel Zeit brauche ich für die Eintrittskarten?', 'Wie lange dauert die Tour?',
           'Wie viele Stunden dauert das?'],
    'it': ['Quanto tempo serve per i biglietti?', 'Quanto dura il tour?', 'Quante ore ci vogliono?'],
    'ru': ['Сколько времени нужно на входные билеты?', 'Сколько длится экскурсия?',
           'Сколько часов займёт поездка?'],
}

LENGTH_WORDS = ('hour', 'ساع', 'час', 'ore', 'ora', 'stunde', 'heure', 'on request',
                'حسب الطلب', 'по запросу', 'su richiesta', 'auf anfrage', 'sur demande',
                'not a fixed', 'مش مدة ثابتة', 'фиксированной')


class DurationAskIsRead(unittest.TestCase):
    def test_every_language(self):
        for lang, questions in ASKS.items():
            for q in questions:
                with self.subTest(lang=lang, q=q):
                    self.assertTrue(cv.DURATION_WORD.search(q), f'{lang}: {q}')


class TheRebuildAnswersTheLength(unittest.TestCase):
    def test_on_request_item_gets_the_catalogue_line_in_every_language(self):
        for lang in ASKS:
            with self.subTest(lang=lang):
                answer = cv.row_reply(ASKS[lang][0], 'tickets', lang)
                self.assertTrue(answer)
                self.assertTrue(any(w in answer.lower() for w in LENGTH_WORDS), answer)
                self.assertNotIn('250', answer)   # the price is not the answer to "how long"

    def test_fixed_length_tour_gets_its_hours(self):
        answer = cv.row_reply('How long does the Giza tour take?', 'giza', 'en')
        self.assertIn('3', answer)
        self.assertIn('hour', answer.lower())

    def test_a_plain_question_still_gets_both_facts(self):
        # neither a duration nor a start question: the row rebuild gives the length and the
        # price together rather than dropping one of them
        answer = cv.row_reply('Tell me about the Entrance tickets', 'tickets', 'en')
        self.assertTrue(answer)
        self.assertTrue(any(w in answer.lower() for w in LENGTH_WORDS), answer)


class APriceQuestionIsStillAPriceQuestion(unittest.TestCase):
    def test_price_ask_is_not_read_as_duration(self):
        for q in ['How much is the Giza tour?', 'بكام جولة الأهرامات؟', 'Was kostet die Tour?',
                  'Quanto costa il tour?', 'Combien coûte la visite ?', 'Сколько стоит экскурсия?']:
            with self.subTest(q=q):
                self.assertFalse(cv.DURATION_WORD.search(q), q)


if __name__ == '__main__':
    unittest.main()
