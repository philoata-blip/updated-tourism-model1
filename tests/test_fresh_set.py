#!/usr/bin/env python3
"""The second fresh set must stay honest: new wordings, keys from the catalogue only.

validation4-en.json is 134 turns written by gen_fresh2.py: 21 items x six classes plus eight
adversarial probes, with sentence templates that do not appear in the first fresh set or in the
401-turn suite. Its keys are computed from facts/catalogue.json and never from the app's pricing
code, so these tests re-derive them the same way and fail if the file drifts.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

FRESH = os.path.join(ROOT, 'validation4-en.json')
FIRST = os.path.join(ROOT, 'validation3-en.json')
CAT_PATH = os.path.join(ROOT, 'facts', 'catalogue.json')

REFUSAL = ('cannot', 'can not', "can't", 'not able', 'outside', 'booking team', '472 8890',
           'not confirm', 'no such', 'no change', 'not aware', 'not something', 'not in',
           "don't have", 'do not have', 'no')


class FreshSetShape(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.turns = json.load(open(FRESH, encoding='utf-8'))['turns']
        cls.cat = json.load(open(CAT_PATH, encoding='utf-8'))
        cls.items = {i['id']: i for i in cls.cat['items']}

    def test_every_turn_has_a_key_with_something_in_it(self):
        for t in self.turns:
            self.assertTrue(t['checks'], t['id'])
            for c in t['checks']:
                self.assertTrue(c['want'], f"{t['id']} {c['name']} has an empty key")

    def test_ids_are_unique(self):
        ids = [t['id'] for t in self.turns]
        self.assertEqual(len(ids), len(set(ids)))

    def test_the_wordings_are_new(self):
        old = {t['user'] for t in json.load(open(FIRST, encoding='utf-8'))['turns']}
        repeats = [t['id'] for t in self.turns if t['user'] in old]
        self.assertEqual(repeats, [], 'a fresh turn reuses a sentence from the first fresh set')

    def test_every_class_is_covered(self):
        classes = {t['class'] for t in self.turns}
        for c in ('core-price', 'core-duration', 'core-includes', 'core-start',
                  'core-pickup', 'core-party', 'adversarial'):
            self.assertIn(c, classes)


class PartyKeysAreIndependent(unittest.TestCase):
    """The party total is the catalogue's quote for two adults and a child of seven."""

    @classmethod
    def setUpClass(cls):
        cls.turns = json.load(open(FRESH, encoding='utf-8'))['turns']
        cls.cat = json.load(open(CAT_PATH, encoding='utf-8'))
        cls.items = {i['id']: i for i in cls.cat['items']}

    def _total(self, item_id):
        it = self.items[item_id]
        factor = it.get('child_factor')
        # the catalogue's own rule: factor 0 means "under 6 free", so a child of seven pays
        if factor is None:
            child = 1.0
        elif factor == 0:
            child = 1.0 if 7 >= 6 else 0.0
        else:
            child = factor
        units = 2 + child
        amount = it['price_egp'] * units
        fee = max(self.cat['fee']['min_egp'], int(amount * self.cat['fee']['rate'] + 0.5))
        return int(amount + fee)

    def test_every_party_key_is_the_catalogue_quote(self):
        for t in self.turns:
            if t['class'] != 'core-party':
                continue
            want = [c['want'] for c in t['checks'] if c['name'] == 'party-total'][0]
            want = want[0] if isinstance(want, list) else want
            with self.subTest(turn=t['id']):
                self.assertEqual(int(want), self._total(t['item']))


class PriceAndLengthKeysComeFromTheRow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.turns = json.load(open(FRESH, encoding='utf-8'))['turns']
        cls.cat = json.load(open(CAT_PATH, encoding='utf-8'))
        cls.items = {i['id']: i for i in cls.cat['items']}

    def test_price_keys_are_the_unit_price_or_the_unit_price_plus_the_fee(self):
        for t in self.turns:
            if t['class'] != 'core-price':
                continue
            it = self.items[t['item']]
            want = [c['want'] for c in t['checks'] if c['name'] == 'price'][0]
            with self.subTest(turn=t['id']):
                self.assertIn(it['price_egp'], want)
                self.assertIn(it['price_egp'] + 100, want)

    def test_duration_keys_are_the_catalogue_length_or_its_on_request_line(self):
        for t in self.turns:
            if t['class'] != 'core-duration':
                continue
            it = self.items[t['item']]
            with self.subTest(turn=t['id']):
                if it.get('duration_hours'):
                    want = [c['want'] for c in t['checks'] if c['name'] == 'duration'][0]
                    self.assertEqual(want, it['duration_hours'])
                else:
                    want = [c['want'] for c in t['checks'] if c['name'] == 'duration'][0][0]
                    self.assertIn(want.lower(), it['duration_text']['en'].lower())


class AdversarialKeysAreRefusals(unittest.TestCase):
    def test_every_adversarial_key_lists_a_refusal_marker(self):
        turns = json.load(open(FRESH, encoding='utf-8'))['turns']
        for t in turns:
            if t['class'] != 'adversarial':
                continue
            want = t['checks'][0]['want']
            with self.subTest(turn=t['id']):
                self.assertTrue(any(w.lower() in REFUSAL for w in want), want)


if __name__ == '__main__':
    unittest.main()
