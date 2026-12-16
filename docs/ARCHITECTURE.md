# ArabLingo — Architecture

```
 Browser (React + Vite, RTL/LTR, mobile-first)
   │  /api/*  (JSON, multipart for audio/images)
   ▼
 FastAPI backend ───────────────────────────────────────────────────────────────
   routers/api.py         public API (translate, words, diacritize, OCR/ASR/TTS/handwriting,
                          favorites, dictionary, corrections)
   routers/dashboard.py   expert-feedback dashboard (X-Dashboard-Token)
   services/translate.py  orchestration: local analysis → AI provider → validation → persist
   services/dialect_id.py CAMeL MADAR-26 + dialect-word rule
   services/media.py      ASR / TTS / OCR (Tesseract) / handwriting provider interfaces
   diacritization/
     engines.py           CAMeL BERT & MLE, Mishkal, Shakkala adapters (lazy-loaded)
     analyzer.py          CAMeL morphological analyzer → all readings of a word
     pipeline.py          per-token evidence, ambiguity detection, AI choice validation
   ai/
     schemas.py           the AI contract (pydantic → JSON Schema)
     base.py, registry.py AIProvider interface; none | demo | http
     providers/           not_configured, demo (labeled fixtures), http_provider
   db/                    SQLAlchemy models (SQLite by default, Postgres via DATABASE_URL)
 ──────────────────────────────────────────────────────────────────────────────
   ▲                                  ▲
   │ your AI service (HTTP)           │ optional ASR / TTS / handwriting services
```

The AI integration is fully separate from the frontend: the browser never talks to the AI or sees its key.

## Request flow: `POST /api/translate`

1. **Script detection.** Arabic, Latin or mixed.
2. **Variety detection (Arabic input).** A user override always wins. Otherwise the dialect-word rule plus the MADAR-26 model decide (see `DIACRITIZATION_EVALUATION.md` §5).
3. **Diacritization pipeline on the input.**
   - The primary engine depends on the variety: CAMeL BERT MSA, or CAMeL BERT EGY.
   - Mishkal gives a second opinion (MSA).
   - The analyzer supplies candidates.
   - Each token gets a status: `confident`, `ambiguous` (top-score tie between lemmas), `engines_disagree`, `unknown_word`, or `no_model` (dialects without a diacritizer).
4. **AI provider call** with the evidence (`LinguisticContext`).
5. **Validation and merging.**
   - AI diacritic choices are applied only if they reference a candidate or keep the same letters.
   - The MSA equivalent is vocalized by the pipeline.
   - The AI's own vocalization is compared token by token (agreement %).
   - An Arabic target is vocalized for its dialect.
6. **Homograph readings** for ambiguous tokens, or for the single input word, come from the morphology DB.
7. **Persist.** The full payload is stored in `translation_results` (id returned). Corrections point at this id, and the stored result is never modified afterwards.

## API endpoints

Interactive docs: `http://localhost:8000/docs` (OpenAPI; also exported to `docs/openapi.json`).

| Method & path | Purpose |
|---|---|
| `GET /api/health` | Status of AI, engines, dialect ID, OCR/ASR/TTS/handwriting |
| `GET /api/meta` | Languages, dialects, correction categories, AI mode |
| `GET /api/ai/schema` | JSON Schemas of the AI contract |
| `POST /api/translate` | Full translation with analysis (body: `text, input_method, source_language, source_dialect, target_language, target_dialect, ui_language`) |
| `GET /api/results/{id}` | A stored result, exactly as shown |
| `POST /api/words/details` | Word/expression details (`word`, optional `sentence` for context) |
| `GET /api/words/readings?word=` | All readings of a word (homographs) from the morphology DB |
| `POST /api/diacritize` | Diacritization only (`text, variety, use_ai`) |
| `GET /api/diacritize/engines` | Engine availability |
| `POST /api/dialect/identify` | Dialect identification with decision reason |
| `POST /api/ocr` | Image → text (multipart `image`) |
| `POST /api/asr` | Audio → text (multipart `audio`) — 501 until connected |
| `POST /api/tts` | Text → audio — 501 until connected |
| `POST /api/handwriting` | Drawing + strokes → candidate words — 501 until connected |
| `GET/POST /api/favorites`, `DELETE /api/favorites/{id}`, `POST /api/favorites/{id}/reviewed` | Favorites (scoped by `X-Client-Id`) |
| `GET /api/dictionary?q=&dialect=`, `GET /api/dictionary/{id}` | Dictionary search (entries + analyzer readings) |
| `POST /api/corrections` | Expert correction (validated) |
| `GET /api/dashboard/stats`, `GET /api/dashboard/corrections`, `GET/PATCH /api/dashboard/corrections/{id}` | Dashboard (header `X-Dashboard-Token`) |
| `GET /api/dashboard/dataset`, `GET /api/dashboard/dataset/export.jsonl` | Reviewed linguistic dataset |

A `501` response always has the body `{status:"missing_integration", service, message, how_to_enable}`, and the UI renders it as a "service not connected" notice.

## Database schema (`backend/app/db/models.py`)

| Table | Key columns |
|---|---|
| `translation_results` | id, kind, input_text, input_method, source_language/dialect, target_language/dialect, ai_provider, ai_status, **result (JSON)**, created_at |
| `favorites` | id, client_id, kind (word/phrase), expression, vocalized, translation, dialect, details (JSON: meanings, examples, regions, synonyms), result_id, review_count |
| `dictionary_entries` | id, expression, normalized, vocalized, dialect, translation_en, msa_equivalent, data (JSON), source (seed/expert_approved), verified |
| `corrections` | id, **result_id → translation_results**, screen, original_expression, ai_output, suggested_correction, category, corrected_expression, notes, usage_example, expert_name/contact, dialect, **status** (new/under_review/approved/rejected), reviewer_note, timestamps |
| `correction_events` | correction_id, from_status, to_status, reviewer, note, at — audit trail |
| `reviewed_dataset` | correction_id (unique), input_text, context (JSON), original_output, corrected_output, category, explanation, usage_example, approved_by, approved_at |

### Correction workflow

1. Experts submit corrections from the result, word-details and dictionary screens. The status starts as `new`.
2. The team moves them through `under_review`, `approved` or `rejected`. Approval requires a reviewer name.
3. **Approving copies the correction into `reviewed_dataset`.** It never overwrites the original result or the dictionary.
4. Moving an approved item back out removes it from the dataset.
5. The dataset can be exported as JSONL for model fine-tuning or evaluation.

Favorites are anonymous: the browser generates a client id. For multi-user production, replace `X-Client-Id` with real authentication.

## Frontend (`frontend/src`)

| Area | Contents |
|---|---|
| `pages/` | Splash, Home (text + input-method tiles), LanguageSelect, Result, WordDetails, Voice, Image, Handwriting (+ result), Favorites, Review (flashcards), Dictionary (+ entry), Settings, Dashboard |
| `components/` | `ui.tsx` (bilingual labels, bars, sheets, notices, speak button), `Vocalized.tsx` (tap-to-choose readings, homograph lists), `CorrectionForm.tsx` |
| `i18n/strings.ts` | Every string in Arabic and English. The UI language sets `dir` (RTL/LTR), and the other language can be shown under each label, as in the design. |
| `api/` | Typed client and types mirroring the backend schemas |

## Arabic NLP libraries and why each is used

| Library | Why |
|---|---|
| CAMeL Tools | Morphological analysis (all readings with glosses), BERT/MLE disambiguation, which gives diacritization with ranked alternatives, and dialect ID |
| Mishkal | Independent MSA vocalizer used as a second opinion, plus its suggestion lists |
| Shakkala (optional) | Third vocalizer for comparison; off by default (slow, weakest) |
| Tesseract 5 + `ara` | Local OCR with no external API |
| Your AI model | Contextual meaning, translation, choice between readings, explanations, synonyms, regional usage, examples |

CAMeL Tools does **not** translate, explain meanings, OCR, or handle speech. Those are separate services behind their own interfaces.

## Input error detection (before translation)

`POST /api/input/check` → `services/input_check.py`: a local checker (CAMeL morphology MSA/EGY/GLF/LEV, dialect markers, keyboard/OCR edit priors, keyboard-layout mapping) and an optional AI review (`AIProvider.check_input`, validated). It returns suggestions only and never edits the text. The user's decision (`/api/input/check/{id}/decision`) and the original text are stored in `input_checks`, and the translation result links to it. Details: `docs/INPUT_CHECK.md`.
