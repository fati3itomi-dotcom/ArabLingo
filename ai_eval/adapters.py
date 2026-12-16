"""Provider adapters for the evaluation. Each adapter receives the SAME frozen TranslateRequest
and returns the raw reply, the parsed JSON, latency and token usage.

Kinds
  arablingo_http     your own service implementing ArabLingo's contract (POST {base_url}/translate)
  openai_compatible  any OpenAI-compatible Chat Completions endpoint (POST {base_url}/chat/completions)
  anthropic          Anthropic Messages API (POST {base_url}/v1/messages)
  mock_gold, mock_weak   offline fake providers used ONLY to self-test this harness (no network)

API keys are read from the environment variable named in the config (`api_key_env`). They are
never written to disk or printed.
"""
from __future__ import annotations

import json
import os
import random
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent


@dataclass
class Reply:
    ok: bool                         # transport succeeded (HTTP 2xx)
    raw_text: str | None             # model text / HTTP body
    parsed: dict | None              # JSON object extracted from the reply
    parse_error: str | None = None
    http_status: int | None = None
    latency_ms: float | None = None  # last attempt
    total_ms: float | None = None    # including retries
    attempts: int = 1
    input_tokens: int | None = None
    output_tokens: int | None = None
    usage_estimated: bool = False
    error: str | None = None
    simulated: bool = False
    extra: dict = field(default_factory=dict)


def system_prompt() -> str:
    import sys
    sys.path.insert(0, str(HERE.parent / "backend"))
    from app.ai.schemas import AITranslation
    schema = json.dumps(AITranslation.model_json_schema(), ensure_ascii=False)
    return (HERE / "prompt.md").read_text(encoding="utf8").replace("{{AI_TRANSLATION_SCHEMA}}", schema)


def extract_json(text: str | None) -> tuple[dict | None, str | None]:
    """Parse a JSON object from a model reply (tolerates Markdown fences / surrounding prose)."""
    if text is None:
        return None, "empty reply"
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    try:
        v = json.loads(t)
        return (v, None) if isinstance(v, dict) else (None, "reply is JSON but not an object")
    except json.JSONDecodeError:
        pass
    s, e = t.find("{"), t.rfind("}")
    if s >= 0 and e > s:
        try:
            v = json.loads(t[s:e + 1])
            return (v, "JSON had to be extracted from surrounding text") if isinstance(v, dict) else (None, "not an object")
        except json.JSONDecodeError as exc:
            return None, f"invalid JSON: {exc.msg}"
    return None, "no JSON object found"


def estimate_tokens(text: str) -> int:
    # rough: ~4 chars/token for Latin text, Arabic is usually denser in tokens; flagged as an estimate
    return max(1, int(len(text) / 3.5))


class Adapter:
    kind = "base"

    def __init__(self, cfg: dict, transport: httpx.BaseTransport | None = None):
        self.cfg = cfg
        self.name = cfg["name"]
        self.timeout = float(cfg.get("timeout_seconds", 60))
        self.max_retries = int(cfg.get("max_retries", 2))
        self.transport = transport
        self.key = None
        env = cfg.get("api_key_env")
        if env:
            self.key = os.environ.get(env)

    def check_ready(self) -> str | None:
        if self.cfg.get("api_key_env") and not self.key:
            return f"environment variable {self.cfg['api_key_env']} is not set"
        if not self.cfg.get("base_url") and self.kind != "anthropic":
            return "base_url is empty"
        if self.kind in ("openai_compatible", "anthropic") and not self.cfg.get("model"):
            return "model is empty"
        return None

    def client(self) -> httpx.Client:
        return httpx.Client(timeout=self.timeout, transport=self.transport)

    def _post(self, url: str, headers: dict, body: dict) -> tuple[httpx.Response | None, float, float, int, str | None]:
        t_all = time.perf_counter()
        last_err, resp, lat = None, None, None
        with self.client() as c:
            for attempt in range(1, self.max_retries + 2):
                t0 = time.perf_counter()
                try:
                    resp = c.post(url, headers=headers, content=json.dumps(body, ensure_ascii=False).encode("utf8"))
                    lat = (time.perf_counter() - t0) * 1000
                    if resp.status_code in (429, 500, 502, 503, 504) and attempt <= self.max_retries:
                        time.sleep(min(2 ** attempt, 20))
                        continue
                    return resp, lat, (time.perf_counter() - t_all) * 1000, attempt, None
                except httpx.HTTPError as exc:
                    last_err = f"{exc.__class__.__name__}"
                    lat = (time.perf_counter() - t0) * 1000
                    if attempt <= self.max_retries:
                        time.sleep(min(2 ** attempt, 20))
                        continue
                    return None, lat, (time.perf_counter() - t_all) * 1000, attempt, last_err
        return resp, lat or 0, (time.perf_counter() - t_all) * 1000, self.max_retries + 1, last_err

    def call(self, request: dict, case: dict, frozen: dict) -> Reply:
        raise NotImplementedError

    def render(self, request: dict) -> dict:
        """What would be sent (used by --dry-run). Never includes the key."""
        raise NotImplementedError


class ArabLingoHTTP(Adapter):
    """Your own service implementing ArabLingo's contract (docs/AI_INTEGRATION.md)."""
    kind = "arablingo_http"

    def render(self, request):
        return {"url": self.cfg["base_url"].rstrip("/") + "/translate", "headers": {"Authorization": "Bearer ***"} if self.cfg.get("api_key_env") else {},
                "body": request}

    def call(self, request, case, frozen):
        r = self.render(request)
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        resp, lat, tot, att, err = self._post(r["url"], headers, request)
        if resp is None:
            return Reply(False, None, None, "no reply", None, lat, tot, att, error=err)
        text = resp.text
        ok = 200 <= resp.status_code < 300
        parsed, perr = extract_json(text) if ok else (None, f"HTTP {resp.status_code}")
        usage = (parsed or {}).get("usage") if isinstance(parsed, dict) else None
        it = (usage or {}).get("input_tokens")
        ot = (usage or {}).get("output_tokens")
        est = it is None
        if est:
            it, ot = estimate_tokens(json.dumps(request, ensure_ascii=False)), estimate_tokens(text or "")
        return Reply(ok, text, parsed, perr, resp.status_code, lat, tot, att, it, ot, est,
                     error=None if ok else f"HTTP {resp.status_code}")


class OpenAICompatible(Adapter):
    kind = "openai_compatible"

    def body(self, request):
        b = {"model": self.cfg["model"],
             "messages": [{"role": "system", "content": system_prompt()},
                          {"role": "user", "content": json.dumps(request, ensure_ascii=False)}]}
        if self.cfg.get("temperature") is not None:
            b["temperature"] = self.cfg["temperature"]
        b[self.cfg.get("max_tokens_param", "max_tokens")] = int(self.cfg.get("max_output_tokens", 2500))
        if self.cfg.get("json_mode", True):
            b["response_format"] = {"type": "json_object"}
        b.update(self.cfg.get("extra_body") or {})
        return b

    def render(self, request):
        return {"url": self.cfg["base_url"].rstrip("/") + "/chat/completions",
                "headers": {"Authorization": "Bearer ***", **(self.cfg.get("extra_headers") or {})}, "body": self.body(request)}

    def call(self, request, case, frozen):
        r = self.render(request)
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.key or ''}", **(self.cfg.get("extra_headers") or {})}
        resp, lat, tot, att, err = self._post(r["url"], headers, r["body"])
        if resp is None:
            return Reply(False, None, None, "no reply", None, lat, tot, att, error=err)
        if not (200 <= resp.status_code < 300):
            return Reply(False, resp.text[:2000], None, f"HTTP {resp.status_code}", resp.status_code, lat, tot, att,
                         error=f"HTTP {resp.status_code}")
        try:
            j = resp.json()
            text = j["choices"][0]["message"].get("content")
            u = j.get("usage") or {}
        except Exception as exc:
            return Reply(False, resp.text[:2000], None, f"unexpected response shape: {exc}", resp.status_code, lat, tot, att, error="bad shape")
        parsed, perr = extract_json(text)
        it, ot = u.get("prompt_tokens"), u.get("completion_tokens")
        est = it is None
        if est:
            it, ot = estimate_tokens(json.dumps(r["body"], ensure_ascii=False)), estimate_tokens(text or "")
        return Reply(True, text, parsed, perr, resp.status_code, lat, tot, att, it, ot, est,
                     extra={"finish_reason": j["choices"][0].get("finish_reason")})


class Anthropic(Adapter):
    kind = "anthropic"

    def body(self, request):
        b = {"model": self.cfg["model"], "max_tokens": int(self.cfg.get("max_output_tokens", 2500)),
             "system": system_prompt(),
             "messages": [{"role": "user", "content": json.dumps(request, ensure_ascii=False)}]}
        if self.cfg.get("temperature") is not None:
            b["temperature"] = self.cfg["temperature"]
        b.update(self.cfg.get("extra_body") or {})
        return b

    def render(self, request):
        base = (self.cfg.get("base_url") or "https://api.anthropic.com").rstrip("/")
        return {"url": base + "/v1/messages", "headers": {"x-api-key": "***", "anthropic-version": self.cfg.get("api_version", "2023-06-01")},
                "body": self.body(request)}

    def call(self, request, case, frozen):
        r = self.render(request)
        headers = {"Content-Type": "application/json", "x-api-key": self.key or "",
                   "anthropic-version": self.cfg.get("api_version", "2023-06-01")}
        resp, lat, tot, att, err = self._post(r["url"], headers, r["body"])
        if resp is None:
            return Reply(False, None, None, "no reply", None, lat, tot, att, error=err)
        if not (200 <= resp.status_code < 300):
            return Reply(False, resp.text[:2000], None, f"HTTP {resp.status_code}", resp.status_code, lat, tot, att,
                         error=f"HTTP {resp.status_code}")
        try:
            j = resp.json()
            text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
            u = j.get("usage") or {}
        except Exception as exc:
            return Reply(False, resp.text[:2000], None, f"unexpected response shape: {exc}", resp.status_code, lat, tot, att, error="bad shape")
        parsed, perr = extract_json(text)
        it, ot = u.get("input_tokens"), u.get("output_tokens")
        est = it is None
        if est:
            it, ot = estimate_tokens(json.dumps(r["body"], ensure_ascii=False)), estimate_tokens(text or "")
        return Reply(True, text, parsed, perr, resp.status_code, lat, tot, att, it, ot, est,
                     extra={"stop_reason": j.get("stop_reason")})


# ---------------------------------------------------------------- offline mocks (harness self-test only)
def gold_answer(case: dict, frozen: dict) -> dict:
    """Build the reply a perfect provider would give, from the dataset's gold data."""
    g, x, refs = case.get("gold") or {}, case.get("expect") or {}, case.get("references") or {}
    ans: dict = {"translation": (refs.get("translation") or [None])[0], "detected_variety": x.get("variety") or frozen.get("detected_variety"),
                 "clarification": {"needed": bool(x.get("clarification")), "question": "Which meaning?" if x.get("clarification") else None,
                                   "interpretations": []},
                 "confidence": 0.9}
    if refs.get("msa_equivalent"):
        ans["msa_equivalent"] = refs["msa_equivalent"][0]
    if g.get("msa_vocalized"):
        ans["msa_equivalent_vocalized"] = g["msa_vocalized"]
        ans.setdefault("msa_equivalent", g["msa_vocalized"])
    if g.get("source_vocalized_any"):
        ans["source_vocalized"] = g["source_vocalized_any"][0]
    if x.get("transliteration_any"):
        ans["transliteration"] = x["transliteration_any"][0]
    if g.get("target_in_translation"):
        tv = refs["translation"][0]
        w = g["target_in_translation"]
        ans["translation_vocalized"] = tv.replace(w["word"], w["vocalized"])
    if g.get("target") and frozen.get("target_index") is not None:
        tok = next(t for t in frozen["request"]["context"]["tokens"] if t["index"] == frozen["target_index"])
        cand = next(c for c in tok["candidates"] if c.get("lemma") == g["target"]["lemma"])
        ans["diacritic_choices"] = [{"index": tok["index"], "candidate_id": cand["id"], "confidence": 0.9, "reason": "gold"}]
    groups = x.get("meaning_groups") or []
    ans["meaning_in_context"] = "; ".join(gr[0] for gr in groups) or None
    hm = x.get("homograph_meanings") or []
    ans["homographs"] = [{"vocalized": case["input"], "meaning": gr[0]} for gr in hm]
    ans["synonyms"] = [{"word": w} for w in (x.get("synonyms_any") or [])[:2]]
    ans["regional_usage"] = [{"region": r["region_any"][0], "meaning": r["meaning_any"][0], "frequency": "common"} for r in x.get("regions") or []]
    return ans


class MockGold(Adapter):
    kind = "mock_gold"

    def check_ready(self):
        return None

    def render(self, request):
        return {"url": "(offline mock)", "body": request}

    def call(self, request, case, frozen):
        ans = gold_answer(case, frozen)
        text = json.dumps(ans, ensure_ascii=False)
        return Reply(True, text, ans, None, 200, 50.0, 50.0, 1, estimate_tokens(json.dumps(request)), estimate_tokens(text), True, simulated=True)


class MockWeak(Adapter):
    """Deliberately flawed answers: wrong readings, missing fields, broken JSON, slow — to check that scoring punishes them."""
    kind = "mock_weak"

    def check_ready(self):
        return None

    def render(self, request):
        return {"url": "(offline mock)", "body": request}

    def call(self, request, case, frozen):
        rnd = random.Random(f"{case['id']}-{self.cfg.get('seed', 1)}")
        if rnd.random() < 0.1:
            return Reply(True, "Sure! Here is the translation: ...", None, "no JSON object found", 200, 900.0, 900.0, 1, 900, 30, True, simulated=True)
        ans = gold_answer(case, frozen)
        if ans.get("diacritic_choices") and rnd.random() < 0.6:
            tok = next(t for t in request["context"]["tokens"] if t["index"] == ans["diacritic_choices"][0]["index"])
            wrong = [c for c in tok["candidates"] if c.get("lemma") != case["gold"]["target"]["lemma"]]
            if wrong:
                ans["diacritic_choices"][0]["candidate_id"] = wrong[0]["id"]
        if rnd.random() < 0.5:
            ans.pop("synonyms", None)
            ans.pop("regional_usage", None)
        if rnd.random() < 0.4 and ans.get("translation"):
            ans["translation"] = ans["translation"].split()[0] + " ..."
        if rnd.random() < 0.3:
            ans["clarification"] = {"needed": not ans["clarification"]["needed"], "interpretations": []}
        if rnd.random() < 0.15:
            ans["confidence"] = "high"          # schema violation (must be a number 0..1)
        text = json.dumps(ans, ensure_ascii=False)
        return Reply(True, text, ans, None, 200, 2500.0 + rnd.random() * 1500, 2600.0, 1, 900, 400, True, simulated=True)


KINDS = {"arablingo_http": ArabLingoHTTP, "openai_compatible": OpenAICompatible, "anthropic": Anthropic,
         "mock_gold": MockGold, "mock_weak": MockWeak}


def make(cfg: dict, transport=None) -> Adapter:
    if cfg["kind"] not in KINDS:
        raise ValueError(f"unknown provider kind {cfg['kind']} (choose from {list(KINDS)})")
    return KINDS[cfg["kind"]](cfg, transport)
