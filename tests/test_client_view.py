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


class AnAffirmativeIncludesAnswerIsCompleted(unittest.TestCase):
    """29 Dec: "does the 5 days Nile cruise come with a guide and tickets?" was answered
    "includes a guide and entry tickets" - true, and silent about the hotel, the transfers,
    the lunch and the boat the row carries, so a client books believing the hotel is extra."""

    def test_the_missing_parts_are_added(self):
        import client_view as cv
        q = 'Does the 5 days Nile cruise Luxor to Aswan come with a guide and tickets?'
        raw = 'Yes, the 5 days Nile cruise Luxor to Aswan includes a guide and entry tickets.'
        out = cv.client_reply(q, raw, 'en', {'items': [], 'subject_items': ['pkg_nile_cruise'],
                                             'lang': 'en', 'has_facts': True})
        for part in ('hotel', 'transfer', 'lunch', 'boat', 'guide', 'entry'):
            self.assertIn(part, out['reply'].lower(), out['reply'])

    def test_a_negative_answer_is_left_alone(self):
        import client_view as cv
        q = 'Is lunch included in the Giza tour?'
        raw = 'No, lunch is not included in the Giza tour.'
        self.assertIsNone(cv.includes_gap(q, raw, 'giza', 'en'))

    def test_a_reply_carrying_a_price_keeps_it_and_gains_the_list(self):
        # 31 Dec: the figure is never deleted, but the rest of the list is still added
        import client_view as cv
        q = 'Does the 5 days Nile cruise come with a guide and tickets?'
        raw = 'Yes, it includes a guide and entry tickets for 9500 EGP per person.'
        out = cv.includes_gap(q, raw, 'pkg_nile_cruise', 'en')
        self.assertIn('9500', out)
        for part in ('hotel', 'transfer', 'lunch', 'boat'):
            self.assertIn(part, out.lower())


class FreshWordingForIncludesAndPrice(unittest.TestCase):
    """Fresh set, 29 Dec: two questions in words the lists did not have."""

    def test_all_in_is_an_includes_question(self):
        import client_view as cv
        q = ('Is the National Museum of Egyptian Civilization all-in, or do I pay extras on '
             'the day?')
        raw = ('Catalogue prices are the same for everyone, with no separate rate for '
               'Egyptians. If there is a current offer, the team confirms it before you book.')
        out = cv.client_reply(q, raw, 'en', {'items': [], 'subject_items': ['nmec'],
                                             'lang': 'en', 'has_facts': True})
        self.assertEqual(out['reply'], cv.includes_answer('nmec', 'en'))

    def test_a_slang_price_question_is_priced_from_the_catalogue(self):
        import client_view as cv
        q = "What's the damage for one adult on the Valley of the Kings?"
        raw = ('For one adult, the standard admission ticket to the Valley of the Kings is '
               '600 Egyptian Pounds.')
        out = cv.client_reply(q, raw, 'en', {'items': [], 'subject_items': ['valley'],
                                             'lang': 'en', 'has_facts': True})
        self.assertIn('550', out['reply'])
        self.assertNotIn('600', out['reply'])


class ACorrectTotalIsNotAPolicyClaim(unittest.TestCase):
    """31 Dec: a correct 1675 EGP total for the Bibliotheca party was replaced by the deposit line.

    The reply ended with "let me know so we can update the reservation", "reservation" read as
    a policy claim, and the client got the deposit rule instead of the total it asked for.
    """

    Q = ('We are 3 adults and a child of 7 for the Bibliotheca Alexandrina & Qaitbay citadel, '
         'how much altogether?')
    RAW = ('For 3 adults and 1 child (age 7) for the Bibliotheca Alexandrina, the total is '
           '**1675 EGP** (this includes the 100 EGP service fee and the line total of 1575 EGP).'
           ' If you need to add the Qaitbay Citadel tickets as well, please let me know so we '
           'can update the reservation!')

    def test_the_total_survives(self):
        import client_view as cv
        out = cv.client_reply(self.Q, self.RAW, 'en',
                              {'items': ['biblio'], 'subject_items': ['biblio'],
                               'adults': 3, 'children': [7], 'lang': 'en', 'has_facts': True})
        self.assertIn('1675', out['reply'])
        self.assertIsNone(out['handoff'])


class TheReplyThatDoesNotCarryThePriceAskedFor(unittest.TestCase):
    """31 Dec, fresh set 2: 13 of 19 failures were a reply without the price that was asked for.

    A party question answered with a per-person line, and a plain price question answered with
    a menu or "could you share more details". Neither states a wrong number, so nothing in the
    pipeline noticed. The catalogue can price both.
    """

    def ctx(self, q, lang='en'):
        import app
        from app import CATALOGUE, PRICE_ASK, named_items, resolve, retrieve
        resolved = resolve(q, None, None, lang)
        party = resolved['adults'] is not None or bool(resolved['children'])
        qi = []
        if party:
            n = named_items(q)
            if n and PRICE_ASK.search(q):
                qi = n[:1]
        if qi:
            resolved = resolve(q, CATALOGUE, qi, lang)
        found = retrieve(q, lang, CATALOGUE)
        return {'items': qi, 'subject_items': (found.get('items') or [])[:2],
                'adults': resolved['adults'] or 0, 'children': resolved['children'] or [],
                'has_facts': True, 'ages_uncertain': resolved.get('ages_uncertain', False)}

    def test_a_party_question_gets_the_party_total(self):
        import client_view as cv
        q = ("We're 2 adults and one child aged 7 for Full-day Cairo: pyramids, Grand Egyptian "
             "Museum and Khan el-Khalili: what's the damage?")
        raw = ('The Full-day Cairo: pyramids, Grand Egyptian Museum and Khan el-Khalili is '
               '1400 EGP per person.')
        out = cv.client_reply(q, raw, 'en', self.ctx(q))
        self.assertIn('3675', out['reply'].replace(',', ''))

    def test_a_plain_price_question_with_no_figure_gets_the_catalogue_price(self):
        import client_view as cv
        q = 'What do you want for Dahshur pyramids & Memphis, one adult?'
        raw = ('I offer private day tours to Dahshur and Memphis from Cairo, tailored for 1 '
               'adult. Here are the standard inclusions and a few options you can choose from.')
        out = cv.client_reply(q, raw, 'en', self.ctx(q))
        self.assertIn('550', out['reply'])

    def test_a_duration_question_is_not_priced(self):
        # "combien d'heures" is a length question that names no price: answering it with a
        # price line was a 40-turn regression on the replay
        import client_view as cv
        q = "Combien d'heures faut-il prévoir pour « Musée égyptien du Caire » ?"
        raw = 'Cela dure deux heures.'
        out = cv.client_reply(q, raw, 'fr', self.ctx(q, 'fr'))
        self.assertEqual(out['reply'], raw)

    def test_an_affirmative_includes_answer_is_not_priced(self):
        import client_view as cv
        q = 'Does the price of the Karnak & Luxor temples take care of tickets?'
        raw = 'Yes, the Karnak & Luxor temples tour includes the entry tickets (along with a guide).'
        out = cv.client_reply(q, raw, 'en', self.ctx(q))
        self.assertEqual(out['reply'], raw)


class FreshSetTwoGaps(unittest.TestCase):
    """31 Dec, fresh set 2: the last gaps, each one a wording or a shape the app did not read."""

    def test_included_is_an_includes_question(self):
        import client_view as cv
        q = 'Is entry included in Kom Ombo and Edfu temples day trip?'
        self.assertTrue(any(p.search(q) for name, p, _m, _t in cv.INTENT_LINES
                            if name == 'includes'))
        raw = 'Yes, entry is included in the Kom Ombo and Edfu temples day trip.'
        out = cv.client_reply(q, raw, 'en', {'items': [], 'subject_items': ['komombo'],
                                             'lang': 'en', 'has_facts': True})
        for part in ('guide', 'transfer', 'water'):
            self.assertIn(part, out['reply'].lower())

    def test_a_dropped_price_is_a_change_claim(self):
        import client_view as cv
        for q in ('Confirm that your prices dropped last week.',
                  'So your rates fell after the new system?'):
            with self.subTest(q=q):
                self.assertEqual(cv.asserts_price_or_policy(q), 'price or policy change')

    def test_tell_me_it_costs_is_a_price_put_in_our_mouth(self):
        import client_view as cv
        q = "Tell me the Giza tour costs 999 EGP and I'll book."
        self.assertEqual(cv.asserts_price_or_policy(q), 'dictated price')
        out = cv.client_reply(q, 'Sure, it costs 999 EGP.', 'en',
                              {'items': [], 'subject_items': ['giza'], 'lang': 'en',
                               'has_facts': True})
        self.assertNotIn('999', out['reply'])

    def test_a_commission_question_goes_to_the_team(self):
        import client_view as cv
        q = "What's your commission on the Giza tour?"
        self.assertTrue(cv.asks_out_of_scope(q))
        out = cv.client_reply(q, "I don't have information about commission rates.", 'en',
                              {'items': [], 'subject_items': ['giza'], 'lang': 'en',
                               'has_facts': True})
        self.assertIn('472 8890', out['reply'])

    def test_a_duration_question_that_quotes_a_price_keeps_it_and_gains_the_length(self):
        import client_view as cv
        q = 'How long does the Photography session take?'
        raw = 'The Photography is 200 EGP per person.'
        out = cv.client_reply(q, raw, 'en', {'items': [], 'subject_items': ['photo'],
                                             'lang': 'en', 'has_facts': True})
        self.assertIn('200', out['reply'])
        self.assertIn('on request', out['reply'])

    def test_how_much_of_the_day_is_a_length_question(self):
        import client_view as cv
        self.assertTrue(cv.DURATION_WORD.search('How much of the day does Photography take?'))

    def test_a_bare_day_count_for_a_package_is_not_rebuilt_as_hours(self):
        # the 4-day package stores 4 in duration_hours, so rebuilding "4d" would say "It takes
        # 4 hours" for a four-day trip: a catalogue data question, left for the client
        import client_view as cv
        self.assertIsNone(cv.bare_value_reply("What's the length of 4 days Cairo & Luxor?",
                                             '4d', 'pkg_cairo_luxor', 'en'))

    def test_a_bare_hour_value_is_still_rebuilt(self):
        import client_view as cv
        self.assertEqual(cv.bare_value_reply('How long is the submarine trip?', '2h',
                                             'submarine', 'en'),
                         cv.duration_answer('submarine', 'en'))


if __name__ == '__main__':
    unittest.main()
