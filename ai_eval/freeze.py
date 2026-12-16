"""Build the exact requests ArabLingo would send to an AI provider, once, and freeze them.

Every provider later receives byte-identical requests from requests.frozen.jsonl, so the
comparison is fair. The request is built with the app's own code (dialect identification,
diacritization pipeline, context builder) — the same steps as POST /api/translate — but
NOTHING is sent anywhere and no provider or API key is used.

    cd ai_eval && python freeze.py            # needs the backend's Python environment (CAMeL Tools data)

Outputs
  dataset/requests.frozen.jsonl   one line per case: {id, request, pipeline, target_index, ...}
  dataset/freeze_report.md        validation: gold lemma present among candidates, variety detection, etc.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import unicodedata
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("PRELOAD_MODELS", "false")

from app.ai.schemas import TranslateRequest  # noqa: E402
from app.diacritization.arabic import strip_diacritics  # noqa: E402
from app.services import translate as svc  # noqa: E402  (read-only use of the app's request builder)

NFC = lambda s: unicodedata.normalize("NFC", s) if isinstance(s, str) else s


def build_request(case: dict):
    """Mirror of app/services/translate.translate() up to the provider call."""
    text = case["input"].strip()
    script = svc.detect_script(text)
    detection = {"script": script, "language": None, "dialect": None, "user_override": None}
    src_res, variety = None, None
    source_dialect = case.get("source_dialect", "auto")
    if script in ("arabic", "mixed"):
        variety, det, override = svc.identify_variety(text, source_dialect)
        detection.update(language="ar", dialect=det, user_override=override, variety=variety)
        src_res, _err = svc._pipeline(text, variety)
    ctx = svc.context_from(script, detection["dialect"], detection["user_override"], src_res)
    req = TranslateRequest(text=text, input_method="text", source_language=case.get("source_language", "auto"),
                           source_dialect=variety or source_dialect, target_language=case["target_language"],
                           target_dialect=case.get("target_dialect") if case["target_language"] == "ar" else None,
                           ui_language="en", context=ctx)
    return req, src_res, detection


def main():
    data = json.loads((HERE / "dataset" / "cases.json").read_text(encoding="utf8"))
    out, report, problems = [], [], 0
    for case in data["cases"]:
        req, res, det = build_request(case)
        target_index, gold_lemma_offered, target_status = None, None, None
        tgt = (case.get("gold") or {}).get("target")
        if tgt and res:
            tok = next((t for t in res.tokens if strip_diacritics(t.word) == tgt["word"]), None)
            if tok:
                target_index = tok.index
                target_status = tok.status
                gold_lemma_offered = any(NFC(c.lemma) == NFC(tgt["lemma"]) for c in tok.candidates)
                in_request = any(NFC(c.lemma) == NFC(tgt["lemma"]) for t in req.context.tokens if t.index == tok.index
                                 for c in t.candidates)
                if not gold_lemma_offered or not in_request:
                    problems += 1
                    report.append(f"- ❌ {case['id']}: gold lemma {tgt['lemma']} not among the candidates sent to the AI")
            else:
                problems += 1
                report.append(f"- ❌ {case['id']}: target word {tgt['word']} not found in tokens")
        want = (case.get("expect") or {}).get("variety")
        got = det.get("variety")
        if want and got and want != got:
            report.append(f"- ⚠️ {case['id']}: ArabLingo detects '{got}', case expects '{want}' (the request is sent as detected — same for every provider)")
        body = json.loads(req.model_dump_json())
        out.append({
            "id": case["id"], "category": case["category"], "request": body,
            "pipeline": res.as_dict() if res else None,
            "detected_variety": got, "target_index": target_index, "target_status": target_status,
            "gold_lemma_offered": gold_lemma_offered,
        })
    lines = [json.dumps(o, ensure_ascii=False, sort_keys=True) for o in out]
    blob = "\n".join(lines) + "\n"
    (HERE / "dataset" / "requests.frozen.jsonl").write_text(blob, encoding="utf8")
    digest = hashlib.sha256(blob.encode()).hexdigest()[:16]
    cases_digest = hashlib.sha256((HERE / "dataset" / "cases.json").read_bytes()).hexdigest()[:16]
    amb = sum(1 for o in out if o["target_status"] in ("ambiguous", "engines_disagree"))
    tg = sum(1 for o in out if o["target_index"] is not None)
    md = [f"# Freeze report", "", f"- cases: {len(out)}", f"- cases.json sha256[:16]: `{cases_digest}`",
          f"- requests.frozen.jsonl sha256[:16]: `{digest}`",
          f"- homograph targets flagged ambiguous by the local pipeline: {amb}/{tg}",
          f"- problems: {problems}", "", "## Notes", ""] + (report or ["- none"])
    (HERE / "dataset" / "freeze_report.md").write_text("\n".join(md) + "\n", encoding="utf8")
    print("\n".join(md))
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
