import os
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_arablingo.db")
os.environ.setdefault("DASHBOARD_TOKEN", "test-token")
os.environ.setdefault("PRELOAD_MODELS", "false")
os.environ.setdefault("AI_PROVIDER", "demo")
db = ROOT / "test_arablingo.db"
if db.exists():
    db.unlink()

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c
