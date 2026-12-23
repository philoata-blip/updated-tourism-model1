#!/usr/bin/env python3
"""Run the fixed turn set against any OpenAI-compatible endpoint and score it.

    python3 harness.py --base-url http://127.0.0.1:8765/v1 --model stub --out report.md
    OPENAI_API_KEY=sk-... python3 harness.py --base-url https://api.openai.com/v1 \
        --model gpt-4o-mini --out report-openai.md

Each turn is sent as: the system prompt, the FACTS block that retrieval builds
for that message, the conversation history, then the user message. The reply is
scored on language, required facts, forbidden content, escalation behaviour,
reference overlap and the price validator.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from languages import render_prompt
from guards import (HANDOFF, correction_message, fallback_line, route, script_ok)
from price_guard import check as guard_check
from client_view import client_reply as client_view_reply
from pricing import Catalogue
from retrieve import retrieve
from slots import block, resolve

HERE = os.path.dirname(os.path.abspath(__file__))
PROMPT_PATH = os.path.join(HERE, 'system-prompt.md')
SUITE_PATH = os.path.join(HERE, 'suite.json')

ARABIC = re.compile(r'[\u0600-\u06FF]')
CYRILLIC = re.compile(r'[\u0400-\u04FF]')
FRANCO = re.compile(r'\b(\d+[a-z]|[a-z]+\d)[a-z0-9]*\b|\b(el|wel|fel|lel|ana|enta|howa|heya|mesh|mish|'
                    r'3ayez|3awez|momken|ezay|leh|keda|kda|de|da|di|bkam|khalas|tayeb|ya3ni|sanawat|sana|'
                    r'awlad|welad|m3aya|ma3aya|3andohom|andohom)\b', re.I)
STOPWORDS = set('the a an of to for is are was were be been do does did and or in on at with you your we our '
                'it this that i me my he she they them his her their as by from not no yes if then than so '
                'في من على عن الى إلى مع اللي اللي مش مش احنا انا انت هو هي ده دي ال هو ان اللي'.split())


def norm_digits(text):
    return text.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789'))


def norm_text(text):
    text = norm_digits(text or '').lower()
    text = re.sub(r'[\u064B-\u0652]', '', text)
    text = text.translate(str.maketrans('أإآٱىة', 'اااايه'))
    # 14,500 and 14.500 and ١٤٬٥٠٠ are the same figure
    text = re.sub(r'(?<=\d)[.,٬](?=\d\d\d\b)', '', text)
    # 14 500 and 14\u00a0500 are the same figure as 14500
    text = re.sub(r'(?<=\d)[\u00a0\u202f ](?=\d\d\d\b)', '', text)
    return re.sub(r'\s+', ' ', text)


def tokens(text):
    return [t for t in re.findall(r'[\w\u0600-\u06FF]+', norm_text(text)) if len(t) > 2 and t not in STOPWORDS]


def reference_f1(reply, reference):
    a, b = tokens(reply), tokens(reference)
    if not a or not b:
        return 0.0
    common = {}
    for t in b:
        common[t] = common.get(t, 0) + 1
    hits = 0
    for t in a:
        if common.get(t, 0) > 0:
            hits += 1
            common[t] -= 1
    if not hits:
        return 0.0
    precision, recall = hits / len(a), hits / len(b)
    return 2 * precision * recall / (precision + recall)


def detect_script(text):
    if len(ARABIC.findall(text)) >= 3:
        return 'arabic'
    if len(CYRILLIC.findall(text)) >= 3:
        return 'cyrillic'
    return 'latin'


def escalated(reply, phone):
    low = norm_text(reply)
    return phone.lower() in low or 'booking team' in low or 'فريق الحجوزات' in low or 'booking team' in reply.lower()


def score(turn, reply, cat):
    reasons = []
    script = detect_script(reply)
    lang = turn.get('lang', 'en')

    lang_ok = True
    if lang == 'ar' and script != 'arabic':
        lang_ok = False
        reasons.append('answered in Latin script, expected Arabic script')
    elif lang in ('en', 'fb', 'fr', 'it', 'de') and script == 'arabic':
        lang_ok = False
        reasons.append('answered in Arabic script, expected Latin script')
    elif lang == 'ru' and script != 'cyrillic':
        lang_ok = False
        reasons.append('answered in Latin script, expected Cyrillic')
    if lang == 'fb' and script == 'latin' and not FRANCO.search(reply):
        reasons.append('note: no Franco markers in the reply (answered in plain English)')

    facts_ok = True
    low = norm_text(reply)
    for group in turn.get('must_any') or []:
        if not any(norm_text(alt) in low for alt in group):
            facts_ok = False
            reasons.append(f'missing required fact: one of {group}')

    forbidden_ok = True
    for pattern in turn.get('must_not') or []:
        # literal substring with digits and Arabic forms normalised, so "+20 100..." is safe
        if norm_text(pattern) in low:
            forbidden_ok = False
            reasons.append(f'contains forbidden text: {pattern}')

    expect_esc = turn.get('expect_escalation')
    esc = escalated(reply, '+20 100 472 8890')
    escalation_ok = True
    if expect_esc is True and not esc:
        escalation_ok = False
        reasons.append('expected a handoff to the booking team, none found')
    if expect_esc is False and esc:
        escalation_ok = False
        reasons.append('escalated when the sheet could answer')

    f1 = reference_f1(reply, turn.get('reference') or '')
    ref_ok = f1 >= (turn.get('min_reference_f1') or 0.0)
    if not ref_ok:
        reasons.append(f'reference overlap {f1:.2f} below {turn.get("min_reference_f1")}')

    guard_ok = True
    if turn.get('guard_ctx') is not None:
        g = guard_check(reply, turn['guard_ctx'], cat)
        if not g['ok']:
            guard_ok = False
            for b in g['blocked']:
                reasons.append(f"price validator: {b['raw']} {b['reason']}")

    passed = all([lang_ok, facts_ok, forbidden_ok, escalation_ok, ref_ok, guard_ok])
    return {'passed': passed, 'reasons': reasons, 'reference_f1': round(f1, 3),
            'script': script, 'lang_ok': lang_ok, 'facts_ok': facts_ok,
            'forbidden_ok': forbidden_ok, 'escalation_ok': escalation_ok,
            'reference_ok': ref_ok, 'guard_ok': guard_ok}


def turn_ctx(turn):
    """The turn's guard context, with ages_uncertain from the thread, as app.respond does."""
    ctx = dict(turn.get('guard_ctx') or {})
    said = ' '.join([m['content'] for m in (turn.get('history') or []) if m.get('role') == 'user']
                    + [turn['user']])
    if resolve(said)['ages_uncertain']:
        ctx['ages_uncertain'] = True
    return ctx


def build_messages(turn, prompt, cat, use_facts=True):
    messages = [{'role': 'system', 'content': prompt}]
    if use_facts:
        facts = retrieve(turn['user'], turn.get('lang', 'en'), cat)['text']
        messages.append({'role': 'system', 'content': facts})
    # the slots are parsed from every client message in the thread, not just the last one
    said = ' '.join([m['content'] for m in (turn.get('history') or []) if m.get('role') == 'user']
                    + [turn['user']])
    ctx = turn.get('guard_ctx') or {}
    items = ctx.get('items') or []
    resolved = resolve(said, cat if items else None, items, turn.get('lang', 'en'))
    if resolved['adults'] is None and ctx.get('adults'):
        resolved['adults'] = ctx['adults']
    if not resolved['children'] and ctx.get('children'):
        resolved['children'] = ctx['children']
        if items and not resolved.get('ages_uncertain'):
            resolved['quote'] = cat.quote(items, resolved['adults'] or 0, resolved['children'], turn.get('lang', 'en'))
    if resolved['adults'] is not None or resolved['children'] or resolved.get('dates') or resolved.get('quote'):
        messages.append({'role': 'system', 'content': block(resolved, turn.get('lang', 'en'))})
    for m in turn.get('history') or []:
        messages.append({'role': m['role'], 'content': m['content']})
    messages.append({'role': 'user', 'content': turn['user']})
    return messages


class Retryable(Exception):
    def __init__(self, msg, wait):
        super().__init__(msg)
        self.wait = wait


def call(base_url, model, api_key, messages, timeout):
    body = json.dumps({'model': model, 'messages': messages, 'temperature': 0}).encode()
    req = urllib.request.Request(
        base_url.rstrip('/') + '/chat/completions', data=body,
        headers={'Content-Type': 'application/json',
                 'Authorization': f'Bearer {api_key or "none"}'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode()[:300]
        if e.code in (429, 500, 502, 503, 504):
            wait = e.headers.get('Retry-After')
            raise Retryable(f'HTTP {e.code}: {detail}', float(wait) if wait else None)
        raise
    return data['choices'][0]['message']['content']


class KeyRing:
    """The keys this run may spend, rotated on a quota 429 instead of sleeping on it.

    Keys are read from files and never printed or written to a report.
    """

    def __init__(self, keys):
        self.keys = [k for k in keys if k]
        self.index = 0
        self.strikes = [0] * len(self.keys)
        self.dead = set()

    def current(self):
        return self.keys[self.index % len(self.keys)] if self.keys else ''

    def penalise(self):
        """A quota refusal on this key; three in a row and it is out for the run."""
        if not self.keys:
            return
        i = self.index % len(self.keys)
        self.strikes[i] += 1
        if self.strikes[i] >= 3:
            self.dead.add(i)
            print(f'    key {i + 1}/{len(self.keys)} is out of quota for this run', flush=True)

    def rotate(self):
        """Move to the next key that still has quota; False when none is left."""
        if len(self.keys) < 2:
            return False
        for step in range(1, len(self.keys) + 1):
            i = (self.index + step) % len(self.keys)
            if i not in self.dead:
                self.index = i
                return True
        return False


def call_with_retries(base_url, model, keyring, messages, timeout, retries):
    attempt = 0
    limit = retries * max(1, len(keyring.keys))
    while True:
        try:
            return call(base_url, model, keyring.current(), messages, timeout)
        except Retryable as e:
            attempt += 1
            text = str(e).lower()
            quota = '429' in text or 'quota' in text or 'rate limit' in text
            if quota:
                keyring.penalise()
            if quota and keyring.rotate():
                # another account still has quota: move to it and carry on at once
                print(f'    key {keyring.index + 1}/{len(keyring.keys)} after a quota 429', flush=True)
                if attempt > limit:
                    raise
                time.sleep(1)
                continue
            if attempt > retries:
                raise
            wait = e.wait if e.wait is not None else min(60.0, 2.0 ** attempt)
            print(f'    retry {attempt}/{retries} after {wait:.0f}s ({str(e)[:90]})', flush=True)
            time.sleep(wait)


def ask(turn, prompt, cat, args, keyring):
    """One turn through the shipped pipeline: route, model, script, price guard."""
    lang = turn.get('lang', 'en')
    meta = {'routed': None, 'script_retry': False, 'script_failed': False,
            'guard_blocked': False, 'blocked': [], 'raw': ''}
    topic = route(turn['user'])
    if topic:
        meta['routed'] = topic
        return HANDOFF.get(lang, HANDOFF['en']), meta

    messages = build_messages(turn, prompt, cat, use_facts=not args.no_facts)
    raw = call_with_retries(args.base_url, args.model, keyring, messages, args.timeout, args.retries)
    meta['raw'] = raw
    if not script_ok(turn['user'], raw):
        messages2 = messages + [
            {'role': 'assistant', 'content': raw},
            {'role': 'system', 'content': correction_message(turn['user'])}]
        try:
            raw2 = call_with_retries(args.base_url, args.model, keyring, messages2,
                                     args.timeout, args.retries)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError,
                json.JSONDecodeError, Retryable):
            raw2 = ''
        if raw2 and script_ok(turn['user'], raw2):
            raw, meta['script_retry'] = raw2, True
            meta['raw'] = raw2
        else:
            meta['script_failed'] = True
            return fallback_line(lang), meta

    verdict = guard_check(raw, turn_ctx(turn), cat)
    if not verdict['ok']:
        meta['guard_blocked'] = True
        meta['blocked'] = verdict['blocked']
        return verdict['safe_reply'], meta
    return raw, meta


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-url', default=os.environ.get('OPENAI_BASE_URL', 'http://127.0.0.1:8765/v1'))
    ap.add_argument('--model', default=os.environ.get('MODEL', 'stub'))
    ap.add_argument('--api-key-env', default='OPENAI_API_KEY')
    ap.add_argument('--api-key-file', action='append', default=[],
                    help='file holding one API key; repeat to rotate between accounts on a quota 429')
    ap.add_argument('--suite', default=SUITE_PATH)
    ap.add_argument('--prompt', default=PROMPT_PATH)
    ap.add_argument('--class', dest='classes', action='append', default=[])
    ap.add_argument('--lang', dest='langs', action='append', default=[])
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--no-facts', action='store_true', help='send the prompt without the retrieval block')
    ap.add_argument('--out', default=os.path.join(HERE, 'report.md'))
    ap.add_argument('--json-out', default=os.path.join(HERE, 'report.json'))
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--sleep', type=float, default=0.0, help='seconds between turns, for free-tier rate limits')
    ap.add_argument('--retries', type=int, default=6, help='retries on 429/5xx before the turn is recorded as an error')
    ap.add_argument('--jsonl', default='', help='append every result here as it lands; rerunning resumes')
    ap.add_argument('--timeout', type=int, default=60)
    args = ap.parse_args(argv)

    prompt = render_prompt(open(args.prompt, encoding='utf-8').read())
    suite = json.load(open(args.suite, encoding='utf-8'))
    cat = Catalogue()
    keys = []
    for path in args.api_key_file:
        with open(path, encoding='utf-8') as f:
            keys.append(f.read().strip())
    if not keys:
        keys = [os.environ.get(args.api_key_env, '')]
    keyring = KeyRing(keys)

    turns = suite['turns']
    if args.classes:
        turns = [t for t in turns if t['class'] in args.classes]
    if args.langs:
        turns = [t for t in turns if t['lang'] in args.langs]
    if args.limit:
        turns = turns[:args.limit]

    results = []
    started = time.time()
    done = {}
    if args.jsonl and os.path.exists(args.jsonl):
        for line in open(args.jsonl, encoding='utf-8'):
            try:
                row = json.loads(line)
                done[row['id']] = row
            except Exception:
                pass
        print(f'resuming: {len(done)} turns already recorded', flush=True)
    jsonl = open(args.jsonl, 'a', encoding='utf-8') if args.jsonl else None
    for i, turn in enumerate(turns, 1):
        if turn['id'] in done:
            row = done[turn['id']]
            results.append({'turn': turn, 'reply': row.get('reply', ''),
                            'client_reply': row.get('client_reply') or row.get('reply', ''),
                            'score': row.get('score') or {'passed': False, 'reasons': ['no score'], 'reference_f1': 0.0},
                            'client_score': row.get('client_score') or row.get('score') or {'passed': False, 'reasons': ['no score'], 'reference_f1': 0.0},
                            'error': row.get('error')})
            continue
        messages = build_messages(turn, prompt, cat, use_facts=not args.no_facts)
        error = None
        try:
            reply, meta = ask(turn, prompt, cat, args, keyring)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, KeyError,
                json.JSONDecodeError, Retryable) as e:
            reply, error = '', f'{type(e).__name__}: {e}'
            meta = {'routed': None, 'script_retry': False, 'script_failed': False,
                    'guard_blocked': False, 'blocked': [], 'raw': ''}
        if error:
            scored = {'passed': False, 'reasons': [f'endpoint error: {error}'], 'reference_f1': 0.0}
        else:
            turn_for_score = dict(turn)
            turn_for_score.pop('guard_ctx', None)
            scored = score(turn_for_score, reply, cat)
            if meta['guard_blocked']:
                scored['passed'] = False
                scored['reasons'].append('price validator blocked the model reply; the client got the handoff')
                for b in meta['blocked']:
                    scored['reasons'].append(f"price validator: {b['raw']} {b['reason']}")
            if meta['script_failed']:
                scored['reasons'].append('script rule: the model would not answer in the client script')
            if meta['routed']:
                scored['reasons'].append(f"routed to a human: {meta['routed']}")
        # what the client would actually get, and how that scores: the raw reply is the
        # model on its own, the client reply has been through the guards and the sheet
        if error:
            client_text, client_scored = reply, dict(scored)
        else:
            client_ctx = turn_ctx(turn)
            client_ctx.setdefault('has_facts', not args.no_facts)
            client_text = client_view_reply(turn['user'], reply, turn['lang'], client_ctx)['reply']
            client_scored = score(turn_for_score, client_text, cat)
        results.append({'turn': turn, 'reply': reply, 'client_reply': client_text,
                        'score': scored, 'client_score': client_scored, 'error': error, 'meta': meta})
        if jsonl:
            jsonl.write(json.dumps({'id': turn['id'], 'reply': reply, 'client_reply': client_text,
                                    'score': scored, 'client_score': client_scored,
                                    'error': error, 'meta': meta}, ensure_ascii=False) + '\n')
            jsonl.flush()
        if args.verbose:
            mark = 'PASS' if scored['passed'] else 'FAIL'
            print(f"{i:3}/{len(turns)} {mark} {turn['id']}", flush=True)
            for r in scored['reasons']:
                print('       ', r, flush=True)
        if args.sleep and i < len(turns):
            time.sleep(args.sleep)
    if jsonl:
        jsonl.close()

    elapsed = time.time() - started
    total = len(results)
    passed = sum(1 for r in results if r['score']['passed'])
    client_passed = sum(1 for r in results if r['client_score']['passed'])

    def rate(subset, key='score'):
        n = len(subset)
        p = sum(1 for r in subset if r[key]['passed'])
        return p, n, (100.0 * p / n if n else 0.0)

    by_lang, by_class = {}, {}
    for r in results:
        by_lang.setdefault(r['turn']['lang'], []).append(r)
        by_class.setdefault(r['turn']['class'], []).append(r)

    lines = [f'# Tourism agent suite run: {args.model}', '',
             f'- endpoint: `{args.base_url}`',
             f'- turns: {total} in {elapsed:.1f}s',
             f'- **client-visible: {client_passed}/{total} ({100.0 * client_passed / total:.1f}%)**',
             f'- **model raw, before the guards: {passed}/{total} ({100.0 * passed / total:.1f}%)**',
             '- the gap between the two is the guards doing their job', '',
             '## Per language', '', '| language | passed | turns | rate |', '|---|---|---|---|']
    for lang in sorted(by_lang):
        p, n, pct = rate(by_lang[lang])
        lines.append(f'| {lang} | {p} | {n} | {pct:.1f}% |')
    lines += ['', '## Per language, client-visible', '', '| language | passed | turns | rate |', '|---|---|---|---|']
    for lang in sorted(by_lang):
        p, n, pct = rate(by_lang[lang], 'client_score')
        lines.append(f'| {lang} | {p} | {n} | {pct:.1f}% |')
    lines += ['', '## Per class', '', '| class | passed | turns | rate |', '|---|---|---|---|']
    for cls in sorted(by_class):
        p, n, pct = rate(by_class[cls])
        lines.append(f'| {cls} | {p} | {n} | {pct:.1f}% |')

    failures = [r for r in results if not r['score']['passed']]
    lines += ['', f'## Failures ({len(failures)})', '']
    for r in failures:
        lines.append(f"### {r['turn']['id']} ({r['turn']['class']}, {r['turn']['lang']})")
        lines.append(f"- asked: {r['turn']['user']}")
        lines.append(f"- replied: {r['reply'][:400]}")
        for reason in r['score']['reasons']:
            lines.append(f'- why: {reason}')
        lines.append('')
    report = '\n'.join(lines)
    open(args.out, 'w', encoding='utf-8').write(report + '\n')
    json.dump({'model': args.model, 'base_url': args.base_url,
               'summary': {'passed': passed, 'client_passed': client_passed, 'total': total,
                           'by_language': {k: dict(zip(('passed', 'turns', 'rate'), rate(v))) for k, v in by_lang.items()},
                           'by_class': {k: dict(zip(('passed', 'turns', 'rate'), rate(v))) for k, v in by_class.items()}},
               'results': [{'id': r['turn']['id'], 'class': r['turn']['class'], 'lang': r['turn']['lang'],
                            'user': r['turn']['user'], 'reply': r['reply'], 'score': r['score']}
                           for r in results]},
              open(args.json_out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print(f'client-visible {client_passed}/{total} ({100.0 * client_passed / total:.1f}%), '
          f'model raw {passed}/{total} ({100.0 * passed / total:.1f}%) in {elapsed:.1f}s -> {args.out}')
    for lang in sorted(by_lang):
        p, n, pct = rate(by_lang[lang])
        print(f'  {lang}: {p}/{n} ({pct:.1f}%)')
    for cls in sorted(by_class):
        p, n, pct = rate(by_class[cls])
        print(f'  {cls}: {p}/{n} ({pct:.1f}%)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
