"""Score recorded provider replies on the seven ArabLingo dimensions.

    python score.py results/<run_id> --config providers.json

Writes results/<run_id>/scores.json, per_case.csv, then calls report.py to build REPORT.md
and the blind human-review sheet.

Dimensions (each 0..1, averaged over the cases where it applies):
  translation        chrF vs references + required meaning concepts; halved if a wrong-sense word appears
  context            right reading of the ambiguous word in the final text, dialect detected correctly,
                     clarification asked when (and only when) needed, homograph meanings covered
  diacritization     1 - DER of the final vocalized MSA sentence (engine + AI choices), the AI's own
                     MSA vocalization, vocalization of key words in Arabic translations
  pronunciation      dialect vocalization (same letters, per word) and transliteration similarity
  synonyms           an acceptable synonym is given; zero if a homograph / wrong-sense word is listed as a synonym
  regional           expected region + meaning pairs found in regional_usage / senses
  schema             reply parses as JSON and validates against AITranslation exactly as the app does
Every automatic metric is a proxy: use the blind human-review sheet for the final judgement.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import json
import re
import statistics
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE.parent / "backend" / "evaluation"))
from app.ai.schemas import AITranslation  # noqa: E402
from app.diacritization.arabic import normalize_for_compare, strip_diacritics  # noqa: E402
from app.diacritization.pipeline import complete_marks, rebuild, Token  # noqa: E402

DIMENSIONS = ["translation", "context", "diacritization", "pronunciation", "synonyms", "regional", "schema"]
WEIGHTS = {d: 1.0 for d in DIMENSIONS}            # equal weights — edit here if your priorities differ
VARIETY_ALIASES = {"glf": "glf", "gulf": "glf", "saudi": "glf", "najdi": "glf", "hijazi": "glf", "khaleeji": "glf",
                   "egy": "egy", "egyptian": "egy", "egypt": "egy", "lev": "lev", "levantine": "lev", "msa": "msa",
                   "modern standard arabic": "msa", "fusha": "msa", "standard": "msa"}


# ------------------------------------------------------------------ text helpers
def norm_ar(s: str) -> str:
    s = strip_diacritics(unicodedata.normalize("NFC", s or ""))
    s = re.sub("[أإآ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ـ", "")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_en(s: str) -> str:
    s = (s or "").lower().replace("’", "'")
    s = re.sub(r"[^\w\s']", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def chrf(hyp: str, ref: str, n: int = 6, beta: float = 2.0) -> float:
    """Sentence-level chrF (character n-grams 1..6, whitespace removed), 0..100."""
    h, r = hyp.replace(" ", ""), ref.replace(" ", "")
    if not h or not r:
        return 0.0
    precs, recs = [], []
    for k in range(1, n + 1):
        hg = defaultdict(int)
        rg = defaultdict(int)
        for i in range(len(h) - k + 1):
            hg[h[i:i + k]] += 1
        for i in range(len(r) - k + 1):
            rg[r[i:i + k]] += 1
        if not hg or not rg:
            continue
        overlap = sum(min(c, rg[g]) for g, c in hg.items())
        precs.append(overlap / sum(hg.values()))
        recs.append(overlap / sum(rg.values()))
    if not precs:
        return 0.0
    p, rc = sum(precs) / len(precs), sum(recs) / len(recs)
    if p + rc == 0:
        return 0.0
    return 100 * (1 + beta ** 2) * p * rc / (beta ** 2 * p + rc)


def core(w: str):
    L = normalize_for_compare(w)
    return [(b, m) for b, m in L[:-1]] + ([(L[-1][0], "")] if L else [])


def der(gold: str, hyp: str) -> float | None:
    """DER on letters (normalized conventions). None if the words/letters differ."""
    gw = [w for w in gold.split() if re.search(r"[ء-ي]", w)]
    hw = [w for w in hyp.split() if re.search(r"[ء-ي]", w)]
    if [norm_ar(x) for x in gw] != [norm_ar(x) for x in hw]:
        return None
    tot = err = 0
    for g, h in zip(gw, hw):
        G, Hh = normalize_for_compare(g), normalize_for_compare(h)
        if [b for b, _ in G] != [b for b, _ in Hh]:
            return None
        tot += len(G)
        err += sum(a[1] != b[1] for a, b in zip(G, Hh))
    return err / tot if tot else None


def text_blob(a: dict) -> str:
    parts = [a.get("translation"), a.get("meaning_in_context"), a.get("notes")]
    for s in a.get("senses") or []:
        parts += [s.get("meaning"), s.get("translation"), " ".join(s.get("regions") or [])]
    for h in a.get("homographs") or []:
        parts += [h.get("meaning"), h.get("example_translation")]
    for i in (a.get("clarification") or {}).get("interpretations") or []:
        parts += [i.get("translation"), i.get("when")]
    return norm_en(" ".join(p for p in parts if isinstance(p, str)))


def has_any(blob: str, words) -> bool:
    return any(norm_en(w) in blob for w in words)


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


# ------------------------------------------------------------------ per-reply scoring
def applicable(case: dict, frozen: dict) -> list[str]:
    """Dimensions a case tests (an invalid reply scores 0 on these, and is not counted elsewhere)."""
    x, g, refs = case.get("expect") or {}, case.get("gold") or {}, case.get("references") or {}
    dims = []
    if refs.get("translation"):
        dims.append("translation")
    if (g.get("target") and frozen.get("target_index") is not None) or x.get("variety") or x.get("clarification") is not None \
            or x.get("homograph_meanings"):
        dims.append("context")
    if g.get("vocalized") or g.get("msa_vocalized") or g.get("target_in_translation"):
        dims.append("diacritization")
    if g.get("source_vocalized_any") or x.get("transliteration_any"):
        dims.append("pronunciation")
    if x.get("synonyms_any") or x.get("not_synonyms"):
        dims.append("synonyms")
    if x.get("regions"):
        dims.append("regional")
    return dims


def apply_choices(pipeline: dict, choices: list) -> tuple[str | None, dict]:
    """Apply the AI's diacritic choices to the frozen pipeline result exactly like the app does."""
    if not pipeline or not pipeline.get("engine"):
        return None, {}
    toks = [Token(**{k: v for k, v in t.items() if k != "candidates"}) for t in pipeline["tokens"]]
    cands = {t["index"]: t["candidates"] for t in pipeline["tokens"]}
    applied = {}
    for ch in choices or []:
        if not isinstance(ch, dict):
            continue
        i = ch.get("index")
        tok = next((t for t in toks if t.index == i and t.status != "not_arabic"), None)
        if tok is None:
            continue
        if ch.get("candidate_id"):
            c = next((c for c in cands.get(i, []) if c["id"] == ch["candidate_id"]), None)
            if c:
                tok.vocalized = complete_marks(c["diac"])
                applied[i] = "candidate"
        elif ch.get("diac") and norm_ar(ch["diac"]) == norm_ar(tok.word):
            tok.vocalized = complete_marks(ch["diac"])
            applied[i] = "free"
    return rebuild(pipeline["text"], toks), applied


def score_reply(case: dict, frozen: dict, row: dict) -> dict:
    x, g, refs = case.get("expect") or {}, case.get("gold") or {}, case.get("references") or {}
    s: dict = {"id": case["id"], "category": case["category"], "repeat": row.get("repeat"),
               "latency_ms": row.get("latency_ms"), "total_ms": row.get("total_ms"), "attempts": row.get("attempts"),
               "input_tokens": row.get("input_tokens"), "output_tokens": row.get("output_tokens"),
               "usage_estimated": row.get("usage_estimated"), "transport_ok": row.get("ok"), "error": row.get("error") or row.get("parse_error")}
    parsed = row.get("parsed")
    valid, a = False, None
    if isinstance(parsed, dict):
        try:
            a = AITranslation.model_validate(parsed).model_dump()
            valid = True
        except Exception as exc:
            s["schema_errors"] = str(exc).splitlines()[0][:200]
    known = set(AITranslation.model_fields)
    s["unknown_fields"] = sorted(set(parsed or {}) - known - {"usage"}) if isinstance(parsed, dict) else []
    s["json_ok"] = isinstance(parsed, dict)
    s["schema_valid"] = valid
    s["d_schema"] = 1.0 if valid and row.get("parse_error") is None else (0.5 if valid else 0.0)
    if not valid:
        for d in applicable(case, frozen):
            s[f"d_{d}"] = 0.0
        return s

    blob = text_blob(a)
    tr = a.get("translation") or ""
    # ---------- translation
    if refs.get("translation"):
        if case["target_language"] == "ar":
            c = max(chrf(norm_ar(tr), norm_ar(r)) for r in refs["translation"])
            s["chrf"] = round(c, 1)
            s["d_translation"] = c / 100
        else:
            c = max(chrf(norm_en(tr), norm_en(r)) for r in refs["translation"])
            groups = x.get("meaning_groups") or []
            cov = sum(has_any(blob, gr) for gr in groups) / len(groups) if groups else None
            bad = [w for w in x.get("must_not") or [] if norm_en(w) in norm_en(tr)]
            s.update(chrf=round(c, 1), concept_coverage=cov, wrong_sense_words=bad)
            v = mean([c / 100, cov])
            s["d_translation"] = v * (0.5 if bad else 1.0) if v is not None else None
    # ---------- context
    parts = []
    final, applied = apply_choices(frozen.get("pipeline"), a.get("diacritic_choices"))
    s["final_vocalized"] = final
    if g.get("target") and frozen.get("target_index") is not None and final:
        ti = frozen["target_index"]
        tok = next(t for t in frozen["pipeline"]["tokens"] if t["index"] == ti)
        # find vocalized target in final text by position of its word
        fw = [w for w in final.split() if norm_ar(w) == norm_ar(tok["word"])]
        ok = bool(fw) and core(fw[0]) == core(g["target"]["vocalized"])
        s["target_reading_correct"] = ok
        s["target_choice_given"] = ti in applied
        parts.append(1.0 if ok else 0.0)
    if x.get("variety"):
        dv = VARIETY_ALIASES.get(norm_en(a.get("detected_variety") or ""), norm_en(a.get("detected_variety") or ""))
        s["variety_correct"] = dv == x["variety"]
        parts.append(1.0 if s["variety_correct"] else 0.0)
    if x.get("clarification") is not None:
        need = bool((a.get("clarification") or {}).get("needed"))
        s["clarification_correct"] = need == x["clarification"]
        parts.append(1.0 if s["clarification_correct"] else 0.0)
    if x.get("homograph_meanings"):
        hm = x["homograph_meanings"]
        s["homograph_coverage"] = sum(has_any(blob, gr) for gr in hm) / len(hm)
        parts.append(s["homograph_coverage"])
    s["d_context"] = mean(parts)
    # ---------- diacritization
    dparts = []
    if g.get("vocalized") and final:
        d = der(g["vocalized"], final)
        s["der_final"] = d
        if d is not None:
            dparts.append(1 - d)
    if g.get("msa_vocalized") and a.get("msa_equivalent_vocalized"):
        d = der(g["msa_vocalized"], a["msa_equivalent_vocalized"])
        s["der_ai_msa"] = d
        s["ai_msa_same_words"] = d is not None
        if d is not None:
            dparts.append(1 - d)
    if g.get("target_in_translation"):
        w = g["target_in_translation"]
        tv = a.get("translation_vocalized") or ""
        hits = [t for t in tv.split() if norm_ar(t) == norm_ar(w["word"])]
        ok = bool(hits) and core(hits[0]) == core(w["vocalized"])
        s["translation_keyword_vocalized_correct"] = ok
        dparts.append(1.0 if ok else 0.0)
    s["d_diacritization"] = mean(dparts)
    # ---------- pronunciation
    pparts = []
    if g.get("source_vocalized_any"):
        sv = a.get("source_vocalized") or ""
        best = 0.0
        if sv and norm_ar(sv) == norm_ar(case["input"]):
            hw = [w for w in sv.split() if re.search(r"[ء-ي]", w)]
            for var in g["source_vocalized_any"]:
                vw = [w for w in var.split() if re.search(r"[ء-ي]", w)]
                if len(vw) == len(hw):
                    best = max(best, sum(core(h) == core(v) for h, v in zip(hw, vw)) / len(vw))
        s["source_vocalized_match"] = best if sv else None
        s["source_vocalized_letters_ok"] = bool(sv) and norm_ar(sv) == norm_ar(case["input"])
        pparts.append(best)
    if x.get("transliteration_any"):
        t = re.sub(r"[^a-z ]", "", unicodedata.normalize("NFKD", a.get("transliteration") or "").encode("ascii", "ignore").decode().lower())
        sims = [difflib.SequenceMatcher(None, t, re.sub(r"[^a-z ]", "", unicodedata.normalize("NFKD", v).encode("ascii", "ignore").decode().lower())).ratio()
                for v in x["transliteration_any"]] if t else [0.0]
        s["transliteration_similarity"] = round(max(sims), 3)
        pparts.append(max(sims))
    s["d_pronunciation"] = mean(pparts)
    # ---------- synonyms
    syns = [norm_ar(y.get("word", "")) for y in a.get("synonyms") or [] if isinstance(y, dict)]
    inp = norm_ar(case["input"])
    forbidden = {norm_ar(w) for w in x.get("not_synonyms") or []}
    if len(inp.split()) == 1:
        forbidden.add(inp)
    violation = [w for w in syns if w in forbidden or (w and len(inp.split()) == 1 and w == inp)]
    s["synonym_violations"] = violation
    if x.get("synonyms_any"):
        ok_set = [norm_ar(w) for w in x["synonyms_any"]]
        hit = any(any(o == y or (len(o) > 2 and o in y) for o in ok_set) for y in syns)
        s["synonym_hit"] = hit
        s["d_synonyms"] = 0.0 if violation else (1.0 if hit else 0.0)
    elif violation:
        s["d_synonyms"] = 0.0
    else:
        s["d_synonyms"] = None
    # ---------- regional usage
    if x.get("regions"):
        items = [(norm_en(r.get("region", "")) + " " + norm_en(r.get("variety") or ""), norm_en(r.get("meaning", "")))
                 for r in a.get("regional_usage") or [] if isinstance(r, dict)]
        items += [(norm_en(" ".join(sn.get("regions") or [])), norm_en(sn.get("meaning", "") + " " + (sn.get("translation") or "")))
                  for sn in a.get("senses") or []]
        found = 0
        for exp in x["regions"]:
            if any(has_any(rg, exp["region_any"]) and has_any(mn, exp["meaning_any"]) for rg, mn in items):
                found += 1
        s["regions_found"] = f"{found}/{len(x['regions'])}"
        s["d_regional"] = found / len(x["regions"])
    else:
        s["d_regional"] = None
    s["translation_text"] = tr
    s["choices"] = a.get("diacritic_choices")
    return s


# ------------------------------------------------------------------ aggregation
def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    f, c = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def aggregate(rows: list[dict], prices: dict) -> dict:
    out = {"n_replies": len(rows)}
    for d in DIMENSIONS:
        out[d] = mean([r.get(f"d_{d}") for r in rows])
        out[f"{d}_n"] = sum(r.get(f"d_{d}") is not None for r in rows)
    ws = [(WEIGHTS[d], out[d]) for d in DIMENSIONS if out[d] is not None]
    out["overall"] = sum(w * v for w, v in ws) / sum(w for w, _ in ws) if ws else None
    lat = [r["latency_ms"] for r in rows if r.get("latency_ms") is not None and r.get("transport_ok")]
    out.update(latency_mean=mean(lat), latency_p50=pct(lat, .5), latency_p95=pct(lat, .95),
               failures=sum(not r.get("transport_ok") for r in rows), json_fail=sum(not r.get("json_ok") for r in rows),
               schema_fail=sum(not r.get("schema_valid") for r in rows))
    it = sum(r.get("input_tokens") or 0 for r in rows)
    ot = sum(r.get("output_tokens") or 0 for r in rows)
    out.update(input_tokens=it, output_tokens=ot, usage_estimated=any(r.get("usage_estimated") for r in rows))
    pi, po, preq = prices.get("price_per_1m_input_usd"), prices.get("price_per_1m_output_usd"), prices.get("price_per_request_usd")
    if pi is not None and po is not None:
        out["cost_usd"] = it / 1e6 * pi + ot / 1e6 * po
    elif preq is not None:
        out["cost_usd"] = preq * len(rows)
    else:
        out["cost_usd"] = None
    out["cost_per_1000_requests_usd"] = out["cost_usd"] / len(rows) * 1000 if out["cost_usd"] is not None and rows else None
    # key sub-metrics
    tr = [r for r in rows if "target_reading_correct" in r]
    out["homograph_reading_accuracy"] = mean([1.0 if r["target_reading_correct"] else 0.0 for r in tr])
    out["homograph_choice_rate"] = mean([1.0 if r.get("target_choice_given") else 0.0 for r in tr])
    out["der_final_mean"] = mean([r.get("der_final") for r in rows])
    out["variety_accuracy"] = mean([1.0 if r["variety_correct"] else 0.0 for r in rows if "variety_correct" in r])
    out["clarification_accuracy"] = mean([1.0 if r["clarification_correct"] else 0.0 for r in rows if "clarification_correct" in r])
    out["chrf_mean"] = mean([r.get("chrf") for r in rows])
    return out


def consistency(rows: list[dict]) -> float | None:
    by = defaultdict(list)
    for r in rows:
        by[r["id"]].append((norm_en(r.get("translation_text") or ""), json.dumps(r.get("choices"), sort_keys=True)))
    multi = [v for v in by.values() if len(v) > 1]
    if not multi:
        return None
    return mean([1.0 if len(set(v)) == 1 else 0.0 for v in multi])


def baseline(cases, frozen) -> dict:
    """Current ArabLingo without any AI: engine choices only (same for every provider)."""
    ders, tr = [], []
    for f in frozen:
        c = cases[f["id"]]
        g = c.get("gold") or {}
        if not f.get("pipeline") or not f["pipeline"].get("engine"):
            continue
        final, _ = apply_choices(f["pipeline"], [])
        if g.get("vocalized"):
            d = der(g["vocalized"], final)
            if d is not None:
                ders.append(d)
        if g.get("target") and f.get("target_index") is not None:
            tok = next(t for t in f["pipeline"]["tokens"] if t["index"] == f["target_index"])
            fw = [w for w in final.split() if norm_ar(w) == norm_ar(tok["word"])]
            tr.append(1.0 if fw and core(fw[0]) == core(g["target"]["vocalized"]) else 0.0)
    return {"der_final_mean": mean(ders), "homograph_reading_accuracy": mean(tr), "n_homographs": len(tr)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--config", default=str(HERE / "providers.json"))
    args = ap.parse_args(argv)
    run = Path(args.run_dir)
    cfg = json.loads(Path(args.config).read_text(encoding="utf8"))
    prices = {p["name"]: p for p in cfg["providers"]}
    cases = {c["id"]: c for c in json.loads((HERE / "dataset" / "cases.json").read_text(encoding="utf8"))["cases"]}
    frozen = {json.loads(l)["id"]: json.loads(l) for l in (HERE / "dataset" / "requests.frozen.jsonl").read_text(encoding="utf8").splitlines() if l.strip()}
    meta = json.loads((run / "run_meta.json").read_text(encoding="utf8"))
    results, per_case = {}, []
    for f in sorted(run.glob("*.jsonl")):
        name = f.stem
        rows = [score_reply(cases[r["id"]], frozen[r["id"]], r) for r in map(json.loads, f.read_text(encoding="utf8").splitlines()) if r.get("id") in cases]
        agg = aggregate(rows, prices.get(name, {}))
        agg["consistency"] = consistency(rows)
        by_cat = defaultdict(list)
        for r in rows:
            by_cat[r["category"]].append(r)
        agg["by_category"] = {k: {d: mean([r.get(f"d_{d}") for r in v]) for d in DIMENSIONS} | {"n": len(v)} for k, v in by_cat.items()}
        results[name] = agg
        for r in rows:
            per_case.append({"provider": name, **{k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v) for k, v in r.items()}})
    scores = {"meta": meta, "providers": results, "baseline_no_ai": baseline(cases, list(frozen.values())), "weights": WEIGHTS}
    (run / "scores.json").write_text(json.dumps(scores, ensure_ascii=False, indent=1), encoding="utf8")
    keys = sorted({k for r in per_case for k in r})
    with open(run / "per_case.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(per_case)
    import report
    report.build(run, scores, cases, cfg)
    print(f"Scores: {run / 'scores.json'}\nReport: {run / 'REPORT.md'}\nHuman review sheet: {run / 'human_review.csv'}")


if __name__ == "__main__":
    main()
