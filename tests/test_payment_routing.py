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


if __name__ == '__main__':
    unittest.main()
