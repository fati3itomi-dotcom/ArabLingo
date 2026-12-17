"""Orchestration: local linguistic analysis -> AI provider -> validated, persisted result."""
from __future__ import annotations

import logging
import re

from sqlalchemy.orm import Session

from ..ai.base import IntegrationMissing, ProviderError
from ..ai.registry import get_provider
from ..ai.schemas import (DialectEvidence, LinguisticContext, TokenEvidence, TranslateRequest, WordDetailsRequest)
from ..db.models import TranslationResult
from ..diacritization.arabic import has_arabic, normalize_for_compare, strip_diacritics
from ..diacritization.pipeline import PIPELINE, PipelineResult, core, tokenize
from ..config import get_settings
from .dialect_id import DIAC_VARIETY, DialectService, dialect_markers

log = logging.getLogger(__name__)
DIALECT = DialectService()
DIALECT_CODES = set(DIAC_VARIETY)             # varieties the AI may report in detected_variety
ARABIC_TARGET_VARIETY = {"msa": "msa", "glf": "glf", "egy": "egy", "lev": "lev", "iraqi": "iraqi",
                         "maghrebi": "maghrebi", "yemeni": "yemeni", "sudanese": "sudanese"}


def detect_script(text: str) -> str:
    ar = len(re.findall(r"[ء-ي]", text))
    la = len(re.findall(r"[A-Za-z]", text))
    if ar and la:
        return "mixed" if min(ar, la) / max(ar, la) > 0.2 else ("arabic" if ar > la else "latin")
    return "arabic" if ar else ("latin" if la else "other")


def _norm(t: str) -> str:
    return re.sub(r"[^ء-يA-Za-z0-9 ]", "", strip_diacritics(t)).strip()


def _low_memory_detection(text: str, variety: str, source: str) -> dict:
    """Dialect evidence when the MADAR model is not loaded (LOW_MEMORY=true): dialect words or the AI."""
    from .dialect_id import VARIETY_LABEL
    reason = {"markers": "Dialect words found in the text (the MADAR model is not loaded on this server).",
              "ai": "Identified by the AI (the MADAR model is not loaded on this server)."}[source]
    return {"is_msa": variety == "msa", "variety": variety, "variety_label": VARIETY_LABEL.get(variety, variety),
            "variety_score": 0.0, "decision_reason": reason, "markers": dialect_markers(text), "model": None,
            "varieties": [], "top": [], "low_confidence": True, "source": source}


def identify_variety(text: str, source_dialect: str) -> tuple[str, dict | None, str | None]:
    """Returns (variety, dialect_detection or None, user_override or None)."""
    if get_settings().low_memory and not DIALECT.available()[0]:
        if source_dialect and source_dialect not in ("auto", ""):
            return source_dialect, None, source_dialect
        markers = dialect_markers(text)
        if markers:                     # majority vote of the dialect-specific words
            counts: dict[str, int] = {}
            for m in markers:
                for v in m["varieties"]:
                    counts[v] = counts.get(v, 0) + 1
            best = sorted(counts, key=lambda v: (-counts[v], v))[0]
            return best, _low_memory_detection(text, best, "markers"), None
        return "msa", None, None        # provisional: the AI may identify a dialect (see translate())
    if source_dialect and source_dialect not in ("auto", ""):
        det = None
        if DIALECT.available()[0]:
            det = DIALECT.identify(text)
        return source_dialect, det, source_dialect
    if not DIALECT.available()[0]:
        return "msa", None, None
    det = DIALECT.identify(text)
    return det["variety"], det, None


def context_from(script: str, det: dict | None, override: str | None, res: PipelineResult | None) -> LinguisticContext:
    d = None
    if det:
        d = DialectEvidence(variety=det["variety"], variety_score=det["variety_score"], low_confidence=det["low_confidence"],
                            top=det["top"][:5], user_override=override)
    elif override:
        d = DialectEvidence(variety=override, variety_score=1.0, low_confidence=False, user_override=override)
    toks = [TokenEvidence.model_validate(t) for t in PIPELINE.evidence(res)] if res else []
    return LinguisticContext(script=script, dialect=d, tokens=toks)


def agreement(pipeline_text: str | None, ai_text: str | None) -> dict | None:
    """Token-level agreement between the pipeline's vocalization and the AI's own vocalization."""
    if not pipeline_text or not ai_text:
        return None
    a = [w for w in tokenize(pipeline_text) if has_arabic(w)]
    b = [w for w in tokenize(ai_text) if has_arabic(w)]
    if [strip_diacritics(x) for x in a] != [strip_diacritics(x) for x in b]:
        return {"comparable": False, "note": "AI vocalization uses different words — not comparable."}
    diff = [i for i, (x, y) in enumerate(zip(a, b)) if core(x) != core(y)]
    return {"comparable": True, "tokens": len(a), "disagreements": diff,
            "agree_ratio": round(1 - len(diff) / max(len(a), 1), 3)}


def homograph_readings(res: PipelineResult | None, single_word: bool) -> list[dict]:
    """Real readings from the morphology DB for ambiguous tokens (or the single input word)."""
    if not res or res.engine is None and not single_word:
        return []
    an = PIPELINE.analyzer("msa")
    if not an.available()[0]:
        return []
    out = []
    for t in res.tokens:
        if t.status == "not_arabic":
            continue
        if single_word or t.status in ("ambiguous", "engines_disagree"):
            readings = an.readings(t.word, 10)
            lemmas = {r["lemma"] for r in readings}
            if readings and (len(lemmas) > 1 or single_word):
                out.append({"index": t.index, "word": t.word, "chosen": t.vocalized,
                            "readings": [{k: r[k] for k in ("diac", "lemma", "pos", "pos_label", "gloss", "forms")}
                                         for r in readings],
                            "source": "CAMeL Tools morphological analyzer (calima-msa-r13)"})
    return out


def _ai_block(fn, req):
    provider = get_provider()
    try:
        data = fn(req)
        return {"status": "ok", "data": data}
    except IntegrationMissing as exc:
        return {**exc.as_dict(), "data": None}
    except ProviderError as exc:
        log.warning("AI provider error: %s", exc)
        return {"status": "error", "message": str(exc), "data": None}
    finally:
        pass


def _pipeline(text: str, variety: str):
    try:
        return PIPELINE.run(text, DIAC_VARIETY.get(variety, variety)), None
    except Exception as exc:  # engine missing
        return None, str(exc)


def translate(db: Session, body) -> dict:
    provider = get_provider()
    text = body.text.strip()
    script = detect_script(text)
    detection = {"script": script, "language": None, "dialect": None, "user_override": None}
    src_res = None
    pipeline_error = None
    variety = None
    if script in ("arabic", "mixed"):
        variety, det, override = identify_variety(text, body.source_dialect)
        detection.update(language="ar", dialect=det, user_override=override, variety=variety)
        src_res, pipeline_error = _pipeline(text, variety)
    else:
        detection["language"] = body.source_language if body.source_language != "auto" else None

    ctx = context_from(script, detection["dialect"], detection["user_override"], src_res)
    req = TranslateRequest(text=text, input_method=body.input_method, source_language=body.source_language,
                           source_dialect=variety or body.source_dialect, target_language=body.target_language,
                           target_dialect=body.target_dialect, ui_language=body.ui_language, context=ctx)
    ai = _ai_block(provider.translate, req)
    data = ai["data"]

    msa = None
    target_diac = None
    if data is not None and get_settings().low_memory and script in ("arabic", "mixed") \
            and not detection["user_override"] and data.detected_variety in DIALECT_CODES \
            and data.detected_variety != variety:
        # no MADAR model on this server: the AI's dialect identification decides, and the local
        # pipeline is re-run for that variety (dialects have no local diacritizer -> AI vocalization)
        variety = data.detected_variety
        detection.update(variety=variety, dialect=_low_memory_detection(text, variety, "ai"))
        src_res, pipeline_error = _pipeline(text, variety)
    if data is not None:
        if src_res:
            ai["rejected_choices"] = PIPELINE.apply_ai(src_res, data.diacritic_choices)
            PIPELINE.apply_ai_vocalized_dialect(src_res, data.source_vocalized)
        if data.detected_language and not detection["language"]:
            detection["language"] = data.detected_language
        # fully vocalized MSA equivalent
        if data.msa_equivalent:
            same = src_res is not None and variety == "msa" and _norm(data.msa_equivalent) == _norm(text)
            m_res = src_res if same else _pipeline(data.msa_equivalent, "msa")[0]
            if m_res and not same:
                ai.setdefault("rejected_choices", []).extend(PIPELINE.apply_ai(m_res, data.msa_diacritic_choices))
            msa = {"text": data.msa_equivalent,
                   "vocalized": m_res.vocalized if m_res else data.msa_equivalent_vocalized,
                   "diacritization": m_res.as_dict() if m_res else None,
                   "ai_vocalized": data.msa_equivalent_vocalized,
                   "agreement": agreement(m_res.vocalized if m_res else None, data.msa_equivalent_vocalized),
                   "same_as_input": same}
        # Arabic target: vocalize the translation
        if body.target_language == "ar" and data.translation and has_arabic(data.translation):
            tv = ARABIC_TARGET_VARIETY.get(body.target_dialect or "msa", "msa")
            t_res, _ = _pipeline(data.translation, tv)
            if t_res and t_res.engine is None:
                PIPELINE.apply_ai_vocalized_dialect(t_res, data.translation_vocalized)
            target_diac = t_res.as_dict() if t_res else None

    single = src_res is not None and len([t for t in src_res.tokens if t.status != "not_arabic"]) == 1
    result = {
        "kind": "translation",
        "demo": provider.mode == "demo",
        "provider": provider.health(),
        "input": {"text": text, "method": body.input_method, "source_language": body.source_language,
                  "source_dialect": body.source_dialect, "target_language": body.target_language,
                  "target_dialect": body.target_dialect},
        "detection": detection,
        "source_diacritization": src_res.as_dict() if src_res else None,
        "pipeline_error": pipeline_error,
        "ai": {k: (v.model_dump() if hasattr(v, "model_dump") else v) for k, v in ai.items()},
        "msa": msa,
        "target_diacritization": target_diac,
        "homographs": homograph_readings(src_res, single),
    }
    row = TranslationResult(kind="translation", input_text=text, input_method=body.input_method,
                            source_language=detection["language"] or body.source_language,
                            source_dialect=variety, target_language=body.target_language,
                            target_dialect=body.target_dialect, ai_provider=provider.name,
                            ai_status=ai["status"], result=result)
    db.add(row)
    db.commit()
    link = getattr(body, "input_check_id", None)
    if link:
        from .input_check import link_translation
        from sqlalchemy.orm.attributes import flag_modified
        result["input_check"] = link_translation(db, link, text, row.id)
        row.result = result
        flag_modified(row, "result")          # same dict object, mutated in place
        db.commit()
    result["id"] = row.id
    result["created_at"] = row.created_at.isoformat()
    return result


def word_details(db: Session, body) -> dict:
    provider = get_provider()
    word = body.word.strip()
    sentence = (body.sentence or "").strip() or None
    script = detect_script(word)
    detection = {"script": script, "language": "ar" if script != "latin" else None, "dialect": None, "user_override": None}
    res = None
    variety = body.dialect or "auto"
    if script in ("arabic", "mixed"):
        variety, det, override = identify_variety(sentence or word, body.dialect or "auto")
        detection.update(dialect=det, user_override=override, variety=variety)
        res, _ = _pipeline(sentence or word, variety)
    ctx = context_from(script, detection["dialect"], detection["user_override"], res)
    req = WordDetailsRequest(word=word, sentence=sentence, dialect=variety, target_language=body.target_language,
                             ui_language=body.ui_language, context=ctx)
    ai = _ai_block(provider.word_details, req)
    data = ai["data"]
    if data is not None and res:
        ai["rejected_choices"] = PIPELINE.apply_ai(res, data.diacritic_choices)
        PIPELINE.apply_ai_vocalized_dialect(res, data.source_vocalized)
    # readings for the word itself (always, even in a sentence)
    readings = []
    an = PIPELINE.analyzer("msa")
    if script != "latin" and an.available()[0]:
        target_tok = strip_diacritics(word.split()[0]) if word else word
        rds = an.readings(target_tok, 12)
        readings = [{"index": 0, "word": target_tok, "chosen": None,
                     "readings": [{k: r[k] for k in ("diac", "lemma", "pos", "pos_label", "gloss", "forms")} for r in rds],
                     "source": "CAMeL Tools morphological analyzer (calima-msa-r13)"}] if rds else []
        if res:
            tok = next((t for t in res.tokens if strip_diacritics(t.word) == target_tok), None)
            if tok and readings:
                readings[0]["chosen"] = tok.vocalized
                readings[0]["index"] = tok.index
    msa = None
    if data is not None and data.msa_equivalent:
        m_res, _ = _pipeline(data.msa_equivalent, "msa")
        msa = {"text": data.msa_equivalent, "vocalized": m_res.vocalized if m_res else data.msa_equivalent_vocalized,
               "diacritization": m_res.as_dict() if m_res else None, "ai_vocalized": data.msa_equivalent_vocalized,
               "agreement": agreement(m_res.vocalized if m_res else None, data.msa_equivalent_vocalized)}
    result = {
        "kind": "word_details", "demo": provider.mode == "demo", "provider": provider.health(),
        "input": {"word": word, "sentence": sentence, "dialect": body.dialect, "target_language": body.target_language},
        "detection": detection, "source_diacritization": res.as_dict() if res else None,
        "ai": {k: (v.model_dump() if hasattr(v, "model_dump") else v) for k, v in ai.items()},
        "msa": msa, "homographs": readings,
    }
    row = TranslationResult(kind="word_details", input_text=word if not sentence else f"{word} | {sentence}",
                            source_language="ar" if script != "latin" else None, source_dialect=variety,
                            target_language=body.target_language, ai_provider=provider.name, ai_status=ai["status"],
                            result=result)
    db.add(row)
    db.commit()
    result["id"] = row.id
    result["created_at"] = row.created_at.isoformat()
    return result
