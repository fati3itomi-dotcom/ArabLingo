---
title: ArabLingo
emoji: 📖
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 8000
pinned: false
short_description: Arabic translation & learning prototype for expert testing
---

# ArabLingo — ترجمة وتعلّم العربية ولهجاتها

AI-powered Arabic translation and learning prototype for **linguistic expert testing**. It covers:
- four input methods: text, voice, image and handwriting
- dialect detection
- context-aware diacritization (tashkeel) with alternative readings
- homographs (same letters, different pronunciation)
- favorites, flashcard review and a dictionary
- an **expert correction workflow**, with a team dashboard and a reviewed dataset

The AI model is **not** connected in this build — you integrate yours through a documented contract. Everything that does not need your AI runs for real:
- CAMeL Tools: diacritization, morphology and dialect ID
- Mishkal: second-opinion diacritization
- Tesseract: OCR
- favorites, dictionary, corrections and dashboard, stored in a database

| Doc | What's inside |
|---|---|
| [docs/DIACRITIZATION_EVALUATION.md](docs/DIACRITIZATION_EVALUATION.md) | Which tashkeel libraries are integrated vs. only evaluated, comparison on real Arabic examples, recommendation |
| [docs/AI_INTEGRATION.md](docs/AI_INTEGRATION.md) | How to connect your AI model (and ASR / TTS / handwriting / OCR providers) |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architecture, request flow, API endpoints, database schema |
| `docs/openapi.json`, `docs/ai_contract.schema.json` | Machine-readable API and AI contract |
| [ai_eval/README.md](ai_eval/README.md) | Kit for comparing AI providers before choosing one (prepared, not yet run) |

## What is real and what is waiting for an integration

| Feature | Status |
|---|---|
| Text input, language/dialect selection, RTL/LTR bilingual UI | ✅ Working |
| Dialect identification (CAMeL MADAR-26 + dialect-word rule), manual override | ✅ Working — shows its reasoning and confidence |
| Diacritization: CAMeL BERT (MSA, Egyptian) + Mishkal, ambiguity detection, tap-to-choose readings | ✅ Working |
| Homographs (عَلَم / عِلْم / عَلِمَ / عَلَّمَ …) from the morphology database | ✅ Working |
| Image upload / camera → OCR (Tesseract `ara+eng`) → editable text | ✅ Working (diacritics in images are usually not preserved) |
| Microphone permission, recording, playback | ✅ Working |
| Handwriting canvas (touch/mouse), Undo / Clear / Done, strokes with timing, "Do you mean?" selection | ✅ Working |
| Favorites (persistent), flashcard review, dictionary search + filters | ✅ Working |
| Input error detection before translation ("Did you mean…?"): typos, missing / extra / substituted / swapped letters, neighbouring keys, wrong keyboard layout, OCR dot confusions, missing / extra spaces — for text, voice, image (OCR) and handwriting input. The user accepts (all, some, or an alternative) or keeps the original; the original is always stored | ✅ Local checker working (CAMeL morphology for MSA/EGY/GLF/LEV + keyboard/OCR rules, dialect-aware). 🔌 AI review (context, real-word errors, dialect veto) uses the connected AI provider — tested offline only. See `docs/INPUT_CHECK.md` |
| Suggest a Correction form → shared DB → dashboard → New / Under Review / Approved / Rejected → reviewed dataset (JSONL export) | ✅ Working |
| Contextual translation, meanings, synonyms, regional usage, examples, MSA equivalent | 🔌 **Your AI model.** Options: `AI_PROVIDER=anthropic` (Claude Haiku 5.5, paid per token; tested offline, **verify with** `python -m app.ai.anthropic_check --live`), `AI_PROVIDER=openrouter` (free `:free` models; integration written and tested offline, **must be verified with a live request**: `python -m app.ai.openrouter_check --live`), or `AI_PROVIDER=http`. `AI_PROVIDER=demo` shows labeled hand-written samples |
| Speech recognition (ASR) | 🔌 Interface ready (`ASR_PROVIDER=http`); optional labeled browser fallback |
| Server text-to-speech with dialect pronunciation | 🔌 Interface ready (`TTS_PROVIDER=http`); falls back to the device voice (MSA-style) |
| Handwriting recognition | 🔌 Interface ready (`HANDWRITING_PROVIDER=http`) |

Every missing integration is shown in the UI as a clear "service not connected" notice. No AI output is simulated without a "Prototype demonstration" label.

## Quick start (development)

Requirements:
- Python 3.10–3.13
- Node 20+
- ~3 GB disk for models
- Tesseract with Arabic, for OCR:
  - Ubuntu: `sudo apt-get install tesseract-ocr tesseract-ocr-ara`
  - macOS: `brew install tesseract tesseract-lang`

```bash
./scripts/setup.sh                  # venv, CPU PyTorch, requirements, CAMeL model data, frontend build, .env
source .venv/bin/activate
cd backend
uvicorn app.main:app --reload --port 8000
```

In a second terminal, for frontend hot-reload:

```bash
cd frontend && npm run dev          # http://localhost:5173 (proxies /api to :8000)
```

When `frontend/dist` exists, the backend also serves the built app at http://localhost:8000. The first request after start-up takes a few seconds while CAMeL BERT loads; models are preloaded in the background.

To try the result screens before your model is connected, set `AI_PROVIDER=demo` in `backend/.env`. Then type for example: `وش`, `مبسوط`, `رفع الطلاب العلم في اليوم الوطني`, `قدم الضيف من السفر`, or `happy` with the target set to Saudi dialect.

**Expert dashboard:** open `/dashboard` and enter `DASHBOARD_TOKEN` from `backend/.env`.

## Tests and evaluation

```bash
cd backend
pytest                                   # pipeline, dialect rule, API, corrections workflow, OCR, AI contract, OpenRouter (simulated), input check
python -m evaluation.run_eval            # diacritization comparison → evaluation/results.md
```

## Deployment

- **Small servers (Render free, 512 MB):** set `LOW_MEMORY=true`. CAMeL BERT/MLE, the morphology databases and MADAR are not loaded; Mishkal and the AI provider take over (about 135 MB measured). Details: `docs/LOW_MEMORY.md`.

- **Public expert-testing site (no AI): Hugging Face Spaces (Docker) + Neon Postgres.** Arabic step-by-step guide: `docs/DEPLOY_AR.md`; upload script: `scripts/deploy_hf.sh USERNAME/SPACE`. Relevant settings: `AI_PROVIDER=none`, `SHOW_SETUP_HINTS=false`, `DATABASE_URL` (plain `postgresql://` URLs are accepted).

- **One container.** `docker build -t arablingo . && docker run -p 8000:8000 --env-file backend/.env arablingo`. It bundles the built frontend, Tesseract and the CAMeL models.
- **With Postgres.** `docker compose up --build` (a shared database for corrections).
- **Secrets.** All keys and the dashboard token come from environment variables (`backend/.env`, never committed). The AI key is used only server-side.
- **Production checklist:**
  - set a strong `DASHBOARD_TOKEN`
  - restrict `CORS_ORIGINS`
  - use Postgres
  - put the app behind HTTPS — the microphone and camera require a secure context
  - replace the anonymous `X-Client-Id` favorites scheme with real user accounts if needed
- **Resources.** About 2 GB of RAM once the MSA and Egyptian BERT models are loaded. A CPU is enough.

The Dockerfile and compose file have not been built in the development environment (no Docker there); the same steps were run manually.

## Project layout

```
backend/
  app/            FastAPI app (routers, services, diacritization, ai, db)
  evaluation/     test set, metrics, run_eval.py, results.md/json
  tests/          pytest suite
frontend/
  src/            React + TypeScript (pages, components, i18n, api)
docs/             evaluation report, AI integration, architecture, OpenAPI
scripts/setup.sh
Dockerfile, docker-compose.yml
```
