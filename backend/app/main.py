from __future__ import annotations

import logging
import threading
import warnings
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .db.models import Base  # noqa: F401  (register models)
from .db.seed import seed_dictionary
from .db.session import SessionLocal, engine
from .routers import api, dashboard

warnings.filterwarnings("ignore", category=SyntaxWarning)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("arablingo")
S = get_settings()


def _preload():
    """Load the NLP models in the background so the first request is fast."""
    from .diacritization.pipeline import PIPELINE
    from .services.translate import DIALECT
    try:
        PIPELINE.run("ذهب الولد إلى المدرسة", "msa")
        DIALECT.available()
        log.info("NLP models loaded")
    except Exception as exc:  # pragma: no cover
        log.warning("Model preload failed: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        n = seed_dictionary(db)
        if n:
            log.info("Seeded %d dictionary entries", n)
    if S.preload_models:
        threading.Thread(target=_preload, daemon=True).start()
    if S.dashboard_token == "change-me":
        log.warning("DASHBOARD_TOKEN is the default value — set it in .env before deploying")
    yield


app = FastAPI(title=S.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in S.cors_origins.split(",") if o.strip()],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(api.router)
app.include_router(dashboard.router)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    errs = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"].replace("Value error, ", "")}
            for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": "Validation failed", "errors": errs})


# Serve the built frontend (frontend/dist) when present: one process for the whole app.
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
