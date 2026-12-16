# Connecting your AI model

ArabLingo never fabricates AI output. Until you connect your model, translation results show the **local linguistic analysis**:
- dialect detection
- fully vocalized text
- every possible reading of ambiguous words
- OCR

They also show a clear "AI model not connected" notice where the AI's contribution would be.

## 1. Choose a provider mode (`backend/.env`)

| `AI_PROVIDER` | Behaviour |
|---|---|
| `none` (default) | AI sections show "not connected" with instructions. Everything local still works. |
| `demo` | Hand-written fixtures for 8 inputs (وش، مبسوط، عساك طيب، وش رأيك في الفكرة، رفع الطلاب العلم في اليوم الوطني، قدم الضيف من السفر، العلم، happy), so testers can see every result screen. Every screen shows a "Prototype demonstration — not AI output" banner, and other inputs say there is no demo data. |
| `http` | Your service. Set `AI_PROVIDER_URL` and `AI_API_KEY`. The key stays on the server and is never sent to the browser. |
| `openrouter` | OpenRouter's OpenAI-compatible API with a `:free` model only (section 1b). |
| `anthropic` | Anthropic Claude API (Messages API), Claude Haiku 5.5 by default. Paid per token (section 1c). |

To use a different transport (an SDK, a queue, a local model), implement `AIProvider` in `backend/app/ai/base.py` and return it from `backend/app/ai/registry.py`.

## 1b. OpenRouter (free models only) — `AI_PROVIDER=openrouter`

ArabLingo calls OpenRouter's OpenAI-compatible Chat Completions API directly. The provider is
`backend/app/ai/providers/openai_compatible.py`. It uses the same contract, schemas and validation as
every other provider; the three workflows map to three system prompts in `backend/app/ai/prompts/`:

| App workflow | Endpoint in the app | Prompt | Validated as |
|---|---|---|---|
| translate | `POST /api/translate` | `translate.md` | `AITranslation` |
| word details | `POST /api/words/details` | `word_details.md` | `AIWordDetails` |
| resolve diacritics | `POST /api/diacritize` (`use_ai=true`, only when ambiguous tokens exist) | `resolve_diacritics.md` | `AIDiacritization` |

**Free-only safeguards** (`AI_REQUIRE_FREE_MODEL=true`, the default):
- The backend refuses to start the provider if `AI_MODEL` does not end with `:free`. The AI sections then show "not ready".
- Every request sends `provider.max_price = {prompt: 0, completion: 0, request: 0, image: 0}`. These are the fields OpenRouter's provider-routing docs define for `max_price` (prompt and completion in USD per million tokens, `request` per request, `image` per image). OpenRouter's docs say `max_price` blocks the request when no provider is within the limit, so a priced endpoint is never used; a `:free` endpoint (all prices 0) is within the limit.
- Exactly one `model` is sent. There is no `models` fallback list and no `openrouter/auto`, so there is no switch to another model.
- No paid model id appears anywhere in the code.

**Configuration (`backend/.env` on the server only):**
```
AI_PROVIDER=openrouter
AI_PROVIDER_URL=https://openrouter.ai/api/v1
AI_API_KEY=<your key — typed locally, never committed or pasted in chat>
AI_MODEL=<a model id ending in :free, verified with the check below>
AI_REQUIRE_FREE_MODEL=true
AI_JSON_MODE=false
AI_TIMEOUT_SECONDS=120
```

**`AI_JSON_MODE`** (default `false`). When `true`, every request also sends `response_format: {"type": "json_object"}`. Turn it on **only** if the model's `supported_parameters` on OpenRouter list `response_format`. The recommended model, `nvidia/nemotron-3-ultra-550b-a55b:free`, does **not** support it, so keep `AI_JSON_MODE=false`; with `false` the field is not sent at all. Either way, the reply is parsed with `extract_json` (strips `<think>` blocks, code fences and surrounding prose) and validated against the Pydantic schema; prose, truncated JSON, non-object JSON or wrong types are rejected with a clear error, and nothing invalid reaches the user. `openrouter_check` fails if `AI_JSON_MODE=true` is set for a model that does not list `response_format`.

**Verify before enabling** (on the machine that has the key):
```bash
cd backend
python -m app.ai.openrouter_check --list-free   # current free models (no key used)
python -m app.ai.openrouter_check               # AI_MODEL is listed, ends with :free, all prices 0, key accepted
python -m app.ai.openrouter_check --live        # one real free translation request, validated end to end
```

**Things to know about free models:**
- **Low daily limits.** About 20 requests per minute and 50 per day for an account that never bought credits. Each translation uses 1 request, and opening word details uses 1 more. When the limit is hit, the app shows "rate limited — free-model limits reached".
- **Speed.** Some free endpoints are slow. Long JSON answers can take tens of seconds; keep `AI_TIMEOUT_SECONDS` high.
- **Changing availability.** Free models come and go. Re-run the check when a model starts failing, and pick another `:free` id if needed.
- **Logging and privacy.** Some free endpoints log prompts or may use them for training; read the model page. Do not send confidential or personal data. `AI_DATA_COLLECTION=deny` restricts routing to providers that do not store data, which may leave no free endpoint.

**Key security:**
- Never use a `VITE_*` variable for the key; those are bundled into the browser.
- Keep `backend/.env` with `chmod 600`.
- `.gitignore` excludes `.env`, `.env.*` and `*.env`. If a `.env` was ever committed, remove it with `git rm --cached backend/.env` and **rotate the key** in the OpenRouter dashboard.
- The backend logs only the task, model, latency and token counts, never prompts, replies or the key.

## 1c. Anthropic Claude — `AI_PROVIDER=anthropic`

Code: `backend/app/ai/providers/anthropic_provider.py`. It uses the same prompts, schemas and validation as the other providers. CAMeL Tools, Mishkal, dialect identification and the local checks run first and are unchanged.

**Request:**
- `POST https://api.anthropic.com/v1/messages`
- headers: `x-api-key`, `anthropic-version: 2026-10-21`
- model: `claude-haiku-5-5`
- `system` = the task prompt; a single `user` message = the request JSON
- `output_config.effort` = `ANTHROPIC_EFFORT`

**Claude Haiku 5.5 rules it follows:**
- No `temperature`, `top_p` or `top_k` (they are rejected).
- No assistant prefill.
- Adaptive thinking is on by default: `thinking` blocks are skipped, and only `text` blocks are parsed. Thinking tokens count toward `ANTHROPIC_MAX_TOKENS`.

**Replies are rejected when:**
- `stop_reason` is `max_tokens` (cut off) or `refusal`;
- the text contains no JSON;
- the JSON does not match the schema.

**Configuration (`backend/.env` on the server only):**
```
AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=<typed locally — never committed or pasted in chat>
ANTHROPIC_MODEL=claude-haiku-5-5
ANTHROPIC_MAX_TOKENS=4000
ANTHROPIC_EFFORT=low
```

**Verify before enabling:**
```bash
cd backend
python -m app.ai.anthropic_check          # key accepted and model available (GET /v1/models/{model}, no tokens)
python -m app.ai.anthropic_check --live   # one real translation request
```

**Key security:**
- The key is read only from `ANTHROPIC_API_KEY`.
- It is sent only in the `x-api-key` header.
- It is removed from any error text.
- It never reaches the browser.
- Logs contain only the task, model, latency, token counts and stop reason — never the user's text, the reply or the key.

**Cost:** Claude Haiku 5.5 is billed per token; see Anthropic's pricing page. Every translation, word-details view and AI input check is one request.

## 2. The HTTP contract

ArabLingo calls these endpoints on `AI_PROVIDER_URL`, with `Authorization: Bearer <AI_API_KEY>` and JSON bodies:

| Call | Request body | Expected reply |
|---|---|---|
| `POST /translate` | `TranslateRequest` | `AITranslation` |
| `POST /word-details` | `WordDetailsRequest` | `AIWordDetails` |
| `POST /resolve-diacritics` | `DiacritizeRequest` | `AIDiacritization` |
| `POST /check-input` (optional; 404 = not supported) | `InputCheckRequest` | `AIInputCheck` |

`check-input` reviews the user's text **before** translation (see `docs/INPUT_CHECK.md`). With `AI_PROVIDER=openrouter` it uses the prompt `backend/app/ai/prompts/check_input.md` and the same free-only safeguards (one `:free` model, `max_price` 0, no `response_format` when `AI_JSON_MODE=false`). It costs one extra request, so by default it is sent only when the local checker finds something suspicious or the input came from OCR / handwriting (`INPUT_CHECK_AI=suspicious`).

- **Machine-readable schemas:** `GET /api/ai/schema` on the ArabLingo backend (also saved in `docs/ai_contract.schema.json`).
- **Source:** `backend/app/ai/schemas.py`.

Replies are validated. A malformed reply becomes an "AI provider error" on screen; it never becomes a half-rendered result. Leave a field empty when the model does not know: empty sections are hidden, while invented content would mislead experts.

### What the request already contains (`context`)

```json
{
  "text": "رفع الطلاب العلم في اليوم الوطني",
  "source_dialect": "msa", "target_language": "en", "ui_language": "ar",
  "context": {
    "script": "arabic",
    "dialect": {"variety": "msa", "variety_score": 0.0, "low_confidence": true, "top": [...]},
    "tokens": [
      {"index": 2, "word": "العلم", "status": "ambiguous", "engine_choice": "العِلْمَ",
       "candidates": [
         {"id": "t2c0", "diac": "العِلْمَ", "lemma": "عِلْم", "pos": "noun", "gloss": "knowledge, knowing (the)", "sources": ["camel"]},
         {"id": "t2c1", "diac": "العَلَمَ", "lemma": "عَلَم", "pos": "noun", "gloss": "flag, banner, badge (the)", "sources": ["camel"]}
       ]}
    ]
  }
}
```

### How diacritization and the AI work together

1. **For each `ambiguous` or `engines_disagree` token, return a `diacritic_choices` entry** with the `candidate_id` that fits the sentence meaning, plus a confidence and a short reason. Example: `{"index": 2, "candidate_id": "t2c1", "confidence": 0.95, "reason": "raised on National Day → flag"}`.
2. **If no candidate fits**, you may return `diac` instead. It must have *exactly the same letters*; ArabLingo shows it as "AI proposal — unverified". Choices that change letters are rejected, and the rejection is shown in the result's analysis panel.
3. **If the context is insufficient**, return `clarification.needed = true`, a question, and the alternative `interpretations`. Do not guess.
4. **For dialect input** (Gulf, Levantine…, which have no reliable diacritizer), return `source_vocalized` (same letters) and `msa_equivalent`. ArabLingo vocalizes `msa_equivalent` with the MSA pipeline. If you also return `msa_diacritic_choices` (indexes into the MSA equivalent's tokens), they are applied the same way. Your own `msa_equivalent_vocalized` is compared token by token, and the agreement percentage is shown.
5. **Keep `homographs` separate from `synonyms`.** Homographs are same letters with a different pronunciation and meaning; synonyms are different words with a similar meaning.

### Suggested instructions for an LLM-based provider

> You are ArabLingo's Arabic language expert. You receive Arabic or other-language text plus linguistic evidence computed by CAMeL Tools and Mishkal (dialect scores, candidate vocalizations with lemma and gloss). Translate by meaning, not word by word. For every ambiguous token, pick one of the given candidate ids based on the sentence meaning; if none fits, give a vocalization with exactly the same letters. Never invent regional usage, frequency, or examples you are not confident about — leave fields empty. If the context is insufficient, set clarification.needed and list the interpretations. Reply with JSON matching the AITranslation schema only.

## 3. Other external services

Each one has an interface plus a "not connected" state that the UI handles. Set `*_PROVIDER=http` and `*_PROVIDER_URL` to connect it. The contracts are in `backend/app/services/media.py`.

| Service | Endpoint called on your service | Status in this build |
|---|---|---|
| ASR (speech → text) | `POST /transcribe` (multipart `audio`, `language`) → `{text, language?, dialect?, confidence?}` | **Not connected.** Recording, permission handling and playback work. Testers can type what they said. The browser's own recognizer can be enabled in Settings as a labeled prototype fallback. |
| TTS (text → speech) | `POST /speak` `{text, language, dialect}` → audio bytes | **Not connected.** The app falls back to the device voice, which is MSA-style with no dialect accent, and says so. |
| Handwriting recognition | `POST /recognize` `{image_png_base64, strokes:[[x,y,t]…], language}` → `{candidates:[{text, confidence}]}` | **Not connected.** The canvas, strokes, undo/clear and "Do you mean?" selection work. Each candidate is enriched with its possible vocalizations from the morphology DB. |
| OCR | `POST /ocr` (multipart `image`, `languages`) → `{text, confidence}` | **Integrated locally: Tesseract 5 (`ara+eng`).** Good on clean print. It usually drops diacritics, so users can edit the text before translating. |
