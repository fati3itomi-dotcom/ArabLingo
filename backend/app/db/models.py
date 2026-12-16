"""Database schema.

translation_results  every result shown to a user (what corrections point at)
favorites            saved words/expressions per client (anonymous device id)
dictionary_entries   curated dictionary (seed + approved corrections can be promoted here)
corrections          expert suggestions, status workflow New -> Under Review -> Approved/Rejected
correction_events    audit trail of status changes
reviewed_dataset     approved corrections only — the training / evaluation set for your AI model
input_checks         input error suggestions shown before translation: original, suggestion, user's decision
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .session import Base


def _now():
    return datetime.now(timezone.utc)


def _uuid():
    return uuid.uuid4().hex


class TranslationResult(Base):
    __tablename__ = "translation_results"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    kind: Mapped[str] = mapped_column(String(20), default="translation")  # translation | word_details | diacritization
    input_text: Mapped[str] = mapped_column(Text)
    input_method: Mapped[str] = mapped_column(String(20), default="text")  # text | voice | image | handwriting
    source_language: Mapped[str | None] = mapped_column(String(20))
    source_dialect: Mapped[str | None] = mapped_column(String(20))
    target_language: Mapped[str | None] = mapped_column(String(20))
    target_dialect: Mapped[str | None] = mapped_column(String(20))
    ai_provider: Mapped[str] = mapped_column(String(40))
    ai_status: Mapped[str] = mapped_column(String(30))
    result: Mapped[dict] = mapped_column(JSON)          # full response payload as shown to the user
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Favorite(Base):
    __tablename__ = "favorites"
    __table_args__ = (UniqueConstraint("client_id", "expression", "kind", name="uq_fav"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(10), default="word")       # word | phrase
    expression: Mapped[str] = mapped_column(String(300))
    vocalized: Mapped[str | None] = mapped_column(String(400))
    translation: Mapped[str | None] = mapped_column(String(400))
    dialect: Mapped[str | None] = mapped_column(String(20))
    details: Mapped[dict] = mapped_column(JSON, default=dict)           # meanings, examples, regions...
    result_id: Mapped[str | None] = mapped_column(String(32))
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class DictionaryEntry(Base):
    __tablename__ = "dictionary_entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    expression: Mapped[str] = mapped_column(String(300), index=True)
    normalized: Mapped[str] = mapped_column(String(300), index=True)    # without diacritics
    vocalized: Mapped[str | None] = mapped_column(String(400))
    dialect: Mapped[str] = mapped_column(String(20), default="msa")
    language: Mapped[str] = mapped_column(String(10), default="ar")
    translation_en: Mapped[str | None] = mapped_column(String(400))
    msa_equivalent: Mapped[str | None] = mapped_column(String(400))
    data: Mapped[dict] = mapped_column(JSON, default=dict)              # meanings, regions, examples, synonyms
    source: Mapped[str] = mapped_column(String(40), default="seed")     # seed | expert_approved
    verified: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Correction(Base):
    __tablename__ = "corrections"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    result_id: Mapped[str | None] = mapped_column(ForeignKey("translation_results.id"), index=True)
    screen: Mapped[str] = mapped_column(String(30), default="translation_result")
    original_expression: Mapped[str] = mapped_column(Text)
    ai_output: Mapped[str] = mapped_column(Text)
    suggested_correction: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40), index=True)
    corrected_expression: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    usage_example: Mapped[str | None] = mapped_column(Text)
    expert_name: Mapped[str | None] = mapped_column(String(120))
    expert_contact: Mapped[str | None] = mapped_column(String(200))
    dialect: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)  # new|under_review|approved|rejected
    reviewer_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
    result: Mapped[TranslationResult | None] = relationship()
    events: Mapped[list["CorrectionEvent"]] = relationship(back_populates="correction", order_by="CorrectionEvent.at")


class CorrectionEvent(Base):
    __tablename__ = "correction_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    correction_id: Mapped[str] = mapped_column(ForeignKey("corrections.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    reviewer: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    correction: Mapped[Correction] = relationship(back_populates="events")


class ReviewedEntry(Base):
    __tablename__ = "reviewed_dataset"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    correction_id: Mapped[str] = mapped_column(ForeignKey("corrections.id"), unique=True)
    input_text: Mapped[str] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSON, default=dict)     # languages, dialect, original result excerpt
    original_output: Mapped[str] = mapped_column(Text)
    corrected_output: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40))
    explanation: Mapped[str | None] = mapped_column(Text)
    usage_example: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[str | None] = mapped_column(String(120))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class InputCheck(Base):
    """A 'Did you mean…?' suggestion shown before translation. The original input is always kept."""
    __tablename__ = "input_checks"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    original_text: Mapped[str] = mapped_column(Text)
    input_method: Mapped[str] = mapped_column(String(20), default="text")
    source_language: Mapped[str | None] = mapped_column(String(20))
    source_dialect: Mapped[str | None] = mapped_column(String(20))
    suggested_text: Mapped[str | None] = mapped_column(Text)
    suggestions: Mapped[list] = mapped_column(JSON, default=list)      # spans, error types, confidence, source
    ai_status: Mapped[str | None] = mapped_column(String(30))
    decision: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    # pending | accepted | partially_accepted | kept_original | user_edited | dismissed (back to editing)
    accepted_indices: Mapped[list] = mapped_column(JSON, default=list)
    final_text: Mapped[str | None] = mapped_column(Text)
    user_edited: Mapped[bool] = mapped_column(default=False)
    result_id: Mapped[str | None] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
