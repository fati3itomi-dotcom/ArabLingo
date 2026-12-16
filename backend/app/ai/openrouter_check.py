"""Pre-flight check for the OpenRouter integration — run it on the machine that holds backend/.env.

    cd backend
    python -m app.ai.openrouter_check --list-free     # list the free models available right now (no key needed)
    python -m app.ai.openrouter_check                 # verify AI_MODEL is free and suitable; check the key's status
    python -m app.ai.openrouter_check --live          # + send ONE real translation request to the free model

Nothing is purchased, no paid model is called, and the API key is never printed.
Exit code 0 = all checks passed.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import warnings

import httpx

warnings.filterwarnings("ignore")
NEEDED = ["max_tokens"]                       # must be supported
WANTED = ["response_format", "structured_outputs", "temperature"]  # nice to have (JSON is also parsed without them)


def is_zero(v) -> bool:
    try:
        return float(v) == 0.0
    except (TypeError, ValueError):
        return v in (None, "")


def ok(msg):
    print(f"  ✔ {msg}")


def bad(msg):
    print(f"  ✘ {msg}")


def warn(msg):
    print(f"  ! {msg}")


def fetch_models(base: str) -> list[dict]:
    r = httpx.get(f"{base}/models", timeout=30)
    r.raise_for_status()
    return r.json().get("data", [])


def list_free(models: list[dict]):
    free = [m for m in models if m.get("id", "").endswith(":free") and all(is_zero(m.get("pricing", {}).get(k)) for k in ("prompt", "completion"))]
    print(f"{len(free)} free models (id ends with ':free' and prompt/completion price is 0):\n")
    for m in sorted(free, key=lambda x: x["id"]):
        sp = set(m.get("supported_parameters") or [])
        flags = ", ".join(p for p in WANTED + NEEDED if p in sp) or "—"
        exp = m.get("expiration_date")
        print(f"- {m['id']}  ctx={m.get('context_length')}  params: {flags}" + (f"  EXPIRES {exp}" if exp else ""))


def check_model(models: list[dict], model_id: str, json_mode: bool = False) -> bool:
    print(f"\n[1] Model '{model_id}'")
    passed = True
    if not model_id:
        bad("AI_MODEL is empty — run with --list-free and choose one")
        return False
    if model_id.endswith(":free"):
        ok("id ends with ':free'")
    else:
        bad("id does not end with ':free'")
        passed = False
    m = next((x for x in models if x.get("id") == model_id), None)
    if not m:
        bad("model not found in OpenRouter's current model list (removed or misspelled)")
        return False
    ok(f"listed by OpenRouter: {m.get('name')}  (context {m.get('context_length')})")
    pr = m.get("pricing", {})
    priced = {k: v for k, v in pr.items() if not is_zero(v)}
    if priced:
        bad(f"non-zero pricing fields: {priced}")
        passed = False
    else:
        ok("all listed prices are 0")
    sp = set(m.get("supported_parameters") or [])
    for p in NEEDED:
        (ok if p in sp else bad)(f"supports '{p}'")
        passed &= p in sp
    for p in WANTED:
        (ok if p in sp else warn)(f"{'supports' if p in sp else 'does not list'} '{p}'")
    if json_mode and "response_format" not in sp:
        bad("AI_JSON_MODE=true but this model does not list 'response_format' — set AI_JSON_MODE=false")
        passed = False
    elif not json_mode:
        ok("AI_JSON_MODE=false — 'response_format' is not sent; replies are parsed and schema-validated")
    mods = (m.get("architecture") or {}).get("output_modalities") or []
    if mods and "text" not in mods:
        bad(f"does not output text: {mods}")
        passed = False
    exp = m.get("expiration_date")
    if exp:
        warn(f"OpenRouter lists an expiration date: {exp} — choose another model before then")
    return passed


def check_key(base: str, key: str) -> bool:
    print("\n[2] API key")
    if not key:
        bad("AI_API_KEY is not set in backend/.env or the environment")
        return False
    r = httpx.get(f"{base}/key", headers={"Authorization": f"Bearer {key}"}, timeout=30)
    if r.status_code != 200:
        bad(f"key check returned HTTP {r.status_code} (invalid or revoked key?)")
        return False
    d = (r.json() or {}).get("data", {})
    safe = {k: d.get(k) for k in ("is_free_tier", "usage", "limit", "limit_remaining", "rate_limit") if k in d}
    ok(f"key accepted. Status: {json.dumps(safe)}")
    if d.get("usage") not in (None, 0, 0.0):
        warn("this key already shows non-zero usage (cost) — check the OpenRouter activity page")
    return True


def live_test(title: str = "[3] Live request (1 free call)") -> bool:
    print(f"\n{title}")
    from ..services import translate as svc
    from ..ai.schemas import TranslateRequest
    from .registry import get_provider
    p = get_provider()
    if getattr(p, "model", None) is None:
        bad(f"provider not ready: {p.health()}")
        return False
    text = "رفع الطلاب العلم في اليوم الوطني"
    variety, det, override = svc.identify_variety(text, "auto")
    res, _ = svc._pipeline(text, variety)
    req = TranslateRequest(text=text, source_language="ar", source_dialect=variety, target_language="en",
                           ui_language="en", context=svc.context_from("arabic", det, override, res))
    t0 = time.perf_counter()
    try:
        out = p.translate(req)
    except Exception as exc:              # ProviderError messages never contain the key
        bad(f"request failed: {exc}")
        return False
    ok(f"reply received in {time.perf_counter() - t0:.1f} s and validated against AITranslation")
    print(f"     translation: {out.translation}")
    rej = svc.PIPELINE.apply_ai(res, out.diacritic_choices)
    print(f"     vocalized with AI choices: {res.vocalized}")
    if rej:
        warn(f"rejected choices: {rej}")
    flag = next((t for t in res.tokens if t.word == "العلم"), None)
    if flag and "الْعَلَم" in flag.vocalized:
        ok("ambiguous word العلم resolved as الْعَلَمَ (flag) — context understood")
    else:
        warn(f"ambiguous word العلم is '{flag.vocalized if flag else '?'}' — expected الْعَلَمَ (flag)")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-free", action="store_true")
    ap.add_argument("--live", action="store_true", help="send one real (free) translation request")
    args = ap.parse_args(argv)
    from ..config import get_settings
    from .registry import OPENROUTER_URL
    s = get_settings()
    base = (s.ai_provider_url or OPENROUTER_URL).rstrip("/")
    print(f"OpenRouter base URL: {base}\nAI_PROVIDER={s.ai_provider}  AI_MODEL={s.ai_model or '(empty)'}  "
          f"AI_REQUIRE_FREE_MODEL={s.ai_require_free_model}  AI_JSON_MODE={s.ai_json_mode}  AI_API_KEY={'set' if s.ai_api_key else 'NOT set'}")
    try:
        models = fetch_models(base)
    except httpx.HTTPError as exc:
        print(f"Cannot reach {base}/models: {exc.__class__.__name__}. Check the network / proxy.")
        return 2
    if args.list_free:
        list_free(models)
        return 0
    passed = check_model(models, s.ai_model, s.ai_json_mode)
    if s.ai_provider != "openrouter":
        warn("AI_PROVIDER is not 'openrouter' — the app will not use OpenRouter until you set it")
    passed &= check_key(base, s.ai_api_key)
    if passed and args.live:
        passed &= live_test()
    elif not args.live:
        print("\n(add --live to send one real free request)")
    print("\nRESULT:", "PASSED" if passed else "FAILED")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
