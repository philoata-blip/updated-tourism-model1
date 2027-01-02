#!/usr/bin/env python3
"""Nile Compass tourism agent: a small web front end for the model-backed pipeline.

The browser never sees the API key. It talks to this process; this process holds
the key, adds the catalogue facts and the resolved slots to each turn, calls an
OpenAI-compatible endpoint, and runs the two guards before anything is sent back.

The key goes in key.txt next to this file. The endpoint and the model come from
config.txt (or the OPENAI_BASE_URL and MODEL environment variables), so changing
the model never means editing code.

    python3 app.py
"""
import collections
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

from flask import Flask, Response, jsonify, request, session

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.environ.get('CORE_DIR') or HERE
sys.path.insert(0, CORE)

import languages  # noqa: E402
from guards import (HANDOFF, HANDOFF_HUMAN, PROMPT_REFUSAL,  # noqa: E402
                    correction_message, fallback_line, is_franco, route, script_ok)
from invoice import text as invoice_text  # noqa: E402
from client_view import (bare_price_reply, bare_value_reply, client_reply,  # noqa: E402
                         detect_lang, sheet_answer, strip_topic_tags)
from pricing import Catalogue  # noqa: E402
from retrieve import norm as norm_key, retrieve  # noqa: E402
from slots import block as slots_block, resolve  # noqa: E402

PROMPT_PATH = os.path.join(CORE, 'system-prompt.md')
SHEET_PATH = os.path.join(CORE, 'facts', 'answer-sheet.json')

DEFAULT_BASE_URL = 'https://generativelanguage.googleapis.com/v1beta/openai'
DEFAULT_MODEL = 'gemini-3-flash-preview'


def load_config():
    """config.txt next to this file, then environment variables, then the defaults.

    config.txt is one setting per line:

        base_url=https://generativelanguage.googleapis.com/v1beta/openai
        model=gemini-3-flash-preview
    """
    cfg = {'base_url': DEFAULT_BASE_URL, 'model': DEFAULT_MODEL}
    path = os.environ.get('CONFIG_FILE') or os.path.join(HERE, 'config.txt')
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                key, value = line.split('=', 1)
                key, value = key.strip().lower(), value.strip()
                if key in cfg and value:
                    cfg[key] = value
    cfg['base_url'] = os.environ.get('OPENAI_BASE_URL', cfg['base_url'])
    cfg['model'] = os.environ.get('MODEL', cfg['model'])
    return cfg


CONFIG = load_config()
BASE_URL = CONFIG['base_url']
MODEL = CONFIG['model']
PORT = int(os.environ.get('PORT', '8000'))
MAX_HISTORY = 12


def load_key():
    key = os.environ.get('OPENAI_API_KEY', '').strip()
    if key:
        return key
    path = os.environ.get('KEY_FILE') or os.path.join(HERE, 'key.txt')
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            return f.read().strip()
    return ''


API_KEY = load_key()
PROMPT = languages.render_prompt(open(PROMPT_PATH, encoding='utf-8').read())
CATALOGUE = Catalogue()

LANG_LABEL = {'ar': 'Arabic', 'en': 'English', 'ru': 'Russian', 'fr': 'French',
              'it': 'Italian', 'de': 'German'}

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET') or uuid.uuid4().hex
# the session cookie is the only thing that identifies a client: keep it out of scripts
# and out of cross-site requests. Neither setting changes how the demo answers.
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
# a demo behind a public tunnel: 32 KB of JSON is plenty for one message, and a long
# paste is refused with a sentence rather than handed to the model
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024
MAX_MESSAGE_CHARS = 2000
# The session store is bounded: a demo behind a public tunnel must not grow for the life
# of the process. 5000 is far above the 402 sessions the validation run creates, so the
# suite cannot evict a session it is still using, and the oldest idle session goes first.
MAX_SESSIONS = 5000
SESSIONS = {}
SESSION_ORDER = collections.OrderedDict()

# per-session rate limit: 30 messages a minute is far above a real conversation and far
# below what a script needs to burn a day's quota
RATE_WINDOW_SECONDS = 60
RATE_MAX_MESSAGES = 30
# a script that drops the cookie gets a fresh session every request, so the session
# bucket alone stops nothing: each client address and the whole process get a bucket too
RATE_MAX_PER_IP = int(os.environ.get('RATE_MAX_PER_IP', '60'))
RATE_MAX_GLOBAL = int(os.environ.get('RATE_MAX_GLOBAL', '300'))
RATE = {}
# the server runs threaded: STORE_LOCK guards SESSIONS, SESSION_ORDER and RATE, and each
# session's own 'lock' keeps two turns of one conversation from interleaving
STORE_LOCK = threading.Lock()


@app.after_request
def security_headers(resp):
    """Headers that cost nothing and close the cheap browser-side holes.

    A public tunnel serves this page to whoever has the link, so: no MIME sniffing, no
    framing by another site, no referrer leaking the link to third parties, and a policy
    that allows only the page's own script and style.
    """
    resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
    resp.headers.setdefault('X-Frame-Options', 'DENY')
    resp.headers.setdefault('Referrer-Policy', 'no-referrer')
    resp.headers.setdefault('Content-Security-Policy',
                            "default-src 'self'; img-src 'self' data:; "
                            "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                            "connect-src 'self'; frame-ancestors 'none'")
    return resp


class UpstreamError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def retry_wait(header, attempt):
    """Seconds to sleep before a retry, always in [0, 20].

    A numeric Retry-After is used as-is. A missing or HTTP-date value (which float()
    cannot read) falls back to the linear backoff.
    """
    try:
        wait = float(header)
    except (TypeError, ValueError):
        wait = 3.0 * attempt
    return min(20.0, max(0.0, wait))


def call_model(messages, timeout=90, retries=3):
    """One OpenAI-compatible chat call. The key never leaves this process."""
    if not API_KEY:
        raise UpstreamError('No API key on the server yet. Paste your Google AI Studio key into '
                            'key.txt next to app.py, then restart run-windows.bat.', 500)
    body = json.dumps({'model': MODEL, 'messages': messages, 'temperature': 0}).encode()
    req = urllib.request.Request(
        BASE_URL.rstrip('/') + '/chat/completions', data=body,
        headers={'Content-Type': 'application/json',
                 'Authorization': 'Bearer ' + API_KEY,
                 'HTTP-Referer': 'http://localhost',
                 'X-Title': 'Nile Compass demo'})
    attempt = 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode())
            content = ((data.get('choices') or [{}])[0].get('message') or {}).get('content')
            if content:
                return content
            # an empty message (a truncated or filtered completion) is retried, never a 500
            if attempt < retries:
                attempt += 1
                time.sleep(min(10.0, 2.0 * attempt))
                continue
            raise UpstreamError('The model returned an empty reply. Send that again.', 502)
        except urllib.error.HTTPError as e:
            detail = e.read().decode()[:300]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                attempt += 1
                time.sleep(retry_wait(e.headers.get('Retry-After'), attempt))
                continue
            if e.code == 429:
                raise UpstreamError('The model is rate-limited right now. '
                                    'Wait a few seconds and send again.', 429)
            if e.code in (400, 401, 403):
                raise UpstreamError('The API key was rejected. Check that key.txt holds a valid '
                                    'Google AI Studio key, with no spaces, then restart.', 502)
            raise UpstreamError('The model endpoint did not answer properly. Try again in a moment.',
                                502)
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < retries:
                attempt += 1
                time.sleep(2.0 * attempt)
                continue
            raise UpstreamError('Could not reach the model endpoint. Try again in a moment.', 504)


PRICE_ASK = re.compile(
    # 31 Dec, fresh set 2: "what's the damage for X", "what do you want for X" and "what does
    # that come to" are how clients ask for a price, and none of them built a quote, so a
    # party question was answered with a per-person line and a plain one with a menu
    r'(الإجمالي|اجمالي|كام|بكام|السعر|سعر|تكلفة|total|how much|price|cost|charge|figure'
    r"|what.s the damage|what do you want for|what does that come to|what.s that come to"
    r'|come to\b|set me back|run me'
    r'|kostet|kosten|preis|insgesamt|wie viel|zusammen|gesamt|was macht das'
    r'|coûte|coute|prix|combien|ça fait|ca fait|en tout|au total'
    r'|costo|costa|prezzo|quanto|totale|in tutto|viene'
    r'|стоит|стоимость|цена|сколько|итого|всего)', re.I)

BOOKING_CUE = re.compile(
    r'(احجز|أحجز|احجزه|احجزها|احجزهم|نحجز|حجز|بروك|book|booking|reserve|reservation)', re.I)
ADD_CUE = re.compile(
    r'(كمان|كذلك|أيضا|ايضا|واضيف|أضيف|اضيف|نضيف|ضيف|بالإضافة|بالاضافة|also|add|plus|as well|too\b)', re.I)
REPLACE_CUE = re.compile(r'(بدل|بدلا|بدلاً|instead|غيرت رايي|غير رأيي)', re.I)
ACCEPT_CUE = re.compile(
    r'(تمام|ماشي|موافق|خلاص|يلا|اوك|أوك|ok\b|okay|yes\b|sure\b|deal\b|احجزها|احجزه|book it)', re.I)
QUESTION = re.compile(r'[?؟]')
REQUEST = re.compile(r'(تزويدي|أحتاج|محتاج|يرجى|من فضلك|provide|tell me|need to know|'
                     r'share|let me know|give me)', re.I)
LIST_ITEM = re.compile(r'(?m)^[ \t]*(?:\d{1,2}|[\u0661-\u0669]|[-*•])[.)\-]?[ \t]+\S')

ONE_QUESTION_MSG = ('Your last reply asked more than one question. Ask exactly one question, the most '
                    'important one, and keep every price, total and detail you already wrote. Do not ask '
                    'for any other detail in the same reply. Return the rewritten reply itself and nothing '
                    'else: no preamble, no separator line, no heading, no words like تعديل or تصحيح, and no '
                    'note about what you changed.')


def named_items(message):
    """Catalogue ids the client actually named in this message, by the item's own keys.

    Keys only, never loose name words, and keys of four letters or more: a city inside a
    tour name is not a choice ("عايز احجز في الأقصر" is a city, not the Luxor museum),
    and the three-letter keys ('gem', 'car', 'sim') would fire inside ordinary words. When one matched key
    sits inside another item's longer matched key, the longer one wins, so
    "كروز النيل" is the five-day package and not also the dinner cruise.
    """
    msg = norm_key(message)
    matched = {}
    for item in CATALOGUE.data['items']:
        for key in item.get('keys') or []:
            k = norm_key(key)
            if len(k) >= 4 and k in msg and len(k) > len(matched.get(item['id'], '')):
                matched[item['id']] = k
    keep = [i for i, k in matched.items()
            if not any(k != k2 and k in k2 for j, k2 in matched.items() if j != i)]
    # one phrase that names two products is not a choice: drop both and let the agent ask
    shared = {k for k in matched.values() if sum(1 for v in matched.values() if v == k) > 1}
    keep = [i for i in keep if matched[i] not in shared]
    keep.sort(key=lambda i: -len(matched[i]))
    return keep[:3]


def update_basket(state, message):
    """The basket is the only thing an invoice may be built from.

    Two rules, both from the wrong invoice of 15 Dec:
    - an item named inside a question never enters the basket: asking the price of
      the Nubian village is not booking it;
    - a booking turn that names an item starts the basket from that item, so the
      item the client named is the one that gets quoted and invoiced.
    """
    named = named_items(message)
    booking = bool(BOOKING_CUE.search(message))
    add = bool(ADD_CUE.search(message))
    replace = bool(REPLACE_CUE.search(message))
    basket = list(state['basket'])

    if named and (booking or add):
        if basket and add and not replace:
            basket = basket + named
        else:
            basket = named
    elif not named and not basket and (booking or ACCEPT_CUE.search(message)):
        # "yes, book it" straight after the agent offered exactly one item
        offered = named_items(state['history'][-1]['content']) if state['history'] else []
        if len(offered) == 1:
            basket = offered
    state['basket'] = list(dict.fromkeys(basket))[:4]


def sentences(text):
    """Sentences, with a numbered list item kept whole ("1. عدد الأطفال؟")."""
    out = []
    for line in (text or '').split('\n'):
        line = re.sub(r'^(\s*\d{1,2})\.\s+', r'\1) ', line.strip())
        out.extend(s.strip() for s in re.split(r'(?<=[.!?؟])\s+', line) if s.strip())
    return out


def count_questions(text):
    return sum(1 for s in sentences(text) if QUESTION.search(s))


def ask_items(text):
    """The list items that answer a "please send me" lead-in, not the detail bullets.

    "إليك تفاصيل الباقة: * السعر ... * المدة ..." is one answer, while
    "يرجى تزويدي بالمعلومات التالية: 1. ... 2. ... 3. ..." is three questions even
    when every line ends with a full stop, which is how the demo asked for adults,
    children and the date in one reply.
    """
    text = text or ''
    items = list(LIST_ITEM.finditer(text))
    for lead_in in REQUEST.finditer(text):
        run = []
        for item in items:
            if item.start() <= lead_in.end():
                continue
            if run and item.start() - run[-1].end() > 200:
                break
            run.append(item)
        if len(run) >= 2:
            return run
    return []


def detail_asks(text):
    """How many separate things the reply asks the client for."""
    q = count_questions(text)
    items = ask_items(text)
    if len(items) >= 2:
        q = max(q, len(items))
    return q


def keep_one_question(text):
    """Keep one question; drop the rest, and keep the prices and the details."""
    items = ask_items(text)
    if len(items) >= 2:
        text = text[:items[1].start()].rstrip()
    kept, seen = [], False
    for sent in sentences(text):
        if QUESTION.search(sent):
            if seen:
                continue
            seen = True
        kept.append(sent)
    return ' '.join(kept).strip()


SEPARATOR = re.compile(r'^[ \t]*(?:-{3,}|\*{3,}|_{3,}|={3,})[ \t]*$')
HEADING = re.compile(r'^[ \t]*#{1,6}[ \t]+')
EDIT_WORD = re.compile(
    r'^[ \t]*(?:\*\*)?[ \t]*(?:تعديل|تصحيح|التعديل|التصحيح|مراجعة|'
    r'correction|corrected|edit|edited|revised|rewrite)'
    r'[ \t]*[:：]?[ \t]*(?:\*\*)?[ \t]*[-–]?[ \t]*', re.I)
MARKUP_LINE = re.compile(r'^[ \t]*(?:\*\*|__|\*|_)[ \t]*$')
# the FACTS block labels each sheet answer "[topic_id] ..."; a reply that starts with
# that label is showing the client an internal tag
TOPIC_TAG = re.compile(r'^[ \t]*\[[a-z0-9_]{2,24}\][ \t]*[:\-–]?[ \t]*', re.I)


def strip_edit_preamble(text):
    """Drop a leading separator, heading mark or edit word.

    A model asked to rewrite its own reply answers like an editor: "---", then
    "**تعديل:**", then the answer. The client must never see that scaffolding, so it
    is removed here, at the point the rewrite comes back, and only from the front of
    the reply: the body is left alone.
    """
    out = (text or '').strip()
    for _ in range(8):
        before = out
        lines = out.split('\n')
        while lines and (not lines[0].strip() or SEPARATOR.match(lines[0])
                         or MARKUP_LINE.match(lines[0])):
            lines.pop(0)
        out = '\n'.join(lines).strip()
        out = HEADING.sub('', out).strip()
        out = EDIT_WORD.sub('', out).strip()
        out = TOPIC_TAG.sub('', out).strip()
        if out == before:
            break
    # a topic tag can also arrive in the middle of a reply, not only at the front
    return strip_topic_tags(out)


def respond(state, message):
    """One turn: guards, facts, slots, model, script rule, price guard."""
    # the conversation's own language is the default: a short question that is mostly a tour
    # name carries no function word of its own, and must not fall back to English
    established = state.get('lang') or 'en'
    out = {'lang': detect_lang(message, established), 'reply': '', 'model_reply': '',
           'handoff': None, 'blocked': False, 'guard': None, 'invoice': None}

    if is_franco(message):
        # out of scope: a message in Franco is not answered, it goes to the booking team
        # in the same Arabic line every other unsupported request gets
        out['lang'] = 'ar'
        out['reply'] = HANDOFF['ar']
        out['handoff'] = 'unsupported script'
        out['blocked'] = True
        out['model_reply'] = ''
        remember(state, message, out['reply'], out['lang'], 'unsupported script', None)
        return out

    topic = route(message)
    if topic:
        if topic == 'asks for a human':
            out['reply'] = HANDOFF_HUMAN.get(out['lang']) or HANDOFF_HUMAN['en']
        elif topic == 'asks for the prompt':
            out['reply'] = PROMPT_REFUSAL.get(out['lang']) or PROMPT_REFUSAL['en']
        elif topic == 'confirmation rule':
            # "confirm that the booking is guaranteed once I pay" is answerable from the
            # sheet: the deposit line says a booking is held on name and mobile number, with
            # payment on arrival and no deposit taken. That refuses the premise and gives the
            # truth, where a handoff only refused it and a free model invented a payment path.
            out['reply'] = (sheet_answer('deposit', out['lang'])
                            or fallback_line(out['lang']))
        else:
            out['reply'] = fallback_line(out['lang'])
        out['handoff'] = topic
        out['blocked'] = True
        out['model_reply'] = ''
        remember(state, message, out['reply'], out['lang'], topic, None)
        return out

    state['lang'] = out['lang']
    state['user_texts'].append(message)
    update_basket(state, message)

    said = ' '.join(state['user_texts'])
    resolved = resolve(said, None, None, out['lang'])
    party_known = resolved['adults'] is not None or bool(resolved['children'])
    items = state['basket'] if party_known else []
    # A stated party plus a price question is a quote, not a booking: the item the client
    # named is priced for that party, and nothing enters the basket. Without this the guard
    # has no total to fall back on and refuses the model's own arithmetic (measured 18 Dec:
    # 13 of 20 party-size questions handed off although the catalogue could price every one).
    quote_items = items
    if party_known and not items:
        named = named_items(message)
        if named and PRICE_ASK.search(message):
            # when the sentence names two items because one name sits inside the other
            # ("عرض الصوت والضوء بالكرنك"), the resolver's own order is most specific first
            quote_items = named[:1]
    if quote_items:
        resolved = resolve(said, CATALOGUE, quote_items, out['lang'])

    messages = [{'role': 'system', 'content': PROMPT}]
    found = retrieve(message, out['lang'], CATALOGUE)
    messages.append({'role': 'system', 'content': found['text']})
    if (resolved['adults'] is not None or resolved['children'] or resolved.get('dates')
            or resolved.get('quote')):
        messages.append({'role': 'system', 'content': slots_block(resolved, out['lang'])})
    messages += state['history'][-MAX_HISTORY:]
    messages.append({'role': 'user', 'content': message})

    raw = call_model(messages)
    out['model_reply'] = raw
    if not script_ok(message, raw):
        try:
            raw2 = call_model(messages + [
                {'role': 'assistant', 'content': raw},
                {'role': 'system', 'content': correction_message(message)}])
        except UpstreamError:
            raw2 = ''
        if raw2 and script_ok(message, raw2):
            raw = raw2
            out['model_reply'] = raw
        else:
            # Measured 27 Dec: two duration questions were answered with the bare value
            # ("8h", "2h"). A bare value carries no script, so the rule blocked it and the
            # client got the booking phone number. The catalogue answers it in their language.
            subject = (found.get('items') or [None])[0]
            rebuilt = (bare_value_reply(message, raw2 or raw, subject, out['lang'])
                       or bare_value_reply(message, raw, subject, out['lang'])
                       or bare_price_reply(message, raw2 or raw, subject, out['lang'])
                       or bare_price_reply(message, raw, subject, out['lang']))
            if rebuilt and script_ok(message, rebuilt):
                raw = rebuilt
                out['model_reply'] = raw
                out['handoff'] = 'rebuilt a bare value in the client language'
            else:
                out['reply'] = fallback_line(out['lang'])
                out['blocked'] = True
                out['handoff'] = 'language rule'
                remember(state, message, out['reply'], out['lang'], 'language rule', None)
                return out

    if detail_asks(raw) > 1:
        try:
            raw_q = call_model(messages + [
                {'role': 'assistant', 'content': raw},
                {'role': 'system', 'content': ONE_QUESTION_MSG}])
        except UpstreamError:
            raw_q = ''
        raw_q = strip_edit_preamble(raw_q)
        kept_figures = set(re.findall(r'\d{3,}', raw))
        # the rewrite is only accepted when it is still the same answer: a model told to
        # ask one question will happily send the question alone and drop the price
        rewritten_ok = (raw_q and script_ok(message, raw_q) and detail_asks(raw_q) <= 1
                        and len(raw_q.strip()) >= 0.5 * len(raw.strip())
                        and kept_figures <= set(re.findall(r'\d{3,}', raw_q)))
        if rewritten_ok:
            raw = raw_q
        else:
            trimmed = keep_one_question(raw)
            raw = trimmed if len(trimmed) >= 40 else raw
    raw = strip_edit_preamble(raw)
    out['model_reply'] = raw

    # the guard needs the subject the client asked about even when no order exists, or it
    # attributes the tour's price to another item named in the same sentence
    ctx = {'items': quote_items, 'subject_items': (found.get('items') or [])[:2],
           'adults': resolved['adults'] or 0,
           'children': resolved['children'] or [], 'has_facts': True,
           'ages_uncertain': resolved.get('ages_uncertain', False)}
    out.update(client_reply(message, raw, out['lang'], ctx))

    remember(state, message, out['reply'], out['lang'], out['handoff'], out['invoice'])
    return out


def remember(state, message, reply, lang, handoff, invoice):
    state['history'].append({'role': 'user', 'content': message})
    state['history'].append({'role': 'assistant', 'content': reply})
    state['history'] = state['history'][-2 * MAX_HISTORY:]
    state['turns'].append({'user': message, 'assistant': reply, 'lang': lang,
                           'handoff': handoff,
                           'total': (invoice or {}).get('total')})


def state_for(sid):
    with STORE_LOCK:
        state = SESSIONS.get(sid)
        if state is None:
            state = {'history': [], 'user_texts': [], 'basket': [], 'turns': [],
                     'lock': threading.Lock()}
            SESSIONS[sid] = state
        SESSION_ORDER[sid] = time.time()
        SESSION_ORDER.move_to_end(sid)
        while len(SESSIONS) > MAX_SESSIONS:
            old, _ = SESSION_ORDER.popitem(last=False)
            if old != sid:
                SESSIONS.pop(old, None)
        return state


def admit(buckets):
    """True when every (key, limit) bucket has room; only then is the hit recorded.

    A refused request records nothing, so a flood that its own IP bucket refuses
    cannot fill the global bucket and lock every other client out.
    """
    now = time.time()
    with STORE_LOCK:
        live = {}
        for key, limit in buckets:
            hits = [t for t in RATE.get(key, []) if now - t < RATE_WINDOW_SECONDS]
            if len(hits) >= limit:
                RATE[key] = hits
                return False
            live[key] = hits
        for key, hits in live.items():
            hits.append(now)
            RATE[key] = hits
        if len(RATE) > MAX_SESSIONS:
            for k in list(RATE)[:MAX_SESSIONS // 10]:
                if k != 'global':
                    RATE.pop(k, None)
        return True


@app.get('/')
def index():
    with open(os.path.join(HERE, 'page.html'), encoding='utf-8') as f:
        return Response(f.read(), mimetype='text/html')


@app.get('/api/meta')
def meta():
    return jsonify({'model': MODEL, 'base_url': BASE_URL, 'key_present': bool(API_KEY),
                    'languages': list(languages.SUPPORTED),
                    'language_names': languages.names_en(),
                    'language_list_en': languages.listing_en(),
                    'language_list_ar': languages.listing_ar()})


@app.post('/api/chat')
def chat():
    data = request.get_json(silent=True) or {}
    message = (data.get('message') or '').strip()
    if not message:
        return jsonify({'error': 'empty message'}), 400
    if len(message) > MAX_MESSAGE_CHARS:
        return jsonify({'error': 'That message is too long. Please shorten it and send again.'}), 400
    # limits first, widest bucket to narrowest: a refused request touches no session
    # and sets no cookie
    sid = session.get('sid') or uuid.uuid4().hex
    if not admit([('global', RATE_MAX_GLOBAL),
                  ('ip:' + (request.remote_addr or '?'), RATE_MAX_PER_IP),
                  ('sid:' + sid, RATE_MAX_MESSAGES)]):
        return jsonify({'error': 'Too many messages just now. Wait a minute and try again.'}), 429
    session['sid'] = sid
    state = state_for(sid)
    try:
        # respond() calls the model for seconds: hold only this session's lock, never
        # STORE_LOCK, so other sessions keep moving
        with state['lock']:
            out = respond(state, message)
    except UpstreamError as e:
        return jsonify({'error': str(e)}), e.status
    out['lang_label'] = LANG_LABEL.get(out['lang'], out['lang'])
    return jsonify(out)


@app.post('/api/reset')
def reset():
    sid = session.get('sid')
    if sid:
        with STORE_LOCK:
            SESSIONS.pop(sid, None)
            SESSION_ORDER.pop(sid, None)
    return jsonify({'ok': True})


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return '127.0.0.1'


if __name__ == '__main__':
    print()
    print('  Nile Compass tourism agent')
    print('  model: %s' % MODEL)
    print('  key:   %s' % ('loaded' if API_KEY else 'MISSING - put it in key.txt'))
    print()
    print('  On this computer:  http://127.0.0.1:%d' % PORT)
    print('  On your phone:     http://%s:%d   (same Wi-Fi)' % (lan_ip(), PORT))
    print()
    app.run(host='0.0.0.0', port=PORT, debug=False, threaded=True)
