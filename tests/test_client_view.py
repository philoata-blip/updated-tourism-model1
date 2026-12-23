import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from client_view import party_echo

MSG = 'how much is the total for 2 adults and 2 kids?'
REPLY = 'The total is 1800 EGP.'


def echo(children, msg=MSG, reply=REPLY, lang='en'):
    return party_echo(msg, reply, {'adults': 2, 'children': children}, lang)


class PartyEchoTest(unittest.TestCase):
    def test_two_children_named_with_ages(self):
        self.assertTrue(echo([5, 9]).endswith('for 2 adults and 2 children aged 5 and 9.'))

    def test_three_children_ages_joined(self):
        self.assertTrue(echo([4, 6, 9]).endswith('3 children aged 4, 6 and 9.'))

    def test_age_zero_kept(self):
        self.assertTrue(echo([0]).endswith('for 2 adults and a 0-year-old.'))

    def test_unknown_ages_drop_aged_part(self):
        self.assertTrue(echo([None, None]).endswith('for 2 adults and 2 children.'))

    def test_single_known_age_keeps_old_copy(self):
        self.assertTrue(echo([7]).endswith('for 2 adults and a 7-year-old.'))

    def test_no_children_unchanged(self):
        self.assertEqual(echo([]), REPLY)

    def test_other_languages_name_count_and_both_ages(self):
        msgs = {
            'ar': 'كام الإجمالي لـ 2 بالغين وطفلين؟',
            'fr': 'combien en tout pour 2 adultes et 2 enfants ?',
            'it': 'quanto viene in tutto per 2 adulti e 2 bambini, insieme?',
            'de': 'was kostet es insgesamt für 2 Erwachsene und 2 Kinder?',
            'ru': 'сколько всего для 2 взрослых и 2 детей?',
        }
        for lang, msg in msgs.items():
            out = echo([5, 9], msg=msg, lang=lang)
            tail = out[len(REPLY):]
            self.assertNotEqual(out, REPLY, lang)
            for token in ('2', '5', '9'):
                self.assertIn(token, tail, lang)


if __name__ == '__main__':
    unittest.main()
