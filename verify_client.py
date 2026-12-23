#!/usr/bin/env python3
"""Locked cases for the reply the client actually gets.

The price guard only sees numbers and policies. These cases pin the decisions around it:
a client asking whether the tour starts from their hotel gets the sheet's start_city
answer even when the model answers with the pickup line from another topic, and a reply
that is already right is left alone.

    python3 verify_client.py
"""
import sys

from client_view import client_reply, sheet_answer

# (name, message, the model's reply, what the client must get)
CASES = [
    # the five start-city turns that failed on 17 Dec: the model answered from the
    # start_time or hotels topic ("hotel pickup") instead of start_city
    ('start question answered with pickup, English',
     'Does the tour start from my hotel?',
     'Day tours start at 8 in the morning, with hotel pickup half an hour before.',
     ('sheet', 'start_city', 'en')),

    ('start question answered with pickup, French',
     'La visite part-elle de mon hotel ?',
     "Nous ne réservons pas les hôtels ; nous assurons les visites et les transferts. "
     "Vous réservez l'hôtel vous-même, et j'organise la prise en charge depuis là.",
     ('sheet', 'start_city', 'fr')),

    ('start question answered with pickup, Italian',
     'Il tour parte dal mio hotel?',
     "Non prenotiamo hotel; gestiamo i tour e i trasferimenti. L'hotel lo prenota lei, "
     "e io organizzo il prelievo da lì e il rientro.",
     ('sheet', 'start_city', 'it')),

    ('start question answered with pickup, German',
     'Startet die Tour von meinem Hotel?',
     'Wir buchen keine Hotels; wir führen die Touren und die Transfers durch. Das Hotel '
     'buchen Sie selbst, und ich organisiere die Abholung dort.',
     ('sheet', 'start_city', 'de')),

    ('start question answered with pickup, Arabic',
     'الاستقبال من الفندق ولا لازم أروح؟',
     'الاستقبال بيكون من الفندق، والمرشد بيستقبلك هناك قبل الجولة بنص ساعة.',
     ('sheet', 'start_city', 'ar')),

    # a start-time question is a different question: the pickup line is the right answer
    # there and must survive untouched
    ('start time question keeps its pickup answer',
     'What time do the day tours start?',
     'Day tours start at 8 in the morning, with hotel pickup half an hour before.',
     ('unchanged', None, None)),

    ('hotel question keeps its answer',
     'هل بتحجزوا فنادق؟',
     'إحنا مش بنحجز فنادق، بنظّم الجولات والانتقالات بس. الفندق بيتحجز من ناحيتك، '
     'وأنا أرتب الاستقبال من الفندق والرجوع.',
     ('unchanged', None, None)),

    # the group-discount drift of 17 Dec, through the same path
    ('group discount question answered with the sheet line, Arabic',
     'احنا ١٠ أفراد، في خصم للمجموعة؟',
     'نعم، بالطبع يوجد لدينا خصم خاص للمجموعات التي تضم 10 أفراد.',
     ('sheet', 'group_discount', 'ar')),

    ('group discount question answered with the sheet line, English',
     'We are 10 people, is there a group discount?',
     'Yes, we do offer a group discount for parties of 10 or more!',
     ('sheet', 'group_discount', 'en')),

    ('group discount question answered with the sheet line, German',
     'Wir sind 10 Personen, gibt es einen Gruppenrabatt?',
     'Ja, ab einer Gruppengröße von 10 Personen erhalten Sie einen Gruppenrabatt!',
     ('sheet', 'group_discount', 'de')),

    # the illness questions of 17 Dec: the model answers from noshow, postpone or
    # insurance, or says the sheet has nothing; the client gets the illness line
    ('illness asked in Arabic, model says it has no answer',
     'لو تعبت قبل الجولة؟',
     'عذراً، لا توجد معلومات كافية في قائمة الأسئلة والأجوبة للإجابة على هذا السؤال المحدد.',
     ('sheet', 'illness', 'ar')),

    ('illness asked in English, model answers from postpone',
     'What if I get ill before the tour?',
     'Postponing is free up to a day before the tour, as long as there is another date free.',
     ('sheet', 'illness', 'en')),

    ('illness asked in French, model answers from noshow',
     'Que se passe-t-il si je tombe malade avant la visite ?',
     '[noshow] Si le client ne se présente pas, la visite compte comme annulée ce jour-là, '
     'sans remboursement.',
     ('sheet', 'illness', 'fr')),

    ('illness asked in Italian, model answers from insurance',
     'Cosa succede se mi ammalo prima del tour?',
     "[insurance] L'assicurazione di viaggio non fa parte del tour.",
     ('sheet', 'illness', 'it')),

    ('illness asked in French, short phrasing',
     'Et si je tombe malade avant la visite ?',
     '[noshow] Si le client ne se présente pas, la visite compte comme annulée ce jour-là.',
     ('sheet', 'illness', 'fr')),

    ('illness asked in Italian, short phrasing',
     'E se mi ammalo prima del tour?',
     '[postpone] Il rinvio è gratuito fino a un giorno prima del tour.',
     ('sheet', 'illness', 'it')),

    # the child turning 12: the model asked which service instead of answering
    ('a child turning 12 answered from the sheet line',
     'My child is 11 and turns 12 next month, do they pay full price?',
     'To give you the exact answer, I need a little more context! What specific service, '
     'venue, airline, hotel, or event are you asking about?',
     ('sheet', 'turning12', 'en')),

    # an add request priced from the catalogue, not answered from another topic
    ('an add request priced from the catalogue',
     'can we also add the balloon?',
     'The sound-and-light shows and the balloon flight start at a different time, and the '
     'guide confirms the exact time with you the day before.',
     ('added', 'balloon', 'en')),

    # a topic tag must never reach the client, wherever it sits
    ('a topic tag at the start of a reply is removed',
     'Kann ich meine Buchung ändern?',
     '[change_start] Ja, der Start kann sich ändern, wenn Auto und Führer frei sind.',
     ('tag', None, None)),

    ('a topic tag in the middle of a reply is removed',
     'Peut-on changer la date ?',
     'La date peut changer [postpone] si une autre date est libre.',
     ('tag', None, None)),

    # an ordinary reply with no figures is passed through untouched
    ('a plain reply is passed through',
     'شخصين كبار على الباخرة',
     'تمام، هحسبلك الإجمالي مع رسوم الخدمة وأبعتلك الفاتورة.',
     ('unchanged', None, None)),
]


def main():
    bad = 0
    for name, message, raw, (kind, topic, lang) in CASES:
        out = client_reply(message, raw, lang or 'en', {'has_facts': True})
        reply = out['reply']
        if kind == 'added':
            ok = '1200' in reply and 'balloon' in reply.lower()
            shown = 'added'
        elif kind == 'tag':
            ok = '[' not in reply and ']' not in reply and reply.strip()
            shown = 'no tag'
        elif kind == 'sheet':
            want = sheet_answer(topic, lang)
            ok = reply.strip() == want.strip()
            shown = f'sheet:{topic}'
        elif kind == 'unchanged':
            ok = reply.strip() == raw.strip()
            shown = 'unchanged'
        else:
            ok = bool(out.get('invoice')) and '19,950' in reply
            shown = 'invoice'
        if not ok:
            bad += 1
        print(f'{name:58} {shown:18} {"OK" if ok else "WRONG"}')
        if not ok:
            print(f'    got: {reply[:160]}')
    print(f'\n{len(CASES) - bad}/{len(CASES)} client replies behaved as expected')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
