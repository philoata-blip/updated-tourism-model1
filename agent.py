#!/usr/bin/env python3
"""Reference runtime: the prompt, the facts block, the model call, the price guard.

This is the loop a real deployment runs per message. Nothing here needs a key
until you pass a base URL that does.

    OPENAI_API_KEY=sk-... python3 agent.py --message "بكام جولة الأهرامات؟" --lang ar \
        --base-url https://api.openai.com/v1 --model gpt-4o-mini

    python3 agent.py --message "hi" --base-url http://127.0.0.1:8765/v1 --model stub
"""
import argparse
import json
import os
import sys

from harness import PROMPT_PATH, call
from languages import render_prompt
from price_guard import check as guard_check
from pricing import Catalogue
from retrieve import retrieve


def reply_to(message, lang='en', history=None, base_url='', model='', api_key='',
             prompt_path=PROMPT_PATH, cat=None, show_facts=False):
    cat = cat or Catalogue()
    prompt = render_prompt(open(prompt_path, encoding='utf-8').read())
    facts = retrieve(message, lang, cat)['text']
    messages = [{'role': 'system', 'content': prompt},
                {'role': 'system', 'content': facts}]
    messages += history or []
    messages.append({'role': 'user', 'content': message})
    raw = call(base_url, model, api_key, messages, 60)
    verdict = guard_check(raw, {'lang': lang, 'has_facts': True}, cat)
    return {'reply': raw, 'sent': raw if verdict['ok'] else verdict['safe_reply'],
            'blocked': not verdict['ok'], 'verdict': verdict,
            'facts': facts if show_facts else None}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--message', required=True)
    ap.add_argument('--lang', default='en')
    ap.add_argument('--base-url', default=os.environ.get('OPENAI_BASE_URL', 'http://127.0.0.1:8765/v1'))
    ap.add_argument('--model', default=os.environ.get('MODEL', 'stub'))
    ap.add_argument('--api-key-env', default='OPENAI_API_KEY')
    ap.add_argument('--history-file')
    ap.add_argument('--show-facts', action='store_true')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)

    history = json.load(open(args.history_file, encoding='utf-8')) if args.history_file else []
    out = reply_to(args.message, args.lang, history, args.base_url, args.model,
                   os.environ.get(args.api_key_env, ''), show_facts=args.show_facts)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    if out['facts']:
        print('--- FACTS sent to the model ---')
        print(out['facts'])
        print('--- model reply ---')
    print(out['reply'])
    if out['blocked']:
        print('\n[blocked by the price validator; this is what the client gets]')
        print(out['sent'])
        for b in out['verdict']['blocked']:
            print(f"  {b['raw']}: {b['reason']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
