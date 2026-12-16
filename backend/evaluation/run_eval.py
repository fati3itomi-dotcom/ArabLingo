"""Compare the Arabic diacritization engines on the hand-annotated test set.

    cd backend && python -m evaluation.run_eval            # writes evaluation/results.json + results.md
    ENABLE_SHAKKALA=1 python -m evaluation.run_eval         # also scores Shakkala (optional extra)
"""
from __future__ import annotations

import json
import os
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app.diacritization.arabic import strip_diacritics  # noqa: E402
from app.diacritization.engines import build_registry  # noqa: E402

REGISTRY = build_registry(include_eval_only=True)
from app.diacritization.analyzer import MorphAnalyzer  # noqa: E402
from evaluation.metrics import compare, normalize_word  # noqa: E402

MSA_ENGINES = ["camel-bert-msa", "camel-mle-msa", "mishkal", "shakkala"]
DIALECT_ENGINES = ["camel-bert-msa", "camel-bert-glf", "camel-bert-egy", "camel-bert-lev", "camel-mle-egy", "mishkal"]


def core_match(gold_word: str, hyp_word: str | None) -> bool:
    if not hyp_word:
        return False
    G, H = normalize_word(gold_word), normalize_word(hyp_word)
    return [b for b, _ in G] == [b for b, _ in H] and [m for _, m in G][:-1] == [m for _, m in H][:-1]


def tie_flag(tok) -> bool:
    """True when two different lemmas share the top score (the engine could not decide)."""
    scored = [a for a in tok.alternatives if a.score is not None]
    if not scored:
        return False
    best = max(a.score for a in scored)
    return len({(a.lemma, a.pos) for a in scored if a.score >= best - 1e-6}) > 1


def main():
    data = json.loads((HERE / "testset.json").read_text(encoding="utf8"))
    engines = {}
    for name in MSA_ENGINES + DIALECT_ENGINES:
        ok, why = REGISTRY[name].available()
        engines[name] = (ok, why)
        print(f"{name:16s} {'OK' if ok else 'UNAVAILABLE: ' + str(why)}")

    analyzer = MorphAnalyzer("msa")
    results = {"engines": {k: {"available": v[0], "reason": v[1]} for k, v in engines.items()},
               "msa": {}, "items": [], "dialect": [], "generated": time.strftime("%Y-%m-%d %H:%M")}

    per_engine = {n: {"all": [0, 0, 0, 0, 0, 0, 0, 0], "homograph_hits": 0, "homograph_n": 0,
                      "gold_in_candidates": 0, "ms": 0} for n in MSA_ENGINES if engines[n][0]}
    analyzer_cover = 0
    for item in data["msa"]:
        plain = strip_diacritics(item["gold"])
        row = {"id": item["id"], "group": item["group"], "input": plain, "gold": item["gold"],
               "sense": item.get("sense"), "outputs": {}}
        tgt = item.get("target")
        if tgt is not None:
            readings = analyzer.readings(plain.split()[tgt])
            hit = any(core_match(item["gold"].split()[tgt], f) for r in readings for f in r["forms"])
            analyzer_cover += hit
            row["analyzer_has_gold_reading"] = hit
        for name, acc in per_engine.items():
            out = REGISTRY[name].diacritize(plain)
            acc["ms"] += out.elapsed_ms
            cmp_rows = compare(item["gold"], out.text)
            letters = sum(r[2] for r in cmp_rows)
            letters_nce = sum(max(r[2] - 1, 0) for r in cmp_rows)
            e = sum(r[3] for r in cmp_rows)
            e_nce = sum(r[4] for r in cmp_rows)
            words = len(cmp_rows)
            w_err = sum(not r[5] for r in cmp_rows)
            w_err_nce = sum(not r[6] for r in cmp_rows)
            a = acc["all"]
            for k, v in enumerate([letters, e, letters_nce, e_nce, words, w_err, w_err_nce, 0]):
                a[k] += v
            o = {"text": out.text, "der": round(e / letters, 3), "wer": round(w_err / words, 3)}
            if tgt is not None:
                hyp_word = cmp_rows[tgt][1]
                ok = core_match(item["gold"].split()[tgt], hyp_word)
                acc["homograph_n"] += 1
                acc["homograph_hits"] += ok
                cands = [a_.diac for t in out.tokens if strip_diacritics(t.diac) == plain.split()[tgt]
                         for a_ in t.alternatives] or ([hyp_word] if hyp_word else [])
                in_c = any(core_match(item["gold"].split()[tgt], c) for c in cands)
                acc["gold_in_candidates"] += in_c
                tok = next((t for t in out.tokens if strip_diacritics(t.diac) == plain.split()[tgt]), None)
                tied = bool(tok) and tie_flag(tok)
                acc["flagged"] = acc.get("flagged", 0) + tied
                acc["errors_flagged"] = acc.get("errors_flagged", 0) + (tied and not ok)
                o.update(target_word=hyp_word, target_correct=ok, gold_in_candidates=in_c, flagged_ambiguous=tied)
            row["outputs"][name] = o
        results["items"].append(row)

    n_h = sum(1 for i in data["msa"] if i.get("target") is not None)
    for name, acc in per_engine.items():
        L, E, Ln, En, W, We, Wn, _ = acc["all"]
        results["msa"][name] = {
            "DER": round(E / L, 3), "DER_no_case_ending": round(En / Ln, 3),
            "WER": round(We / W, 3), "WER_no_case_ending": round(Wn / W, 3),
            "homograph_accuracy": f"{acc['homograph_hits']}/{acc['homograph_n']}",
            "gold_reading_offered": f"{acc['gold_in_candidates']}/{acc['homograph_n']}",
            "avg_ms_per_sentence": round(acc["ms"] / len(data["msa"])),
            "homograph_errors": acc["homograph_n"] - acc["homograph_hits"],
            "errors_flagged_by_score_tie": acc.get("errors_flagged", 0),
            "targets_flagged_by_score_tie": acc.get("flagged", 0),
        }
    results["analyzer_gold_reading_coverage"] = f"{analyzer_cover}/{n_h}"

    # dialect: qualitative outputs + dialect identification
    try:
        from app.services.dialect_id import DialectService
        did = DialectService()
    except Exception as exc:  # pragma: no cover
        did, _ = None, exc
    for item in data["dialect"]:
        row = {**item, "outputs": {}}
        for name in DIALECT_ENGINES:
            if not engines[name][0]:
                continue
            out = REGISTRY[name].diacritize(item["text"])
            row["outputs"][name] = {"text": out.text, "unknown_tokens": [t.source for t in out.tokens if not t.known]}
        if did and did.available()[0]:
            row["dialect_id"] = did.identify(item["text"])["top"][:3]
        results["dialect"].append(row)

    # dialect identification: MADAR model alone vs decision rule (dialect word list + model)
    if did and did.available()[0]:
        exp = {"D01": "glf", "D02": "glf", "D03": "glf", "D04": "egy", "D05": "lev", "D06": "lev"}
        rows = [(strip_diacritics(i["gold"]), "msa") for i in data["msa"]] + [(i["text"], exp[i["id"]]) for i in data["dialect"]]
        model_ok = rule_ok = 0
        for text, want in rows:
            r = did.identify(text)
            model_ok += r["model"]["variety"] == want
            rule_ok += r["variety"] == want
        results["dialect_id"] = {"items": len(rows), "model_only_correct": model_ok, "rule_correct": rule_ok,
                                 "note": "In-sample: the dialect word list was written while looking at this test set."}

    (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf8")
    write_markdown(results)
    print(json.dumps(results["msa"], indent=1), "\nanalyzer coverage", results["analyzer_gold_reading_coverage"])


def write_markdown(r):
    L = ["# Diacritization evaluation — raw results", "", f"Generated {r['generated']} by `evaluation/run_eval.py`.", "",
         "| Engine | DER | DER (no case ending) | WER | WER (no case ending) | Homograph accuracy | Gold reading offered | Errors caught by tie flag | ms / sentence |",
         "|---|---|---|---|---|---|---|---|---|"]
    for n, m in r["msa"].items():
        L.append(f"| {n} | {m['DER']:.1%} | {m['DER_no_case_ending']:.1%} | {m['WER']:.1%} | {m['WER_no_case_ending']:.1%} | "
                 f"{m['homograph_accuracy']} | {m['gold_reading_offered']} | "
                 f"{m['errors_flagged_by_score_tie']}/{m['homograph_errors']} | {m['avg_ms_per_sentence']} |")
    L += ["", f"CAMeL morphological analyzer lists the gold reading for {r['analyzer_gold_reading_coverage']} ambiguous target words.", "",
          ""]
    if r.get("dialect_id"):
        d = r["dialect_id"]
        L += [f"Dialect identification (22 MSA + 6 dialect sentences): MADAR model alone {d['model_only_correct']}/{d['items']}, "
              f"decision rule {d['rule_correct']}/{d['items']} ({d['note']})", ""]
    L += ["## Per sentence", ""]
    for it in r["items"]:
        L.append(f"**{it['id']}** ({it['group']}{' — ' + it['sense'] if it.get('sense') else ''})  ")
        L.append(f"- gold: {it['gold']}")
        for n, o in it["outputs"].items():
            mark = "" if "target_correct" not in o else (" ✅" if o["target_correct"] else " ❌")
            L.append(f"- {n}: {o['text']}{mark}")
        L.append("")
    L += ["## Dialect sentences (qualitative)", ""]
    for d in r["dialect"]:
        L.append(f"**{d['id']}** {d['dialect']}: {d['text']}  (MSA: {d['msa']})")
        if d.get("dialect_id"):
            L.append("- CAMeL dialect ID: " + ", ".join(f"{x['label']} {x['score']:.2f}" for x in d["dialect_id"]))
        for n, o in d["outputs"].items():
            unk = f" — no analysis for: {' '.join(o['unknown_tokens'])}" if o["unknown_tokens"] else ""
            L.append(f"- {n}: {o['text']}{unk}")
        L.append("")
    (HERE / "results.md").write_text("\n".join(L), encoding="utf8")


if __name__ == "__main__":
    main()
