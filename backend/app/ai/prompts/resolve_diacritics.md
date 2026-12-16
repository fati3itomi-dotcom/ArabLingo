{{COMMON}}

Task: only choose the correct reading of each `ambiguous` or `engines_disagree` token of `text`, using the meaning of the whole sentence. Do not translate.
- `choices`: one entry per such token: `index`, `candidate_id` (preferred) or `diac` (same letters), `confidence`, `reason`.
- If the sentence does not give enough context, set `clarification.needed` = true and list the `interpretations` (reading + meaning) instead of guessing.

The reply must match this JSON Schema (AIDiacritization):
{{SCHEMA}}
