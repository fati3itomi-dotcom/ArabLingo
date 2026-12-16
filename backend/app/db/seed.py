from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..diacritization.arabic import strip_diacritics
from .models import DictionaryEntry

SEED = Path(__file__).resolve().parents[1] / "data" / "seed_dictionary.json"


def seed_dictionary(db: Session) -> int:
    if db.scalar(select(func.count()).select_from(DictionaryEntry)):
        return 0
    entries = json.loads(SEED.read_text(encoding="utf8"))["entries"]
    for e in entries:
        db.add(DictionaryEntry(expression=e["expression"], normalized=strip_diacritics(e["expression"]),
                               vocalized=e.get("vocalized"), dialect=e.get("dialect", "msa"),
                               translation_en=e.get("translation_en"), msa_equivalent=e.get("msa_equivalent"),
                               data=e.get("data", {}), source="seed", verified=False))
    db.commit()
    return len(entries)
