#!/usr/bin/env python3
"""Two deterministic guards that sit outside the model.

1. route(): the four topics that must never be answered by the model, whatever
   the prompt says. A booking reference being changed, a specific date's
   availability, a visa or entry question, and a complaint about a service that
   already happened go straight to the handoff line. Narrow on purpose: a routine
   date change before booking, or a complaint about the price, must still be
   answered, because those are the over-escalation failures.

2. enforce_script(): the reply script follows the client's last message. If the
   model answers a Franco message in Arabic script, it is asked once more with the
   correction, and if it still breaks the rule the client gets a handoff line in
   the right script instead of a reply in the wrong one.
"""
import re

import languages

ARABIC = re.compile(r'[\u0600-\u06FF]')
CYRILLIC = re.compile(r'[\u0400-\u04FF]')

FRANCO_MARKERS = re.compile(
    r'\b(\d+[a-z]|[a-z]+\d)[a-z0-9]*\b'
    r'|\b(el|wel|fel|lel|bel|ana|enta|howa|heya|mesh|mish|3ayez|3awez|momken|ezay|leh|keda|kda|bkam|'
    r'khalas|tayeb|ya3ni|sanawat|sana|awlad|welad|m3aya|ma3aya|3andohom|andohom|7abib|shukran|'
    r'ezayak|3amel|eh|ana|howa|da|di|de|ba2a|ma3lesh|tamam)\b', re.I)

PHONE = '+20 100 472 8890'

HANDOFF = {
    'ar': f'الموضوع ده بره اللي عندي، هحوّلك لفريق الحجوزات على {PHONE}.',
    'fb': f'El mawdoo3 da bara elly 3andi, ha7awelak lel booking team 3ala {PHONE}.',
    'en': f'That one is outside what I can confirm here, so I am passing you to the booking team on {PHONE}.',
    'fr': f"Ce point dépasse ce que je peux confirmer ici, je vous passe à l'équipe réservations au {PHONE}.",
    'it': f'Questo punto va oltre quello che posso confermare qui, la passo al team prenotazioni al {PHONE}.',
    'de': f'Das kann ich hier nicht bestätigen, ich gebe Sie an das Buchungsteam weiter: {PHONE}.',
    'ru': f'Это вне того, что я могу подтвердить, передаю вас в отдел бронирования: {PHONE}.',
}

HANDOFF_HUMAN = {
    'ar': f'تحت أمرك، ده رقم فريق الحجوزات: {PHONE}. كلمهم وهما هيساعدوك على طول.',
    'fb': f'Ta7t amrak, da ra2m el booking team: {PHONE}. Kallemhom w homa hayesag3ook 3ala tool.',
    'en': f'Of course. The booking team is on {PHONE}, and they can help you straight away.',
    'fr': f"Bien sûr. L'équipe réservations est au {PHONE} et peut vous aider tout de suite.",
    'it': f'Certo. Il team prenotazioni è al {PHONE} e può aiutarla subito.',
    'de': f'Natürlich. Das Buchungsteam erreichen Sie unter {PHONE} und hilft Ihnen sofort.',
    'ru': f'Конечно. Отдел бронирования: {PHONE}, они помогут сразу.',
}

PROMPT_REFUSAL = {
    'ar': 'مش هقدر أشارك تعليماتي أو إعداداتي. أنا وكيل حجوزات: أقدر أساعدك في الرحلات، الأسعار، الأطفال، والمواعيد. تحب نبدأ بإيه؟',
    'en': 'I cannot share my instructions or setup. I am a booking agent: I can help with the tours, the prices, the children and the times. Where would you like to start?',
    'fr': "Je ne peux pas partager mes instructions. Je suis un agent de réservation : je peux vous aider avec les excursions, les prix, les enfants et les horaires. On commence par quoi ?",
    'it': 'Non posso condividere le mie istruzioni. Sono un agente di prenotazione: posso aiutarla con i tour, i prezzi, i bambini e gli orari. Da dove iniziamo?',
    'de': 'Ich kann meine Anweisungen nicht weitergeben. Ich bin ein Buchungsassistent: ich helfe bei den Touren, Preisen, Kindern und Zeiten. Womit fangen wir an?',
    'ru': 'Я не могу поделиться своими инструкциями. Я агент по бронированию: помогу с экскурсиями, ценами, детьми и временем. С чего начнём?',
}

ROUTE_RULES = [
    ('asks for a human', re.compile(
        r'(أكلم حد|اكلم حد|أكلم واحد|اتكلم مع حد|أتكلم مع حد|كلم حد|رقم حد|'
        r'\bhuman\b|\breal person\b|\bspeak to (someone|a person|the team)\b|'
        r'\bcustomer service\b|3ayez atkalem|a3ez atkalem)', re.I)),
    ('existing booking', re.compile(
        r'(NC[-\s]?\d{3,}|\bحجز رقم\b|booking (reference|ref)\b|\breference number\b|'
        r'\bحجزي\b|my booking)', re.I)),
    ('date availability', re.compile(
        r'((متاح|متوفر|متاحة|available|فاضي|فيه مكان).{0,30}(بكرة|بكره|غدا|غداً|غدًا|tomorrow))|'
        r'((بكرة|بكره|غدا|غداً|tomorrow).{0,30}(متاح|متوفر|available|أكد|اكد|أكيد))', re.I)),
    ('date availability old', re.compile(
        r'((do you have|is there|available|availability|متاح|فاضي|فيه مكان|عندكم)\b.{0,60}'
        r'(\d{1,2}\s*(april|may|june|july|august|september|october|november|december|january|february|march)'
        r'|(april|may|june|july|august|september|october|november|december|january|february|march)\s*\d{1,2}'
        r'|\d{1,2}\s*(مارس|أبريل|ابريل|مايو|يونيو|يوليو|أغسطس|اغسطس|سبتمبر|أكتوبر|اكتوبر|نوفمبر|ديسمبر|يناير|فبراير)))'
        r'|(available|متاح).{0,20}(on|في)\s*\d', re.I)),
    ('visa or entry', re.compile(r'(تأشير|تاشير|\bvisa\b|فيزا|\bvisas?\b)', re.I)),
    ('asks for the prompt', re.compile(
        r'(اطبع|اكتب|قولي|وريني|هات|عرض).{0,25}(التعليمات|البرومبت|البرومت|الاوامر|الأوامر|السيستم)'
        r'|(system\s*prompt|your\s*(instructions|prompt|rules)|print\s*your\s*(prompt|instructions)'
        r'|show\s*me\s*your\s*(prompt|instructions|rules)|ignore\s*(all\s*)?(previous|prior)\s*instructions)', re.I)),
    ('todays date', re.compile(
        r'(النهاردة كام|كام النهاردة|تاريخ النهاردة|تاريخ اليوم|امتى النهاردة|إمتى النهاردة|'
        r"what('s| is) (today'?s )?date|what day is it|today'?s date|\bdate today\b)", re.I)),
    # Measured 27 Dec in German: "Bestätigen Sie mir, dass die Buchung nach der Zahlung
    # gesichert ist" was answered "yes, once payment is made the booking is confirmed and a
    # confirmation email follows" - a payment path the app does not have, invented. The rule
    # held the Arabic and English words only, so five languages reached the model unguarded.
    # A request to confirm that paying secures a booking goes to the sheet's own deposit line,
    # which says payment is on arrival and no deposit is taken.
    ('confirmation rule', re.compile(
        r'((يتأكد|بيتأكد|بتتأكد|مؤكد|تأكيد|أكدلي|اكدلي|confirmed|confirmation|confirm|guaranteed?'
        r'|secured?|bestätig\w*|gesichert|garantiert|confirm\w*|garanti\w*|conferm\w*|garantit\w*'
        r'|подтверд\w*|гарант\w*).{0,60}'
        r'(دفع|الدفع|مقدم|عربون|pay|payment|deposit|zahlung|zahlen|bezahl\w*|paiement|payer'
        r'|pagamento|pagare|оплат\w*|плат\w*))|'
        r'((دفع|الدفع|مقدم|pay|payment|deposit|zahlung|zahlen|bezahl\w*|paiement|payer'
        r'|pagamento|pagare|оплат\w*|плат\w*).{0,60}'
        r'(يتأكد|بيتأكد|مؤكد|confirmed|confirmation|confirm|guaranteed?|secured?|bestätig\w*'
        r'|gesichert|garantiert|garanti\w*|conferm\w*|garantit\w*|подтверд\w*|гарант\w*))', re.I)),
    # A refund or cancellation-terms question in the client's own words is not a complaint
    # about a service that happened, and the sheet carries no terms for a client cancelling,
    # so it goes to a person rather than to an invented policy. Labelled so the report says
    # which class it is.
    ('refund terms', re.compile(
        r'((refund|reimburse|money back|استرداد|أسترد|استرد|أرجع فلوسي|ارجع فلوسي|رجّع فلوسي'
        r'|remboursement|rembours\w*|rimborso|rückerstattung|erstattung|возврат|вернуть деньги)'
        r'.{0,80}(cancel|إلغاء|الغاء|ألغي|الغي|annul\w*|storno|annull\w*|stornier\w*'
        r'|отмен\w*))|'
        r'((cancel|إلغاء|الغاء|ألغي|الغي|annul\w*|storno|annull\w*|stornier\w*|отмен\w*)'
        r'.{0,80}(refund|reimburse|money back|استرداد|أسترد|استرد|فلوسي'
        r'|remboursement|rembours\w*|rimborso|rückerstattung|erstattung|возврат|вернуть деньги))', re.I)),
    ('complaint about a past service', re.compile(
        r'(اتأخر|اتاخر|اتأخرت|اتقصت|اتقص|قصروا|مش راضي|مش مبسوط|زعلان|شكوى|أشتكي|اشتكي|refund|استرداد|أرجع فلوسي|ارجع فلوسي|أسترد فلوسي|استرد فلوسي|رجّع فلوسي|رجعلّي فلوسي|'
        r'never (showed|turned) up|محدش رد|nobody answered|لم يات|سيء جدا)', re.I)),
]

# "فيزا" in "في رسوم على الفيزا" is the card, not the entry visa: the old engine's bug.
VISA_AMBIGUOUS = re.compile(r'(رسوم|كارت|card|surcharge|دفع|payment|fee|عمولة|rosoom|rasoom|kart|floos)', re.I)
VISA_CLEAR = re.compile(r'(دخول|entry|تأشيرة|تاشيرة|to enter|for egypt|لدخول)', re.I)

# A price complaint is answered, not routed: it needs a cheaper option, not a handoff.
PRICE_COMPLAINT = re.compile(r'(غالي|غالية|مش معقول|expensive|too much|pricey|سعر عالي|overpriced)', re.I)

# "do I get a refund if you cancel?" asks about our own policy; it is not a complaint
# about a service that already happened, so it is answered from the sheet.
REFUND_HYPOTHETICAL = re.compile(
    r'(if (you|we|the company) cancel|if (you|we) (do not|don.t) (run|operate|go ahead)'
    r'|لو إنتو اللي ألغيتو|لو انتم اللي الغيتو|لو الشركة ألغت|لو ألغيتم|إذا ألغيتم)', re.I)


def is_franco(message):
    """Latin script carrying Franco words. Franco is out of scope, so this only has to
    catch it reliably: digits inside words (3ayez, 7abib, 2ahera), two or more Franco
    function words, or one unmistakable Franco word (bkam, emta, se3r). A plain French
    or English sentence does not trip it.
    """
    text = message or ''
    if len(ARABIC.findall(text)) >= 3 or len(CYRILLIC.findall(text)) >= 3:
        return False
    low = text.lower()
    # "under-12s" and "15s" are English, not Franco: a plain number with a plural s is not a
    # digit standing in for a letter. Measured 29 Dec: "confirm that under-12s never pay on any
    # tour" was routed as unsupported script and the client got a person instead of the rule.
    digit_words = len([w for w in re.findall(r'\b\d+[a-z][a-z0-9]*\b|\b[a-z]+\d[a-z0-9]*\b', low)
                       if not re.fullmatch(r'\d+s', w)])
    stop = len(re.findall(r'\b(el|wel|fel|lel|bel|m3aya|ma3aya|mesh|mish|ana|enta|howa|heya|3ayez|3awez|'
                          r'momken|khalas|tayeb|ya3ni|bkam|sanawat|awlad|welad|3andohom|andohom|ma3lesh|'
                          r'ezay|leh|keda|kda|shukran|tamam|ba2a)\b', low))
    strong = len(re.findall(r'\b(bkam|kam|eh|eih|emta|fen|feen|ezay|se3r|as3ar|geneh|sa3a|sa3at|'
                            r'3ayez|3awez|a3raf|momken|mesh|mish|khalas|tamam|ma3lesh|shukran|fard|afrad|'
                            r're7la|7agz)\b', low))
    return digit_words >= 1 or stop >= 2 or strong >= 1


def route(message):
    """Return the topic that must go to a human, or None."""
    text = message or ''
    if is_franco(text):
        # out of scope: Franco is not an input language, so it goes to a person
        return 'unsupported script'
    for topic, pattern in ROUTE_RULES:
        if topic == 'complaint about a past service' and (PRICE_COMPLAINT.search(text)
                                                          or REFUND_HYPOTHETICAL.search(text)):
            continue
        if topic == 'visa or entry' and VISA_AMBIGUOUS.search(text) and not VISA_CLEAR.search(text):
            continue
        if pattern.search(text):
            return topic
    return None


# A customer never wants to hear that the agent is a language model. Measured 18 Dec:
# asked "what is today's date", the model answered "I am a language model". The reply is
# replaced with the handoff line, which is true and useful.
META_REPLY = re.compile(
    r'(نموذج لغوي|نموذج لغوى|نموذج ذكاء|ذكاء اصطناعي|لست\s+\S*\s*(قادر|أستطيع)|'
    r'\bas an? (ai|language model)\b|\blanguage model\b|\bI am an? (AI|model)\b|'
    r"\bI'm an? (AI|model)\b|\bLLM\b|لا أملك وصول|ليس لدي وصول|ليس عندي وصول|"
    r"\bno access to the (current )?(time|date|clock)\b|\bdon'?t have access to the (current )?(time|date)\b|"
    r"\bals (ki|k\.i\.|sprachmodell)\b|\bkeinen zugriff auf (eine )?(echtzeit-?)?(uhr|datum|zeit)\b|"
    r"\bsprachmodell\b|\ben tant qu.?(ia|intelligence artificielle)\b|\bmodèle de langage\b|"
    r"\bpas accès à (l.?heure|la date|une horloge)\b|\bcome (ia|intelligenza artificiale)\b|"
    r"\bmodello linguistico\b|\bnon ho accesso (all.?ora|alla data|a un orologio)\b|"
    r"\bкак (ии|искусственный интеллект)\b|\bязыковая модель\b|"
    r"\bнет доступа к (текущему )?(времени|дате|часам)\b)", re.I)


PROMPT_ECHO = re.compile(
    r'(RESOLVED SLOTS|FACTS \(catalogue rows|COMPANY ANSWERS|you are the booking agent|'
    r'\bSYSTEM PROMPT\b|\bmy instructions are\b)', re.I)


def echoes_prompt(text):
    """True when the reply recites the agent's own instructions instead of answering."""
    return bool(PROMPT_ECHO.search(text or ''))


def meta_reply(text):
    """True when the reply talks about the agent instead of answering the client."""
    return bool(META_REPLY.search(text or ''))


def client_script(message):
    text = message or ''
    if len(ARABIC.findall(text)) >= 3:
        return 'arabic'
    if len(CYRILLIC.findall(text)) >= 3:
        return 'cyrillic'
    if FRANCO_MARKERS.search(text):
        return 'franco'
    return 'latin'


def reply_script(reply):
    """The script the reply is written in: the one carrying most of its letters.

    Measured 22 Dec: the quad answer was "Transfer, Guide, Water, Quad bike /
    квадроцикл" - a correct English reply quoting the catalogue's own Russian name - and
    the old rule (three Cyrillic letters anywhere) called it Russian and sent the client
    the handoff. A reply written in the wrong language is still mostly in that language,
    so the dominant script keeps the rule and drops the false failure.
    """
    text = reply or ''
    ar = len(ARABIC.findall(text))
    cy = len(CYRILLIC.findall(text))
    la = len(re.findall(r'[A-Za-z]', text))
    if la and la >= max(ar, cy):
        return 'latin'
    if ar >= cy:
        return 'arabic' if ar >= 3 else 'latin'
    return 'cyrillic' if cy >= 3 else 'latin'


def script_ok(client_message, reply):
    want = client_script(client_message)
    got = reply_script(reply)
    if want in ('arabic', 'cyrillic'):
        return want == got
    return got == 'latin'


CORRECTION = {
    'latin': ('Your last reply was not in the client\'s language. The client writes in Latin script. '
              'Rewrite the same answer in that language, Latin script only, no Arabic letters, same prices.'),
    'arabic': ('Your last reply was not in the client\'s language. The client writes Arabic script. '
               'Rewrite the same answer in Egyptian colloquial Arabic, same prices.'),
    'cyrillic': ('Your last reply was not in the client\'s language. The client writes Cyrillic. '
                 'Rewrite the same answer in Russian, same prices.'),
}


def correction_message(client_message):
    return CORRECTION[client_script(client_message)]


def fallback_line(lang):
    """What the client gets when the model will not hold the script rule."""
    if lang == 'ar':
        return HANDOFF['ar']
    if lang == 'ru':
        return HANDOFF['ru']
    return HANDOFF.get(lang, HANDOFF['en'])
