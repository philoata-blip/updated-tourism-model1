# Nile Compass tourism agent: the model-ready core

Everything needed to run the tourism agent on a language model, without a key and
without spending anything. The catalogue stays the only source of prices, and the
answer sheet stays the regression suite.

## The suite is 239 turns in six languages (14 Dec 2026)

The answer sheet now exists in French, Italian, German and Russian, translated from the
English sheet with the same facts and the same numbers, and the item names still come
from the catalogue's own translations. `add_translations.py` holds the translations and
their keyword lists; `questions_extra_langs.py` holds the 116 questions.

239 turns: 174 answer-sheet (29 topics x 6 languages), 48 price, 6 guard, 5 dead-area,
4 failure-class, 2 booking. Arabic 45, English 46, and 37 each in fr/it/de/ru.

## Franco is out of scope (18 Dec 2026)

Philo dropped Franco as a supported input language. There is no transliteration layer and no
Franco dictionary in the app: a message caught by `is_franco()` in `guards.py` gets the same
booking-team line as any other out-of-scope request, in Arabic script. The prompt does not list
it, and the validation suite carries no Franco turns, because a Franco question has no correct
catalogue answer to score.

## What is in here

| file | what it does |
|---|---|
| `system-prompt.md` | the prompt: company facts, booking and invoice rules, the twelve guards, the escalation rule, the language rule. About 1,800 tokens. |
| `facts/catalogue.json` | the catalogue as data: 47 activities and 7 add-ons, prices, durations, names in seven languages, includes, child rule per item, fee rule, company facts, policies. |
| `facts/answer-sheet.json` | the 29-entry answer sheet in Arabic, English and Franco, with the keyword list each entry matches on. |
| `retrieve.py` | turns one client message into the FACTS block for that turn: the matching catalogue rows plus the matching sheet answer. This is what keeps the prompt small. |
| `pricing.py` | the invoice arithmetic: per-item child factor, subtotal, `max(100, 5%)` service fee, total. |
| `price_guard.py` | the validator that runs on the model's reply before it is sent. |
| `agent.py` | the reference loop: prompt + FACTS + endpoint + guard, one message in, one guarded reply out. |
| `harness.py` | runs `suite.json` against any OpenAI-compatible endpoint and scores it. |
| `build_suite.py` | builds `suite.json` from the answer sheet, the catalogue and the failure classes. |
| `suite.json` | 141 fixed turns: 87 answer-sheet, 36 price, 6 guard, 5 failure-class, 5 dead-area, 2 booking. |
| `stub_server.py` | an OpenAI-compatible endpoint that answers from the suite, so the harness can be proven with no key. |
| `verify_validator.py` | proves the validator blocks fabricated prices and passes real ones. |
| `run_selftest.sh` | runs both proofs and writes the reports. |
| `report-stub.md` / `report-stub.json` | the last harness run against the stub endpoint. |


## The basket: what an invoice may contain (15 Dec 2026)

The live demo invoiced three activities the client never chose. Two causes, both in
`app.py`, both fixed there:

- **the item named was dropped.** `pick_items` matched catalogue keys and loose name
  words; "الباخرة" was neither a key of the five-day cruise nor a word of its Arabic
  name, so the cruise never entered the turn and the model answered from nothing.
  The cruise now carries `باخرة / بواخر / سفينة / باخرة النيل / cruise ship`, and the
  basket matcher (`named_items`) reads **keys only**, so a city inside a tour name
  ("عايز احجز في الأقصر") is never a choice.
- **the basket filled itself.** Every item named in *any* message, including a price
  question, was added to `state['items']` and kept; the first turn that carried a party
  size invoiced all of it. `update_basket` now has three rules: an item named inside a
  question never enters the basket; a booking turn that names an item starts the basket
  from that item; an add-on ("كمان", "also") appends. The invoice is built from the
  basket and from nothing else.

Two smaller things came with it:

- `invoice.py` writes the invoice from the order the catalogue computed. When the model's
  own wording carries a figure that is not the order's, the client gets this text instead
  of a handoff in the middle of a booking.
- one question at a time: a reply that asks for more than one detail (a numbered list
  under "please send me") is rewritten once, then cut to one ask. A rewrite that drops
  the prices is rejected and the original is trimmed instead.

| file | what it does |
|---|---|
| `invoice.py` | the invoice text from the order, in the client's language, no model involved. |
| `verify_booking.py` | the multi-turn regression suite for the basket: named item, later add-on, bare party size, enquiries, one question at a time. |

## Deterministic slots and the two guards (added after the first model runs)

| file | what it does |
|---|---|
| `slots.py` | parses the party, the children and their ages, the dates and the total **in code**, and hands the model a RESOLVED SLOTS block beside FACTS. The model never computes a total; the guard checks its sentence against the computed number. |
| `add_translations.py` | the fr/it/de/ru answer sheet, translated from English, plus their keyword lists. |
| `questions_extra_langs.py` | the 116 questions the four added languages are scored on. |
| `languages.py` | the one list of supported languages. The prompt's language sentence, the Franco handoff line and the suite builder all read it, so adding or removing a language cannot leave a stale sentence behind. |
| `guards.py` | the routing list (booking reference, date availability, visa, a complaint about a past service go straight to a human before the model is asked) and the script rule (a Franco message gets a Franco reply: one correction pass, then a handoff line in the right script). |
| `verify_guards.py` | 39 checks: the routing table over all 141 turns (4 route, no over-escalation on the routine date change or the price complaint), the total and fee rule, the two false blocks that a real model produced, and the script rule. |
| `rescore_guards.py` | replays recorded model output through the current guards with no new model calls, so a throttled run still produces a number. Labelled as a replay in its report. |

Party arithmetic is locked down in `verify_guards.py` with exact figures: "17 of us including
5 kids" is 12 adults and 5 children, 6,525 subtotal, 326 fee, 6,851 total, and the guard blocks
any reply that states a party the invoice was not built for. "17 people, five of the children
are between 2 and 14" is still 12 adults and 5 children, but a range that reaches 12 gives no
quote: the agent asks for each child's age first, and no total or invoice is shown until then.

Run `python3 verify_guards.py` and `python3 verify_validator.py` before trusting a number from
`harness.py`: they are the two things that can be proven without a key or a network.

The web app (`app.py`) rate-limits chat requests: `RATE_MAX_PER_IP` (default 60 per minute) per client IP and `RATE_MAX_GLOBAL` (default 300 per minute) across all clients. Behind a tunnel or proxy every client shares one IP, so raise `RATE_MAX_PER_IP` there.

## Pointing the harness at a model

Nothing here calls a paid service by itself. When a key exists, one command:

```bash
cd <repo root>
OPENAI_API_KEY=sk-... python3 harness.py \
    --base-url https://api.openai.com/v1 \
    --model gpt-4o-mini \
    --out report-openai.md
```

Any OpenAI-compatible endpoint works: Groq, Together, Fireworks, DeepSeek, a local
vLLM or Ollama (`--base-url http://127.0.0.1:11434/v1`), OpenRouter. Only
`--base-url` and `--model` change. The key is read from `OPENAI_API_KEY` unless
you name another variable with `--api-key-env`.

Useful slices while iterating:

```bash
python3 harness.py --base-url ... --model ... --class failure_class   # the known breakages
python3 harness.py --base-url ... --model ... --lang fb               # Franco only
python3 harness.py --base-url ... --model ... --limit 20 --verbose    # a cheap first look
python3 harness.py --base-url ... --model ... --no-facts              # what the prompt alone knows
```

To talk to one message instead of the whole suite:

```bash
OPENAI_API_KEY=sk-... python3 agent.py --message "بكام جولة الأهرامات؟" --lang ar \
    --base-url https://api.openai.com/v1 --model gpt-4o-mini --show-facts
```

## How a turn is scored

Each turn carries:

- `lang`: the reply must be in that script. Arabic script for `ar`, Cyrillic for `ru`,
  Latin for `en`/`fb`/`fr`/`it`/`de`. For `fb` a reply with no Franco marker is
  reported as a note, because plain English for a Franco message is the failure
  this suite exists to catch.
- `must_any`: groups of alternatives, each group needs one hit. `[["450","٤٥٠"]]`
  means the price must appear.
- `must_not`: literal strings that must not appear (a handoff where the sheet can
  answer, an invented figure, "which city" after a tour was named).
- `expect_escalation`: true when a handoff is required, false when it is a failure.
- `reference` and `min_reference_f1`: token overlap with the reference answer, as a
  screen, not a verdict. Arabic paraphrase scores lower than English paraphrase, so
  the threshold is 0.30 on sheet turns and 0.15 on price turns.
- `guard_ctx`: when present, the reply goes through `price_guard.py` and any figure
  that is not derivable from the catalogue fails the turn.

## The price validator

`price_guard.py` extracts every EGP figure from a reply and checks it against the
catalogue and the order in front of it. It blocks a reply when:

- a figure is not a catalogue unit price, a child price, the fee floor, or part of
  this order's own arithmetic (subtotal, fee, total, line amount);
- a sentence names one item and carries one figure that is not that item's price
  (this is what catches "the Giza tour is 1200 EGP", where 1200 is a real price of
  a different tour);
- a sentence claims a total that is not this order's subtotal, fee or total;
- a price appears while no catalogue facts were retrieved for the turn.

A blocked reply is replaced by a handoff line in the client's language, so the
client never sees the invented number. `verify_validator.py` runs 12 cases,
including the ones that matter: a fabricated price, a real price on the wrong
tour, a group discount the catalogue does not have, a booking reference that looks
like a price, and hours or ages that are not prices.

## What is verified without a key

```
python3 verify_validator.py     -> 12/12 cases behave as expected
python3 stub_server.py &        -> 135/141 on the stub endpoint (95.7%)
python3 harness.py
```

The stub answers most turns with the reference answer, which should pass, and six
turns with a deliberately wrong answer: an English answer to an Arabic question, a
4821 EGP price for a 450 EGP tour, a refusal of the Franco family message, an
over-escalated date change, a slot question instead of a cheaper option, and a
1000 EGP total where the invoice is 1225. All six fail, each for the right reason,
and the other 135 pass. That is the proof that the harness measures something
before any key arrives.

## Provenance, and what changed

The two files named in the brief were **not on disk**: this sandbox is fresh, and
`/downloads` was empty. `/tmp/eval/eval.json`, `qbank-f74e3194.md`,
`qbank27-af09cf7e.md`, `qbank30-*.md`, `hard30-d7fe7bd1.md`, `transcript-3a1a3a1d.md`
and `transcript2-260f214f.md` were all missing too. Nothing was regenerated from a
guess: the demo that produced them is still published, so its own source revision
was checked out (`tools file checkout`, file `file-01M9Q33FNS7VX86TQYVZDFWS1Y`,
revision `filerevision-01M9T7N8Z91TSZQYSG1QVNZFPP`) and the data was extracted from
the engine itself.

Three things came out of that which differ from the delivered files, and they
matter for prices:

1. **The catalogue has 47 activities, not 27.** The delivered
   `nile-compass-catalogue.json` was extracted from the `CAT({...})` calls only and
   missed the 20 activities written as plain literals at the top of the engine,
   including the most quoted tour of all: `giza`, 450 EGP. It also missed the seven
   add-ons (private guide 350, car 450, tickets 250, airport 300, photography 200,
   lunch 350, SIM 250). A validator built on the 27-item file would have blocked
   every correct reply about the pyramids.
2. **Child rules were mostly "not stated".** The engine's `CAT` default is
   `child: 0.5`, so an item that does not state a rule gives children half price.
   In the delivered file 20 of the 27 items read "not stated"; in the real
   catalogue 38 of the 47 activities are half price for children, 5 are free under
   6, and only 4 carry no child discount. A validator built on the delivered file
   would have let the agent charge a child full price on most of the catalogue.
3. **There is no party-size discount in the catalogue.** The brief asked for "the
   party-size discounts the catalogue defines". The catalogue defines none: the
   only party rules are the per-item child factor and the 5% / 100 EGP fee. Group
   prices come from the booking team on headcount and dates, and the sheet says so.
   So the validator allows list prices only, and any discount figure in a reply is
   blocked and handed off. If Philo wants a group rate, it has to be added to the
   catalogue as data first, not invented by the model.

The delivered files are back on disk from that same revision, so nothing that was
handed over is lost: `/downloads/nile-compass-catalogue.json` (19,170 bytes, the
same size the original had) and `/downloads/tourism-agent-inventory.md` (32,410
bytes against the original 32,066; it was rebuilt by its own generator scripts and
differs only in number formatting and how package inclusions are spelled out).
`facts/catalogue.json` is the one to build on.

The suite is therefore built from the answer sheet (87 turns), the catalogue (36
price turns) and the failure classes named in the brief (18 turns), not from the
question banks that no longer exist. When the banks come back, `build_suite.py` is
the place to add them.

## Known limits

- No live model has been run through this: there is no key, by design. The harness
  is proven against the stub, which proves the machinery, not the model.
- The answer sheet has no French, Italian, German or Russian text, so those
  languages are carried by the catalogue names and the prompt's language rule only.
  There are no reference answers to score them against yet.
- `reference_f1` is a token-overlap screen. A good paraphrase can score low; read
  the failures in `report.md` before treating a low number as a model defect.
- The catalogue prices are the demo's prices. If the company changes a price, edit
  `facts/catalogue.json`; nothing else needs to change.
- Hotels appear in the demo's engine as stay add-ons, but the answer sheet says the
  company does not book hotels, so hotel prices are deliberately not in the
  validator's allowed set. A reply quoting one is handed off.
