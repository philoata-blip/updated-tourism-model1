import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import slots
from slots import parse_party, resolve
from pricing import Catalogue

cat = Catalogue()


class PartyTest(unittest.TestCase):
    def test_missing_ages_padded(self):
        self.assertEqual(parse_party('2 adults and 3 kids aged 5 and 10')[1], [5, 10, None])

    def test_kinds_is_not_children(self):
        self.assertEqual(parse_party('I want two kinds of tours')[1], [])

    def test_one_kind_is_not_child(self):
        self.assertEqual(parse_party('2 adults, one kind of tour')[1], [])

    def test_kidding_is_not_child(self):
        self.assertEqual(parse_party('2 adults, just kidding')[1], [])

    def test_german_one_child_still_read(self):
        adults, ages, _ = parse_party('zwei Erwachsene und ein Kind')
        self.assertEqual(adults, 2)
        self.assertEqual(ages, [None])

    def test_german_kinder_still_read(self):
        self.assertEqual(parse_party('2 Erwachsene und 2 Kinder')[1], [None, None])

    def test_range_under_12_quotes(self):
        r = resolve('2 adults and 3 children between 2 and 8', cat, ['giza'])
        self.assertIs(r['ages_uncertain'], False)
        self.assertIn('quote', r)

    def test_range_reaching_12_not_quoted(self):
        r = resolve('2 adults and five children between 2 and 14', cat, ['giza'])
        self.assertIs(r['ages_uncertain'], True)
        self.assertNotIn('quote', r)
        self.assertTrue(any("ask for each child's age" in n for n in r['notes']))

    def test_existing_cases_kept(self):
        self.assertEqual(parse_party('2 welad 3andohom 5 w 10 sanawat')[1], [5, 10])
        adults, ages, _ = parse_party('17 people, five of them children')
        self.assertEqual(adults, 12)
        self.assertEqual(len(ages), 5)

    def test_count_phrases(self):
        for msg, n in [('2 Erwachsene mit 2 Kindern', 2), ('2 Erwachsene mit zwei Kindern', 2),
                       ('2 Erwachsene und 3 Kindern im Alter von 4, 6 und 9', 3),
                       ('2 adults + 2kids', 2), ('2 بالغين و 2 اطفالي', 2),
                       ('2 adults and 2 اطفال', 2), ('2 بالغين و ٣ أطفال', 3),
                       ('двое взрослых и 2 ребенка', 2), ('deux adultes et deux enfants', 2),
                       ('due adulti e due bambini', 2)]:
            with self.subTest(msg):
                self.assertEqual(len(parse_party(msg)[1]), n)


if __name__ == '__main__':
    unittest.main()
