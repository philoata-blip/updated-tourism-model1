#!/usr/bin/env python3
"""Regression tests for the ten findings from the code review of 23 Dec.

Every test is one of the reviewer's scenarios. Run from the repository root:

    python3 -m unittest discover -s tests -v
"""
import os
import sys
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CORE = ROOT
sys.path.insert(0, ROOT)
sys.path.insert(0, CORE)

from pricing import Catalogue            # noqa: E402
from slots import parse_party            # noqa: E402
import client_view                       # noqa: E402
import app as app_module                 # noqa: E402


class Pricing(unittest.TestCase):
    """1. A child of 6 or more never rides free; an unknown age never pays less."""

    def setUp(self):
        self.cat = Catalogue()

    def amount(self, item, adults, children):
        return self.cat.quote([item], adults, children)['lines'][0]['amount']

    def test_children_aged_eight_and_ten_pay_full_on_an_under_six_free_item(self):
        q = self.cat.quote(['nilecruise'], 2, [8, 10])['lines'][0]
        self.assertEqual(q['child_units'], 2.0)
        self.assertEqual(q['amount'], 2600)

    def test_a_bare_child_count_is_not_free_on_an_under_six_free_item(self):
        self.assertEqual(self.amount('nilecruise', 2, 2), 2600)

    def test_children_under_six_are_free_where_the_item_says_so(self):
        self.assertEqual(self.amount('nilecruise', 2, [4, 5]), 1300)

    def test_an_unknown_age_is_never_charged_less_than_the_rule(self):
        half = self.amount('giza', 3, [7])
        unknown = self.amount('giza', 3, [None])
        self.assertEqual(half, unknown)

    def test_a_half_price_item_still_charges_half(self):
        self.assertEqual(self.amount('giza', 3, [7]), 1575)


class Layout(unittest.TestCase):
    """2. The app starts in the shipped layout, with tourism-model/ and facts/ in place."""

    def test_core_directory_and_its_data_are_where_app_expects_them(self):
        self.assertTrue(os.path.isdir(app_module.CORE))
        self.assertTrue(os.path.isfile(os.path.join(app_module.CORE, 'facts', 'catalogue.json')))
        self.assertTrue(os.path.isfile(os.path.join(app_module.CORE, 'facts', 'answer-sheet.json')))
        self.assertTrue(os.path.isfile(os.path.join(app_module.CORE, 'system-prompt.md')))

    def test_the_catalogue_and_the_sheet_load(self):
        self.assertTrue(Catalogue().items)
        self.assertTrue(client_view.sheet_topic_ids())


class Slots(unittest.TestCase):
    """3, 4, 7: missing ages, ordinary words that look like children, and age ranges."""

    def test_three_children_with_two_ages_keeps_three_children(self):
        adults, ages, _ = parse_party('2 adults and 3 kids aged 5 and 10')
        self.assertEqual(adults, 2)
        self.assertEqual(len(ages), 3)
        self.assertEqual(ages[:2], [5, 10])
        self.assertIsNone(ages[2])

    def test_ordinary_words_are_not_children(self):
        self.assertEqual(parse_party('I want two kinds of tours')[1], [])
        self.assertEqual(parse_party('I am kidding')[1], [])

    def test_an_age_range_reaching_twelve_is_not_priced_as_children(self):
        _, ages, notes = parse_party('five children between 2 and 14')
        self.assertEqual(len(ages), 5)
        # the ages stay unknown, and the app says so, so no total is quoted for them
        self.assertTrue(all(a is None for a in ages))
        self.assertTrue(any('reaches 12' in n for n in notes))

    def test_an_age_range_under_twelve_is_children(self):
        _, ages, _ = parse_party('five children between 2 and 9')
        self.assertEqual(len(ages), 5)
        self.assertTrue(all(a is None for a in ages))


class RetryAfter(unittest.TestCase):
    """5. A Retry-After date does not crash the request."""

    def test_a_date_header_falls_back_instead_of_raising(self):
        delay = app_module.retry_wait('Wed, 21 Oct 2026 07:28:00 GMT', 1)
        self.assertGreater(delay, 0.0)
        self.assertLessEqual(delay, 60.0)

    def test_a_numeric_header_is_used(self):
        self.assertEqual(app_module.retry_wait('2', 1), 2.0)

    def test_an_absurd_header_is_clamped(self):
        self.assertLessEqual(app_module.retry_wait('9999', 1), 60.0)
        self.assertGreater(app_module.retry_wait('9999', 1), 0.0)


class RateLimit(unittest.TestCase):
    """6. The limit is kept per address and globally, not only per session cookie."""

    def setUp(self):
        app_module.RATE.clear()

    def test_an_address_bucket_limits_even_with_no_session(self):
        limited = [app_module.admit([('ip:10.0.0.9', 5)]) for _ in range(9)]
        self.assertIn(False, limited)

    def test_two_addresses_have_separate_buckets(self):
        for _ in range(5):
            app_module.admit([('ip:10.0.0.1', 5)])
        self.assertTrue(app_module.admit([('ip:10.0.0.2', 5)]))


class Threading(unittest.TestCase):
    """8. Session state carries a lock and survives concurrent access."""

    def test_every_session_has_its_own_lock(self):
        a = app_module.state_for('t-a')
        b = app_module.state_for('t-b')
        self.assertIsNotNone(a.get('lock'))
        self.assertIsNot(a['lock'], b['lock'])

    def test_concurrent_turns_on_one_session_do_not_raise(self):
        state = app_module.state_for('t-c')
        errors = []

        def work():
            try:
                with state['lock']:
                    app_module.remember(state, 'hi', 'hello', 'en', None, None)
            except Exception as e:  # pragma: no cover - the point is that it never fires
                errors.append(e)

        threads = [threading.Thread(target=work) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(state['turns']), 20)


class PartyEcho(unittest.TestCase):
    """9. party_echo names every child, including an infant, not just the first."""

    def test_two_children_are_both_named(self):
        out = client_view.party_echo(
            'how much altogether for 3 adults and 2 children',
            'The total is 2500 EGP.',
            {'adults': 3, 'children': [7, 9]}, 'en')
        self.assertIn('7', out)
        self.assertIn('9', out)

    def test_an_infant_is_not_dropped(self):
        out = client_view.party_echo(
            'we are 2 adults with a baby, how much altogether', 'The total is 2500 EGP.',
            {'adults': 2, 'children': [0]}, 'en')
        self.assertIn('0-year-old', out)


class DeadBranches(unittest.TestCase):
    """10. The unreachable "hotel pickup" branches are gone."""

    def test_client_view_has_no_hotel_pickup_reason_branch(self):
        src = open(client_view.__file__, encoding='utf-8').read()
        self.assertNotIn("'hotel pickup' in reasons", src)


if __name__ == '__main__':
    unittest.main()
