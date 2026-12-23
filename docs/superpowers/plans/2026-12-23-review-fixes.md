# Code-Review Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the 10 `/code-review` findings so the Nile Compass agent starts, prices every child correctly, and survives concurrent and scripted traffic.

**Architecture:** Each fix stays at the narrowest layer: `pricing.py` (child money), `slots.py` (party parsing), `app.py` (startup paths, upstream retry, rate limit, locking), and `client_view.py` (reply text). New regression tests go in one stdlib `unittest` file per layer under `tests/`. The existing `verify_*.py` scripts stay the wider regression gate.

**Tech Stack:** Python 3, Flask >= 3.0, stdlib `unittest` (pytest is not installed; add no dependencies).

**Spec:** The 10 findings of the `/code-review` run on 2026-12-23, restated in "Source findings" below. The catalogue `child_rule` strings (`catalogue.json`) are the pricing authority.

## Global Constraints

- Standard library only, plus Flask. No new entries in `requirements.txt`.
- The catalogue is the only source of money. No fix may invent a figure.
- Child rules: `child_factor 0.5` = "under 12 half price"; `child_factor 0` = "under 6 free" (6 and over pay the full unit price); `child_factor null` = full price. A child aged 12 or over always pays full.
- Six languages: ar, en, fr, it, de, ru. Any new client-facing copy exists in all six.
- Work on branch `dev`. One commit per task.
- Run all tests from the repo root: `python3 -m unittest discover -s tests -v`.

## Source findings

1. `pricing.py:75`: "under 6 free" items charge 0 for children aged 6 to 11 and for unknown ages.
2. `app.py:28`: the startup paths expect `tourism-model/` and `facts/`, but the repo is flat, so startup raises `FileNotFoundError`.
3. `slots.py:130`: when fewer ages are given than the child count, the missing children are dropped from the price.
4. `slots.py:41`: `CHILD`/`NUM`/`ADULT` have no word boundaries, so "two kinds" reads as 2 children.
5. `app.py:176`: a `Retry-After` header in HTTP-date form raises `ValueError`, which becomes a 500.
6. `app.py:497`: the rate limit is keyed only on the session cookie, so a cookieless script bypasses it.
7. `slots.py:117`: an age range is discarded, so children 12 or older in the range are undercharged.
8. `app.py:584`: with `threaded=True`, `SESSIONS`, `SESSION_ORDER`, `RATE` and the per-session state have no lock.
9. `client_view.py:668`: `party_echo` names only the first child and drops age 0.
10. `client_view.py:847`: the `'hotel pickup' in reasons` branch is dead code, because no guard emits that reason.

## Review Focus

1. A mixed party on an "under 6 free" item (ages 3 and 8 on `nilecruise`) must charge 0 + 650. Test in Task 2.
2. A German count with no age ("zwei Erwachsene und ein Kind") must still read as 1 child after the boundary fix. Test in Task 3.
3. "one kind of tour" in English must not read as a child. Test in Task 3.
4. Two simultaneous requests on one session must leave the history in user/assistant order, never interleaved. Test in Task 5.
5. The validation runner (`run_validation.py`) sends every turn from 127.0.0.1 with a fresh cookie, so the per-IP limit must stay overridable by env var, or a validation run gets 429s. Test in Task 5.

---

### Task 1: Repo layout matches the code (finding 2)

**Files:**
- Move: `catalogue.json` → `facts/catalogue.json`, `answer-sheet.json` → `facts/answer-sheet.json` (`git mv`)
- Modify: `app.py:28` (default `CORE` becomes `HERE`)
- Test: `tests/test_layout.py`

**Interfaces:**
- Produces: `facts/catalogue.json` and `facts/answer-sheet.json` at the repo root, and `import app` works with no env vars. Every later task relies on this.

- [ ] **Step 1: Write the failing test** `tests/test_layout.py`

```python
import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

class LayoutTest(unittest.TestCase):
    def test_catalogue_loads_with_default_path(self):
        from pricing import Catalogue
        self.assertIn('giza', Catalogue().items)

    def test_app_imports_without_core_dir(self):
        os.environ.pop('CORE_DIR', None)
        import app
        self.assertTrue(app.PROMPT)
```

- [ ] **Step 2: Run it.** `python3 -m unittest tests.test_layout -v`. Expected: FAIL with `FileNotFoundError ... facts/catalogue.json`.
- [ ] **Step 3: Implement.** `mkdir facts && git mv catalogue.json answer-sheet.json facts/`. In `app.py:28`, set `CORE = os.environ.get('CORE_DIR') or HERE`.
- [ ] **Step 4: Run it.** `python3 -m unittest tests.test_layout -v`. Expected: PASS.
- [ ] **Step 5: Baseline the old suites.** Run `python3 verify_validator.py; python3 verify_guards.py; python3 verify_client.py; python3 verify_booking.py`. Record each PASS/FAIL count in the commit message. Later tasks must not raise any FAIL count, except for the cases each task names as intentional.
- [ ] **Step 6: Commit.** `git add -A facts app.py tests && git commit -m "fix: load facts/ and prompt from repo root"`

### Task 2: "Under 6 free" pricing (finding 1)

**Files:**
- Modify: `pricing.py:69-79` (the per-age loop in `Catalogue.quote`)
- Test: `tests/test_pricing.py`

**Interfaces:**
- Consumes: Task 1 layout.
- Produces: `Catalogue.quote(item_ids, adults, children, lang)` keeps its signature and return shape. Only `child_units` and `amount` change, and only for `child_factor == 0` items.

- [ ] **Step 1: Write the failing tests** `tests/test_pricing.py`. Each case calls `Catalogue().quote(...)` and asserts on `['lines'][0]['amount']`:
  - `test_under6_free_older_children_pay_full`: `quote(['nilecruise'], 2, [8, 10])` → `2600`
  - `test_under6_free_mixed`: `quote(['nilecruise'], 2, [3, 8])` → `1950`
  - `test_under6_free_infant`: `quote(['nilecruise'], 2, [0])` → `1300`
  - `test_under6_free_unknown_age_pays_full`: `quote(['nilecruise'], 2, 2)` → `2600`
  - `test_half_price_unchanged`: `quote(['giza'], 2, [5, 10])` → `1350`, and `quote(['giza'], 2, [12])` → `1350`
  - `test_no_discount_unchanged`: `quote(['balloon'], 1, [5])` → `2400`
- [ ] **Step 2: Run them.** `python3 -m unittest tests.test_pricing -v`. Expected: `older_children`, `mixed` and `unknown_age` FAIL; the other 3 PASS.
- [ ] **Step 3: Implement.** In the loop: when `factor == 0`, a child adds `0.0` if `age is not None and age < 6`, else `1.0`. All other factors keep the current logic.
- [ ] **Step 4: Run them.** `python3 -m unittest tests.test_pricing -v`. Expected: PASS. Then rerun the 4 `verify_*.py` scripts and compare against the Task 1 baseline.
- [ ] **Step 5: Commit.** `git commit -am "fix: under-6-free items charge full from age 6 and for unknown ages"` (add the test file).

### Task 3: Party parser counts only real children (findings 3, 4, 7)

**Files:**
- Modify: `slots.py:39-46` (`NUM`, `CHILD`, `ADULT`), `slots.py:113-131` (range and ages branches), `slots.py:174-185` (`CHILD_W`), `slots.py:251-263` (`resolve`)
- Test: `tests/test_slots.py`

**Interfaces:**
- Consumes: Task 2 pricing (unknown age on an under-6-free item = full).
- Produces: `parse_party(message) -> (adults, ages, notes)`, unchanged shape. `resolve(...)` adds the key `'ages_uncertain': bool`, and leaves out `'quote'` when that key is True.

- [ ] **Step 1: Write the failing tests** `tests/test_slots.py`:
  - `test_missing_ages_padded`: `parse_party('2 adults and 3 kids aged 5 and 10')[1] == [5, 10, None]`
  - `test_kinds_is_not_children`: `parse_party('I want two kinds of tours')[1] == []`
  - `test_one_kind_is_not_child`: `parse_party('2 adults, one kind of tour')[1] == []`
  - `test_kidding_is_not_child`: `parse_party('2 adults, just kidding')[1] == []`
  - `test_german_one_child_still_read`: `parse_party('zwei Erwachsene und ein Kind')` → adults `2`, ages `[None]`
  - `test_german_kinder_still_read`: `parse_party('2 Erwachsene und 2 Kinder')[1] == [None, None]`
  - `test_range_under_12_quotes`: `resolve('2 adults and 3 children between 2 and 8', cat, ['giza'])` has `ages_uncertain False` and a `'quote'`
  - `test_range_reaching_12_not_quoted`: `resolve('2 adults and five children between 2 and 14', cat, ['giza'])` has `ages_uncertain True`, no `'quote'`, and a note containing `ask for each child's age`
  - `test_existing_cases_kept`: `parse_party('2 welad 3andohom 5 w 10 sanawat')[1] == [5, 10]`, and `parse_party('17 people, five of them children')` → adults `12`, 5 ages
- [ ] **Step 2: Run them.** `python3 -m unittest tests.test_slots -v`. Expected: the pad, kinds, kidding and range tests FAIL.
- [ ] **Step 3: Implement.**
  - `NUM`: digits as `\d{1,2}(?!\d)` with lookbehind `(?<!\d)`. Number words wrapped in `(?<!\w)…(?!\w)`.
  - `CHILD` and `ADULT`: wrap the alternation in `(?<!\w)(?:…)(?!\w)`. Remove `kind` and `kindes` from `CHILD`. Add one German-only count rule in the "count only" step: `(?<!\w)(ein|eine|einem|einen|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn)\s+kind(?:es)?(?!\w)` → that many `None` ages.
  - `CHILD_W`: same `(?<!\w)…(?!\w)` wrap.
  - Ages branch: `ages = found[:n] + [None] * (n - len(found))` when `n` exceeds the number of ages found.
  - Range branch: if `hi >= 12`, append the note `f'{n} children aged {lo}-{hi}; the range reaches 12, so ask for each child\'s age before stating a total'`. `resolve` sets `ages_uncertain` when that note is present, and skips `cat.quote`.
- [ ] **Step 4: Run them.** `python3 -m unittest tests.test_slots -v`. Expected: PASS. Rerun the 4 `verify_*.py` scripts and compare against the baseline.
- [ ] **Step 5: Commit.** `git commit -am "fix: party parser word boundaries, padded ages, uncertain age ranges"`

### Task 4: Retry-After parsing (finding 5)

**Files:**
- Modify: `app.py:172-177` (inside `call_model`)
- Test: `tests/test_app_upstream.py`

**Interfaces:**
- Produces: `retry_wait(header: str | None, attempt: int) -> float` in `app.py`: the seconds to sleep, always in `[0, 20]`.

- [ ] **Step 1: Write the failing tests:**
  - `retry_wait('3', 1) == 3.0`
  - `retry_wait('Wed, 21 Oct 2026 07:28:00 GMT', 2) == 6.0` (falls back to the backoff `3.0 * attempt`)
  - `retry_wait('9999', 1) == 20.0`
  - `retry_wait(None, 1) == 3.0`
  - `retry_wait('-5', 1) == 0.0`
- [ ] **Step 2: Run them.** `python3 -m unittest tests.test_app_upstream -v`. Expected: FAIL with `AttributeError: retry_wait`.
- [ ] **Step 3: Implement** `retry_wait`: `float()` inside a try/except on `TypeError` and `ValueError`. Fallback `3.0 * attempt`. Clamp to `[0, 20]`. `call_model` calls `time.sleep(retry_wait(e.headers.get('Retry-After'), attempt))`.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit.** `git commit -am "fix: tolerate HTTP-date Retry-After and clamp the wait"`

### Task 5: Rate limit per IP, and thread-safe sessions (findings 6, 8)

**Files:**
- Modify: `app.py:113-122` (limits and locks), `app.py:487-512` (`state_for`, `rate_limited`), `app.py:526-545` (`chat`, `reset`)
- Test: `tests/test_app_sessions.py`

**Interfaces:**
- Consumes: `app.respond(state, message)`, unchanged.
- Produces: `rate_limited(key: str, limit: int) -> bool`, which now takes the bucket key and its limit. Constants `RATE_MAX_PER_IP = int(os.environ.get('RATE_MAX_PER_IP', '60'))` and `RATE_MAX_GLOBAL = int(os.environ.get('RATE_MAX_GLOBAL', '300'))`. Each session state gains `'lock': threading.Lock()`. A module-level `STORE_LOCK = threading.Lock()` guards `SESSIONS`, `SESSION_ORDER` and `RATE`.

- [ ] **Step 1: Write the failing tests.** Use `app.app.test_client()`, and monkeypatch `app.respond` with a stub that sleeps 0.05 s and appends to the history:
  - `test_cookieless_script_is_limited`: set `RATE_MAX_PER_IP = 5`. Send 6 POSTs to `/api/chat`, each with a fresh client (no cookie). The 6th returns `429`.
  - `test_limited_request_creates_no_session`: after the 429, `len(app.SESSIONS)` is unchanged by the rejected call.
  - `test_same_session_turns_serialized`: 2 threads post on one client (shared cookie). History roles read exactly `['user','assistant','user','assistant']`.
  - `test_per_ip_limit_env_override`: with `RATE_MAX_PER_IP=1000` in env, reload `app`, and 70 cookieless posts all return 200.
- [ ] **Step 2: Run them.** `python3 -m unittest tests.test_app_sessions -v`. Expected: the first 3 FAIL.
- [ ] **Step 3: Implement.** In `chat()`, check limits in this order before touching any session: `rate_limited('global', RATE_MAX_GLOBAL)`, then `rate_limited('ip:' + request.remote_addr, RATE_MAX_PER_IP)`, then `rate_limited('sid:' + sid, RATE_MAX_MESSAGES)`. Only after these 3 pass, set `session['sid']` and call `state_for`. `rate_limited` and `state_for` run under `STORE_LOCK`. Hold `state['lock']` around `respond(state, message)`. `reset()` pops under `STORE_LOCK`.
- [ ] **Step 4: Run them.** Expected: PASS. Rerun `python3 verify_booking.py` and compare against the baseline.
- [ ] **Step 5: Commit.** `git commit -am "fix: per-IP and global rate limits, locks on session state"`

### Task 6: Reply text fixes (findings 9, 10)

**Files:**
- Modify: `client_view.py:655-680` (`party_echo`), `client_view.py:837` (regex), `client_view.py:847-860` (dead branch)
- Test: `tests/test_client_view.py`

**Interfaces:**
- Produces: `party_echo(message, reply, ctx, lang) -> str`, same signature.

- [ ] **Step 1: Write the failing tests.** Call `party_echo('how much is the total for 2 adults and 2 kids?', 'The total is 1800 EGP.', ctx, 'en')`:
  - `ctx = {'adults': 2, 'children': [5, 9]}` → ends with `for 2 adults and 2 children aged 5 and 9.`
  - `ctx = {'adults': 2, 'children': [0]}` → ends with `for 2 adults and a 0-year-old.`
  - `ctx = {'adults': 2, 'children': [None, None]}` → ends with `for 2 adults and 2 children.`
  - `ctx = {'adults': 2, 'children': [7]}` → ends with `for 2 adults and a 7-year-old.` (existing copy kept)
  - Also run a 2-child case for each of `ar fr it de ru`. Assert that the tail contains `2` and both ages.
- [ ] **Step 2: Run them.** `python3 -m unittest tests.test_client_view -v`. Expected: the multi-child and age-0 cases FAIL.
- [ ] **Step 3: Implement.** Filter children with `a is not None`. With 1 child of known age, keep the existing tails. Otherwise use the plural tails below. `{ages}` joins with `, ` and the language's "and" before the last age. When any age is unknown, drop the `aged …` part.
  - en: `for {a} adults and {n} children aged {ages}.`
  - ar: `لـ {a} كبار و{n} أطفال أعمارهم {ages} سنين.`
  - fr: `pour {a} adultes et {n} enfants de {ages} ans.`
  - it: `per {a} adulti e {n} bambini di {ages} anni.`
  - de: `für {a} Erwachsene und {n} Kinder im Alter von {ages} Jahren.`
  - ru: `для {a} взрослых и {n} детей ({ages} лет).`

  Delete the `elif 'hotel pickup' in reasons:` branch, and the `hotel pickup|` token in the line 837 regex.
- [ ] **Step 4: Run them.** Expected: PASS. Rerun `python3 verify_client.py` and compare against the baseline.
- [ ] **Step 5: Commit.** `git commit -am "fix: party echo names every child; drop dead hotel-pickup branch"`

### Task 7: Final gate

- [ ] **Step 1:** Run `python3 -m unittest discover -s tests -v`. Expected: all PASS.
- [ ] **Step 2:** Run the 4 `verify_*.py` scripts. Expected: no FAIL count above the Task 1 baseline, except for cases a task named as intentional (record them).
- [ ] **Step 3:** Run `python3 app.py` with no key, and check that `GET /` returns 200. Then stop the server.
- [ ] **Step 4:** Update the README file table if it still mentions `tourism-model/`, then commit.
