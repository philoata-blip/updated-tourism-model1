#!/usr/bin/env python3
"""The start route: a start-time question must reach the sheet's own start line.

Arabic and Russian both failed this in the 26 Dec run on a55ab24. The Arabic keys
carried "ميعاد البداية" but not the everyday possessive form "معادها إمتى" that the
client actually writes, so a start question fell through to the catalogue row and the
model answered with the duration. Russian had the same hole for "отправление"/"выезд".

Every phrasing below is one the client used or a plain variant of it, and each one is
its own test, so a future key edit that drops one of them fails on the phrasing it broke.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from pricing import Catalogue          # noqa: E402
import retrieve                         # noqa: E402

CAT = Catalogue()
AR_ITEM = '«جولة طعام في وسط البلد»'
RU_ITEM = '«Пробное погружение, два дайва»'

AR_PHRASINGS = [
    'معادها إمتى؟',
    'معاده إمتى؟',
    'ميعادها إمتى؟',
    'موعدها إمتى؟',
    'معاد الجولة إمتى؟',
    'ميعاد الجولة إمتى؟',
    'امتى الجولة؟',
    'الجولة بتبدأ امتى؟',
    'بتبدأ امتى؟',
    'هتبدأ امتى؟',
    'بتنطلق امتى؟',
    'وقت البداية إمتى؟',
    'وقت الانطلاق إمتى؟',
    'امتى هنبدأ؟',
    'امتى هنبدا؟',
    'هنبدأ امتى؟',
]

DE_PHRASINGS = [
    'Wann geht es bei der Tour los?',
    'Wann geht die Tour los?',
    'Wann gehts los?',
    'Wann fängt die Tour an?',
    'Ab wann geht die Tour?',
    'Um wie viel Uhr startet die Tour?',
    'Wann startet die Tour?',
    'Wann beginnt die Tour?',
    'Was ist die Startzeit?',
    'Wie spät geht es los?',
]

RU_PHRASINGS = [
    'Когда отправление?',
    'Во сколько отправление?',
    'Когда выезд?',
    'Во сколько выезд?',
    'Когда начинается экскурсия?',
]


class StartTopicReached(unittest.TestCase):
    def _topics(self, message, lang):
        return retrieve.retrieve(message, lang)['topics']

    def test_arabic_phrasings_reach_the_start_topic(self):
        for phrase in AR_PHRASINGS:
            with self.subTest(phrase=phrase):
                topics = self._topics(f'{AR_ITEM} {phrase}', 'ar')
                self.assertIn('start_time', topics,
                              f'Arabic start question not routed: {phrase}')

    def test_russian_phrasings_reach_the_start_topic(self):
        for phrase in RU_PHRASINGS:
            with self.subTest(phrase=phrase):
                topics = self._topics(f'{phrase} {RU_ITEM}', 'ru')
                self.assertIn('start_time', topics,
                              f'Russian start question not routed: {phrase}')

    def test_german_phrasings_reach_the_start_topic(self):
        # measured 28 Dec: "Wann geht es bei ... los?" reached no topic at all, so the model
        # answered "keine festen Startzeiten" for a tour the sheet says starts at 8
        for phrase in DE_PHRASINGS:
            with self.subTest(phrase=phrase):
                topics = self._topics(f'{phrase} „Römisches Amphitheater“', 'de')
                self.assertIn('start_time', topics, f'German start question not routed: {phrase}')

    def test_the_start_line_is_the_sheets_own_arabic_sentence(self):
        facts = retrieve.retrieve(f'{AR_ITEM} معادها إمتى؟', 'ar')['text']
        self.assertIn('٨ الصبح', facts)
        self.assertIn('الاستقبال من الفندق', facts)

    def test_the_german_start_answer_is_the_sheets_own_sentence(self):
        import client_view as cv
        q = 'Wann geht es bei „Römisches Amphitheater“ los?'
        out = cv.client_reply(q, 'Keine festen Startzeiten hinterlegt.', 'de',
                              {'items': ['roman'], 'subject_items': ['roman']})
        self.assertIn('8 Uhr', out.get('reply') or '')

    def test_a_price_question_is_not_routed_to_the_start_line(self):
        # the negative control: a price question must not pick up the start line instead of
        # the catalogue row. (A separate, older gap: an Arabic duration question reaches
        # start_time and not the duration topic, because a bare "اي ساعه" key matches any
        # message with "ساعه" in it. That predates this change and is reported, not fixed.)
        topics = self._topics('بكام «جولة طعام في وسط البلد»؟', 'ar')
        self.assertNotIn('start_time', topics)


class OnRequestRowCarriesItsStartLine(unittest.TestCase):
    """An add-on has no fixed start, so its row must carry the sheet's own start line.

    Without it the model answered a start question with the duration line that sits in
    the same row - right in substance, wrong line, and the checker keys on the line.
    """

    def test_arabic_row_has_the_start_line(self):
        row = [r for r in CAT.price_rows(['guide'], 'ar') if r.startswith('- guide')][0]
        self.assertIn('starts:', row)
        self.assertIn('بيبدأ في الوقت اللي تتفق عليه معانا', row)

    def test_russian_row_has_the_start_line(self):
        row = [r for r in CAT.price_rows(['guide'], 'ru') if r.startswith('- guide')][0]
        self.assertIn('starts:', row)
        self.assertIn('о котором вы договоритесь', row.split('starts:')[1])

    def test_a_fixed_length_tour_row_is_unchanged(self):
        row = [r for r in CAT.price_rows(['giza'], 'en') if r.startswith('- giza')][0]
        self.assertIn('3h', row)
        self.assertNotIn('starts:', row)


if __name__ == '__main__':
    unittest.main()
