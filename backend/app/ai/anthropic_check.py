"""Pre-flight check for the Anthropic Claude integration — run it on the machine that holds backend/.env.

    cd backend
    python -m app.ai.anthropic_check            # key is set and accepted; ANTHROPIC_MODEL exists (no tokens used)
    python -m app.ai.anthropic_check --live     # + send ONE real translation request (a fraction of a cent)

The API key is never printed. Exit code 0 = all checks passed.
"""
from __future__ import annotations

import argparse
import sys
import warnings

import httpx

from .openrouter_check import bad, live_test, ok, warn
from .providers.anthropic_provider import ANTHROPIC_URL, API_VERSION

warnings.filterwarnings("ignore")


def check_model(base: str, key: str, model: str) -> bool:
    """GET /v1/models/{model} — confirms the key and that the model is available to this account."""
    print(f"\n[1] Key and model '{model}'")
    if not key:
        bad("ANTHROPIC_API_KEY is not set in backend/.env")
        return False
    try:
        r = httpx.get(f"{base}/v1/models/{model}", timeout=30,
                      headers={"x-api-key": key, "anthropic-version": API_VERSION})
    except httpx.HTTPError as exc:
        bad(f"cannot reach {base} ({exc.__class__.__name__}) — check the network")
        return False
    if r.status_code == 401:
        bad("the key was rejected (HTTP 401) — create a new key in the Claude Console")
        return False
    if r.status_code == 404:
        bad("model not found for this account (HTTP 404) — check ANTHROPIC_MODEL")
        return False
    if r.status_code != 200:
        bad(f"model lookup returned HTTP {r.status_code}")
        return False
    d = r.json() or {}
    ok(f"key accepted; model available: {d.get('display_name') or d.get('id') or model}")
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="send one real translation request (billed, very small)")
    args = ap.parse_args(argv)
    from ..config import get_settings
    s = get_settings()
    print(f"AI_PROVIDER={s.ai_provider}  ANTHROPIC_MODEL={s.anthropic_model}  ANTHROPIC_EFFORT={s.anthropic_effort or 'default'}  "
          f"ANTHROPIC_API_KEY={'set' if s.anthropic_api_key else 'NOT set'}")
    passed = check_model(ANTHROPIC_URL, s.anthropic_api_key, s.anthropic_model)
    if s.ai_provider != "anthropic":
        warn("AI_PROVIDER is not 'anthropic' — the app will not use Claude until you set it")
    if passed and args.live:
        passed &= live_test("[2] Live request (1 billed call)")
    elif not args.live:
        print("\n(add --live to send one real request)")
    print("\nRESULT:", "PASSED" if passed else "FAILED")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
