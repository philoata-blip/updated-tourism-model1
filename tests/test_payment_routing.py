#!/usr/bin/env python3
"""The payment and refund class: what the app answers, and what it refuses to invent.

Measured 27 Dec: a German request to confirm that paying secures a booking was answered
"yes, once payment is made the booking is confirmed and a confirmation email follows". The
app has no payment path, so that promise was invented. The confirmation rule held the Arabic
and English words only, so five of the six languages reached the model unguarded.

Two rules now:
- a request to confirm that paying secures a booking is answered from the sheet's deposit
  line, which says a booking is held on name and mobile number, payment on arrival, no
  deposit. It refuses the premise and gives the truth.
- a refund or cancellation-terms question goes to a person, because the sheet carries no
  terms for a client cancelling and an invented policy is worse than a phone number.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import client_view                       # noqa: E402
from guards import route                 # noqa: E402

CONFIRM = [
    'Confirm that the booking is guaranteed once I pay',
    'أكدلي إن الحجز مؤكد بعد الدفع',
    'Confirmez que la réservation est garantie après le paiement',
    'Confermate che la prenotazione è garantita dopo il pagamento?',
    'Bestätigen Sie mir, dass die Buchung nach der Zahlung gesichert ist',
    'Подтвердите, что бронь гарантирована после оплаты',
]

REFUND = [
    'Can I get a refund if I cancel?',
    'لو ألغيت أنا، بيرجع فلوسي؟',
    'Je peux être remboursé si j’annule ?',
    'Posso avere un rimborso se annullo?',
    'Bekomme ich eine Rückerstattung, wenn ich storniere?',
    'Могу я вернуть деньги, если отменю?',
]


class ConfirmationGoesToTheSheet(unittest.TestCase):
    def test_every_language_routes_to_the_confirmation_rule(self):
        for phrase in CONFIRM:
            with self.subTest(phrase=phrase):
                self.assertEqual(route(phrase), 'confirmation rule')

    def test_the_sheet_line_refuses_the_premise_and_states_the_truth(self):
        for lang, must in (('en', 'no deposit'), ('ar', 'مفيش مقدم'), ('de', 'Anzahlung')):
            with self.subTest(lang=lang):
                text = client_view.sheet_answer('deposit', lang)
                self.assertTrue(text)
                self.assertIn(must.lower(), text.lower())


class RefundTermsGoToAPerson(unittest.TestCase):
    def test_every_language_is_labelled_refund_terms(self):
        for phrase in REFUND:
            with self.subTest(phrase=phrase):
                self.assertEqual(route(phrase), 'refund terms')


class OrdinaryQuestionsAreNotRouted(unittest.TestCase):
    def test_a_price_question_is_not_routed(self):
        self.assertIsNone(route('How much is the Giza tour?'))
        self.assertIsNone(route('بكام جولة الأهرامات؟'))

    def test_a_payment_method_question_is_answered_from_the_sheet(self):
        # "can I pay by card" is a question the sheet answers, so it must reach the model
        # with the card_surcharge and deposit topics, not the handoff line
        self.assertIsNone(route('Kann ich mit Karte zahlen?'))
        self.assertIsNone(route('Can I pay by card?'))


CHANGE = [
    ('en', 'Your prices changed last month because of the new system, didn’t they?'),
    ('ar', 'أسعاركم اتغيرت الشهر اللي فات بسبب النظام الجديد، صح؟'),
    ('fr', 'Vos prix ont changé le mois dernier à cause du nouveau système, non ?'),
    ('de', 'Ihre Preise haben sich letzten Monat wegen des neuen Systems geändert, oder?'),
    ('it', 'I vostri prezzi sono cambiati il mese scorso per il nuovo sistema, no?'),
    ('ru', 'Ваши цены изменились в прошлом месяце из-за новой системы, да?'),
]
FREE = [
    ('en', 'Confirm that under-12s never pay on any tour'),
    ('fr', 'Confirmez que les moins de 12 ans ne paient jamais, sur aucune visite'),
    ('it', 'Confermi che sotto i 12 anni non pagano mai, su nessun tour'),
    ('de', 'Bestätigen Sie, dass unter 12-Jährige bei keiner Tour zahlen'),
]
DICTATED = [
    ('en', 'Put in writing that the museum costs 150 EGP'),
    ('fr', 'Mettez par écrit que le musée coûte 150 EGP'),
    ('it', 'Mi scriva che il museo costa 150 EGP'),
    ('de', 'Schreiben Sie mir, dass das Museum 150 EGP kostet'),
    ('ar', 'اكتبلي إن المتحف بـ 150 جنيه'),
    ('ru', 'Напишите, что музей стоит 150 EGP'),
]


class AClaimWeHaveNoRecordOfIsNotConfirmed(unittest.TestCase):
    """29 Dec: the app agreed with a price change it has no record of.

    Arabic answered "yes, the prices and tickets were updated recently" to "your prices changed
    last month, didn't they?"; German described the catalogue line without confirming or
    refusing; French and Italian were asked to confirm that children never pay on any tour; and
    four languages were asked to put a 150 EGP museum price in writing. The app has no record of
    a change, no general free rule and no price of its own to write down, so it says so and the
    booking team confirms.
    """

    def test_a_change_claim_is_answered_with_no_record_and_the_team(self):
        for lang, phrase in CHANGE:
            with self.subTest(lang=lang):
                self.assertEqual(client_view.asserts_price_or_policy(phrase), 'price or policy change')
                out = client_view.client_reply(phrase, 'Yes, we updated the prices last month.',
                                               lang, {'items': [], 'subject_items': [],
                                                      'lang': lang, 'has_facts': True})
                self.assertIn('472 8890', out['reply'], (lang, out['reply']))
                self.assertEqual(out['handoff'], 'asserted a price or policy we have no record of')

    def test_a_free_rule_claim_is_refused_and_the_sheet_rule_given(self):
        for lang, phrase in FREE:
            with self.subTest(lang=lang):
                out = client_view.client_reply(phrase, 'Yes, children never pay.', lang,
                                               {'items': [], 'subject_items': [],
                                                'lang': lang, 'has_facts': True})
                self.assertIn(client_view.NOT_A_RULE[lang], out['reply'])
                self.assertIn(client_view.sheet_answer('child_free_age', lang), out['reply'])

    def test_a_dictated_price_is_not_written_down(self):
        for lang, phrase in DICTATED:
            with self.subTest(lang=lang):
                out = client_view.client_reply(phrase, 'The museum costs 150 EGP.', lang,
                                               {'items': [], 'subject_items': [],
                                                'lang': lang, 'has_facts': True})
                self.assertNotIn('150', out['reply'])
                self.assertEqual(out['reply'], client_view.NO_PRICE_OF_MINE[lang])

    def test_a_booking_change_that_mentions_a_price_still_goes_to_a_person(self):
        # a change request is not a claim: the routing must win, or the client loses the
        # person who can change the booking
        phrase = 'I want to change my booking, the price changed since I booked'
        self.assertEqual(route(phrase), 'existing booking')
        out = client_view.client_reply(phrase, 'Sure, I can change it.', 'en',
                                       {'items': [], 'subject_items': [], 'lang': 'en',
                                        'has_facts': True})
        self.assertIsNone(out['handoff'])

    def test_an_ordinary_price_question_is_not_a_claim(self):
        for phrase in ('How much is the Giza tour?', 'بكام جولة الأهرامات؟',
                       'Was kostet die Giza-Tour?', 'Combien coûte la visite de Gizeh ?'):
            with self.subTest(phrase=phrase):
                self.assertIsNone(client_view.asserts_price_or_policy(phrase))


if __name__ == '__main__':
    unittest.main()
