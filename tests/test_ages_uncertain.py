import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app
from pricing import Catalogue

MSG = 'how much is the total for the giza tour, 2 adults and five children between 2 and 14?'


def fresh_state():
    return {'history': [], 'user_texts': [], 'basket': [], 'turns': []}


class AgesUncertainEndToEnd(unittest.TestCase):
    """A range reaching 12 leaves the ages unknown: no total and no invoice reach the client."""

    def setUp(self):
        self.real = app.call_model

    def tearDown(self):
        app.call_model = self.real

    def run_turn(self, reply):
        app.call_model = lambda messages, *a, **k: reply
        return app.respond(fresh_state(), MSG)

    def catalogue_total(self):
        # what the guard used to price with unknown ages read as half price
        return Catalogue().quote(['giza'], 2, [None] * 5, 'en')['total']

    def assert_no_total(self, out):
        self.assertIsNone(out['invoice'])
        self.assertNotIn(str(self.catalogue_total()), out['reply'].replace(',', ''))
        self.assertNotIn('2126', out['reply'].replace(',', ''))

    def test_bare_wrong_total_not_replaced_by_catalogue_quote(self):
        out = self.run_turn('The total is 3150 EGP.')
        self.assert_no_total(out)
        self.assertNotIn('3150', out['reply'])

    def test_ask_ages_reply_gets_no_invoice(self):
        out = self.run_turn('Happy to price it. How old is each of the five children?')
        self.assert_no_total(out)


if __name__ == '__main__':
    unittest.main()
