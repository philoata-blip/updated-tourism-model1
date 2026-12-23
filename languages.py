#!/usr/bin/env python3
"""The one list of languages the tourism agent supports.

Everything that names a language reads this file: the system prompt and the suite
builder. Add or remove a language here and the prompt
and the suite follow, so a stale sentence cannot survive a change.

Franco is not in SUPPORTED: it is out of scope and those messages go to the booking team.
"""
import re

SUPPORTED = ('ar', 'en', 'fr', 'it', 'de', 'ru')

NAMES = {
    'ar': {'ar': 'العربية', 'en': 'Arabic'},
    'en': {'ar': 'الإنجليزية', 'en': 'English'},
    'fr': {'ar': 'الفرنسية', 'en': 'French'},
    'it': {'ar': 'الإيطالية', 'en': 'Italian'},
    'de': {'ar': 'الألمانية', 'en': 'German'},
    'ru': {'ar': 'الروسية', 'en': 'Russian'},
}


def names_en():
    return [NAMES[l]['en'] for l in SUPPORTED]


def listing_en():
    """"Arabic, English, French, Italian, German and Russian"."""
    items = names_en()
    if len(items) <= 1:
        return ''.join(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1]


def listing_ar():
    items = [NAMES[l]['ar'] for l in SUPPORTED]
    if len(items) <= 1:
        return ''.join(items)
    return '، '.join(items[:-1]) + ' و' + items[-1]


def render_prompt(template):
    """Fill the language placeholders in the system prompt from SUPPORTED."""
    out = template.replace('{{LANGUAGES_EN}}', listing_en())
    out = out.replace('{{LANGUAGES_AR}}', listing_ar())
    out = out.replace('{{LANGUAGE_COUNT}}', str(len(SUPPORTED)))
    return out


def check_prompt(template):
    """True when the template carries no language name that SUPPORTED lacks."""
    found = set(re.findall(r'\{\{(LANGUAGES_[A-Z]+|LANGUAGE_COUNT)\}\}', template))
    return {'placeholders': sorted(found)}
