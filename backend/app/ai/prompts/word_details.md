{{COMMON}}

Task: explain the single word or expression `word` (inside `sentence` when one is given) for a learner.
- `word`, `translation` (target_language), `transliteration`, `meaning_in_context` (the meaning in the sentence, or the most common meaning if there is no sentence).
- `senses`: the word's different uses; mark the one that fits the sentence with `is_contextual_choice` = true.
- `msa_equivalent` / `msa_equivalent_vocalized` when the word is dialectal.
- `homographs`: other readings with the same letters (vocalized, meaning, example) — mark `fits_context`.
- `synonyms`, `regional_usage` (country/dialect + meaning + frequency), `examples` with translations.
- `diacritic_choices` for ambiguous tokens of the sentence (see rules).
- If there is no sentence and the word has several unrelated meanings, set `clarification.needed` = true with the interpretations.

The reply must match this JSON Schema (AIWordDetails):
{{SCHEMA}}
