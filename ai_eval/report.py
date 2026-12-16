"""Build REPORT.md and a blind human-review sheet from scores.json (called by score.py)."""
from __future__ import annotations

import csv
import json
import random
from pathlib import Path

DIM_LABEL = {
    "translation": "Translation accuracy", "context": "Contextual understanding", "diacritization": "Diacritization",
    "pronunciation": "Pronunciation", "synonyms": "Synonyms", "regional": "Regional usage", "schema": "JSON / schema compatibility",
}
CAT_LABEL = {"msa_homograph": "MSA homographs", "msa_general": "MSA general", "saudi": "Saudi", "egyptian": "Egyptian",
             "regional_word": "Regional words", "needs_clarification": "Needs clarification", "en_to_arabic": "English → Arabic"}


def f(v, kind="pct"):
    if v is None:
        return "—"
    if kind == "pct":
        return f"{v * 100:.1f}%"
    if kind == "ms":
        return f"{v:,.0f} ms"
    if kind == "usd":
        return f"${v:,.4f}"
    return str(v)


def build(run: Path, scores: dict, cases: dict, cfg: dict):
    meta, P = scores["meta"], scores["providers"]
    names = list(P)
    sim = meta.get("simulated")
    L = []
    if sim:
        L += ["> **HARNESS SELF-TEST — NOT A MODEL EVALUATION.** These numbers come from offline mock providers that",
              "> read the answer key. They only show that the pipeline (run → score → report) works.", ""]
    L += ["# ArabLingo — AI provider comparison", "",
          f"- Run: `{meta['run_id']}` ({meta['started']} → {meta.get('finished', '?')})",
          f"- Cases: {meta['n_cases']} × {meta['repeats']} repeat(s) — dataset `{meta['cases_sha']}`, frozen requests `{meta['frozen_sha']}`, prompt `{meta['prompt_sha']}`",
          "- Providers:"]
    for p in meta["providers"]:
        L.append(f"  - **{p['name']}** — kind `{p['kind']}`, model `{p.get('model', '—')}`, temperature {p.get('temperature', '—')}, "
                 f"max output {p.get('max_output_tokens', '—')}")
    L += ["", "## 1. Summary", "", "| Dimension | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for d in DIM_LABEL:
        L.append(f"| {DIM_LABEL[d]} | " + " | ".join(f(P[n][d]) for n in names) + " |")
    L.append("| **Overall (equal weights)** | " + " | ".join(f"**{f(P[n]['overall'])}**" for n in names) + " |")
    L += ["", "### Key measurements", "", "| Measurement | No AI (current pipeline) | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
    b = scores["baseline_no_ai"]
    rows = [("Ambiguous word read correctly (16 homograph sentences)", "homograph_reading_accuracy", "pct", b.get("homograph_reading_accuracy")),
            ("AI gave an explicit choice for the ambiguous word", "homograph_choice_rate", "pct", None),
            ("Final MSA DER (lower is better)", "der_final_mean", "pct", b.get("der_final_mean")),
            ("Dialect / variety detected correctly", "variety_accuracy", "pct", None),
            ("Clarification asked when (and only when) needed", "clarification_accuracy", "pct", None),
            ("chrF vs reference translations (0–100)", "chrf_mean", "num", None),
            ("Same answer across repeats", "consistency", "pct", None)]
    for label, k, kind, base in rows:
        vals = [f(P[n].get(k)) if kind == "pct" else (f"{P[n][k]:.1f}" if P[n].get(k) is not None else "—") for n in names]
        L.append(f"| {label} | {f(base) if base is not None else '—'} | " + " | ".join(vals) + " |")
    L += ["", "## 2. Response time and reliability", "", "| | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for label, k, kind in [("Mean latency", "latency_mean", "ms"), ("Median (p50)", "latency_p50", "ms"), ("p95", "latency_p95", "ms"),
                           ("Transport failures (after retries)", "failures", "num"), ("Replies that are not JSON", "json_fail", "num"),
                           ("Replies that fail the schema", "schema_fail", "num")]:
        L.append(f"| {label} | " + " | ".join(f(P[n].get(k), kind) if kind != "num" else str(P[n].get(k)) for n in names) + " |")
    L += ["", "## 3. Estimated cost", "", "| | " + " | ".join(names) + " |", "|---|" + "---|" * len(names),
          "| Input tokens | " + " | ".join(f"{P[n]['input_tokens']:,}" for n in names) + " |",
          "| Output tokens | " + " | ".join(f"{P[n]['output_tokens']:,}" for n in names) + " |",
          "| Token counts | " + " | ".join("estimated (chars ÷ 3.5)" if P[n]["usage_estimated"] else "reported by provider" for n in names) + " |",
          "| Cost of this run | " + " | ".join(f(P[n]["cost_usd"], "usd") for n in names) + " |",
          "| Cost per 1,000 translations | " + " | ".join(f(P[n]["cost_per_1000_requests_usd"], "usd") for n in names) + " |",
          "", "Prices come from `price_per_1m_input_usd` / `price_per_1m_output_usd` (or `price_per_request_usd`) in the config — "
              "copy them from each provider's pricing page on the day of the run. \"—\" means no price was entered.", ""]
    L += ["## 4. By category", ""]
    for n in names:
        L += [f"### {n}", "", "| Category | n | " + " | ".join(DIM_LABEL[d] for d in DIM_LABEL) + " |", "|---|---|" + "---|" * len(DIM_LABEL)]
        for cat, v in P[n]["by_category"].items():
            L.append(f"| {CAT_LABEL.get(cat, cat)} | {v['n']} | " + " | ".join(f(v[d]) for d in DIM_LABEL) + " |")
        L.append("")
    L += ["## 5. Worst cases (lowest average score)", ""]
    import csv as _csv
    pc = list(_csv.DictReader(open(run / "per_case.csv", encoding="utf-8-sig")))
    for n in names:
        rs = [r for r in pc if r["provider"] == n]

        def avg(r):
            v = [float(r[f"d_{d}"]) for d in DIM_LABEL if r.get(f"d_{d}") not in (None, "")]
            return sum(v) / len(v) if v else 0
        worst = sorted(rs, key=avg)[:8]
        L += [f"**{n}**", "", "| Case | Input | Score | Translation | Problem |", "|---|---|---|---|---|"]
        for r in worst:
            prob = r.get("error") or r.get("schema_errors") or r.get("wrong_sense_words") or ""
            if r.get("target_reading_correct") == "False":
                prob = (prob + " wrong reading of the ambiguous word").strip()
            L.append(f"| {r['id']} | {cases[r['id']]['input']} | {avg(r) * 100:.0f}% | {(r.get('translation_text') or '')[:60]} | {str(prob)[:80]} |")
        L.append("")
    L += ["## 6. Human review", "",
          "Automatic scores are proxies. Linguistic experts should fill `human_review.csv` (providers are anonymised as",
          "Model X / Model Y; the key is in `human_review_key.json` — open it only after scoring).", "",
          "| Human criterion (1–5) | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for c in ["Translation accuracy", "Contextual meaning", "Diacritics / pronunciation", "Synonyms", "Regional usage", "Would you trust it in the app?"]:
        L.append(f"| {c} | " + " | ".join("_to fill_" for _ in names) + " |")
    L += ["", "## 7. Decision", "", "_To be written by the team after the human review._", "",
          "| Question | Answer |", "|---|---|",
          "| Which provider is more accurate on Saudi and Egyptian input? | |",
          "| Which provider resolves ambiguous words better? | |",
          "| Is the latency acceptable for interactive use (target p95 < ? s)? | |",
          "| Monthly cost at expected volume (translations/month × cost per 1,000) | |",
          "| Data-protection / hosting constraints (region, retention, contracts) | |",
          "| Selected provider and reason | |", "",
          "## Method notes", "",
          "- Identical frozen requests (built with ArabLingo's own pipeline), identical system prompt (`prompt.md`), settings from the config.",
          "- Diacritization is scored on the text the app would display: engine vocalization + the AI's validated choices.",
          "- Dialect vocalization and transliteration checks are lenient; dialect pronunciation varies by speaker.",
          "- The dataset was written by the development team and should be reviewed by a linguist before decisions are made.",
          f"- Weights: {scores['weights']}"]
    (run / "REPORT.md").write_text("\n".join(L) + "\n", encoding="utf8")
    _human_sheet(run, names, cases)


def _human_sheet(run: Path, names: list[str], cases: dict):
    rnd = random.Random(f"blind-{run.name}")
    labels = ["Model X", "Model Y", "Model Z", "Model W"][: len(names)]
    shuffled = names[:]
    rnd.shuffle(shuffled)
    key = dict(zip(labels, shuffled))
    (run / "human_review_key.json").write_text(json.dumps(key, indent=1), encoding="utf8")
    replies = {}
    for n in names:
        for line in (run / f"{n}.jsonl").read_text(encoding="utf8").splitlines():
            r = json.loads(line)
            if r.get("repeat", 1) == 1:
                replies[(n, r["id"])] = r.get("parsed") or {}
    cols = ["case", "category", "input", "reference"]
    for lab in labels:
        cols += [f"{lab} translation", f"{lab} MSA", f"{lab} meaning", f"{lab} synonyms", f"{lab} regional",
                 f"{lab} score translation (1-5)", f"{lab} score context (1-5)", f"{lab} score diacritics (1-5)",
                 f"{lab} score synonyms (1-5)", f"{lab} score regional (1-5)", f"{lab} comment"]
    with open(run / "human_review.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for cid, c in cases.items():
            row = [cid, c["category"], c["input"], " | ".join((c.get("references") or {}).get("translation", []))]
            for lab in labels:
                a = replies.get((key[lab], cid), {})
                syn = ", ".join(s.get("word", "") for s in a.get("synonyms") or [] if isinstance(s, dict))
                reg = "; ".join(f"{r.get('region')}: {r.get('meaning')}" for r in a.get("regional_usage") or [] if isinstance(r, dict))
                row += [a.get("translation", ""), a.get("msa_equivalent_vocalized") or a.get("msa_equivalent", ""),
                        a.get("meaning_in_context", ""), syn, reg, "", "", "", "", "", ""]
            w.writerow(row)
