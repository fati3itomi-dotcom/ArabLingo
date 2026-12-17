# LOW_MEMORY mode (small servers, e.g. Render free with 512 MB RAM)

Set `LOW_MEMORY=true` in the server's environment. Leave it `false` (the default) on machines with enough memory; nothing changes there.

## Why

Memory measured on this project (resident memory of one Python process):

| Component | Memory |
|---|---|
| App (FastAPI, database, dictionary) | ~70 MB |
| Mishkal (MSA diacritizer) | +55 MB |
| CAMeL MADAR dialect model | +250 MB |
| CAMeL morphology database, MSA only | +375 MB (the 4 databases: +1.15 GB) |
| CAMeL MLE disambiguator | +550 MB |
| CAMeL BERT diacritizer (loads PyTorch) | +1.4 GB |

On 512 MB, any one of the CAMeL components, on top of the app, uses most or all of the memory. The server then runs out of memory and the platform answers 502.

## What changes when `LOW_MEMORY=true`

| Feature | Normal mode | LOW_MEMORY |
|---|---|---|
| MSA diacritization | CAMeL BERT, with Mishkal as a second opinion. The AI resolves ambiguous words. | **Mishkal**. Every word for which Mishkal proposes different readings is marked *ambiguous* with Mishkal's candidates. The AI picks one by candidate id, and the letters are checked. |
| Egyptian diacritization | CAMeL BERT | **AI** vocalization: the letters must be identical, and it is marked unverified. |
| Gulf / Levantine / other dialects | AI vocalization | Same |
| Dialect identification | MADAR-26 + dialect-word rule | **Dialect-word rule**. If there are no dialect words, the **AI's `detected_variety`** decides, and the source is shown as "ai". The user's own choice always wins. |
| Homograph list (CAMeL readings), `/api/words/readings`, morphology in dictionary search | CAMeL morphology database | Not available (503 / empty). The AI's homographs, senses and synonyms still appear. |
| Input check ("Did you mean?") | Local checker + AI | AI review only. Without an AI it never interrupts. |
| Everything else (OCR, dictionary, favorites, corrections, dashboard, input-check log) | Unchanged | Unchanged |

Measured with `LOW_MEMORY=true` while serving translations (MSA and dialect), the input check, word details, dictionary search and health: about **135 MB peak**. PyTorch is not imported, and no morphology database is loaded. The test `tests/test_low_memory.py::test_process_memory_stays_small` enforces a limit of under 300 MB.

The model files do not have to be installed on a LOW_MEMORY server, because only Mishkal (a pip package) is used.

## Settings on Render

| Variable | Value |
|---|---|
| `LOW_MEMORY` | `true` |
| `AI_PROVIDER` | `anthropic` |
| `ANTHROPIC_API_KEY` | (secret) |
| `DATABASE_URL` | Neon / Postgres URL (Render's disk is not permanent) |
| `DASHBOARD_TOKEN` | a long random value |
| `PRELOAD_MODELS` | `true` (preloads Mishkal only) |
