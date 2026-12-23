import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pricing import Catalogue


def amount(item, adults, children):
    return Catalogue().quote([item], adults, children)['lines'][0]['amount']


class PricingTest(unittest.TestCase):
    def test_under6_free_older_children_pay_full(self):
        self.assertEqual(amount('nilecruise', 2, [8, 10]), 2600)

    def test_under6_free_mixed(self):
        self.assertEqual(amount('nilecruise', 2, [3, 8]), 1950)

    def test_under6_free_infant(self):
        self.assertEqual(amount('nilecruise', 2, [0]), 1300)

    def test_under6_free_unknown_age_pays_full(self):
        self.assertEqual(amount('nilecruise', 2, 2), 2600)

    def test_half_price_unchanged(self):
        self.assertEqual(amount('giza', 2, [5, 10]), 1350)
        self.assertEqual(amount('giza', 2, [12]), 1350)

    def test_no_discount_unchanged(self):
        self.assertEqual(amount('balloon', 1, [5]), 2400)


if __name__ == '__main__':
    unittest.main()
