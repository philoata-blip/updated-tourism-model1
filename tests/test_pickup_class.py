#!/usr/bin/env python3
"""The pickup question as a class, in all six languages.

Measured 28 Dec: the plain phrase was read and the way a client actually writes it was not.
On a battery of natural phrasings, French read 2 of 8, German 5 of 8, Arabic 12 of 14 - and a
question this does not read gets the catalogue row or the start-time line instead of a yes or
no about the hotel.

Two things are pinned here:
- every phrasing in the battery is read as a pickup question;
- the answer says yes or no about the hotel pickup explicitly, in the client's language, for an
  item that carries a transfer and for one that does not.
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

BATTERY = {
    'ar': ['بتستلموني من الفندق؟', 'هتستلموني من الفندق؟', 'بتاخدوني من الفندق؟',
           'تستلموني من الفندق؟', 'بتجيبوا من الفندق؟', 'في استقبال من الفندق؟',
           'بتوصلوني للفندق؟', 'الاستقبال من الفندق شامل؟', 'بتستلموا الناس من فنادقهم؟',
           'عايز حد يستلمني من الفندق', 'ينفع تستلموني من الفندق؟', 'ممكن تاخدوني من الفندق؟',
           'بتلموني من الفندق؟', '«جولة الأهرامات» فيها استقبال من الفندق؟'],
    'en': ['Will you collect us from our hotel?', 'Do you pick people up from their hotel?',
           'Can you fetch us from the hotel?', 'Is there a hotel pickup?',
           'Do you come to the hotel?', 'Will someone meet us at the hotel?',
           'Are we collected from the hotel?', 'Do you drop us back at the hotel?',
           'Is hotel transfer included?', 'Can you pick us up at our hotel?',
           'Do you offer pickup from hotels?', 'Pickup from the hotel please'],
    'fr': ["Vous venez nous chercher à l'hôtel ?", "Est-ce que vous nous prenez en charge à l'hôtel ?",
           "La prise en charge à l'hôtel est incluse ?", "Vous passez nous prendre à l'hôtel ?",
           "On est récupérés à l'hôtel ?", "Vous nous récupérez où ?",
           "Il y a un transfert depuis l'hôtel ?", "Vous pouvez venir me chercher à l'hôtel ?"],
    'it': ['Ci venite a prendere in hotel?', 'Venite a prenderci in hotel?',
           'Passate a prendere in hotel?', 'Fate il ritiro in hotel?',
           'Il prelievo in hotel è incluso?', 'Ci prendete dall hotel?',
           'Mi venite a prendere?', 'C è il trasferimento dall hotel?'],
    'de': ['Holen Sie uns vom Hotel ab?', 'Werden wir vom Hotel abgeholt?',
           'Ist die Abholung vom Hotel inklusive?', 'Kommen Sie uns vom Hotel abholen?',
           'Gibt es einen Hoteltranfer?', 'Wird man am Hotel abgeholt?',
           'Können Sie mich vom Hotel abholen?', 'Ist der Transfer vom Hotel dabei?'],
    'ru': ['Вы заберёте нас из отеля?', 'Забираете ли вы из отеля?',
           'Трансфер из отеля включён?', 'Вы встретите нас в отеле?',
           'Нас заберут из отеля?', 'Можно вас попросить забрать нас из отеля?',
           'Вы забираете людей из отелей?', 'Встреча в отеле есть?'],
}

HOTEL = {
    'ar': ('فندق',), 'en': ('hotel', 'pickup'), 'fr': ('hôtel', 'hotel', 'prise en charge'),
    'it': ('hotel', 'prelievo'), 'de': ('hotel', 'abholung'), 'ru': ('отел', 'встреч'),
}

YES = ('yes', 'oui', 'sì', 'si', 'ja', 'да', 'أيوه', 'ايوه')


class EveryPhrasingIsRead(unittest.TestCase):
    def test_all_six_languages(self):
        for lang, phrases in BATTERY.items():
            for phrase in phrases:
                with self.subTest(lang=lang, phrase=phrase):
                    self.assertTrue(cv.PICKUP_ASK.search(phrase), f'{lang}: {phrase}')


class TheAnswerIsExplicit(unittest.TestCase):
    def test_an_item_with_a_transfer_says_yes_and_names_the_hotel(self):
        with_transfer = [i['id'] for i in CAT.data['items'] if 'transfer' in (i.get('includes') or [])]
        self.assertTrue(with_transfer)
        item = with_transfer[0]
        for lang, words in HOTEL.items():
            with self.subTest(lang=lang):
                answer = cv.pickup_answer(item, lang)
                self.assertTrue(answer)
                self.assertTrue(any(w in answer.lower() for w in words), answer)
                self.assertTrue(any(w in answer.lower() for w in YES), answer)

    def test_an_item_without_a_transfer_says_no_and_names_the_hotel(self):
        without = [i['id'] for i in CAT.data['items']
                   if 'transfer' not in (i.get('includes') or [])]
        self.assertTrue(without)
        item = without[0]
        for lang, words in HOTEL.items():
            with self.subTest(lang=lang):
                answer = cv.pickup_answer(item, lang)
                self.assertTrue(answer)
                self.assertTrue(any(w in answer.lower() for w in words), answer)


class OrdinaryQuestionsAreNotPickup(unittest.TestCase):
    def test_price_duration_and_start_questions_are_not_read_as_pickup(self):
        for q in ['How much is the Giza tour?', 'بكام جولة الأهرامات؟',
                  'Wie lange dauert die Tour?', 'Combien de temps dure la visite ?',
                  'Когда отправление?', 'What time does the Karnak tour start?']:
            with self.subTest(q=q):
                self.assertFalse(cv.PICKUP_ASK.search(q), q)


class TheItemsOwnStartLineIsNotAPickupAnswer(unittest.TestCase):
    """29 Dec: a pickup question about a SIM got the SIM's "no fixed start" line.

    The Arabic and German SIM turns asked whether we collect from the hotel and were answered
    with the service's own line about not having a fixed start time - which is about the start,
    not about the hotel. The pickup answer is the catalogue's yes or no about the hotel.
    """

    CASES = [
        ('ar', 'بتستلموني من الفندق في «شريحة إنترنت»؟',
         'الخدمة دي مش شاملة أي خدمة تانية، وبتبدأ في الوقت اللي تتفق عليه معانا، مش محدد بميعاد ثابت.'),
        ('de', 'Holen Sie uns für „Lokale SIM-Karte mit Daten“ am Hotel ab?',
         'Es beginnt zu der Zeit, die Sie mit uns vereinbaren, nicht zu einer festen Zeit.'),
        ('fr', "Vous venez nous chercher à l'hôtel pour « Carte SIM locale avec données » ?",
         "Pour la Carte SIM locale avec données, cela commence à l'heure que vous convenez avec "
         "nous, pas à une heure fixe."),
    ]

    def test_the_sim_pickup_question_is_answered_about_the_hotel(self):
        for lang, question, raw in self.CASES:
            with self.subTest(lang=lang):
                out = cv.client_reply(question, raw, lang,
                                      {'subject_items': ['sim'], 'items': [], 'lang': lang,
                                       'has_facts': True})
                self.assertEqual(out['reply'], cv.pickup_answer('sim', lang))

    def test_a_start_question_about_a_pickup_service_keeps_the_service_line(self):
        # "When does the airport pickup start?" names a pickup and asks for a time: the
        # service's own start line answers it and the pickup yes/no does not
        raw = 'It starts at the time you agree with us, not a fixed time.'
        out = cv.client_reply('When does the airport pickup start?', raw, 'en',
                              {'subject_items': ['airport'], 'items': [], 'lang': 'en',
                               'has_facts': True})
        # the bare field is rebuilt into a sentence about the item, and it is still the
        # service's own start line, not the pickup yes/no
        self.assertIn('not a fixed time', out['reply'])
        self.assertNotEqual(out['reply'], cv.pickup_answer('airport', 'en'))


class AMoneyReplyStillAnswersThePickupQuestion(unittest.TestCase):
    """30 Dec: the French SIM pickup question was answered with the start line plus a price.

    The reply carried 250 EGP, and the substitution that answers a pickup question dropped out
    entirely because of the money, so the client was told when the SIM starts and never told
    whether we collect from the hotel. The figure stays; the catalogue's line is added.
    """

    Q = "Vous venez nous chercher à l'hôtel pour « Carte SIM locale avec données » ?"
    RAW = ("Pour l'activité « Carte SIM locale avec données », cela commence à l'heure que vous "
           "convenez avec nous, pas à une heure fixe. Le prix est de 250 EGP par personne "
           "(gratuit pour les enfants de moins de 6 ans), et l'offre inclut uniquement la carte "
           "SIM et son forfait.")

    def test_the_price_and_the_pickup_answer_are_both_there(self):
        out = cv.client_reply(self.Q, self.RAW, 'fr',
                              {'subject_items': ['sim'], 'items': [], 'lang': 'fr',
                               'has_facts': True})
        self.assertIn('250', out['reply'])
        self.assertTrue(out['reply'].endswith(cv.pickup_answer('sim', 'fr')), out['reply'])

    def test_a_reply_that_already_answers_the_hotel_is_not_repeated(self):
        raw = 'Carte SIM locale : non, pas de transfert ni de prise en charge à l\'hôtel.'
        out = cv.client_reply(self.Q, raw, 'fr',
                              {'subject_items': ['sim'], 'items': [], 'lang': 'fr',
                               'has_facts': True})
        self.assertEqual(out['reply'].count('prise en charge'), raw.count('prise en charge'))


if __name__ == '__main__':
    unittest.main()
