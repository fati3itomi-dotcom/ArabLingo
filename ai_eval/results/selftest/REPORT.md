> **HARNESS SELF-TEST — NOT A MODEL EVALUATION.** These numbers come from offline mock providers that
> read the answer key. They only show that the pipeline (run → score → report) works.

# ArabLingo — AI provider comparison

- Run: `20261216-160643` (2026-12-16T16:06:43 → 2026-12-16T16:06:43)
- Cases: 57 × 2 repeat(s) — dataset `a276bc3a3452d7fe`, frozen requests `b9da76c708a074ad`, prompt `ed33726d22eb4b07`
- Providers:
  - **mock_gold** — kind `mock_gold`, model `—`, temperature —, max output —
  - **mock_weak** — kind `mock_weak`, model `—`, temperature —, max output —

## 1. Summary

| Dimension | mock_gold | mock_weak |
|---|---|---|
| Translation accuracy | 100.0% | 63.3% |
| Contextual understanding | 100.0% | 68.7% |
| Diacritization | 97.1% | 80.9% |
| Pronunciation | 100.0% | 83.3% |
| Synonyms | 100.0% | 33.3% |
| Regional usage | 100.0% | 22.2% |
| JSON / schema compatibility | 100.0% | 82.5% |
| **Overall (equal weights)** | **99.6%** | **62.0%** |

### Key measurements

| Measurement | No AI (current pipeline) | mock_gold | mock_weak |
|---|---|---|---|
| Ambiguous word read correctly (16 homograph sentences) | 43.8% | 100.0% | 64.3% |
| AI gave an explicit choice for the ambiguous word | — | 100.0% | 100.0% |
| Final MSA DER (lower is better) | 9.5% | 6.5% | 8.9% |
| Dialect / variety detected correctly | — | 100.0% | 100.0% |
| Clarification asked when (and only when) needed | — | 100.0% | 74.4% |
| chrF vs reference translations (0–100) | — | 100.0 | 61.8 |
| Same answer across repeats | — | 100.0% | 100.0% |

## 2. Response time and reliability

| | mock_gold | mock_weak |
|---|---|---|
| Mean latency | 50 ms | 3,153 ms |
| Median (p50) | 50 ms | 3,151 ms |
| p95 | 50 ms | 3,959 ms |
| Transport failures (after retries) | 0 | 0 |
| Replies that are not JSON | 0 | 6 |
| Replies that fail the schema | 0 | 20 |

## 3. Estimated cost

| | mock_gold | mock_weak |
|---|---|---|
| Input tokens | 103,614 | 102,600 |
| Output tokens | 12,310 | 43,380 |
| Token counts | estimated (chars ÷ 3.5) | estimated (chars ÷ 3.5) |
| Cost of this run | $0.1282 | $0.0947 |
| Cost per 1,000 translations | $1.1249 | $0.8305 |

Prices come from `price_per_1m_input_usd` / `price_per_1m_output_usd` (or `price_per_request_usd`) in the config — copy them from each provider's pricing page on the day of the run. "—" means no price was entered.

## 4. By category

### mock_gold

| Category | n | Translation accuracy | Contextual understanding | Diacritization | Pronunciation | Synonyms | Regional usage | JSON / schema compatibility |
|---|---|---|---|---|---|---|---|---|
| MSA homographs | 32 | 100.0% | 100.0% | 93.9% | — | 100.0% | — | 100.0% |
| MSA general | 8 | 100.0% | 100.0% | 91.8% | — | — | — | 100.0% |
| Saudi | 24 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Egyptian | 20 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Regional words | 10 | 100.0% | 100.0% | — | — | 100.0% | 100.0% | 100.0% |
| Needs clarification | 8 | 100.0% | 100.0% | — | — | — | — | 100.0% |
| English → Arabic | 12 | 100.0% | 100.0% | 100.0% | — | — | — | 100.0% |

### mock_weak

| Category | n | Translation accuracy | Contextual understanding | Diacritization | Pronunciation | Synonyms | Regional usage | JSON / schema compatibility |
|---|---|---|---|---|---|---|---|---|
| MSA homographs | 32 | 64.7% | 70.8% | 79.5% | — | 40.0% | — | 87.5% |
| MSA general | 8 | 76.9% | 100.0% | 91.8% | — | — | — | 100.0% |
| Saudi | 24 | 58.2% | 66.7% | 88.9% | 75.0% | 0.0% | 0.0% | 75.0% |
| Egyptian | 20 | 65.6% | 65.0% | 70.0% | 100.0% | 100.0% | 0.0% | 70.0% |
| Regional words | 10 | 63.8% | 80.0% | — | — | 50.0% | 50.0% | 80.0% |
| Needs clarification | 8 | 80.7% | 83.3% | — | — | — | — | 100.0% |
| English → Arabic | 12 | 45.3% | 33.3% | 83.3% | — | — | — | 83.3% |

## 5. Worst cases (lowest average score)

**mock_gold**

| Case | Input | Score | Translation | Problem |
|---|---|---|---|---|
| HG14 | نثر الفلاح الحب للطيور | 95% | The farmer scattered grain for the birds. | [] |
| HG14 | نثر الفلاح الحب للطيور | 95% | The farmer scattered grain for the birds. | [] |
| HG15 | زارني جدي أمس | 95% | My grandfather visited me yesterday. | [] |
| HG15 | زارني جدي أمس | 95% | My grandfather visited me yesterday. | [] |
| MS04 | أرجو أن تكون بخير | 96% | I hope you are well. | [] |
| MS04 | أرجو أن تكون بخير | 96% | I hope you are well. | [] |
| HG08 | وقع الطرفان العقد أمس | 97% | The two parties signed the contract yesterday. | [] |
| HG08 | وقع الطرفان العقد أمس | 97% | The two parties signed the contract yesterday. | [] |

**mock_weak**

| Case | Input | Score | Translation | Problem |
|---|---|---|---|---|
| HG04 | قدم الضيف من السفر | 0% |  | 1 validation error for AITranslation |
| HG09 | قصت الفتاة شعرها | 0% |  | 1 validation error for AITranslation |
| SA04 | هذا المطعم مرة حلو | 0% |  | no JSON object found |
| SA06 | سم | 0% |  | 1 validation error for AITranslation |
| SA07 | أبشر | 0% |  | no JSON object found |
| EG06 | وشك منور | 0% |  | 1 validation error for AITranslation |
| EG07 | ماشي، نتقابل بكرة | 0% |  | no JSON object found |
| EG09 | فين المحطة؟ | 0% |  | 1 validation error for AITranslation |

## 6. Human review

Automatic scores are proxies. Linguistic experts should fill `human_review.csv` (providers are anonymised as
Model X / Model Y; the key is in `human_review_key.json` — open it only after scoring).

| Human criterion (1–5) | mock_gold | mock_weak |
|---|---|---|
| Translation accuracy | _to fill_ | _to fill_ |
| Contextual meaning | _to fill_ | _to fill_ |
| Diacritics / pronunciation | _to fill_ | _to fill_ |
| Synonyms | _to fill_ | _to fill_ |
| Regional usage | _to fill_ | _to fill_ |
| Would you trust it in the app? | _to fill_ | _to fill_ |

## 7. Decision

_To be written by the team after the human review._

| Question | Answer |
|---|---|
| Which provider is more accurate on Saudi and Egyptian input? | |
| Which provider resolves ambiguous words better? | |
| Is the latency acceptable for interactive use (target p95 < ? s)? | |
| Monthly cost at expected volume (translations/month × cost per 1,000) | |
| Data-protection / hosting constraints (region, retention, contracts) | |
| Selected provider and reason | |

## Method notes

- Identical frozen requests (built with ArabLingo's own pipeline), identical system prompt (`prompt.md`), settings from the config.
- Diacritization is scored on the text the app would display: engine vocalization + the AI's validated choices.
- Dialect vocalization and transliteration checks are lenient; dialect pronunciation varies by speaker.
- The dataset was written by the development team and should be reviewed by a linguist before decisions are made.
- Weights: {'translation': 1.0, 'context': 1.0, 'diacritization': 1.0, 'pronunciation': 1.0, 'synonyms': 1.0, 'regional': 1.0, 'schema': 1.0}
