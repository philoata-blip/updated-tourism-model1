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
import client_view as cv                # noqa: E402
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


class ALengthIsNotAClockTime(unittest.TestCase):
    """29 Dec: "At what hour does the Dolphin House boat trip set off?" was left unanswered.

    The model's reply said it had no departure time and that the trip is a 7-hour one. "a 7"
    in "a 7-hour trip" was read as a clock time, so the reply counted as an answer and the
    sheet's own start line never replaced it.
    """

    RAW = ("I don't have the exact departure time for the Dolphin House boat trip in my "
           "system, only that it is a 7-hour trip. Would you like me to help you with "
           "anything else regarding this excursion?")

    def test_a_seven_hour_trip_is_not_a_start_time(self):
        self.assertFalse(cv.CLOCK_TIME.search(self.RAW))

    def test_the_start_line_answers_the_question(self):
        out = cv.client_reply('At what hour does the Dolphin House boat trip set off?',
                              self.RAW, 'en',
                              {'subject_items': ['dolphin'], 'items': [], 'lang': 'en',
                               'has_facts': True})
        self.assertEqual(out['reply'], cv.sheet_answer('start_time', 'en'))

    def test_a_clock_time_is_still_read_as_one(self):
        for text in ('It starts at 8 in the morning.', 'Abfahrt um 8 Uhr.',
                     'Départ à 8 heures.', 'Начало в 8:00.'):
            with self.subTest(text=text):
                self.assertTrue(cv.CLOCK_TIME.search(text), text)


class TheDepartureVerbIsAStartQuestion(unittest.TestCase):
    def test_leave_asks_for_a_start(self):
        for q in ('What time does the boat leave?', 'When do we leave for the trip?',
                  'What time does it leave the hotel?'):
            with self.subTest(q=q):
                self.assertTrue(cv.asks_start_question(q), q)

    def test_leaving_a_bag_is_not_a_start_question(self):
        for q in ('Can I leave my bag at the hotel?', 'I want to leave a review'):
            with self.subTest(q=q):
                self.assertFalse(cv.asks_start_question(q), q)


class HowEarlyAsksForTheStart(unittest.TestCase):
    """Fresh set, 29 Dec: "How early do I need to be up for the Karnak & Luxor temples?"

    The wording named no start word in the list, so a reply that said the catalogue has no
    fixed start time stood as the answer, and the sheet's own start line never replaced it.
    """

    def test_how_early_is_a_start_question(self):
        for q in ('How early do I need to be up for the Karnak & Luxor temples?',
                  'How soon should we be ready?', 'What time should I be at the hotel?'):
            with self.subTest(q=q):
                self.assertTrue(cv.asks_start_question(q), q)

    def test_the_start_line_replaces_a_no_fixed_time_reply(self):
        raw = ('The duration for the Karnak & Luxor temples tour is 3 hours, but the catalogue '
               'does not specify a fixed departure or start time, as tours are usually arranged '
               'based on your preferred schedule.')
        out = cv.client_reply('How early do I need to be up for the Karnak & Luxor temples?',
                              raw, 'en', {'items': [], 'subject_items': ['karnak'],
                                          'lang': 'en', 'has_facts': True})
        self.assertEqual(out['reply'], cv.sheet_answer('start_time', 'en'))


class AReplyThatAdmitsItDoesNotKnowIsNotAnAnswer(unittest.TestCase):
    """31 Dec, Italian: "A che ora si parte per «5 giorni di crociera sul Nilo...»?" was answered
    "Non ho informazioni specifiche sull'orario di partenza", and the word "orario" in it counted
    as a start time, so the sheet's own start line never replaced it."""

    Q = 'A che ora si parte per «5 giorni di crociera sul Nilo da Luxor ad Assuan»?'
    RAW = ("Non ho informazioni specifiche sull'orario di partenza per la crociera sul Nilo da "
           "5 giorni. Se desideri, posso verificare se ci sono dettagli generali sui trasferimenti "
           "o sulle escursioni.")

    def test_the_sheet_start_line_replaces_it(self):
        out = cv.client_reply(self.Q, self.RAW, 'it',
                              {'items': [], 'subject_items': ['pkg_nile_cruise'],
                               'lang': 'it', 'has_facts': True})
        self.assertEqual(out['reply'], cv.sheet_answer('start_time', 'it'))

    def test_the_phrases_are_read_in_every_language(self):
        for text in ("I don't have the exact departure time for that tour.",
                     "Ich habe keine genauen Informationen zur Abfahrt.",
                     "Je n'ai pas l'heure de départ exacte.",
                     'Не знаю точного времени отправления.',
                     'معنديش معلومات عن ميعاد البداية.'):
            with self.subTest(text=text):
                self.assertTrue(cv.says_it_does_not_know(text), text)

    def test_a_real_answer_is_not_read_as_not_knowing(self):
        for text in ('It starts at 8 in the morning.',
                     'Der Transfer ist enthalten, Abholung 30 Minuten vorher.',
                     'Il tour inizia alle 8 del mattino.'):
            with self.subTest(text=text):
                self.assertFalse(cv.says_it_does_not_know(text), text)


if __name__ == '__main__':
    unittest.main()
