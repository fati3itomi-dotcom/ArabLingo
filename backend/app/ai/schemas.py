"""The contract between ArabLingo and your AI model.

ArabLingo sends the AI a request that already contains the *linguistic evidence* computed
locally (dialect-ID scores, diacritization candidates from CAMeL Tools / Mishkal, all
morphological readings of each word). The AI's job is contextual: pick the right reading,
translate by meaning, explain, and say when context is insufficient.

Every field the AI returns is validated against these models. Fields are optional where
the AI may legitimately not know — leave them empty rather than guessing.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Variety = Literal["msa", "glf", "egy", "lev", "iraqi", "maghrebi", "yemeni", "sudanese", "unknown"]


# ----------------------------------------------------------------- evidence sent to the AI
class CandidateReading(BaseModel):
    id: str                                  # e.g. "t2c0" — return this id to pick it
    diac: str                                # fully vocalized form
    lemma: str | None = None
    pos: str | None = None
    gloss: str | None = None                 # English gloss from the morphology DB
    sources: list[str] = []                  # engines that proposed it


class TokenEvidence(BaseModel):
    index: int
    word: str
    status: Literal["confident", "ambiguous", "engines_disagree", "unknown_word"]
    engine_choice: str | None = None
    candidates: list[CandidateReading] = []


class DialectEvidence(BaseModel):
    variety: str
    variety_score: float
    low_confidence: bool
    top: list[dict] = []
    user_override: str | None = None


class LinguisticContext(BaseModel):
    """Computed by ArabLingo before calling the AI."""
    script: Literal["arabic", "latin", "mixed", "other"]
    dialect: DialectEvidence | None = None
    tokens: list[TokenEvidence] = []


# ----------------------------------------------------------------- requests
class TranslateRequest(BaseModel):
    text: str
    input_method: Literal["text", "voice", "image", "handwriting"] = "text"
    source_language: str = "auto"            # ISO 639-1 or "auto"
    source_dialect: str = "auto"             # Variety or "auto"
    target_language: str = "en"
    target_dialect: str | None = None        # when target is Arabic: msa / glf / egy / lev ...
    ui_language: Literal["ar", "en"] = "en"
    context: LinguisticContext


class WordDetailsRequest(BaseModel):
    word: str
    sentence: str | None = None              # surrounding sentence, if any
    dialect: str | None = None
    target_language: str = "en"
    ui_language: Literal["ar", "en"] = "en"
    context: LinguisticContext


class DiacritizeRequest(BaseModel):
    text: str
    variety: str = "msa"
    context: LinguisticContext


# ----------------------------------------------------------------- AI output
class DiacriticChoice(BaseModel):
    index: int                               # token index from LinguisticContext.tokens
    candidate_id: str | None = None          # preferred: one of the offered candidates
    diac: str | None = None                  # only if no candidate fits (will be flagged as unverified)
    confidence: float = Field(ge=0, le=1)
    reason: str | None = None


class Sense(BaseModel):
    meaning: str                             # explanation in ui_language
    translation: str | None = None           # in target language
    vocalized: str | None = None
    is_contextual_choice: bool = False       # the sense that fits this input
    regions: list[str] = []


class Synonym(BaseModel):
    word: str
    vocalized: str | None = None
    transliteration: str | None = None
    difference: str | None = None            # subtle difference in meaning / register


class Homograph(BaseModel):
    """Same (or nearly same) letters, different pronunciation and meaning — NOT a synonym."""
    vocalized: str
    transliteration: str | None = None
    meaning: str
    pos: str | None = None
    example: str | None = None
    example_translation: str | None = None
    fits_context: bool | None = None


class RegionalUsage(BaseModel):
    region: str                              # country / dialect, e.g. "Saudi Arabia (Najdi)"
    variety: str | None = None
    meaning: str
    frequency: Literal["common", "regional", "rare", "unknown"] = "unknown"


class Example(BaseModel):
    arabic: str
    vocalized: str | None = None
    translation: str | None = None
    sense: str | None = None


class Interpretation(BaseModel):
    reading: str
    translation: str
    when: str | None = None                  # what context would make this reading right


class Clarification(BaseModel):
    needed: bool = False
    question: str | None = None
    interpretations: list[Interpretation] = []


class AITranslation(BaseModel):
    detected_language: str | None = None
    detected_variety: str | None = None
    source_vocalized: str | None = None      # dialect input only: AI-proposed vocalization (same letters!)
    translation: str | None = None           # main translation in target language / dialect
    translation_vocalized: str | None = None
    transliteration: str | None = None
    msa_equivalent: str | None = None        # undiacritized is fine; ArabLingo vocalizes it
    msa_equivalent_vocalized: str | None = None
    meaning_in_context: str | None = None
    senses: list[Sense] = []
    synonyms: list[Synonym] = []
    homographs: list[Homograph] = []
    regional_usage: list[RegionalUsage] = []
    examples: list[Example] = []
    diacritic_choices: list[DiacriticChoice] = []
    msa_diacritic_choices: list[DiacriticChoice] = []
    clarification: Clarification = Clarification()
    confidence: float | None = Field(default=None, ge=0, le=1)
    notes: str | None = None


class AIWordDetails(AITranslation):
    word: str | None = None


class AIDiacritization(BaseModel):
    choices: list[DiacriticChoice] = []
    clarification: Clarification = Clarification()


# ----------------------------------------------------------------- input check (before translation)
InputErrorType = Literal["typo", "missing_letter", "extra_letter", "substituted_letter", "swapped_letters",
                         "keyboard_typo", "keyboard_layout", "ocr_error", "missing_space", "extra_space",
                         "wrong_word", "unintended_input"]


class InputCandidate(BaseModel):
    id: str                                  # e.g. "t3k0" — return this id to pick it
    text: str                                # the corrected word(s)
    error_type: InputErrorType
    known_in: list[str] = []                 # morphology databases that contain it (msa, egy, glf, lev)
    local_score: float | None = None         # share of the local ranking (0..1)


class InputToken(BaseModel):
    index: int
    word: str


class SuspiciousToken(BaseModel):
    index: int
    word: str
    reasons: list[str] = []                  # unknown_word, ocr_low_confidence, ...
    candidates: list[InputCandidate] = []
    local_confidence: float | None = None


class InputCheckRequest(BaseModel):
    """Sent BEFORE translation. The AI only reviews the input; it must not translate it."""
    text: str
    input_method: Literal["text", "voice", "image", "handwriting"] = "text"
    source_language: str = "auto"
    source_dialect: str = "auto"
    ui_language: Literal["ar", "en"] = "en"
    tokens: list[InputToken] = []            # every Arabic word, by index
    suspicious: list[SuspiciousToken] = []   # words the local checker could not validate
    dialect: DialectEvidence | None = None
    ocr_confidence: float | None = None


class InputSuggestion(BaseModel):
    index: int                               # first token index
    span: int = Field(default=1, ge=1, le=2) # 2 = the suggestion replaces tokens index and index+1 (extra space)
    original: str
    suggestion: str
    candidate_id: str | None = None
    error_type: InputErrorType = "typo"
    confidence: float = Field(ge=0, le=1)
    reason: str | None = None


class ValidToken(BaseModel):
    index: int
    word: str
    kind: Literal["dialect", "colloquial", "name", "foreign", "rare_word", "abbreviation", "valid"] = "valid"
    variety: str | None = None
    reason: str | None = None


class AIInputCheck(BaseModel):
    suggestions: list[InputSuggestion] = []
    valid_tokens: list[ValidToken] = []      # suspicious words that are in fact correct (dialect, names...)
    notes: str | None = None
