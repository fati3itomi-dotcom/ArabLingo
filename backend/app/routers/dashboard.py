"""Expert-feedback dashboard API (project team only — requires X-Dashboard-Token)."""
from __future__ import annotations

import hmac
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.models import Correction, CorrectionEvent, InputCheck, ReviewedEntry
from ..db.session import get_db

STATUSES = ["new", "under_review", "approved", "rejected"]


def require_team(x_dashboard_token: str | None = Header(None)):
    expected = get_settings().dashboard_token
    if not x_dashboard_token or not hmac.compare_digest(x_dashboard_token, expected):
        raise HTTPException(401, "Invalid or missing dashboard token")


router = APIRouter(prefix="/api/dashboard", dependencies=[Depends(require_team)])


def _c(c: Correction, full=False):
    d = {"id": c.id, "result_id": c.result_id, "screen": c.screen, "original_expression": c.original_expression,
         "ai_output": c.ai_output, "suggested_correction": c.suggested_correction, "category": c.category,
         "corrected_expression": c.corrected_expression, "notes": c.notes, "usage_example": c.usage_example,
         "expert_name": c.expert_name, "expert_contact": c.expert_contact, "dialect": c.dialect, "status": c.status,
         "reviewer_note": c.reviewer_note, "created_at": c.created_at.isoformat(), "updated_at": c.updated_at.isoformat()}
    if full:
        d["events"] = [{"from": e.from_status, "to": e.to_status, "reviewer": e.reviewer, "note": e.note,
                        "at": e.at.isoformat()} for e in c.events]
        d["result"] = c.result.result if c.result else None
    return d


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    by_status = dict(db.execute(select(Correction.status, func.count()).group_by(Correction.status)).all())
    by_cat = dict(db.execute(select(Correction.category, func.count()).group_by(Correction.category)).all())
    return {"by_status": {s: by_status.get(s, 0) for s in STATUSES}, "by_category": by_cat,
            "total": sum(by_status.values()), "reviewed_dataset": db.scalar(select(func.count()).select_from(ReviewedEntry)),
            "input_checks": dict(db.execute(select(InputCheck.decision, func.count()).group_by(InputCheck.decision)).all())}


@router.get("/input-checks")
def input_checks(decision: str | None = None, limit: int = 200, db: Session = Depends(get_db)):
    """'Did you mean…?' suggestions and what users chose — to measure precision and tune the thresholds."""
    q = select(InputCheck).order_by(InputCheck.created_at.desc()).limit(min(max(limit, 1), 1000))
    if decision:
        q = q.where(InputCheck.decision == decision)
    return [{"id": r.id, "original_text": r.original_text, "suggested_text": r.suggested_text, "final_text": r.final_text,
             "decision": r.decision, "input_method": r.input_method, "ai_status": r.ai_status,
             "suggestions": r.suggestions, "user_edited": r.user_edited, "result_id": r.result_id,
             "created_at": r.created_at.isoformat()} for r in db.execute(q).scalars()]


@router.get("/corrections")
def list_corrections(status: str | None = None, category: str | None = None, q: str | None = None,
                     limit: int = 100, offset: int = 0, db: Session = Depends(get_db)):
    stmt = select(Correction)
    if status:
        stmt = stmt.where(Correction.status == status)
    if category:
        stmt = stmt.where(Correction.category == category)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Correction.original_expression.like(like), Correction.suggested_correction.like(like),
                              Correction.notes.like(like), Correction.expert_name.like(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Correction.created_at.desc()).limit(min(limit, 500)).offset(offset))
    return {"total": total, "items": [_c(c) for c in rows]}


@router.get("/corrections/{cid}")
def get_correction(cid: str, db: Session = Depends(get_db)):
    c = db.get(Correction, cid)
    if not c:
        raise HTTPException(404, "Not found")
    return _c(c, full=True)


class StatusIn(BaseModel):
    status: Literal["new", "under_review", "approved", "rejected"]
    reviewer: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=4000)


@router.patch("/corrections/{cid}")
def set_status(cid: str, body: StatusIn, db: Session = Depends(get_db)):
    """Status workflow. Approving copies the correction into the reviewed dataset; the original
    result is never modified. Moving an approved item back out removes it from the dataset."""
    c = db.get(Correction, cid)
    if not c:
        raise HTTPException(404, "Not found")
    if body.status == "approved" and not (body.reviewer or "").strip():
        raise HTTPException(422, "Reviewer name is required to approve a correction")
    prev = c.status
    c.status = body.status
    if body.note is not None:
        c.reviewer_note = body.note
    db.add(CorrectionEvent(correction_id=c.id, from_status=prev, to_status=body.status, reviewer=body.reviewer,
                           note=body.note))
    existing = db.scalar(select(ReviewedEntry).where(ReviewedEntry.correction_id == c.id))
    if body.status == "approved" and not existing:
        r = c.result.result if c.result else {}
        db.add(ReviewedEntry(
            correction_id=c.id, input_text=c.original_expression,
            context={"result_id": c.result_id, "screen": c.screen, "dialect": c.dialect,
                     "input": r.get("input"), "detection_variety": (r.get("detection") or {}).get("variety")},
            original_output=c.ai_output, corrected_output=c.corrected_expression or c.suggested_correction,
            category=c.category, explanation="\n".join(x for x in [c.suggested_correction, c.notes] if x),
            usage_example=c.usage_example, approved_by=body.reviewer, approved_at=datetime.now(timezone.utc)))
    elif body.status != "approved" and existing:
        db.delete(existing)
    db.commit()
    db.refresh(c)
    return _c(c, full=True)


def _r(e: ReviewedEntry):
    return {"id": e.id, "correction_id": e.correction_id, "input_text": e.input_text, "context": e.context,
            "original_output": e.original_output, "corrected_output": e.corrected_output, "category": e.category,
            "explanation": e.explanation, "usage_example": e.usage_example, "approved_by": e.approved_by,
            "approved_at": e.approved_at.isoformat()}


@router.get("/dataset")
def dataset(db: Session = Depends(get_db)):
    return [_r(e) for e in db.scalars(select(ReviewedEntry).order_by(ReviewedEntry.approved_at.desc()))]


@router.get("/dataset/export.jsonl")
def export(db: Session = Depends(get_db)):
    rows = [json.dumps(_r(e), ensure_ascii=False) for e in db.scalars(select(ReviewedEntry))]
    return StreamingResponse(iter([r + "\n" for r in rows]), media_type="application/x-ndjson",
                             headers={"Content-Disposition": "attachment; filename=arablingo_reviewed_dataset.jsonl"})
