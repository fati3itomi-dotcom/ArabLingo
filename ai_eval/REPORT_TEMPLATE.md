# ArabLingo — AI provider comparison (template)

> Status: **NOT RUN.** This is the empty template. `score.py` fills the same structure automatically
> (`results/<run_id>/REPORT.md`); the human-review and decision sections are filled by the team.

## Run information

| Item | Value |
|---|---|
| Date / run id | |
| Dataset version / sha | `cases.json` … / `requests.frozen.jsonl` … |
| System prompt sha | |
| Repeats per case | 3 (recommended) |
| Provider A — kind / model / temperature / max output | |
| Provider B — kind / model / temperature / max output | |
| Prices used (USD per 1M input / output tokens) and the date they were copied | |

## 1. Accuracy (automatic, 0–100%)

| Dimension | No AI (current pipeline) | Provider A | Provider B | What it measures |
|---|---|---|---|---|
| Translation accuracy | — | | | chrF vs references + required meaning concepts; halved if a wrong-sense word appears |
| Contextual understanding | — | | | correct reading of ambiguous words, dialect detection, clarification only when needed |
| Diacritization | | | | 1 − DER of the displayed MSA text; the AI's own MSA vocalization; key words in Arabic translations |
| Pronunciation | — | | | dialect vocalization (same letters), transliteration similarity |
| Synonyms | — | | | acceptable synonym given; homographs must not be listed as synonyms |
| Regional usage | — | | | expected region + meaning pairs |
| JSON / schema compatibility | — | | | reply validates against `AITranslation` as the app requires |
| **Overall (equal weights)** | — | | | |

| Key measurement | No AI | A | B |
|---|---|---|---|
| Ambiguous word read correctly (16 sentences) | | | |
| Final MSA DER (lower is better) | | | |
| Dialect detected correctly (Saudi / Egyptian) | | | |
| Clarification accuracy | | | |
| Consistency across repeats | | | |

## 2. Response time and reliability

| | A | B |
|---|---|---|
| Mean / p50 / p95 latency | | |
| Failures after retries | | |
| Non-JSON replies / schema failures | | |

## 3. Cost

| | A | B |
|---|---|---|
| Input / output tokens for the run | | |
| Tokens reported by provider or estimated | | |
| Cost of the run | | |
| Cost per 1,000 translations | | |
| Estimated monthly cost at ___ translations / month | | |

## 4. By category (Saudi, Egyptian, MSA homographs, regional words, clarification, English → Arabic)

_(table per provider)_

## 5. Human review (linguistic experts, blind: Model X / Model Y)

| Criterion (1–5, average of experts) | A | B |
|---|---|---|
| Translation accuracy | | |
| Contextual meaning | | |
| Diacritics / pronunciation | | |
| Synonyms | | |
| Regional usage | | |
| Would you trust it in the app? | | |
| Number of experts / cases reviewed | | |

## 6. Decision

| Question | Answer |
|---|---|
| More accurate on Saudi and Egyptian input | |
| Better at ambiguous words (context-aware diacritization) | |
| Latency acceptable for interactive use (target p95 < __ s) | |
| Monthly cost at expected volume | |
| Data protection / hosting region / retention terms | |
| **Selected provider and reason** | |
