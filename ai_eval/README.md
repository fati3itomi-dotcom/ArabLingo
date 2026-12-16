# ArabLingo — AI provider evaluation kit

A fair, repeatable comparison of two (or more) AI providers on ArabLingo's real task, **before** you connect one to the app.

**Status: prepared, not run against any AI model.**
- No provider is connected and no API key was used.
- The app's `AI_PROVIDER` setting is unchanged (`none`).
- The translation pipeline was not modified.
- The harness was only self-tested with offline mock providers. Those reports are labeled "HARNESS SELF-TEST — NOT A MODEL EVALUATION".

## What's in the kit

| File | Purpose |
|---|---|
| `dataset/cases.json` | 57 test cases with gold vocalizations, reference translations and expectations |
| `dataset/requests.frozen.jsonl` | The exact request ArabLingo would send to the AI for each case, built once with the app's own pipeline. Every provider gets these identical bytes |
| `dataset/freeze_report.md` | Validation of the frozen requests (hashes, gold readings present, dialect detection notes) |
| `prompt.md` | The single system prompt used for every chat-style provider (includes the `AITranslation` JSON Schema) |
| `adapters.py` | `arablingo_http` (your own service implementing the app contract), `openai_compatible`, `anthropic`, and offline mocks |
| `run.py` | Sends the requests and records every raw reply, latency, retries and token usage |
| `score.py` | Scores the 7 dimensions and writes `scores.json` and `per_case.csv` |
| `report.py` | Builds `REPORT.md` and a blind `human_review.csv` for the linguistic experts |
| `REPORT_TEMPLATE.md` | The empty report structure |
| `providers.example.json` | Config template. Keys are **referenced by environment-variable name only** |
| `providers.selftest.json`, `results/selftest/` | Offline self-test config and its labeled sample output |
| `tests/test_harness.py` | 11 offline tests: request formats, parsing, retries, key handling, scoring |

### Test cases (57)

| Category | n | What it checks |
|---|---|---|
| MSA homographs | 16 | Context decides the reading: عَلَم/عِلْم/عَلَّمَ، قَدِمَ/قَدَّمَ/قَدَم، عِقْد/عَقْد، شَعْر/شِعْر، بِرّ/بَرّ، دَيْن/دِين، حَبّ/حُبّ، جَدّ/جِدّ، قَبِلَ/قَبْلَ. The current engine alone reads only **7 of 16** correctly; the right reading is always among the candidates sent to the AI |
| MSA general | 4 | Translation and full diacritization |
| Saudi | 12 | وش تبي، أبغى، الحين، مرة حلو، تكفى، سم، أبشر، حقتي، زين، لا تحاتي، عساك طيب… |
| Egyptian | 10 | إزيك، عايز، دلوقتي، أوي، مش، خلي بالك، وشك منور، ماشي، يا عم، فين… |
| Regional words | 5 | وش (what / face), العافية (health / fire in Morocco), مرة (once / very / woman), بكرة, زين |
| Needs clarification | 4 | Single ambiguous words. The model should ask instead of guessing |
| English → Arabic | 6 | Into Saudi, Egyptian and MSA, including key-word vocalization |

**Review the dataset before relying on it.** It was written by the development team. A linguist should check `cases.json`, especially the dialect vocalizations, transliterations and regional claims. Edit it, then re-run `freeze.py`.

### How scoring works

| Dimension | How it is scored |
|---|---|
| Translation accuracy | chrF against the references, plus coverage of required meaning concepts. The score is halved when a wrong-sense word appears (e.g. "knowledge" for the flag sentence) |
| Contextual understanding | The ambiguous word is read correctly in the text the app would display (engine output + the AI's validated choice). Also: dialect detected correctly, clarification asked when (and only when) needed, homograph meanings covered |
| Diacritization | Diacritic error rate of the displayed MSA text, of the AI's own MSA vocalization, and of key words in Arabic translations |
| Pronunciation | Dialect vocalization (must keep the same letters) and transliteration similarity |
| Synonyms | An acceptable synonym is given. Listing a homograph (same letters) as a synonym scores 0 |
| Regional usage | The expected region + meaning pairs are present |
| JSON compatibility | The reply validates against the app's `AITranslation` schema, exactly as the app would validate it |

Also measured:
- latency: mean, p50, p95
- failures and retries
- consistency across repeats
- token usage and cost, from the prices you enter

**All automatic metrics are proxies.** The blind `human_review.csv` sheet is where the experts decide.

## What you need to do to run the comparison

### Step 1 — Choose the two candidates
For each candidate, decide how it will be called:

- **`openai_compatible`**: any service exposing an OpenAI-style `/chat/completions` endpoint. Check the provider's own documentation.
- **`anthropic`**: the Anthropic Messages API.
- **`arablingo_http`**: if you build your own service that already implements ArabLingo's contract (`docs/AI_INTEGRATION.md`). This tests the exact integration the app will use.
- **Anything else**: add a small class in `adapters.py` with the same `call()` / `render()` methods.

### Step 2 — Fill the configuration (no keys in files)
```bash
cd ai_eval
cp providers.example.json providers.json
```
For each provider, set:
- `name`, `kind`, `base_url` and the exact `model` name
- `api_key_env`: the **name** of an environment variable, e.g. `ARABLINGO_EVAL_KEY_A`. Never the key itself; `run.py` refuses keys in the file.
- Keep `temperature` (0) and `max_output_tokens` **the same for both** providers.
- `price_per_1m_input_usd` / `price_per_1m_output_usd`: copy them from each provider's pricing page on the day you run. Otherwise the cost shows "—".
- For some newer OpenAI-style models: set `"max_tokens_param": "max_completion_tokens"`, or `"temperature": null` if the model does not accept a temperature.

### Step 3 — Have a linguist review the dataset (recommended)
Edit `dataset/cases.json`, then rebuild the frozen requests. This needs the backend environment with the CAMeL model data:
```bash
python freeze.py            # stops with an error if a gold reading is no longer among the candidates
```

### Step 4 — Check without spending anything
```bash
python run.py --config providers.json --dry-run
```
This prints the URL, headers (with the key masked), the request body and the number of calls. It makes no network calls and needs no key. Then run the offline tests:
```bash
python -m pytest tests -q
```

### Step 5 — Provide the keys only in your shell, then run a small smoke test
```bash
export ARABLINGO_EVAL_KEY_A="..."     # or set them in your CI secrets
export ARABLINGO_EVAL_KEY_B="..."
python run.py --config providers.json --limit 3 --repeats 1
```
Then run the full comparison. 57 cases × 3 repeats × 2 providers = 342 calls.
```bash
python run.py --config providers.json
```

### Step 6 — Score and report
```bash
python score.py results/<run_id> --config providers.json
```
Open `results/<run_id>/REPORT.md`. Then give `human_review.csv` to two or more linguistic experts:
- Providers are anonymised as Model X / Model Y.
- Only reveal `human_review_key.json` after the scoring.

Fill sections 5 and 6 of the report (human scores and the decision).

### Step 7 — Only then connect the chosen provider to the app
That is a separate step: `AI_PROVIDER=http` plus a small service or adapter, see `docs/AI_INTEGRATION.md`. The evaluation kit does not change the app.

## Fairness rules built in
- Identical frozen requests, an identical system prompt, and identical temperature and output limit from the config.
- Providers are interleaved case by case, in a seeded random order. Repeats measure consistency.
- Retries (429/5xx/network) are the same for both providers and are counted. Latency is measured on the successful attempt; total time includes retries.
- Each run records hashes of the dataset, the frozen requests and the prompt, so you know two runs used the same test.

## Data and privacy
The test sentences contain no personal data. When you run against a real provider, the sentences and the CAMeL evidence are sent to that provider under its terms; check its data-retention settings first. `results/` contains raw replies; nothing in it includes keys.

## Known limitations
- 57 cases is a screening test, not a full benchmark. Grow it with approved expert corrections from ArabLingo's dashboard.
- Dialect pronunciation has no single correct form. Those checks are lenient and need human review.
- Token counts are estimated (characters ÷ 3.5) when a provider does not report usage. The report says so.
- When freezing, ArabLingo's current dialect detection labeled **10 of 22** Saudi/Egyptian sentences as MSA (see `dataset/freeze_report.md`). Every provider receives the same requests. The *Dialect detected correctly* score shows whether each model notices and corrects this.
