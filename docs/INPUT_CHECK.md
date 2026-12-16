# Input error detection — "Did you mean…?"

Before translating, ArabLingo checks the input for unintended errors. It suggests corrections but never changes the user's text by itself. If the input is valid, or the checker is unsure, translation starts without any extra step.

## Flow

1. The app calls `POST /api/input/check`. This happens for every input method: typed text (`text`), speech (`voice`), image OCR (`image`, with Tesseract's per-word confidences) and handwriting (`handwriting`).
2. If the reply is `status: "suggestions"`, the app opens the **Did you mean?** sheet. It shows:
   - the original input with the suspicious words highlighted;
   - the corrected text;
   - for each suggestion: the error type, a reason, the confidence, its source (local checker / AI / both), and other options.
3. The user picks one of four actions:
   - **Use correction & translate**: accept all suggestions, only some of them (checkboxes), or another listed option.
   - **Keep my text & translate**: translate the original text.
   - **Back to editing** (or close the sheet): nothing is translated and the text stays in the box.
4. The choice is recorded with `POST /api/input/check/{id}/decision` (`accept` | `keep_original` | `dismiss`).
5. The translation request carries `input_check_id`. The stored result then includes `input_check`: the original text, the suggestion, the decision and the corrections applied.
6. When a correction was applied, the result screen shows the original text and a **Translate my original text instead** button.
7. Every suggestion that was shown is listed in the expert dashboard under **Input correction suggestions**, together with the user's decision. This lets the team measure precision and tune the thresholds.

If the check fails, for example because the server is unreachable or the AI provider returns an error, the original text is translated. The check is an aid, never a gate.

## Stage 1 — local checker (always, no network)

Source: `backend/app/services/input_check.py`.

**When a word counts as valid.** A word is accepted when any of these is true:
- It is found in a CAMeL Tools morphology database: MSA (calima-msa-r13), Egyptian (egy-r13), Gulf (glf-01) or Levantine (lev-01).
- It is in ArabLingo's dialect-marker list or in its dictionary.
- It is a common colloquial form:
  - expressive elongation: حلوووو is valid because حلو is valid;
  - an attached ل plus pronoun: يبغالها;
  - dialect negation: ماتقلقش.

Informal spellings (ه for ة, ا for أ) and homographs (علم) are therefore valid.

**When a word becomes a suspect.** A word found nowhere is a suspect. The checker then generates every one-edit variant that is a real word:
- a missing letter, an extra letter, a substituted letter, or two swapped letters;
- a missing space (ذهبتالى → ذهبت الى) or an extra space (المدر سة → المدرسة).

**How variants are ranked.** Each variant's weight is how likely that edit is for the input method, multiplied by how frequent the resulting word is:

| Edit | Typed text | Voice | Image (OCR) / handwriting |
|---|---|---|---|
| Neighbouring key on the Arabic keyboard | high | low | low |
| Letters that differ only by dots (ب ت ث ن ي، ج ح خ، د ذ، ر ز، س ش، ص ض، ط ظ، ع غ، ف ق، ه ة، ى ي) | medium | low | **high** |
| Similar sounds (س ص، ت ط، ذ ز ظ، ق ك …) | high | **high** | low |
| Any other substitution | very low | very low | low |

**Confidence.** Confidence = (share of the best variant among all variants) × a base value:
- base 0.92 for MSA text;
- base 0.86 when the text is dialectal, where unknown words are more often genuine dialect;
- base 0.94 for OCR and handwriting.

The confidence is reduced for very short words.

**Wrong keyboard layout.** Latin text such as `hgsghl ugd;l` is mapped through the Arabic keyboard layout to السلام عليكم. A suggestion is made only if most of the mapped words are real Arabic words. The reverse case (Arabic letters typed while meaning English) is also detected.

## Stage 2 — AI review (optional, `INPUT_CHECK_AI`)

**When the AI is called.** In `suspicious` mode (the default), the provider is called only in these cases:
- the local checker found a suspect;
- the input came from OCR or handwriting, where errors often produce real but wrong words;
- no morphology database is installed.

Typed input whose words are all valid costs no AI request, which matters on OpenRouter's free daily limit.

**What the AI receives.** The request contains the sentence, every word with its index, the suspects with their ranked variants, and the dialect evidence.

**What the AI can do:**
- confirm a local variant (the source becomes "local + AI" and the confidence is combined);
- propose a different correction;
- flag a real word that is clearly wrong in context;
- declare a suspect valid (dialect word, name, rare word), which removes the local suggestion.

**How AI replies are validated (`_validate_ai`).** A suggestion is rejected when any of these is true:
- it changes more than 1 letter of a short word, or more than 2 letters of a longer one;
- it touches a dialect-marker word (for example, it would change وش to ماذا);
- it is not a real word in the morphology database and its confidence is below 0.9.

A flag on a word that exists, such as الطلب → الطلاب, needs a confidence of at least `INPUT_CHECK_REALWORD_MIN_CONFIDENCE` (0.85). Rejected items are listed in `ai.rejected`. When no morphology data is installed, nothing can be verified locally, so the strictest threshold applies.

**Fallback.** If the AI fails, times out (`INPUT_CHECK_AI_TIMEOUT_SECONDS`) or is not connected, the local result is used and `ai.status` says why.

## Settings (`backend/.env`)

| Variable | Default | Meaning |
|---|---|---|
| `INPUT_CHECK_ENABLED` | `true` | Turns the whole feature on or off |
| `INPUT_CHECK_AI` | `suspicious` | `off` \| `suspicious` \| `always` |
| `INPUT_CHECK_MIN_CONFIDENCE` | `0.70` | Suggestions below this are not shown |
| `INPUT_CHECK_REALWORD_MIN_CONFIDENCE` | `0.85` | Minimum confidence for flags on existing words |
| `INPUT_CHECK_AI_TIMEOUT_SECONDS` | `25` | How long to wait for the AI before using the local result |

## Tests (`backend/tests/test_input_check.py`)

**Part A** runs on any machine. CAMeL Tools is replaced by a fixed lexicon and OpenRouter by a simulator, so no model data or network is needed. It covers:
- a mistyped word, a missing letter and a substituted letter;
- valid Gulf, Egyptian and colloquial expressions;
- an ambiguous word (علم);
- OCR mistakes and the wrong keyboard layout;
- thresholds and uncertain input;
- accept, keep, partial accept, choosing an alternative and dismiss;
- storing the original with the translation;
- the dashboard log;
- the AI paths: confirm, dialect veto, rejected rewrites, the real-word threshold, the error fallback, when the AI is called, and low-confidence OCR words.

**Part B** runs the same scenarios against the real CAMeL Tools databases. It is skipped when they are not installed.

## Known limits

- **Real-word errors.** A typo that produces another real word (الطلب for الطلاب) cannot be detected locally. Only the AI review catches it, and only from context.
- **Coverage of the databases.** Words that are not in the CAMeL databases or in the dialect list, such as rare dialect words and new names, can be suspects. The dialect-aware base confidence, the confidence threshold and the AI's veto keep false suggestions rare, but not impossible. The dashboard log shows how often users keep their original text, which tells the team where to raise thresholds or add words.
- **Single edits only.** Only one edit per word is generated locally. Words with several errors are left to the AI or stay unflagged.
