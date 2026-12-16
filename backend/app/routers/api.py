"""Public API used by the ArabLingo app."""
from __future__ import annotations

import base64
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..ai.base import IntegrationMissing, ProviderError
from ..ai.registry import get_provider
from ..ai.schemas import (AIDiacritization, AIInputCheck, AITranslation, AIWordDetails, DiacritizeRequest,
                          InputCheckRequest, LinguisticContext, TranslateRequest, WordDetailsRequest)
from ..config import get_settings
from ..db.models import Correction, DictionaryEntry, Favorite, TranslationResult
from ..db.session import get_db
from ..diacritization.arabic import strip_diacritics
from ..diacritization.pipeline import PIPELINE
from ..services import input_check as checker
from ..services import translate as svc
from ..services.dialect_id import VARIETY_LABEL, DialectService
from ..services.media import ASRService, HandwritingService, OCRService, TTSService

router = APIRouter(prefix="/api")
S = get_settings()
DIALECT = DialectService()

LANGUAGES = [
    {"code": "ar", "name": "Arabic", "native": "العربية"}, {"code": "en", "name": "English", "native": "English"},
    {"code": "fr", "name": "French", "native": "Français"}, {"code": "es", "name": "Spanish", "native": "Español"},
    {"code": "de", "name": "German", "native": "Deutsch"}, {"code": "tr", "name": "Turkish", "native": "Türkçe"},
    {"code": "ur", "name": "Urdu", "native": "اردو"}, {"code": "id", "name": "Indonesian", "native": "Bahasa Indonesia"},
    {"code": "zh", "name": "Chinese", "native": "中文"},
]
DIALECTS = [
    {"code": "msa", "name": "Modern Standard Arabic", "native": "العربية الفصحى", "diacritizer": True},
    {"code": "glf", "name": "Saudi / Gulf", "native": "اللهجة السعودية / الخليجية", "diacritizer": False},
    {"code": "egy", "name": "Egyptian", "native": "اللهجة المصرية", "diacritizer": True},
    {"code": "lev", "name": "Levantine", "native": "اللهجة الشامية", "diacritizer": False},
    {"code": "iraqi", "name": "Iraqi", "native": "اللهجة العراقية", "diacritizer": False},
    {"code": "maghrebi", "name": "Maghrebi", "native": "اللهجة المغاربية", "diacritizer": False},
    {"code": "yemeni", "name": "Yemeni", "native": "اللهجة اليمنية", "diacritizer": False},
    {"code": "sudanese", "name": "Sudanese", "native": "اللهجة السودانية", "diacritizer": False},
]
DIALECT_CODES = {d["code"] for d in DIALECTS}
CATEGORIES = ["word_recognition", "translation", "meaning", "diacritics", "dialect_identification", "synonym",
              "regional_usage", "example"]


def _missing(exc: IntegrationMissing):
    return JSONResponse(status_code=501, content=exc.as_dict())


def _client(x_client_id: str | None) -> str:
    if not x_client_id or len(x_client_id) < 8 or len(x_client_id) > 64:
        raise HTTPException(400, "X-Client-Id header (8–64 chars) is required")
    return x_client_id


# ------------------------------------------------------------------------- meta
@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"ok": True, "ai": get_provider().health(), "dialect_id": {"available": DIALECT.available()[0]},
            "engines": PIPELINE.status(), "asr": ASRService().info(), "tts": TTSService().info(),
            "ocr": OCRService().info(), "handwriting": HandwritingService().info()}


@router.get("/meta")
def meta():
    return {"languages": LANGUAGES, "dialects": DIALECTS, "correction_categories": CATEGORIES,
            "ai": get_provider().health(), "max_text_chars": S.max_text_chars}


@router.get("/ai/schema")
def ai_schema():
    """JSON Schemas of the AI contract — give these to whoever implements your AI service."""
    models = {"TranslateRequest": TranslateRequest, "AITranslation": AITranslation,
              "WordDetailsRequest": WordDetailsRequest, "AIWordDetails": AIWordDetails,
              "DiacritizeRequest": DiacritizeRequest, "AIDiacritization": AIDiacritization,
              "InputCheckRequest": InputCheckRequest, "AIInputCheck": AIInputCheck}
    return {k: m.model_json_schema() for k, m in models.items()}


# ------------------------------------------------------------------------- translation
class TranslateIn(BaseModel):
    text: str = Field(min_length=1)
    input_method: Literal["text", "voice", "image", "handwriting"] = "text"
    source_language: str = "auto"
    source_dialect: str = "auto"
    target_language: str = "en"
    target_dialect: str | None = None
    ui_language: Literal["ar", "en"] = "en"
    input_check_id: str | None = Field(default=None, max_length=32)   # links the result to a "Did you mean" decision

    @field_validator("text")
    @classmethod
    def _len(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("text is empty")
        if len(v) > S.max_text_chars:
            raise ValueError(f"text longer than {S.max_text_chars} characters")
        return v

    @field_validator("source_dialect")
    @classmethod
    def _dial(cls, v):
        if v not in DIALECT_CODES | {"auto"}:
            raise ValueError("unknown dialect")
        return v


@router.post("/translate")
def translate(body: TranslateIn, db: Session = Depends(get_db)):
    return svc.translate(db, body)


# ------------------------------------------------------------------------- input error detection
class OcrWord(BaseModel):
    text: str = Field(max_length=200)
    confidence: float | None = Field(default=None, ge=0, le=1)


class InputCheckIn(BaseModel):
    text: str = Field(min_length=1)
    input_method: Literal["text", "voice", "image", "handwriting"] = "text"
    source_language: str = "auto"
    source_dialect: str = "auto"
    ui_language: Literal["ar", "en"] = "en"
    ocr_words: list[OcrWord] | None = Field(default=None, max_length=2000)   # per-word OCR confidence, if known
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)

    @field_validator("text")
    @classmethod
    def _len(cls, v):
        return TranslateIn._len(v)

    @field_validator("source_dialect")
    @classmethod
    def _dial(cls, v):
        return TranslateIn._dial(v)


@router.post("/input/check")
def input_check(body: InputCheckIn, db: Session = Depends(get_db)):
    """Review the input before translation. Never changes the text: returns suggestions the user may accept."""
    b = body.model_copy(update={"ocr_words": [w.model_dump() for w in body.ocr_words] if body.ocr_words else None})
    return checker.check_input(db, b)


class InputDecisionIn(BaseModel):
    decision: Literal["accept", "keep_original", "dismiss"]   # dismiss = back to editing, nothing translated
    accepted_indices: list[int] | None = None      # accept only some suggestions (default: all)
    replacements: dict[int, str] | None = None     # token index -> one of that suggestion's alternatives
    final_text: str | None = Field(default=None, max_length=10000)


@router.post("/input/check/{check_id}/decision")
def input_check_decision(check_id: str, body: InputDecisionIn, db: Session = Depends(get_db)):
    try:
        out = checker.apply_decision(db, check_id, body.decision, body.accepted_indices, body.final_text, body.replacements)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if not out:
        raise HTTPException(404, "Input check not found")
    return out


class WordIn(BaseModel):
    word: str = Field(min_length=1, max_length=120)
    sentence: str | None = Field(default=None, max_length=1000)
    dialect: str | None = None
    target_language: str = "en"
    ui_language: Literal["ar", "en"] = "en"


@router.get("/results/{result_id}")
def get_result(result_id: str, db: Session = Depends(get_db)):
    """A stored result exactly as it was shown (used for reload / share links / corrections)."""
    r = db.get(TranslationResult, result_id)
    if not r:
        raise HTTPException(404, "Result not found")
    return {**r.result, "id": r.id, "created_at": r.created_at.isoformat()}


@router.post("/words/details")
def word_details(body: WordIn, db: Session = Depends(get_db)):
    return svc.word_details(db, body)


@router.get("/words/readings")
def readings(word: str = Query(min_length=1, max_length=60), variety: str = "msa"):
    """All readings of a word from the morphology database (homographs: same letters, different pronunciation)."""
    an = PIPELINE.analyzer(variety)
    ok, why = an.available()
    if not ok:
        raise HTTPException(503, why)
    rds = an.readings(word, 15)
    return {"word": strip_diacritics(word), "variety": an.variety, "homograph": len({r["lemma"] for r in rds}) > 1,
            "readings": rds, "source": f"CAMeL Tools morphological analyzer"}


class DiacritizeIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    variety: str = "auto"
    use_ai: bool = True


@router.post("/diacritize")
def diacritize(body: DiacritizeIn):
    variety, det, override = svc.identify_variety(body.text, body.variety)
    res, err = svc._pipeline(body.text, variety)
    if res is None:
        raise HTTPException(503, err)
    ai = {"status": "skipped"}
    if body.use_ai and res.ambiguous:
        ctx = svc.context_from(svc.detect_script(body.text), det, override, res)
        try:
            out = get_provider().resolve_diacritics(DiacritizeRequest(text=body.text, variety=variety, context=ctx))
            ai = {"status": "ok", "rejected_choices": PIPELINE.apply_ai(res, out.choices),
                  "clarification": out.clarification.model_dump()}
        except IntegrationMissing as exc:
            ai = exc.as_dict()
        except ProviderError as exc:
            ai = {"status": "error", "message": str(exc)}
    return {"variety": variety, "dialect": det, "diacritization": res.as_dict(), "ai": ai,
            "demo": get_provider().mode == "demo"}


@router.get("/diacritize/engines")
def engines():
    return PIPELINE.status()


class DialectIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/dialect/identify")
def dialect_identify(body: DialectIn):
    ok, why = DIALECT.available()
    if not ok:
        raise HTTPException(503, why)
    return DIALECT.identify(body.text)


# ------------------------------------------------------------------------- input methods
def _check_upload(data: bytes, kinds: tuple[str, ...], content_type: str | None):
    if len(data) > S.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File larger than {S.max_upload_mb} MB")
    if not data:
        raise HTTPException(400, "Empty file")
    if content_type and not content_type.startswith(kinds):
        raise HTTPException(415, f"Unsupported file type {content_type}")


@router.post("/ocr")
async def ocr(image: UploadFile = File(...), languages: str = Form("ara+eng")):
    data = await image.read()
    _check_upload(data, ("image/",), image.content_type)
    try:
        from PIL import Image
        import io
        Image.open(io.BytesIO(data)).verify()
    except Exception:
        raise HTTPException(415, "The file is not a readable image")
    try:
        return OCRService().extract(data, languages)
    except IntegrationMissing as exc:
        return _missing(exc)
    except ProviderError as exc:
        raise HTTPException(502, str(exc))


@router.post("/asr")
async def asr(audio: UploadFile = File(...), language: str = Form("auto")):
    data = await audio.read()
    _check_upload(data, ("audio/", "video/webm", "application/octet-stream"), audio.content_type)
    try:
        out = ASRService().transcribe(data, audio.filename or "audio.webm", audio.content_type or "audio/webm", language)
    except IntegrationMissing as exc:
        return _missing(exc)
    except ProviderError as exc:
        raise HTTPException(502, str(exc))
    text = (out.get("text") or "").strip()
    if text and DIALECT.available()[0] and svc.detect_script(text) == "arabic":
        out["dialect_detection"] = DIALECT.identify(text)
    return out


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    language: str = "ar"
    dialect: str | None = None


@router.post("/tts")
def tts(body: TTSIn):
    try:
        audio, mime = TTSService().speak(body.text, body.language, body.dialect)
        return Response(content=audio, media_type=mime)
    except IntegrationMissing as exc:
        return _missing(exc)
    except ProviderError as exc:
        raise HTTPException(502, str(exc))


class HandwritingIn(BaseModel):
    image_png_base64: str = Field(min_length=20)
    strokes: list | None = None
    language: str = "ar"


@router.post("/handwriting")
def handwriting(body: HandwritingIn):
    try:
        png = base64.b64decode(body.image_png_base64.split(",")[-1], validate=True)
    except Exception:
        raise HTTPException(400, "image_png_base64 is not valid base64")
    _check_upload(png, ("image/",), "image/png")
    try:
        out = HandwritingService().recognize(png, body.strokes, body.language)
    except IntegrationMissing as exc:
        return _missing(exc)
    except ProviderError as exc:
        raise HTTPException(502, str(exc))
    # enrich each candidate with its possible readings (useful when letters are ambiguous)
    an = PIPELINE.analyzer("msa")
    if an.available()[0]:
        for c in out.get("candidates", [])[:6]:
            if " " not in c.get("text", "").strip():
                c["readings"] = [r["diac"] for r in an.readings(c["text"], 4)]
    return out


# ------------------------------------------------------------------------- favorites
class FavoriteIn(BaseModel):
    kind: Literal["word", "phrase"] = "word"
    expression: str = Field(min_length=1, max_length=300)
    vocalized: str | None = Field(default=None, max_length=400)
    translation: str | None = Field(default=None, max_length=400)
    dialect: str | None = None
    details: dict = {}
    result_id: str | None = None


def _fav(f: Favorite):
    return {"id": f.id, "kind": f.kind, "expression": f.expression, "vocalized": f.vocalized,
            "translation": f.translation, "dialect": f.dialect, "details": f.details, "result_id": f.result_id,
            "review_count": f.review_count, "created_at": f.created_at.isoformat()}


@router.get("/favorites")
def list_favorites(kind: str | None = None, x_client_id: str | None = Header(None), db: Session = Depends(get_db)):
    cid = _client(x_client_id)
    q = select(Favorite).where(Favorite.client_id == cid).order_by(Favorite.created_at.desc())
    if kind:
        q = q.where(Favorite.kind == kind)
    return [_fav(f) for f in db.scalars(q)]


@router.post("/favorites", status_code=201)
def add_favorite(body: FavoriteIn, x_client_id: str | None = Header(None), db: Session = Depends(get_db)):
    cid = _client(x_client_id)
    kind = "phrase" if len(body.expression.split()) > 1 else body.kind
    existing = db.scalar(select(Favorite).where(Favorite.client_id == cid, Favorite.expression == body.expression,
                                                Favorite.kind == kind))
    if existing:
        return _fav(existing)
    f = Favorite(client_id=cid, kind=kind, expression=body.expression, vocalized=body.vocalized,
                 translation=body.translation, dialect=body.dialect, details=body.details, result_id=body.result_id)
    db.add(f)
    db.commit()
    return _fav(f)


@router.delete("/favorites/{fav_id}", status_code=204)
def delete_favorite(fav_id: int, x_client_id: str | None = Header(None), db: Session = Depends(get_db)):
    cid = _client(x_client_id)
    f = db.get(Favorite, fav_id)
    if not f or f.client_id != cid:
        raise HTTPException(404, "Not found")
    db.delete(f)
    db.commit()


@router.post("/favorites/{fav_id}/reviewed")
def mark_reviewed(fav_id: int, x_client_id: str | None = Header(None), db: Session = Depends(get_db)):
    cid = _client(x_client_id)
    f = db.get(Favorite, fav_id)
    if not f or f.client_id != cid:
        raise HTTPException(404, "Not found")
    f.review_count += 1
    db.commit()
    return _fav(f)


# ------------------------------------------------------------------------- dictionary
def _entry(e: DictionaryEntry):
    return {"id": e.id, "expression": e.expression, "vocalized": e.vocalized, "dialect": e.dialect,
            "dialect_label": VARIETY_LABEL.get(e.dialect, e.dialect), "language": e.language,
            "translation_en": e.translation_en, "msa_equivalent": e.msa_equivalent, "data": e.data,
            "source": e.source, "verified": e.verified}


@router.get("/dictionary")
def search_dictionary(q: str = "", dialect: str | None = None, language: str | None = None, limit: int = 50,
                      db: Session = Depends(get_db)):
    qn = strip_diacritics(q.strip())
    stmt = select(DictionaryEntry)
    if qn:
        like = f"%{qn}%"
        stmt = stmt.where(or_(DictionaryEntry.normalized.like(like), DictionaryEntry.translation_en.ilike(like)))
    if dialect:
        stmt = stmt.where(DictionaryEntry.dialect == dialect)
    if language:
        stmt = stmt.where(DictionaryEntry.language == language)
    entries = [_entry(e) for e in db.scalars(stmt.order_by(DictionaryEntry.expression).limit(min(limit, 200)))]
    morph = None
    if qn and svc.detect_script(qn) == "arabic" and " " not in qn:
        an = PIPELINE.analyzer("msa")
        if an.available()[0]:
            rds = an.readings(qn, 12)
            if rds:
                morph = {"word": qn, "homograph": len({r["lemma"] for r in rds}) > 1, "readings": rds,
                         "source": "CAMeL Tools morphological analyzer"}
    return {"entries": entries, "morphology": morph}


@router.get("/dictionary/{entry_id}")
def get_entry(entry_id: int, db: Session = Depends(get_db)):
    e = db.get(DictionaryEntry, entry_id)
    if not e:
        raise HTTPException(404, "Not found")
    return _entry(e)


# ------------------------------------------------------------------------- corrections (experts)
class CorrectionIn(BaseModel):
    result_id: str | None = None
    screen: Literal["translation_result", "word_details", "dictionary"] = "translation_result"
    original_expression: str = Field(min_length=1, max_length=2000)
    ai_output: str = Field(min_length=1, max_length=4000)
    suggested_correction: str = Field(min_length=2, max_length=4000)
    category: str
    corrected_expression: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=4000)
    usage_example: str | None = Field(default=None, max_length=1000)
    expert_name: str | None = Field(default=None, max_length=120)
    expert_contact: str | None = Field(default=None, max_length=200)
    dialect: str | None = None

    @field_validator("category")
    @classmethod
    def _cat(cls, v):
        if v not in CATEGORIES:
            raise ValueError(f"category must be one of {CATEGORIES}")
        return v

    @field_validator("suggested_correction", "original_expression", "ai_output")
    @classmethod
    def _strip(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


@router.post("/corrections", status_code=201)
def submit_correction(body: CorrectionIn, db: Session = Depends(get_db)):
    if body.result_id and not db.get(TranslationResult, body.result_id):
        raise HTTPException(400, "Unknown result_id")
    c = Correction(**body.model_dump())
    db.add(c)
    db.commit()
    return {"id": c.id, "status": c.status, "created_at": c.created_at.isoformat()}
