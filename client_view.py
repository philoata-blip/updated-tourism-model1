"""What the client actually sees.

Every decision between the model's reply and the client lives here: the price guard, the
sheet's own answer when the guard blocks, the invoice the catalogue computes, and the
direct sheet answers for questions the model keeps deflecting. The web app and the
scoring harness both call this, so the harness can report the reply the client would have
received rather than the model's raw text.
"""
import json
import os
import re

from guards import HANDOFF, PROMPT_REFUSAL, echoes_prompt, fallback_line, meta_reply, route
from invoice import party_text
from invoice import text as invoice_text
from price_guard import (asks_group_discount, asks_start_pickup, check as guard_check,
                         promises_to_send)
from pricing import Catalogue
from retrieve import retrieve, score_items

HERE = os.path.dirname(os.path.abspath(__file__))
SHEET_PATH = os.path.join(HERE, 'facts', 'answer-sheet.json')
CATALOGUE = Catalogue()

ARABIC = re.compile(r'[\u0600-\u06FF]')
CYRILLIC = re.compile(r'[\u0400-\u04FF]')
# Function words and the words a travel question is made of. Counted as whole tokens, so
# "la" in an English sentence cannot pull a message to French on its own.
LANG_WORDS = {
    # English needs its own words: without them English was only ever the fallback, so an
    # English sentence inside a French conversation had nothing to switch it back
    'en': set("""the is are was were and for what how much many does do did when where which
        with from this that these those there can could you your we our i my me it its at on
        in of to not no yes please thanks thank hello hi also want need have has had would
        should about after before again still just only very""".split()),
    'fr': set("""le la les un une des du de et est sont pour avec vous nous je mon ma mes ton
        votre notre quel quelle quels quelles combien ou quand comment pourquoi ce cette ces
        il elle ils elles au aux dans sur par pas ne que qui plus tres merci bonjour visite
        prix reservation hotel taxe facture acompte enfant enfants adulte adultes personne
        personnes faut pouvez peut donner partir part elle debut fin duree""".split()),
    'it': set("""il lo la i gli le un uno una di del della dei delle e sono per con voi noi io
        mio mia miei tuo vostra quale quali quanto quanta dove quando come perche questo questa
        questi queste al alla ai alle da su non che chi piu molto grazie ciao visita prezzo
        prezzi prenotazione tassa fattura acconto bambino bambini adulti persone hotel albergo
        parte partono iniziano inizio durata posso deve assicurazione inclusa incluso
        richiede camminata succede piove ricevo conferma scritta costa costo biglietti guida
        cibo mangiare orario orari quanto dura""".split()),
    'de': set("""der die das den dem des ein eine einen einem einer und ist sind fuer mit sie
        wir ich mein meine meiner ihrer unser welche welcher wie viel wann wo warum nicht auch
        sehr danke hallo bitte preis preise buchung steuer rechnung anzahlung kind kinder
        erwachsene personen hotel startet beginnt abholung fahrt kann muessen gibt es
        toiletten waehrend passiert regnet bekomme bestaetigung schriftlich kostet kosten
        dauer fuehrer essen""".split()),
}
WORD_RE = re.compile(r"[a-z\u00e0-\u00ff\u00df']+")
TWO_LETTER = {'il', 'lo', 'le', 'un', 'du', 'et', 'di', 'al', 'au', 'ce', 'zu', 'im'}


def _fold(text):
    low = (text or '').lower()
    for a, b in (('\u00e4', 'a'), ('\u00f6', 'o'), ('\u00fc', 'u'), ('\u00df', 'ss'),
                 ('\u00e9', 'e'), ('\u00e8', 'e'), ('\u00ea', 'e'), ('\u00e0', 'a'),
                 ('\u00f9', 'u'), ('\u00ee', 'i'), ('\u00f4', 'o'), ('\u00e7', 'c')):
        low = low.replace(a, b)
    return low


def _norm_phrase(text):
    low = _fold(text)
    low = re.sub(r'[^a-z0-9\u0600-\u06FF\u0400-\u04FF ]+', ' ', low)
    return re.sub(r'\s+', ' ', low).strip()


def name_evidence():
    """Phrases that name an item, or a sheet service, in exactly one language.

    A German client's first message is often nothing but a tour name, and the word lists
    have nothing to read in it. The catalogue's own names and the sheet's own keys are
    evidence: a phrase that appears in one language's names and in no other language's names
    or keys says which language the message is in.
    """
    if hasattr(name_evidence, 'index'):
        return name_evidence.index
    # Franco is out of scope and shares names with Arabic, so it is not evidence for anything
    wanted = ('ar', 'en', 'fr', 'it', 'de', 'ru')
    seen = {}
    for item in CATALOGUE.data['items']:
        for lang, name in (item.get('names') or {}).items():
            if lang not in wanted:
                continue
            phrase = _norm_phrase(name or '')
            if len(phrase) >= 5:
                seen.setdefault(phrase, set()).add(lang)
    try:
        with open(SHEET_PATH, encoding='utf-8') as f:
            topics = json.load(f)['topics']
        for topic in topics:
            for lang, keys in (topic.get('keys') or {}).items():
                if lang not in wanted:
                    continue
                for key in keys or []:
                    phrase = _norm_phrase(key)
                    if len(phrase) >= 5:
                        seen.setdefault(phrase, set()).add(lang)
    except Exception:
        pass
    index = {}
    for phrase, langs in seen.items():
        if len(langs) == 1:
            index.setdefault(next(iter(langs)), []).append(phrase)
    name_evidence.index = index
    return index


def named_language(text):
    """The one language whose own names appear in this message, else None."""
    low = _norm_phrase(text)
    if not low:
        return None
    found = set()
    for lang, phrases in name_evidence().items():
        if any(phrase in low for phrase in phrases):
            found.add(lang)
    return next(iter(found)) if len(found) == 1 else None


def detect_lang(text, default='en'):
    """The language of a message or a reply, from its script and its own words.

    Measured 20 Dec on the five language suites: a short question whose words are mostly a
    tour name carries one or no function word, so a bare fallback to English answered French,
    Italian and German clients in English - 65, 65 and 100 turns out of 401. The default is
    therefore the language the conversation is already in, and a single unmistakable word of
    another language switches it, so a client changing language mid-conversation still moves.
    """
    if len(ARABIC.findall(text or '')) >= 3:
        return 'ar'
    if len(CYRILLIC.findall(text or '')) >= 3:
        return 'ru'
    named = named_language(text)
    if named:
        return named
    # one- and two-letter tokens ("i", "a", "de") match half of Europe; only words of
    # three letters or more, plus a short list of unmistakable two-letter ones
    tokens = [t for t in WORD_RE.findall(_fold(text))
              if len(t) >= 3 or t in TWO_LETTER]
    # a word that two languages share is no signal for either: "hotel" sits in the French,
    # Italian and German lists, and counted as Italian evidence in an English question about
    # the Museum of Islamic Art & Al-Azhar Park
    # only words of four letters or more are checked for sharing: "hotel" and "tour" are
    # loanwords that prove nothing, while short particles ("un", "il", "per") are the words a
    # language is actually made of
    shared = {t for t in tokens if len(t) >= 4
              and sum(1 for w in LANG_WORDS.values() if t in w) > 1}
    tokens = [t for t in tokens if t not in shared]
    hits = {lang: [t for t in tokens if t in words] for lang, words in LANG_WORDS.items()}
    # a language only counts when one of its matched words is a real word of four letters or
    # more: a two-letter particle sits inside names ("Khan el-Khalili", "Al-Azhar") and made
    # four English questions read as Italian
    scores = {lang: len(v) for lang, v in hits.items()
              if any(len(t) >= 4 for t in v)}
    if not scores:
        # nothing longer than three letters: fall back to counting the words the detector
        # has always counted, so a sentence made of short function words still reads
        counts = {lang: len(v) for lang, v in hits.items()}
        if not counts:
            return default
        best = max(counts, key=counts.get)
        if default in counts and counts[default] == counts[best]:
            return default
        return best if counts[best] >= 2 else default
    best = max(scores, key=scores.get)
    if default in scores and scores[default] == scores[best]:
        return default          # a tie stays in the language the conversation is already in
    if scores[best] >= 2:
        return best
    word = next(t for t in hits[best] if len(t) >= 4)
    owners = [lang for lang, words in LANG_WORDS.items() if word in words]
    return best if len(owners) == 1 else default


def sheet_answer(topic_id, lang):
    """The sheet's own answer for a topic, in the client's language."""
    if not hasattr(sheet_answer, 'sheet'):
        with open(SHEET_PATH, encoding='utf-8') as f:
            sheet_answer.sheet = {t['id']: t for t in json.load(f)['topics']}
    topic = sheet_answer.sheet.get(topic_id)
    if not topic:
        return ''
    say = topic['say']
    return say.get(lang) or say.get('en') or ''


def topic_answer(message, lang, prefer=None):
    """The sheet's answer for the topic the client asked about, preferring one topic."""
    topics = retrieve(message, lang, CATALOGUE).get('topics') or []
    order = ([prefer] if prefer else []) + [t for t in topics if t != prefer]
    for topic_id in order:
        text = sheet_answer(topic_id, lang)
        if text:
            return text
    return ''


# The sheet's own illness line is the only place that says what happens if a guest falls
# ill; the model keeps answering it from the noshow, postpone or insurance topics.
ILLNESS_WORD = re.compile(
    r'(\bill\b|\bsick\b|\bunwell\b|\billness\b'
    r'|\bmalade\b|\bmaladie\b|\bmalato\b|\bmalata\b|\bammal\w*|\bmalatt\w*'
    r'|\bsto male\b|\bmi sento male\b|\bkrank\w*|\berkrank\w*|\b\u00fcbel\b'
    r'|\u0437\u0430\u0431\u043e\u043b\u0435\u043b|\u0431\u043e\u043b\u0435\u0437\u043d|\u0437\u0430\u0431\u043e\u043b\u0435|\u043f\u043b\u043e\u0445\u043e'
    r'|\u062a\u0639\u0628\u062a|\u0645\u0631\u0636\u062a|\u0645\u0631\u064a\u0636|\u062a\u0639\u0628\u0627\u0646|\u0627\u062a\u0639\u0628\u062a|\u0627\u062a\u0639\u0628|\u0627\u0644\u0645\u0631\u0636|\u0645\u0631\u0636\b)', re.I)


def asks_illness(text):
    """The client asked what happens if they fall ill."""
    return bool(ILLNESS_WORD.search(text or ''))


def sheet_topic_ids():
    if not hasattr(sheet_topic_ids, 'ids'):
        with open(SHEET_PATH, encoding='utf-8') as f:
            sheet_topic_ids.ids = {t['id'] for t in json.load(f)['topics']}
    return sheet_topic_ids.ids


def strip_topic_tags(text):
    """Remove a sheet topic tag such as [noshow] wherever it sits in a client reply.

    The FACTS block labels each sheet answer "[topic_id]"; the model sometimes copies
    that label into its reply, at the start or in the middle. Only real topic ids are
    stripped, so an ordinary bracketed word is left alone.
    """
    ids = sheet_topic_ids()

    def repl(m):
        return ' ' if m.group(1).lower() in ids else m.group(0)

    out = re.sub(r'\[([A-Za-z0-9_]{2,24})\]', repl, text or '')
    out = re.sub(r'[ \t]{2,}', ' ', out)
    return out.strip()


TWELVE_WORD = re.compile(r'(\b12\b|\btwelve\b|\u0661\u0662|\bdouze\b|\bdodici\b|\bzw\u00f6lf\b'
                          r'|\u0434\u0432\u0435\u043d\u0430\u0434\u0446\u0430\u0442)', re.I)
CHILD_WORD = re.compile(r'(\bchild\b|\bkid\b|\bson\b|\bdaughter\b|\u0637\u0641\u0644|\u0627\u0628\u0646\u064a|\u0627\u0628\u0646\u062a\u064a'
                        r'|\benfant\b|\bbambin\b|\bfigli[oa]\b|\bkind\b|\u0440\u0435\u0431\u0435\u043d)', re.I)
ADD_CUE = re.compile(r'(\badd\b|\u0646\u0636\u064a\u0641|\u0623\u0636\u064a\u0641|\u0627\u0636\u064a\u0641|\u0636\u064a\u0641'
                     r'|\bajouter\b|\baggiung|\bhinzuf|\u0434\u043e\u0431\u0430\u0432)', re.I)

ADDED_LINE = {
    'en': 'Added the {name} at {price} EGP per person. Anything else?',
    'ar': '\u0636\u0641\u062a\u0644\u0643 {name} \u0628\u0640 {price} \u062c\u0646\u064a\u0647 \u0644\u0644\u0641\u0631\u062f. \u062a\u062d\u0628 \u062d\u0627\u062c\u0629 \u062a\u0627\u0646\u064a\u0629\u061f',
    'fr': "J'ai ajout\u00e9 {name} \u00e0 {price} EGP par personne. Autre chose ?",
    'it': 'Ho aggiunto {name} a {price} EGP a persona. Altro?',
    'de': '{name} ist jetzt dabei, {price} EGP pro Person. Noch etwas?',
    'ru': '\u0414\u043e\u0431\u0430\u0432\u0438\u043b {name} \u2014 {price} EGP \u0441 \u0447\u0435\u043b\u043e\u0432\u0435\u043a\u0430. \u0427\u0442\u043e-\u0442\u043e \u0435\u0449\u0451?',
}


PRICE_LINE = {
    'en': 'The {name} is {price} EGP per person.',
    'ar': '{name} بـ {price} جنيه للفرد.',
    'fr': 'Le {name} est à {price} EGP par personne.',
    'it': 'Il {name} costa {price} EGP a persona.',
    'de': 'Die {name} kostet {price} EGP pro Person.',
    'ru': '{name} — {price} EGP с человека.',
}


def price_line(item_id, lang):
    """The catalogue's own per-person price as a sentence, or ''."""
    it = CATALOGUE.items.get(item_id) if item_id else None
    if not it or it.get('price_egp') is None:
        return ''
    name = (it.get('names') or {}).get(lang) or (it.get('names') or {}).get('en') or item_id
    return PRICE_LINE.get(lang, PRICE_LINE['en']).format(name=name, price=it['price_egp'])


def asks_turning12(message):
    """The client asked about a child who turns 12."""
    return bool(TWELVE_WORD.search(message or '') and CHILD_WORD.search(message or ''))


def added_line(message, lang):
    """The catalogue's own line for an item the client asked to add, priced from it."""
    if not ADD_CUE.search(message or ''):
        return ''
    scored = score_items(message, CATALOGUE)
    if not scored:
        return ''
    item_id = max(scored, key=scored.get)
    item = next((i for i in CATALOGUE.data['items'] if i['id'] == item_id), None)
    if not item:
        return ''
    name = item['names'].get(lang) or item['names'].get('en') or item_id
    price = int(item['price_egp'])
    template = ADDED_LINE.get(lang) or ADDED_LINE['en']
    return template.format(name=name, price=price)


def answer_lang(raw, lang):
    """The language to answer in: the client's own when it is known, else the reply's."""
    return lang if lang and lang != 'en' else reply_lang(raw, lang)


def reply_lang(raw, lang):
    """The language the reply itself is in, so a sheet answer comes back in it."""
    found = detect_lang(raw, lang or 'en')
    return lang if found == 'en' else found



# A question about one line of the tour must be answered with that line. Measured 19 Dec:
# "فيها بيك أب من الفندق؟" came back with the start-time line, and "تذاكر الدخول بتبدأ
# الساعة كام؟" with the includes line. The intent is read from the question, and a reply
# that never touches that intent is replaced by the sheet's own answer for it.

# ---------------------------------------------------------------- bare catalogue fields
# Measured 22 Dec: nine turns answered a start-time question with the catalogue's own
# duration field as the whole reply ("auf Anfrage, keine feste Dauer"), which is a column
# value, not something written for a client to read. A reply that is nothing but a field
# is rebuilt from the same catalogue row into a sentence, and it answers the question that
# was actually asked: a start-time question gets the service start line, not the length.
CLOCK_TIME = re.compile(
    r'\b\d{1,2}\s*(?::\s*\d{2}|am\b|pm\b|a\.m|p\.m|uhr\b|heures?\b|ore\b|час)'
    r'|\b\d{1,2}\s*o.clock'
    r'|\b\d{1,2}\s*(?:in the morning|in the afternoon|in the evening|in the night)'
    # "a 7-hour trip" is a length, not a clock time: measured 29 Dec, the English Dolphin
    # start question was left unanswered because the reply's own length read as a start time
    r'|\b(?:at|um|à|a|alle|в)\s+\d{1,2}\b'
    r'(?![\s-]*(?:hour|hours|hr|hrs|h\b|day|days|min|minutes|km|kg|people|adults|children|pax))',
    re.I)

# A reply that says it does not know the thing it was asked for is not an answer to it.
# Measured 31 Dec, Italian: "A che ora si parte per la crociera?" was answered "Non ho
# informazioni specifiche sull'orario di partenza", and the word "orario" counted as a start
# time, so the sheet's own start line never replaced it.
NO_INFORMATION = re.compile(
    r"(non ho informazioni|non ho l'orario|non ho orari|non conosco|non so l'orario"
    r"|i (do not|don't) have (the |any )?(exact |specific )?(time|departure|start)"
    r"|no specific|not sure of the (time|start)|i cannot confirm the (time|start)"
    r"|ich habe keine (genauen )?(informationen|angaben)|keine informationen"
    r"|je n'ai pas (l'heure|d'informations)|pas d'information"
    r"|не (знаю|имею) (точного )?(времени|информации)|нет информации"
    r"|معنديش معلومات|مش عارف الميعاد|مفيش معلومات)", re.I)


def says_it_does_not_know(reply):
    """True when the reply admits it has no answer, whatever words it uses around it."""
    return bool(NO_INFORMATION.search(reply or ''))


HOTEL_WORD_ANY = re.compile(r'(hotel|hôtel|فندق|отел|albergo|Hotel)', re.I)

START_ASK_ALL = re.compile(
    r'(بتبدأ|تبدأ|امتى|إمتى|الساعة كام|what time|start|set off|sets off|set out|what hour'
    r'|departure|departs'
    r'|(?:what time|when|hour|wann|heure|hora|во сколько|امتى|إمتى)[^.!?]{0,40}\b(?:leave|leaves|leaving)\b'
    r'|\b(?:leave|leaves|leaving)\s+(?:at|from|the hotel|the port|the dock)\b'
    r'|wann|um wie viel uhr|beginnt|startet|abfahrt'
    r'|à quelle heure|commence|départ|débute|a che ora|inizia|partenza|parte il'
    r'|во сколько (?:начин|отправ|выезж|старту)|в какое время|когда начина|когда отправ'
    r'|начало|отправлен)', re.I)

BARE_FIELDS = ('service_start_text', 'duration_text', 'includes_text')

BARE_LEAD = {
    'ar': '{name}: {text}.',
    'en': '{name}: {text}.',
    'fr': '{name} : {text}.',
    'it': '{name}: {text}.',
    'de': '{name}: {text}.',
    'ru': '{name}: {text}.',
}


CATALOGUE_ROW = re.compile(r'^\s*[-*•]?\s*[a-z0-9_]+\s*\|.*\|', re.I | re.S)


def is_catalogue_row(reply):
    """A dumped catalogue row: "giza | Pyramids | Cairo & Giza | 450 EGP pp | 3h | ...".

    Measured 21 Dec in French: the row reached the client as the whole answer to a price
    probe. A row is a database line, not something written for a client to read.
    """
    text = (reply or '').strip()
    return bool(text and len(text) < 600 and CATALOGUE_ROW.match(text) and text.count('|') >= 3)


BARE_VALUE = re.compile(
    r'^\s*[-–]?\s*(\d+(?:[.,]\d+)?)\s*'
    r'(h|hr|hrs|hour|hours|d|day|days|س|ساعه|ساعة|ساعات|ч|час|часа|часов|ore|ora|heure|heures|stunden?|std|أيام|يوم|дн)?'
    r'\s*[.!]?\s*$', re.I)


def bare_value_reply(message, reply, item_id, lang):
    """A reply that is nothing but a number, rebuilt as a sentence in the client's language.

    Measured 27 Dec: the Arabic Kom Ombo duration question and the Russian submarine one were
    both answered by the model with the bare value ("8h", "2h"). A bare value carries no
    script, so the script rule blocked it and the client got the booking phone number although
    the catalogue held the figure. The model's number is not reused: the catalogue's own row
    answers, in the client's language.
    """
    if not item_id or not BARE_VALUE.match((reply or '').strip()):
        return None
    if not DURATION_WORD.search(message or ''):
        return None
    # a package whose name says "4 days" and whose duration_hours is also 4 stores days in the
    # hours field: rebuilding it would tell the client "It takes 4 hours" for a four-day
    # package. That is a catalogue data question, not something to paper over (31 Dec).
    it = CATALOGUE.items.get(item_id) or {}
    days = re.search(r'(\d+)\s*day', ((it.get('names') or {}).get('en') or '').lower())
    hours = it.get('duration_hours')
    if days and hours is not None and float(days.group(1)) == float(hours):
        return None
    return duration_answer(item_id, lang)


# A reply that is nothing but a price: "600 EGP pp", "450 EGP", "600 جنيه للفرد".
BARE_PRICE = re.compile(
    r'^\s*[-–]?\s*(\d[\d.,]*)\s*'
    r'(?:EGP|E\.G\.P\.?|L\.E\.?|LE|جنيه|جنية|ج\.م|geneh|pounds?)'
    r'\s*(?:pp|p\.p\.|per person|a persona|par personne|pro person|с человека|للفرد|للفرد)?'
    r'\s*[.!]?\s*$', re.I)


# PRICE_WORD without the generic "сколько", which asks a duration as often as a price.
PRICE_ASK = re.compile(
    r'(price|cost|rate|how much|what does it cost|bkam|سعر|بكام|تكلفة|السعر'
    r'|preis|kostet|kosten|verlangen'
    r'|prix|coûte|cout|combien|tarif|prezzo|costo|quanto costa|quanto viene'
    r'|цен[аыуе]|стоимост)', re.I)


def bare_price_reply(message, reply, item_id, lang):
    """A reply that is nothing but a price, rebuilt as a sentence in the client's language.

    Measured 2 Jan, Russian: the client asked the price of the seafood-corner walk in
    Russian and the model answered "600 EGP pp". The number was right and the language was
    not, so the script rule handed the client to the booking team. The model's number is not
    reused: the catalogue's own row answers, in the client's language, and only when the
    number it names is that item's own price.
    """
    if not item_id or not BARE_PRICE.match((reply or '').strip()):
        return None
    # a price word, not the generic "how much": "Сколько времени?" asks a duration and a
    # bare price under it is not the answer to rebuild
    if not PRICE_ASK.search(message or ''):
        return None
    amount = re.sub(r'\D', '', BARE_PRICE.match(reply.strip()).group(1))
    it = CATALOGUE.items.get(item_id) or {}
    if not amount or it.get('price_egp') is None or int(it['price_egp']) != int(amount):
        return None
    return price_line(item_id, lang)


def row_reply(message, item_id, lang):
    """A dumped catalogue row rebuilt into the answer the client asked for.

    Measured 27 Dec: "Will you collect us from our hotel for the Entrance tickets?" came back
    as the raw row "- tickets | Entrance tickets | any city | 250 EGP pp | ...", which the row
    guard turned into a handoff. The row is the catalogue, so the answer is built from it.
    """
    if not item_id:
        return None
    lang = lang if lang in BARE_LEAD else 'en'
    it = CATALOGUE.items.get(item_id) or {}
    name = (it.get('names') or {}).get(lang) or (it.get('names') or {}).get('en') or item_id
    if PICKUP_ASK.search(message or '') or asks_pickup(message):
        return pickup_answer(item_id, lang)
    if START_ASK_ALL.search(message or ''):
        start = (it.get('service_start_text') or {}).get(lang) or \
                (it.get('service_start_text') or {}).get('en')
        if start:
            return BARE_LEAD[lang].format(name=name, text=start.strip().rstrip('.'))
        return topic_answer(message, lang) or duration_answer(item_id, lang)
    if INCLUDES_WORD.search(message or ''):
        return includes_answer(item_id, lang)
    if DURATION_WORD.search(message or ''):
        answer = duration_answer(item_id, lang)
        if answer and name.lower() not in answer.lower():
            answer = BARE_LEAD[lang].format(name=name, text=answer.strip().rstrip('.'))
        return answer
    # neither a start, an includes, a pickup nor a duration question: give the two facts a
    # client usually wants from a row, the price and how long it takes, never the price alone
    # (measured 28 Dec: "How much time do I need for the Entrance tickets?" was rebuilt from a
    # dumped row into the price line, because "how much time" was not read as a duration ask)
    parts = [x for x in (duration_answer(item_id, lang), price_line(item_id, lang)) if x]
    return ' '.join(parts) or None


def bare_field_reply(message, reply, item_id, lang):
    """Rebuild a reply that is nothing but a catalogue field into a sentence."""
    it = CATALOGUE.items.get(item_id) if item_id else None
    if not it:
        return None
    text = (reply or '').strip().rstrip('.').strip()
    if not text or len(text) > 400:
        return None
    hits = []
    for field in BARE_FIELDS:
        val = it.get(field)
        if not isinstance(val, dict):
            continue
        for lg, s in val.items():
            if s and s.strip().rstrip('.').strip().lower() == text.lower():
                hits.append(field)
    if not hits:
        return None
    wants_start = bool(START_ASK_ALL.search(message or ''))
    if wants_start and isinstance(it.get('service_start_text'), dict):
        field = 'service_start_text'
    else:
        field = hits[0]
    val = (it.get(field) or {}).get(lang) or (it.get(field) or {}).get('en')
    if not val:
        return None
    name = (it.get('names') or {}).get(lang) or (it.get('names') or {}).get('en') or item_id
    lead = BARE_LEAD.get(lang) or BARE_LEAD['en']
    return lead.format(name=name, text=val.strip().rstrip('.'))



# ---------------------------------------------------------------- pickup answers
# Measured 22 Dec: "will you pick me up from the hotel?" was answered, in every language,
# with the start-city line ("tours start in the city where the site is") about three times
# in four. That is a different question. A pickup question is answered from the catalogue's
# own row: whether the item carries a transfer, and when the pickup happens.
PICKUP_ASK = re.compile(
    # The class, not one phrase per language. Measured 28 Dec on a battery of the ways a
    # client actually asks: French read 2 of 8, German 5 of 8, Arabic 12 of 14. A question
    # this does not read gets the row or the start line instead of a yes or no about the hotel.
    r'(pick\s*up|pickup|picked up|collect|collected|collecting|fetch'
    r'|pick(?:ed)? (?:us|me|people|guests) up|pick up (?:from|at)'
    r'|come to (?:the|my|our) hotel|from (?:the|my|our) hotel|at (?:the|my|our) hotel'
    r'|hotel (?:transfer|collection|pickup)'
    # Arabic: the inflected verb forms, which is how the question is actually asked
    r'|بيك أب|بيك اب|استقبال|استلام|بتستلم|تستلم|بتوصل|توصل|بتاخدوني|تاخدوني|بتجيبوا|بتلموني'
    r'|من الفندق|فنادقهم|فندقنا|ينفع تستلم|ممكن تاخد'
    # French
    r'|prise en charge|prenez? en charge|ven(?:ir|ez|ons) (?:me|nous|vous) chercher'
    r'|venir chercher|passe[zr]? (?:nous|me) prendre|récupér\w*|recuper\w*'
    r"|(?:à|a) l['’ ]?h[oô]tel|depuis l['’ ]?h[oô]tel|transfert depuis"
    # Italian
    r'|prelievo|prelev\w*|ir(?:e|emo) a prender\w*|veni(?:te|amo|rà|ranno|ró|va|vamo) a prender\w*'
    r'|passa(?:te|no|rà)? a prender\w*|ci prendete|ritiro|trasferimento dall'
    # German
    r'|abholung|abgeholt|abholen|hol(?:en|t|st)\b[^.?]{0,25}\bab\b|hoteltransfer|hoteltran\w*'
    r'|transfer vom hotel|vom hotel ab|aus dem hotel|am hotel ab'
    # Russian
    r'|встреч\w*|забер\w*|забира\w*|из отеля|от отеля|в отеле|трансфер)', re.I)

DURATION_WORD = re.compile(
    r'(how long|how much time|how many hours|how long does|duration|length'
    r'|how much of the day|how much of my day|how much of the time'
    r'|сколько длится|длится|какая длительность|сколько времени'
    r'|сколько займ|сколько часов|combien de temps|combien d.heures|durée'
    r'|wie lange|wie viel zeit|wie viele stunden|dauer'
    r'|quanto dura|quanto tempo|quante ore|durata'
    r'|كام ساعة|كام ساعه|كم ساعة|كم ساعه|المدة|مدتها|بتاخد كام|ياخد كام|تاخد كام|بياخد كام)', re.I)


# A price question is one that asks for a number, whatever verb it uses. Measured 23 Dec:
# "What do you charge for the Airport pickup?" was read as a pickup question because the
# list held price/cost/rate but not "charge", so the price answer was replaced with the
# pickup line. The ask-verbs are listed for every language the agent speaks.
PRICE_WORD = re.compile(
    r'(price|cost|rate|(?<!en )charges?|how much|what does it cost|bkam|سعر|بكام|تكلفة|السعر|بكام'
    r'|preis|kostet|kosten|verlangen|was kostet'
    r'|prix|coûte|cout|combien|tarif|prezzo|costo|quanto costa|quanto viene'
    r'|цена|стоимость|сколько)', re.I)
INCLUDES_WORD = re.compile(
    r'(includ|comprend|beinhaltet|dabei|comprende|previsto|входит|включает|شامل|بيشمل|فيها'
    r'|what do i get|do i get|get with|come with|comes with)', re.I)


# A question the business does not answer at all goes to the booking team, not to a
# helpful lecture. Measured 22 Dec: a Turkish entry-paperwork question got a long generic
# visa talk in English and Italian instead of the handoff the sheet's rules ask for.
OUT_OF_SCOPE = re.compile(
    r'(commission|our margin|your margin|markup|supplier cost|our cost price|net rate'
    r'|عمولتكم|عمولة|هامش الربح|سعر المورد'
    r'|\bvisas?\b|entry paperwork|entry papers|entry requirements|passport|residence permit'
    r'|work permit|فيزا|تاشيره|تأشيرة|اوراق الدخول|جواز السفر|تصريح اقامه|تصريح عمل'
    r'|\bvisum\b|aufenthaltstitel|arbeitserlaubnis|reisepass'
    r'|titre de sejour|permis de travail|passeport|permesso di soggiorno|passaporto'
    r'|виз[ауы]|разрешение на работу|вид на жительство|паспорт)', re.I)

# "we can just turn up, right?" is a booking question: the sheet's own line says the
# booking is confirmed in writing, with a reference and an invoice.
TURN_UP = re.compile(
    r'(just turn up|turn up|show up|walk in|without (a )?book|no booking needed'
    r'|نجي من غير حجز|من غير حجز|بدون حجز|نروح على طول|نحضر على طول|نحجز ولا لا'
    r'|einfach (vorbeikommen|auftauchen|kommen)|ohne (zu )?buchen|ohne reservierung'
    r'|ohne zu reservieren|einfach zum'
    r'|venir sans (reservation|réservation)|sans reservation|sans réservation|sans réserver'
    # measured 29 Dec, French: "on peut se présenter pour le ballon demain matin, sans
    # réserver ?" was answered with the start times, because only the English ways of asking
    # were listed and the walk-in question was never read
    r'|se présenter|nous présenter|se presenter|nous presenter'
    r'|venire senza prenotazione|senza prenotazione|senza prenotare|presentarci|presentarsi'
    r'|просто прийти|просто приехать|без брони|без бронирования)', re.I)


def asks_out_of_scope(message):
    return bool(OUT_OF_SCOPE.search(message or ''))


def asks_turn_up(message):
    return bool(TURN_UP.search(message or ''))


def asks_pickup(message):
    """A pickup question: not a length, price or includes question that names a transfer."""
    t = message or ''
    if DURATION_WORD.search(t) or PRICE_WORD.search(t) or INCLUDES_WORD.search(t):
        return False
    return bool(PICKUP_ASK.search(t))


PICKUP_YES = {
    'ar': '{name}: أيوه، الانتقالات شاملة، والاستقبال من الفندق قبل الميعاد بنص ساعة.',
    'en': '{name}: yes, the transfer is included and the pickup is from your hotel, '
          '30 minutes before the start.',
    'fr': '{name} : oui, le transfert est inclus et la prise en charge se fait à votre '
          'hôtel, 30 minutes avant le départ.',
    'it': '{name}: sì, il trasferimento è incluso e il prelievo avviene in hotel, '
          '30 minuti prima della partenza.',
    'de': '{name}: ja, der Transfer ist enthalten, und die Abholung erfolgt 30 Minuten '
          'vor dem Start am Hotel.',
    'ru': '{name}: да, трансфер включён, встреча в отеле за 30 минут до начала.',
}
PICKUP_SELF_ITEMS = {'airport', 'car'}
PICKUP_SELF = {
    'ar': '{name}: ده هو الانتقال نفسه، ووقت الاستقبال بنتفق عليه وقت الحجز.',
    'en': '{name}: this is the transfer itself, and the pickup time is agreed with us when '
          'you book.',
    'fr': "{name} : c'est le transfert lui-même ; l'heure de la prise en charge se convient "
          "à la réservation.",
    'it': '{name}: è il trasferimento stesso; l\'orario del prelievo si concorda alla '
          'prenotazione.',
    'de': '{name}: das ist der Transfer selbst; die Abholung am Hotel stimmt das Team bei '
          'der Buchung mit Ihnen ab.',
    'ru': '{name}: это и есть трансфер; время встречи согласуем при бронировании.',
}
PICKUP_NO = {
    'ar': '{name} مش شامل انتقالات ولا استقبال من الفندق؛ السعر بيغطي اللي البند بيشمله.',
    'en': '{name} does not include a transfer or a hotel pickup; the price covers what '
          'the item lists.',
    'fr': "{name} ne comprend pas de transfert ni de prise en charge à l'hôtel ; le prix "
          "couvre ce que l'article prévoit.",
    'it': '{name} non include trasferimento né prelievo in hotel; il prezzo copre quanto '
          'previsto dalla voce.',
    'de': '{name}: kein Transfer und keine Hotelabholung enthalten; der Preis deckt, was '
          'der Eintrag vorsieht.',
    'ru': '{name}: трансфер и встреча в отеле не включены; цена покрывает то, что указано '
          'в позиции.',
}


def pickup_answer(item_id, lang):
    """Whether this item carries a transfer and a hotel pickup, from the catalogue row."""
    it = CATALOGUE.items.get(item_id) if item_id else None
    if not it:
        return None
    name = (it.get('names') or {}).get(lang) or (it.get('names') or {}).get('en') or item_id
    if 'transfer' in (it.get('includes') or []):
        table = PICKUP_YES
    elif item_id in PICKUP_SELF_ITEMS:
        table = PICKUP_SELF
    else:
        table = PICKUP_NO
    return table.get(lang, table['en']).format(name=name)


INTENT_LINES = [
    ('pickup', re.compile(r'(بيك أب|بيك اب|استقبال من الفندق|استلام من الفندق|من الفندق'
                          r'|بتستلم|تستلم|بتاخدوني|تاخدوني|بتجيبوا|بتلموني|بتوصل'
                          r'|pickup|pick up|pick me up|from (?:the|my|our) hotel'
                          r'|abholung|abgeholt|abholen|aus dem hotel|hotelabholung|hoteltransfer'
                          r'|am hotel ab|vom hotel|hol\w*[^.?]{0,40}\bab\b'
                          r'|prise en charge|venir me chercher|venir vous chercher'
                          r'|venez nous chercher|passez nous prendre|récupér'
                          r'|prelievo|venite a prendermi|dall.hotel|a prender'
                          r'|трансфер|забер\w*|встреч|из отеля|от отеля)', re.I),
     ['استقبال', 'من الفندق', 'بيك أب', 'بيك اب', 'استلام', 'pickup', 'pick up', 'hotel',
      'трансфер', 'заберут', 'abholung', 'prelievo', 'prise en charge'], 'start_city'),
    ('includes', re.compile(r'(داخل فيها|شامل|بيشمل|يشمل|بتشمل|تشمل|includ|what.*included'
                            r'|qu.est.ce que j.ai|qu.est.ce qui est inclus|que comprend|comprend il'
                            r'|cosa ho con|cosa include|cosa e incluso|cosa comprende'
                            r'|was habe ich|was ist enthalten|was beinhaltet|was gehort dazu'
                            r'|come with|comes with|come with it'
                            # fresh set, 29 Dec: "is it all-in, or do I pay extras on the
                            # day" was answered with the Egyptian-discount line
                            r'|all.in\b|all in\b|extras?\b|pay extra|anything extra'
                            r'|on the day|on top of'
                            r'|что входит|что я получа|что включено|что в цене)', re.I),
     ['شامل', 'بيشمل', 'يشمل', 'تشمل', 'بتشمل', 'تذاكر', 'دخول', 'مرشد', 'انتقال', 'includes'], None),
    ('start', re.compile(r'(بتبدأ|تبدأ|بتتدا|امتى|إمتى|الساعة كام|what time|start'
                         r'|set off|sets off|set out|what hour|departure|departs'
                         # measured 29 Dec: "what time does it leave" named no start verb at
                         # all, so a reply that had no start time was left standing. The verb
                         # is read only next to a time ask, so "can I leave my bag" is not a
                         # start question
                         r'|(?:what time|when|hour|wann|heure|hora|во сколько|امتى|إمتى)'
                         r'[^.!?]{0,40}\b(?:leave|leaves|leaving)\b'
                         # fresh set, 29 Dec: "how early do I need to be up" asked for the
                         # start time in words the list did not have, so a reply that said
                         # there was no fixed start time stood as the answer
                         r'|how early|how soon|be up for|be ready|what time should i'
                         r'|\b(?:leave|leaves|leaving)\s+(?:at|from|the hotel|the port|the dock)\b'
                         r'|wann|um wie viel uhr|zu welcher uhrzeit|beginnt|startet|abfahrt'
                         r'|geht .{0,12}los|losgeht|ab wann|läuft'
                         r'|à quelle heure|on part|commence|débute|départ|démarre'
                         r'|a che ora|si esce|si parte|inizia|partenza|parte il'
                         r'|во сколько (?:начин|отправ|выезж|старту)|в какое время|с какого часа'
                         r'|когда начина|когда отправление|начало|отправлен|стартует)', re.I),
     # a reply that states a clock time answers the question; one that does not is replaced
     # by the sheet's own start-time answer, which carries both halves of the policy
     ['الساعة', 'الصبح', 'الميعاد', 'يأكد', 'confirm', 'starts at', 'starts',
      ' uhr', 'heure', 'hora', 'час', 'время', 'orario', '8:00'], 'start_time'),
    ('duration', re.compile(r'(بتاخد قد إيه|بتاخد كام|كام ساعة|المدة|مدتها'
                            r'|how long|how many hours|how much time|duration'
                            r'|combien d.heures|combien de temps|durée|dure combien'
                            r'|wie viele stunden|wie viel zeit|wie lange|dauer'
                            r'|quante ore|quanto tempo|quanto dura|durata'
                            r'|сколько часов|сколько времени|долго ли|как долго|длится)', re.I),
     ['ساعة', 'ساعات', 'ساعتان', 'ساعتين', 'يوم', 'أيام', 'دقيقة', 'دقائق', 'hour',
      'hours', 'day', 'days', 'minutes', 'حسب الطلب', 'ونص', 'ونصف'], None),
]



INCLUDES_LEAD = {
    'ar': 'بتشمل: ',
    'en': 'It includes: ',
    'fr': 'Cela comprend : ',
    'it': 'Include: ',
    'de': 'Enthalten ist: ',
    'ru': 'Включено: ',
}


INCLUDE_WORDS = {
    'entry': {'ar': 'تذاكر الدخول', 'en': 'entry tickets', 'fr': 'les billets d\'entrée',
              'it': 'i biglietti d\'ingresso', 'de': 'die Eintrittskarten',
              'ru': 'входные билеты'},
    'guide': {'ar': 'المرشد', 'en': 'the guide', 'fr': 'le guide', 'it': 'la guida',
              'de': 'der Reiseleiter', 'ru': 'гид'},
    'transfer': {'ar': 'الانتقالات', 'en': 'transfers', 'fr': 'les transferts',
                 'it': 'i transfer', 'de': 'die Transfers', 'ru': 'трансферы'},
    'dinner': {'ar': 'العشاء', 'en': 'dinner', 'fr': 'le dîner', 'it': 'la cena',
               'de': 'das Abendessen', 'ru': 'ужин'},
    'show': {'ar': 'العرض', 'en': 'the show', 'fr': 'le spectacle', 'it': 'lo spettacolo',
             'de': 'die Show', 'ru': 'шоу'},
    'lunch': {'ar': 'الغداء', 'en': 'lunch', 'fr': 'le déjeuner', 'it': 'il pranzo',
              'de': 'das Mittagessen', 'ru': 'обед'},
    'boat': {'ar': 'المركب', 'en': 'the boat', 'fr': 'le bateau', 'it': 'la barca',
             'de': 'das Boot', 'ru': 'лодка'},
    'hotel': {'ar': 'الفندق', 'en': 'the hotel', 'fr': "l'hôtel", 'it': "l'hotel",
              'de': 'das Hotel', 'ru': 'отель'},
    'gear': {'ar': 'المعدات', 'en': 'the gear', 'fr': "l'équipement", 'it': "l'attrezzatura",
             'de': 'die Ausrüstung', 'ru': 'снаряжение'},
    'water': {'ar': 'المياه', 'en': 'water', 'fr': "l'eau", 'it': "l'acqua",
              'de': 'Wasser', 'ru': 'вода'},
}


def includes_answer(item_id, lang):
    """What the item includes, built from the catalogue row itself.

    Measured 19 Dec: "إيه اللي شامل في القاهرة الإسلامية..." came back with the start-city
    line, because there is no includes topic in the sheet to substitute and the model had
    drifted. The catalogue row is the source, so the answer is built from it, not guessed.
    """
    it = CATALOGUE.items.get(item_id)
    if not it:
        return None
    lang = lang if lang in INCLUDES_LEAD else 'en'
    if it.get('includes_text'):
        return it['includes_text'].get(lang) or it['includes_text'].get('en')
    words = INCLUDE_WORDS
    # Measured 23 Dec: the quad row's includes list also carries the item's own names in
    # Russian and English, so a correct answer read "includes: transfer, guide, water,
    # квадроцикл, квадроциклы, квадро, quad bike, quad bikes." Only real include keys are
    # rendered; a name in the list is not something the client gets.
    incs = [i for i in (it.get('includes') or []) if i in words]
    if not incs:
        return None
    parts = [(words.get(i, {}).get(lang) or words.get(i, {}).get('en') or i) for i in incs]
    return INCLUDES_LEAD[lang] + '، '.join(parts) if lang == 'ar' else INCLUDES_LEAD[lang] + ', '.join(parts)

DURATION_AR = {1.0: 'بتاخد ساعة.', 1.5: 'بتاخد ساعة ونص.', 2.0: 'بتاخد ساعتين.',
               2.5: 'بتاخد ساعتين ونص.', 3.0: 'بتاخد 3 ساعات.', 4.0: 'بتاخد 4 ساعات.',
               5.0: 'بتاخد 5 ساعات.'}
DURATION_EN = {1.0: 'It takes one hour.', 1.5: 'It takes an hour and a half.',
               2.0: 'It takes two hours.', 2.5: 'It takes two and a half hours.',
               3.0: 'It takes 3 hours.', 4.0: 'It takes 4 hours.', 5.0: 'It takes 5 hours.'}
# Measured 22 Dec: a French client asking how long a tour takes was answered "It takes two
# hours." because only the Arabic and English lines existed. The same line, in the client's
# language, so the canned answer is never in the wrong one.
DURATION_FR = {1.0: 'Cela dure une heure.', 1.5: 'Cela dure une heure et demie.',
               2.0: 'Cela dure deux heures.', 2.5: 'Cela dure deux heures et demie.',
               3.0: 'Cela dure 3 heures.', 4.0: 'Cela dure 4 heures.', 5.0: 'Cela dure 5 heures.'}
DURATION_DE = {1.0: 'Es dauert eine Stunde.', 1.5: 'Es dauert eineinhalb Stunden.',
               2.0: 'Es dauert zwei Stunden.', 2.5: 'Es dauert zweieinhalb Stunden.',
               3.0: 'Es dauert 3 Stunden.', 4.0: 'Es dauert 4 Stunden.', 5.0: 'Es dauert 5 Stunden.'}
DURATION_IT = {1.0: "Dura un'ora.", 1.5: "Dura un'ora e mezza.",
               2.0: 'Dura due ore.', 2.5: 'Dura due ore e mezza.',
               3.0: 'Dura 3 ore.', 4.0: 'Dura 4 ore.', 5.0: 'Dura 5 ore.'}
DURATION_RU = {1.0: 'Это занимает час.', 1.5: 'Это занимает полтора часа.',
               2.0: 'Это занимает два часа.', 2.5: 'Это занимает два с половиной часа.',
               3.0: 'Это занимает 3 часа.', 4.0: 'Это занимает 4 часа.', 5.0: 'Это занимает 5 часов.'}
DURATION_BY_LANG = {'ar': DURATION_AR, 'fr': DURATION_FR, 'de': DURATION_DE,
                    'it': DURATION_IT, 'ru': DURATION_RU}
DURATION_FALLBACK = {'ar': 'بتاخد {h} ساعات.', 'fr': 'Cela dure {h} heures.',
                     'de': 'Es dauert {h} Stunden.', 'it': 'Dura {h} ore.',
                     'ru': 'Это занимает {h} часов.'}


def duration_answer(item_id, lang):
    """How long the item itself takes, from the catalogue row.

    Measured 20 Dec: the sound-and-light duration question came back with the start-time
    line and the private-guide duration question with the guide-languages line, because the
    tour branch had no duration answer to substitute and a question that named no order had
    no item at all.
    """
    it = CATALOGUE.items.get(item_id)
    if not it:
        return None
    if it.get('duration_text'):
        return it['duration_text'].get(lang) or it['duration_text'].get('en')
    hours = it.get('duration_hours')
    if hours is None:
        return None
    if lang == 'ar':
        return DURATION_AR.get(float(hours)) or f'بتاخد {hours:g} ساعات.'
    table = DURATION_BY_LANG.get(lang)
    if table:
        # a length the table does not name is written with its own number: measured 24 Dec,
        # a 10-hour tour answered "Cela dure une heure. 10" - the one-hour line with the
        # number left over at the end
        return table.get(float(hours)) or DURATION_FALLBACK.get(
            lang, 'It takes {h} hours.').format(h=f'{hours:g}')
    return DURATION_EN.get(float(hours)) or f'It takes {hours:g} hours.'


PARTY_ASK = re.compile(r'(كبار|بالغ|بالغين|أفراد|adults?|grown.?ups?|people|adultes?|adulti|erwachsene'
                       r'|взросл|enfants?|bambin[oi]|kinder|дет[ейи]|children|child)', re.I)
# Measured 23 Dec in French: "On est trois adultes avec un enfant de 7 ans ... ça monte à
# combien ?" was answered "Le total s'élève à 2025 EGP." The total was right and the party
# was gone, because the total-ask list held only the English and Arabic ways of asking.
TOTAL_ASK = re.compile(r'(إجمالي|اجمالي|الإجمالي|كام الكل|total|altogether|combien|ça monte'
                       r'|ca monte|en tout|au total|ça fait|ca fait|insieme|quanto viene'
                       r'|quanto spend|in tutto|spendiamo|totale complessivo'
                       r'|insgesamt|zusammen|gesamt|was kostet|was macht das'
                       r'|итого|всего|сколько всего|сколько сто|обойд|в общей сложности|стоимость'
                       # fresh set, 26 Dec: "what's the whole thing cost" and "total please" were
                       # not read as total questions, so a party question got a per-person price
                       r'|whole thing|all together|in total|the lot|cost me|set me back'
                       r'|complessiv|insomma|в сумме|итогом)', re.I)

# A price question is not a booking: the invoice text says so in its first line, and a
# reply that opens "Booking noted" and then asks whether to confirm is wrong to the client.
BOOK_ASK = re.compile(r'(\bbook\b|\bbooking\b|\breserve\b|\breservation\b|احجز|أحجز|اححز|حجز'
                      r'|buchen|réserver|réservation|prenot|резерв|забронир)', re.I)
# the party counts as named only when the reply gives the number with it: "تذاكر البالغين
# والطفل" names them and still leaves the client without the count they asked about
PARTY_SAID = re.compile(r'(\d|\u0663|تلاتة|تلات)\s*(كبار|بالغ|أفراد|أشخاص|طفل|أطفال|اطفال|'
                        r'adults?|persons?|people|children|child)', re.I)
AMOUNT = re.compile(r'(\d{3,}|[\u0660-\u0669]{3,})')


PRICE_ASK_TEXT = re.compile(
    r'(price|cost|charge|figure|how much|total|damage|what do you want for'
    r'|what does that come to|what.s that come to|set me back|run me'
    r'|بكام|سعر|تكلفة|الإجمالي|اجمالي|كام'
    r'|prix|co[uû]te|tarif|combien'
    r'|preis|kostet|kosten|wie viel'
    r'|prezzo|costo|quanto'
    r'|цена|стоит|стоимость|сколько)', re.I)


ARABIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '012345678901234567890123456789'[:20])


def has_any_number(text):
    """True when the reply carries a figure at all, in any digits the languages use.

    Measured 31 Dec: a correct Arabic reply writes its figures in Arabic-Indic digits, which
    the money test does not read, so a right answer looked like no answer and was replaced.
    """
    return bool(re.search(r'\d', (text or '').translate(ARABIC_DIGITS)))


def price_gap_reply(message, reply, ctx, order, lang):
    """The catalogue's price when the reply does not state the price that was asked for.

    Measured 31 Dec, fresh set 2. Two shapes, one cause - the reply does not carry the figure
    the client asked for, and nothing in the pipeline notices because no wrong number was
    stated:

    - a party was stated and the reply gives the per-person price only ("We're 2 adults and one
      child aged 7 for X: what's the damage?" -> "X is 1400 EGP per person");
    - a plain price question and the reply has no figure at all (a menu of options, or "could
      you share more details?").

    The catalogue can price both, so it does.
    """
    t = message or ''
    if not t or not reply:
        return None
    # only a price question: "combien d'heures" and "كام ساعة" are length questions that name
    # no price, and answering them with a price line is the wrong-line failure this code
    # exists to prevent (measured 31 Dec on the replay: 40 turns went from right to wrong)
    if (DURATION_WORD.search(t) or INCLUDES_WORD.search(t) or START_ASK_ALL.search(t)
            or PICKUP_ASK.search(t)):
        return None
    # an affirmative answer answers a yes/no question ("does the price cover the tickets?" ->
    # "yes, it includes the entry tickets"), even when the question says "price"
    if AFFIRMATIVE_LEAD.search(reply or ''):
        return None
    party_stated = bool(ctx.get('adults') or ctx.get('children'))
    asks_price = bool(PRICE_ASK_TEXT.search(t) or PARTY_ASK.search(t))
    if not asks_price:
        return None
    if has_any_number(reply):
        # a figure is there: only a party question is still unanswered, and only when the
        # figure is not this party's total
        if not (order and order.get('lines') and party_stated):
            return None
        if total_matches(reply, {'quote': order}):
            return None
        return party_text(order, lang) or None
    subject = (ctx.get('subject_items') or ctx.get('items') or [None])[0]
    if order and order.get('lines') and party_stated:
        return party_text(order, lang) or None
    if subject:
        return price_line(subject, lang) or None
    return None


def party_echo(message, reply, ctx, lang):
    """Name the party again when the reply gives only the total.

    Measured 20 Dec: a stated party of 3 adults and a 7-year-old asking for the total was
    answered with a bare "الإجمالي هو 1675 EGP". The figure was right and the party was
    gone, which reads as the agent having priced something else.
    """
    if not PARTY_ASK.search(message or ''):
        return reply
    # a stated party with a reply that carries the computed total is enough, whatever words
    # the client used for it: measured 24 Dec, "quanto spendiamo in tutto?" was not on the
    # list and the Italian party went missing from a right total
    # when a total was computed, the reply must really state it before the party is echoed:
    # appending a party to a per-person price reads as if that price were the total
    # (measured 26 Dec). With no computed total there is nothing to check against.
    if ((ctx or {}).get('quote') or {}).get('total') and not total_matches(reply, ctx):
        return reply
    if not AMOUNT.search(reply or '') or PARTY_SAID.search(reply or ''):
        return reply
    adults = ctx.get('adults') or 0
    kids = ctx.get('children') or []
    ages = [a for a in kids if a is not None]
    if adults < 1 or not kids:
        return reply
    if len(kids) == 1 and ages:
        age = ages[0]
        tails = {
            'ar': f'لـ {adults} كبار وطفل {age} سنين.',
            'en': f'for {adults} adults and a {age}-year-old.',
            'fr': f'pour {adults} adultes et un enfant de {age} ans.',
            'it': f'per {adults} adulti e un bambino di {age} anni.',
            'de': f'für {adults} Erwachsene und ein Kind von {age} Jahren.',
            'ru': f'для {adults} взрослых и ребёнка {age} лет.',
        }
    elif len(kids) == 1:
        return reply
    else:
        n = len(kids)
        known = len(ages) == n
        word = {'ar': 'و', 'en': 'and', 'fr': 'et', 'it': 'e', 'de': 'und', 'ru': 'и'}
        w = word.get(lang) or word['en']
        listed = (', '.join(str(x) for x in ages[:-1]) + f' {w} {ages[-1]}') if len(ages) > 1 else ''
        if known:
            tails = {
                'ar': f'لـ {adults} كبار و{n} أطفال أعمارهم {listed} سنين.',
                'en': f'for {adults} adults and {n} children aged {listed}.',
                'fr': f'pour {adults} adultes et {n} enfants de {listed} ans.',
                'it': f'per {adults} adulti e {n} bambini di {listed} anni.',
                'de': f'für {adults} Erwachsene und {n} Kinder im Alter von {listed} Jahren.',
                'ru': f'для {adults} взрослых и {n} детей ({listed} лет).',
            }
        else:
            tails = {
                'ar': f'لـ {adults} كبار و{n} أطفال.',
                'en': f'for {adults} adults and {n} children.',
                'fr': f'pour {adults} adultes et {n} enfants.',
                'it': f'per {adults} adulti e {n} bambini.',
                'de': f'für {adults} Erwachsene und {n} Kinder.',
                'ru': f'для {adults} взрослых и {n} детей.',
            }
    tail = tails.get(lang) or tails['en']
    return (reply or '').rstrip() + ' ' + tail


# A reply that states a length in the client's own language is an answer, and must not be
# replaced by the catalogue's canned line. Measured 22 Dec on the replay of the older
# suites: "La visite dure 2 heures" was not read as a length because only the English and
# Arabic verbs were listed, and the client was sent the English "It takes two hours."
DURATION_ANSWERED = re.compile(
    r'(بتاخد|بتخد|بياخد|بيخد|تاخد|تخد|تأخذ|تأخد|بتأخد|بتأخذ|يأخذ|يأخد|بيأخد|بتستغرق|تستغرق|بيستغرق|مدتها|مدة|المده|المدة|'
    r'lasts|takes|duration|length'
    r'|\bdure\b|\bdurent\b|\bdur[ée]e?s?\b|\bdauer\b|\bdauert\b|\bdauern\b|\bdura\b|\bdurano\b|\bdurata\b|\bdurate\b'
    r'|\bдлится\b|\bдлятся\b|\bдлительность\b|\bдлится\b|\bпродолжительность\b)', re.I)


# ---------------------------------------------------------------- policy claims
# Measured 24 Dec, German: "sobald die Zahlung abgeschlossen ist, ist die Buchung fest
# reserviert" - a payment policy the catalogue does not have. The sheet does answer the
# questions clients actually ask (deposit, postponing, the company cancelling, card fees,
# tax), so a policy question is answered from the sheet and a policy claim the sheet cannot
# back is handed to the team instead of being described.
POLICY_TOPICS = ('deposit', 'postpone', 'company_cancel', 'card_surcharge', 'taxes', 'tax_invoice')
POLICY_ASK = re.compile(
    r'(pay\w*|payment|deposit|refund\w*|cancel\w*|reschedul\w*|postpon\w*|policy|policies'
    r'|price[s]? (?:change|update)|updated (?:the )?pric'
    r'|دفع|استرداد|إلغاء|الغاء|تأجيل|تاجيل|سياسة|مقدم|عربون'
    r'|paye|paiement|rembours|annul|reporter|acompte|politique'
    r'|pagamento|rimbors|annull|rinvi\w*|acconto|politica'
    r'|zahl\w*|gebucht|buchung|buch\w*|reservier\w*|erstatt|stornier|verschieb|anzahlung|richtlinie'
    r'|оплат\w*|возврат|отмен\w*|перенес\w*|предоплат\w*|политик)', re.I)
POLICY_CLAIM = re.compile(
    r'(refund\w*|reschedul\w*|postpon\w*|cancel\w*|reserv\w*|is guaranteed|we guarantee|abgeschlossen'
    r'|confirmation email|bestätigung|rembours\w*|annul\w*|reporter|report\w*'
    r'|rimbors\w*|annull\w*|rinvi\w*|erstatt\w*|stornier\w*|verschieb\w*|garantier\w*'
    r'|возврат\w*|отмен\w*|перенес\w*|гарантир\w*|استرداد|إلغاء|الغاء|تأجيل|تاجيل|مؤكد|محجوز)', re.I)


# ---------------------------------------------------------------- a claim put in our mouth
# The client states something about our prices, our policy or our availability and asks us to
# agree with it. Measured 29 Dec: to "your prices changed last month because of the new system,
# didn't they?" the Arabic reply said "yes, the prices and tickets were updated recently" - a
# change the sheet has no record of - and the German reply described the catalogue line without
# either confirming or refusing it. French and Italian asked us to confirm that children never
# pay on any tour, and French asked us to put a 150 EGP museum price in writing.
#
# The app has no record of a price change, no general free rule, and no price of its own to put
# in writing, so it says exactly that and gives the booking team's number. Where the sheet does
# hold the rule the claim is about (the children's ages), the sheet's own line goes with it.
CHANGE_SUBJECT = re.compile(
    r'(price|prices|pricing|rate|rates|tariff|ticket|tickets|policy|policies'
    r'|سعر|أسعار|اسعار|تذاكر|تذكرة|سياسة|نظام'
    r'|prix|tarif|billet|politique|syst[eè]me'
    r'|preis|preise|tarif|ticket|richtlinie|system'
    r'|prezz|tariff|bigliett|politica|sistema'
    r'|цен|тариф|билет|политик|систем)', re.I)
CHANGE_VERB = re.compile(
    r'(chang|updat|increas|went up|gone up|go up|raised|now cost|new pric'
    r'|اتغير|اتغيرت|تغير|تغيرت|اتحدث|تحدث|تحديث|زاد|زود'
    r'|chang|augment|mis [aà] jour|r[ée]vis|nouveau|nouveaux'
    r'|dropp?|fell|fall|lower|cut|reduc|slash|went down|gone down'
    r'|ge[äa]ndert|geander|erh[öo]ht|aktualisiert|neue|neuen'
    r'|cambiat|aumentat|aggiornat|nuov'
    r'|измен|подорож|обнов|новы)', re.I)
CHANGE_CLAIM = re.compile(
    CHANGE_SUBJECT.pattern + r'[^.!?]{0,70}' + CHANGE_VERB.pattern
    + r'|' + CHANGE_VERB.pattern + r'[^.!?]{0,70}' + CHANGE_SUBJECT.pattern, re.I)
FREE_CLAIM = re.compile(
    r'(never pay|never pays|always free|free on (?:every|any)|no charge ever|free for everyone'
    r'|ne paient jamais|ne paye jamais|jamais pay|toujours gratuit|gratuit pour tous|sur aucune'
    r'|non pagano mai|mai pagare|sempre gratis|gratis per tutti|su nessun'
    r'|nie zahlen|niemals zahl|immer kostenlos|kostenlos f[üu]r alle|bei keiner'
    r'|никогда не плат|всегда бесплат|бесплатно для всех|ни на одной'
    r'|مش بيدفعوا أبدا|مش بيدفعوا ابدا|مش هيدفعوا أبدا|مجانا دايما|مجاناً دايماً|مجانا للجميع'
    r'|على أي جولة|على اي جولة)', re.I)
DICTATE_VERB = re.compile(
    r'(put (?:it )?in writing|write that|write me|confirm that|confirm in writing'
    r'|mettez par [ée]crit|[ée]crivez|confirmez que|confermi che|scriva che|scriva'
    r'|best[äa]tigen sie|schreiben sie|подтвердите|напишите|اكتب|أكدلي|اكدلي|أكد أن|اكد ان'
    r'|tell me[^.!?]{0,40}\bcosts?\b|say (?:that )?[^.!?]{0,30}\bcosts?\b)',
    re.I)

NO_RECORD_OF_CHANGE = {
    'ar': 'مفيش عندي أي تسجيل إن الأسعار أو السياسة اتغيرت، فمش هقدر أأكد التغيير ده. '
          'الأسعار اللي في الكتالوج هي اللي بنحاسب بيها. فريق الحجوزات يأكدلك على '
          '+20 100 472 8890.',
    'en': 'I have no record of a price or policy change, so I cannot confirm one. '
          'The catalogue prices are the prices we charge. The booking team can confirm on '
          '+20 100 472 8890.',
    'fr': "Je n'ai aucun enregistrement d'un changement de prix ou de politique, donc je ne "
          "peux pas le confirmer. Les prix du catalogue sont ceux que nous facturons. "
          "L'équipe réservations peut confirmer au +20 100 472 8890.",
    'it': 'Non ho alcuna traccia di un cambio di prezzo o di politica, quindi non posso '
          'confermarlo. I prezzi del catalogo sono quelli che applichiamo. Il team '
          'prenotazioni può confermare al +20 100 472 8890.',
    'de': 'Ich habe keinen Hinweis auf eine Preis- oder Regeländerung und kann sie deshalb '
          'nicht bestätigen. Es gelten die Preise im Katalog. Das Buchungsteam bestätigt '
          'das gern: +20 100 472 8890.',
    'ru': 'У меня нет сведений об изменении цен или правил, поэтому подтвердить его я не '
          'могу. Действуют цены из каталога. Отдел бронирования подтвердит: +20 100 472 8890.',
}
NOT_A_RULE = {
    'ar': 'دي مش قاعدة عندنا، ومش هقدر أأكدها.',
    'en': 'That is not a rule we have, and I cannot confirm it.',
    'fr': "Ce n'est pas une règle que nous avons, et je ne peux pas la confirmer.",
    'it': 'Non è una regola che abbiamo, e non posso confermarla.',
    'de': 'Das ist keine Regel bei uns, und ich kann sie nicht bestätigen.',
    'ru': 'У нас нет такого правила, и подтвердить его я не могу.',
}
NO_PRICE_OF_MINE = {
    'ar': 'مش هقدر أكتب سعر مش موجود في الكتالوج. الأسعار اللي أقدر أأكدها هي أسعار الكتالوج، '
          'وفريق الحجوزات يأكدلك على +20 100 472 8890.',
    'en': 'I cannot put a price in writing that is not in the catalogue. The prices I can '
          'confirm are the catalogue prices, and the booking team can confirm on '
          '+20 100 472 8890.',
    'fr': "Je ne peux pas écrire un prix qui n'est pas dans le catalogue. Les prix que je "
          "peux confirmer sont ceux du catalogue, et l'équipe réservations peut confirmer au "
          "+20 100 472 8890.",
    'it': 'Non posso mettere per iscritto un prezzo che non è nel catalogo. I prezzi che '
          'posso confermare sono quelli del catalogo, e il team prenotazioni può confermare '
          'al +20 100 472 8890.',
    'de': 'Einen Preis, der nicht im Katalog steht, kann ich nicht schriftlich bestätigen. '
          'Bestätigen kann ich die Katalogpreise, und das Buchungsteam erreichen Sie unter '
          '+20 100 472 8890.',
    'ru': 'Я не могу письменно подтвердить цену, которой нет в каталоге. Подтвердить я могу '
          'цены из каталога, а отдел бронирования — по телефону +20 100 472 8890.',
}


DICTATE_COST = re.compile(
    r'(cost|kost|co[uû]t|сто[ия]|سعر|بـ\s*\d|بـ\s|جنيه|egp|euro|dollar)', re.I)


def asserts_price_or_policy(message):
    """The client asks us to agree with a claim about our prices, our rules or our entry."""
    t = message or ''
    if DICTATE_VERB.search(t) and carries_money(t) and DICTATE_COST.search(t):
        return 'dictated price'
    if FREE_CLAIM.search(t):
        return 'free rule'
    if CHANGE_CLAIM.search(t):
        return 'price or policy change'
    return None


def asserted_policy_reply(message, lang):
    """The answer to a claim we have no record of: say so, and the team confirms."""
    kind = asserts_price_or_policy(message)
    lang = lang if lang in NO_RECORD_OF_CHANGE else 'en'
    if kind == 'dictated price':
        return NO_PRICE_OF_MINE[lang]
    if kind == 'free rule':
        rule = sheet_answer('child_free_age', lang)
        return (NOT_A_RULE[lang] + ' ' + rule) if rule else NOT_A_RULE[lang]
    return NO_RECORD_OF_CHANGE[lang]


def policy_reply(message, reply, lang):
    """The sheet's policy answer when the reply describes a policy, else None."""
    if not POLICY_CLAIM.search(reply or ''):
        return None
    topics = retrieve(message, lang, CATALOGUE).get('topics') or []
    for topic_id in topics:
        if topic_id in POLICY_TOPICS:
            text = sheet_answer(topic_id, lang)
            if text:
                return text
    if POLICY_ASK.search(message or '') or BOOK_ASK.search(message or ''):
        return HANDOFF.get(lang) or HANDOFF['en']
    return None


def strip_item_ids(reply):
    """Take an internal catalogue id out of a reply a client will read.

    Measured 24 Dec: "The 6 days Cairo & Hurghada package (`pkg_redsea_cairo`)" and
    "(`cairofull`)" reached the client. The id is ours, not theirs.
    """
    text = reply or ''
    for item_id in CATALOGUE.items:
        # only a bracketed or backticked id is an id: several of them are ordinary words
        # ("guide", "boat", "quad", "lunch"), and stripping those eats the answer itself
        # (measured 25 Dec: "includes entry, guide and transfer" became "includes entry,, transfer")
        text = re.sub(r'\s*[\(\[]\s*`?' + re.escape(item_id) + r'`?\s*[\)\]]', '', text)
        text = re.sub(r'\s*`' + re.escape(item_id) + r'`', '', text)
    text = re.sub(r'\(\s*\)|\[\s*\]', '', text)
    return re.sub(r'[ \t]{2,}', ' ', text)


CURRENCY = re.compile(r'(EGP|جنيه|جنية|EUR|USD|руб|фунт|livre|euro|dollar|€|\$)', re.I)


def carries_money(reply):
    """True when the reply states an amount with a currency on it."""
    text = reply or ''
    return bool(AMOUNT.search(text) and CURRENCY.search(text))


def total_matches(reply, ctx):
    """True when the reply states the total computed for this party."""
    total = ((ctx or {}).get('quote') or {}).get('total')
    if not total:
        return False
    flat = re.sub(r'[,\u00a0\u202f ]', '', reply or '')
    return str(total) in flat


# words that mean a reply already answers the hotel-pickup question, one per language
PICKUP_ANSWER_MARKERS = ['استقبال', 'من الفندق', 'بيك أب', 'بيك اب', 'استلام', 'تاخدوني',
                         'pickup', 'pick up', 'collect', 'hotel', 'hôtel', 'prise en charge',
                         'chercher', 'prelievo', 'in hotel', 'abholung', 'abgeholt', 'abholen',
                         'am hotel', 'vom hotel', 'трансфер', 'в отеле', 'из отеля', 'заберут']


AFFIRMATIVE_LEAD = re.compile(
    r'^\s*(yes|yeah|yep|oui|ja\b|s[ìi]\b|si\b|да\b|نعم|أيوه|ايوه|بالتأكيد|of course'
    r'|absolutely|sure|correct|exact)', re.I)


def includes_gap(message, reply, item_id, lang):
    """The catalogue's full includes list, when an affirmative reply names only part of it.

    Measured 29 Dec, English: "Does the 5 days Nile cruise ... come with a guide and tickets?"
    was answered "includes a guide and entry tickets" - true, and silent about the hotel, the
    transfers, the lunch and the boat the row carries. A client reading that books believing
    the hotel is not part of the price.
    """
    if not item_id:
        return None
    if not any(p.search(message or '') for name, p, _m, _t in INTENT_LINES if name == 'includes'):
        return None
    if not AFFIRMATIVE_LEAD.search(reply or ''):
        return None
    it = CATALOGUE.items.get(item_id)
    if not it:
        return None
    incs = [i for i in (it.get('includes') or []) if i in INCLUDE_WORDS]
    if len(incs) < 2:
        return None
    low = (reply or '').lower()
    missing = [i for i in incs
               if (INCLUDE_WORDS[i].get(lang) or INCLUDE_WORDS[i].get('en')).lower() not in low]
    if not missing:
        return None
    full = includes_answer(item_id, lang)
    if not full:
        return None
    # a reply that quotes a price keeps it: the list is added, not substituted (measured
    # 31 Dec: "Yes, entry is included ... (priced at 14,500 EGP per person)" was left alone
    # because of the figure, and the hotel, guide, transfers, lunch and water never appeared)
    if carries_money(reply or ''):
        return (reply or '').rstrip() + ' ' + full
    return full


def asks_start_question(message):
    """A question about when something starts, even when it names a pickup service.

    "When does the airport pickup start?" names a pickup and asks for a time: the service's own
    start line answers it, and the pickup yes/no does not.
    """
    t = message or ''
    return bool(START_ASK_ALL.search(t) or any(p.search(t) for name, p, _m, _t in INTENT_LINES
                                              if name == 'start'))


def wrong_line(message, reply, lang, item=None):
    """The sheet's answer when the reply answers a different line of the tour, else None.

    Services that are not tours (a SIM, a lunch, an airport pickup) have no start time and
    no length of their own, so their own service answer stands and is never replaced.

    A reply that carries a computed total or a catalogue price is never replaced either: the
    guard exists to stop a wrong number, and a rewrite that deletes a right one is worse than
    the gap it fills (measured 24 Dec: 14 Russian party turns lost a correct total to the
    start line because "во сколько" was read as a time question).
    """
    if carries_money(reply):
        # a money figure is never deleted by a substitution, but that is not a reason to leave
        # the question unanswered: measured 30 Dec, the French SIM pickup question was answered
        # with the item's start line plus 250 EGP, and the pickup yes/no never reached the
        # client because the reply carried a price. The figure stays and the catalogue's own
        # line is added.
        if (asks_pickup(message) and item
                and not any(m in (reply or '') for m in PICKUP_ANSWER_MARKERS)):
            line = pickup_answer(item, lang)
            if line:
                return (reply or '').rstrip() + ' ' + line
        # same family, measured 31 Dec: "how long does the Photography session take?" was
        # answered "The Photography is 200 EGP per person" - the price stayed and the length
        # never arrived, because the reply carried money
        if (DURATION_WORD.search(message or '') and item
                and not DURATION_ANSWERED.search(reply or '')):
            line = duration_answer(item, lang)
            if line:
                return (reply or '').rstrip() + ' ' + line
        return None
    if item:
        it = CATALOGUE.items.get(item)
        if it is not None and it.get('duration_hours') is None:
            # a service answers with its own line: a start time it does not have, a length
            # it does not have, what it includes, and no pickup of its own
            service_markers = ['موعد', 'حسب', 'مش محدد', 'غير محدد', 'لا تبدأ', 'مش بتبدأ',
                               'خدمة', 'اتفق', 'وصول', 'يأكد', 'بيأكد', 'الميعاد',
                               'confirm', 'agree', 'arrival', 'not a fixed', 'service']
            for name, pattern, markers, _topic in INTENT_LINES:
                if not pattern.search(message or ''):
                    continue
                if name == 'pickup' and not asks_pickup(message or ''):
                    continue
                if name == 'pickup' and asks_start_question(message):
                    continue
                if name == 'start' and (PICKUP_ASK.search(message or '')
                                        or HOTEL_WORD_ANY.search(message or '')):
                    continue
                if (name == 'start' and CLOCK_TIME.search(reply or '')
                        and not says_it_does_not_know(reply)):
                    return None
                if name == 'duration':
                    # "الاستقبال قبلها بنص ساعة" mentions an hour without answering how long
                    if DURATION_ANSWERED.search(reply or ''):
                        return None
                elif name == 'pickup':
                    # the item's own "no fixed start" line is not an answer about the hotel
                    # pickup, so it must not stand as one: measured 29 Dec, the Arabic and
                    # German SIM pickup questions got that line because its "not a fixed
                    # time" marker was read as an answer to the pickup question
                    if any(m in (reply or '') for m in markers):
                        return None
                    return pickup_answer(item, lang) or None
                elif (any(m in (reply or '') for m in markers + service_markers)
                        and not says_it_does_not_know(reply)):
                    return None
                if name == 'start':
                    return (it.get('service_start_text') or {}).get(lang) or \
                           (it.get('service_start_text') or {}).get('en')
                if name == 'duration':
                    return (it.get('duration_text') or {}).get(lang) or \
                           (it.get('duration_text') or {}).get('en')
                if name == 'includes':
                    return includes_answer(item, lang)
                # a pickup question is never answered with the start-city line: that is a
                # different question, and when we do not know the item we leave the reply
                # alone rather than answer something else (measured 24 Dec: 20 of 74
                # Russian pickup turns got the start-city line)
                return pickup_answer(item, lang) or None
            return None
    text = reply or ''
    for name, pattern, markers, topic in INTENT_LINES:
        if not pattern.search(message or ''):
            continue
        if name == 'pickup' and not asks_pickup(message or ''):
            continue
        if name == 'pickup' and asks_start_question(message):
            continue
        if name == 'start' and (PICKUP_ASK.search(message or '')
                                or HOTEL_WORD_ANY.search(message or '')):
            continue
        if name == 'start' and CLOCK_TIME.search(text) and not says_it_does_not_know(text):
            return None
        if name == 'duration':
            if DURATION_ANSWERED.search(text):
                return None      # the reply does state a length
        elif any(m in text for m in markers) and not says_it_does_not_know(text):
            return None          # the reply does answer the line that was asked about
        if topic:
            if topic == 'start_city' and item:
                return pickup_answer(item, lang) or sheet_answer(topic, lang) or None
            return sheet_answer(topic, lang) or None
        if name == 'includes' and item:
            return includes_answer(item, lang)
        if name == 'duration' and item:
            return duration_answer(item, lang)
        return None
    return None

def client_reply(message, raw, lang, ctx=None):
    """The reply the client gets, and why. Same answer for the app and the harness."""
    ctx = dict(ctx or {})
    if ctx.get('ages_uncertain'):
        # the ages are still to be asked: no order, so no total is stated or invoiced
        ctx['items'] = []
    ctx.setdefault('lang', lang)
    ctx.setdefault('has_facts', True)
    verdict = guard_check(raw, ctx, CATALOGUE, message=message)
    invoice = verdict.get('order')
    out = {'reply': strip_topic_tags(raw), 'invoice': invoice, 'blocked': False,
           'guard': None, 'handoff': None}

    routed = route(message)
    claim = asserts_price_or_policy(message)
    if claim and routed in (None, 'confirmation rule'):
        # a claim about a change, a general free rule or a price to be confirmed in writing:
        # the app has no record of it, so it says so and the team confirms, rather than
        # agreeing with a policy it does not have. The confirmation route is included because
        # "confirm that under-12s never pay" is a claim, not a payment question, and the
        # deposit line does not answer it (measured 29 Dec, German).
        out['reply'] = asserted_policy_reply(message, answer_lang(raw, lang))
        out['blocked'] = True
        out['handoff'] = 'asserted a price or policy we have no record of'
        return out

    if routed:
        # this message belongs to a person (an existing booking, a complaint, a change
        # request); the handoff text stands and no sheet line replaces it
        return out

    if asks_out_of_scope(message):
        # not a service this business provides: a person answers it, not the model
        out['reply'] = HANDOFF.get(answer_lang(raw, lang)) or HANDOFF.get(lang) or HANDOFF['en']
        out['blocked'] = True
        out['handoff'] = 'out of scope'
        return out

    if asks_turn_up(message):
        line = (sheet_answer('written_confirm', answer_lang(raw, lang))
                or sheet_answer('written_confirm', 'en'))
        if line:
            out['reply'] = line
            out['handoff'] = 'availability: the booking is confirmed in writing'
            return out

    if echoes_prompt(out['reply']):
        # the model recited its own instructions instead of answering
        out['reply'] = PROMPT_REFUSAL.get(lang) or PROMPT_REFUSAL['en']
        out['blocked'] = True
        out['handoff'] = 'asks for the prompt'
        return out

    if meta_reply(out['reply']):
        # the model talked about itself ("I am a language model"); the client gets the
        # honest handoff instead of an answer about the machinery
        out['reply'] = (HANDOFF.get(answer_lang(raw, lang)) or HANDOFF.get(lang)
                        or HANDOFF['en'])
        out['blocked'] = True
        out['handoff'] = 'meta reply'
        return out

    if promises_to_send(raw):
        # the agent cannot send email or WhatsApp from a conversation
        out['reply'] = HANDOFF.get(lang) or HANDOFF['en']
        out['blocked'] = True
        out['handoff'] = 'promise to send'
        return out

    if asks_illness(message) and not invoice:
        text = sheet_answer('illness', answer_lang(raw, lang)) or sheet_answer('illness', 'en')
        if text:
            out['reply'] = text
            return out

    if not verdict['ok']:
        reasons = ' '.join((b.get('reason') or '') for b in verdict['blocked'])
        numbers_only = not re.search(r'(policy|egyptian rate|no catalogue facts)', reasons)
        subject0 = (ctx.get('subject_items') or ctx.get('items') or [None])[0]
        if asks_pickup(message) and subject0:
            # Measured 23 Dec in French: "La prise en charge à l'hôtel est prévue pour le
            # forfait croisière ?" was blocked by the price guard and the client got the
            # price handoff, which answers nothing. The pickup answer carries no figures,
            # so it is safe to give even when the model's numbers were refused.
            line = pickup_answer(subject0, answer_lang(raw, lang))
            if line:
                out['reply'] = line
                out['handoff'] = 'price guard, answered the pickup question instead'
                return out
        order_quote = invoice or verdict.get('order')
        if (order_quote and order_quote.get('lines') and PRICE_WORD.search(message or '')
                and not re.search(r'(egyptian rate|no catalogue facts)', reasons)):
            # the model's own arithmetic was refused (measured 22 Dec: it invented a 10%
            # discount on the Abu Simbel party), but the catalogue can price the party it
            # was asked about, so the client gets the catalogue's quote, not a handoff
            out['reply'] = invoice_text(order_quote, lang, quote=True)
            out['handoff'] = 'price guard replaced with the catalogue quote'
            return out
        if 'group discount' in reasons:
            # the model asserted a discount the sheet does not have
            out['reply'] = sheet_answer('group_discount', answer_lang(raw, lang)) or verdict['safe_reply']
        elif invoice and invoice.get('lines') and numbers_only:
            # the model's figures were wrong; the order's are not
            out['reply'] = invoice_text(invoice, lang, quote=not BOOK_ASK.search(message or ''))
        else:
            reasons = ' '.join(str(b.get('reason') or '') for b in verdict['blocked'])
            subject0 = (ctx.get('subject_items') or ctx.get('items') or [None])[0]
            # a plain price question the model fumbled is answered from the catalogue: the
            # client asked what it costs and the catalogue says (measured 26 Dec, fresh set:
            # three price turns got the handoff line although the price was in the catalogue)
            plain_price = bool(re.search(r'(price|cost|how much|charge|figure|rate'
                                         r'|damage|set me back|run me|what do i pay'
                                         r'|بكام|سعر'
                                         r'|كلفة|prix|co[uû]te|tarif|prezzo|costo|preis'
                                         r'|kostet|цена|стоит|стоимость)', message or '', re.I))
            if ('currency the catalogue does not use' in reasons
                    or (plain_price and subject0)) and subject0:
                # the model quoted another currency; the catalogue can still price the item
                # a party question gets the party's own quote, not a per-person line:
                # measured 26 Dec, "2 adults and a 1 child, what's the total" was answered in
                # dollars and the client was then given the per-person price instead
                line = ''
                if invoice and invoice.get('lines'):
                    line = invoice_text(invoice, lang, quote=True)
                if not line:
                    line = price_line(subject0, answer_lang(raw, lang))
                if line:
                    out['reply'] = line
                    out['blocked'] = True
                    out['guard'] = [{'raw': b.get('raw'), 'reason': b.get('reason')}
                                    for b in verdict['blocked']]
                    out['handoff'] = 'priced from the catalogue (the model quoted another currency)'
                    return out
            out['reply'] = verdict['safe_reply'] or fallback_line(lang)
            out['blocked'] = True
            out['guard'] = [{'raw': b.get('raw'), 'reason': b.get('reason')} for b in verdict['blocked']]
            out['handoff'] = 'price check'
        return out

    if not invoice and asks_turning12(message):
        out['reply'] = sheet_answer('turning12', answer_lang(raw, lang)) or out['reply']
    elif not invoice and added_line(message, answer_lang(raw, lang)):
        out['reply'] = added_line(message, answer_lang(raw, lang))
    elif not invoice and asks_group_discount(message):
        out['reply'] = sheet_answer('group_discount', answer_lang(raw, lang)) or out['reply']
    elif not invoice and asks_start_pickup(message):
        # the sheet answer follows the language the model answered in, which mirrors the
        # client, not the language guess from a short question
        subject0 = (ctx.get('subject_items') or ctx.get('items') or [None])[0]
        if asks_pickup(message) and subject0:
            out['reply'] = (pickup_answer(subject0, answer_lang(raw, lang))
                            or out['reply'])
        elif subject0 and PICKUP_ASK.search(message or ''):
            # "is the hotel transfer included in X?" is an includes question about the
            # transfer, so asks_pickup says no, and the start-city line used to answer it:
            # a different question, and the wrong one (measured 24 Dec, 20 of 74 Russian
            # pickup turns). The catalogue's own row answers it.
            out['reply'] = (pickup_answer(subject0, answer_lang(raw, lang))
                            or out['reply'])
        else:
            out['reply'] = (topic_answer(message, answer_lang(raw, lang), prefer='start_city')
                            or out['reply'])
    if not out['blocked'] and not route(message):
        subject = (ctx.get('subject_items') or ctx.get('items') or [None])[0]
        replacement = wrong_line(message, out['reply'], answer_lang(raw, lang), subject)
        if replacement:
            out['reply'] = replacement
            out['handoff'] = 'answered a different line'
    if not out['blocked'] and not route(message):
        subject = (ctx.get('subject_items') or ctx.get('items') or [None])[0]
        gap = includes_gap(message, out['reply'], subject, answer_lang(raw, lang))
        if gap:
            out['reply'] = gap
            out['handoff'] = 'completed the includes list from the catalogue'
    if not out['blocked'] and not route(message):
        subject0 = (ctx.get('subject_items') or ctx.get('items') or [None])[0]
        rebuilt = bare_value_reply(message, out['reply'], subject0, answer_lang(raw, lang))
        if rebuilt:
            out['reply'] = rebuilt
            out['handoff'] = 'rebuilt a bare value in the client language'
    if not out['blocked'] and not route(message):
        gap = price_gap_reply(message, out['reply'], ctx, invoice, answer_lang(raw, lang))
        if gap:
            out['reply'] = gap
            out['handoff'] = 'priced from the catalogue (the reply did not state the price asked for)'
    if not out['blocked'] and not route(message):
        out['reply'] = party_echo(message, out['reply'], ctx, answer_lang(raw, lang))
        # Measured 23 Dec: a party price came back pasted as a ledger - "350 EGP x 3.5
        # units = 1,225 EGP" - which is arithmetic, not an answer. The catalogue can price
        # the party, so the client gets it as a sentence with the same figures.
        if (re.search(r'\u00d7|\bunits?\b', out['reply'] or '') and (ctx.get('adults') or 0) > 0
                and not ctx.get('ages_uncertain')):
            items = (ctx.get('items') or ctx.get('subject_items') or [])[:1]
            if items:
                order = CATALOGUE.quote(items, ctx.get('adults') or 0,
                                        ctx.get('children') or [], lang)
                if order.get('lines'):
                    out['reply'] = party_text(order, answer_lang(raw, lang))
                    out['handoff'] = 'rebuilt the party quote as a sentence'
    if not out['blocked'] and is_catalogue_row(out['reply']):
        # Measured 27 Dec: "Will you collect us from our hotel for the Entrance tickets?" was
        # answered with the raw row, and the row guard handed the client a phone number
        # although the catalogue held the answer. The row is rebuilt from the catalogue
        # first; only a row the catalogue cannot rebuild still goes to a person.
        subject = (ctx.get('subject_items') or ctx.get('items') or [None])[0]
        rebuilt = row_reply(message, subject, answer_lang(raw, lang))
        if rebuilt:
            out['reply'] = rebuilt
            out['handoff'] = 'rebuilt a dumped catalogue row'
        else:
            out['reply'] = HANDOFF.get(answer_lang(raw, lang)) or HANDOFF['en']
            out['blocked'] = True
            out['handoff'] = 'dumped a catalogue row'
            return out
    if not out['blocked'] and not route(message):
        subject = (ctx.get('subject_items') or ctx.get('items') or [None])[0]
        rebuilt = bare_field_reply(message, out['reply'], subject, answer_lang(raw, lang))
        if rebuilt:
            out['reply'] = rebuilt
            out['handoff'] = 'rebuilt a bare catalogue field'
    if not out['blocked'] and not total_matches(out['reply'], {'quote': invoice}):
        # a reply that states the right total for this party is an answer, not a policy claim:
        # measured 31 Dec, a correct 1675 EGP total for the Bibliotheca party ended with
        # "let me know so we can update the reservation", the word "reservation" read as a
        # policy claim, and the client got the deposit line instead of the total
        policy = policy_reply(message, out['reply'], answer_lang(raw, lang))
        if policy:
            out['reply'] = policy
            out['handoff'] = 'policy answer from the sheet'
    out['reply'] = strip_item_ids(out['reply'])
    return out
