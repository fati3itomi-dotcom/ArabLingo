{{COMMON}}

Task: translate `text` from `source_language`/`source_dialect` into `target_language` (and `target_dialect` when the target is Arabic).
- `translation`: the translation. If the target is Arabic, write it in the requested dialect and give `translation_vocalized`.
- If the input is Arabic dialect: give `source_vocalized` (same letters, dialect pronunciation) and `transliteration`.
- If the input is dialectal or not Arabic: give `msa_equivalent` and `msa_equivalent_vocalized`.
- `meaning_in_context`, `senses`, `synonyms`, `homographs`, `regional_usage`, `examples` as described in the schema.
- `diacritic_choices`: one entry per ambiguous / engines_disagree token (see rules).
- If the context is not enough to decide the meaning (e.g. a single ambiguous word), set `clarification.needed` = true, ask one short question and list the `interpretations`. Do not guess.

The reply must match this JSON Schema (AITranslation):
{{SCHEMA}}
