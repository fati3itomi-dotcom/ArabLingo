"""AI provider for OpenAI-compatible Chat Completions APIs (used for OpenRouter).

It implements the same AIProvider interface and returns the same validated schemas
(AITranslation, AIWordDetails, AIDiacritization) as every other provider, so the
diacritization pipeline, the result screens and the correction workflow are unchanged.

Free-only safeguards (AI_REQUIRE_FREE_MODEL=true, the default):
  * the configured model id must end with ":free" — otherwise the provider refuses to start;
  * every request carries provider.max_price = 0, so OpenRouter will not route it to a priced endpoint;
  * the request never contains a "models" list, so there is no fallback to any other model.

Security: the API key lives only in the Authorization header of outgoing requests. It is
never logged, never put in error messages and never returned to the browser.
"""
from __future__ import annotations

import json
import logging
import re
import time
from functools import lru_cache
from pathlib import Path

import httpx
from pydantic import ValidationError

from ..base import AIProvider, ProviderError
from ..schemas import AIDiacritization, AIInputCheck, AITranslation, AIWordDetails

log = logging.getLogger("arablingo.ai")
logging.getLogger("httpx").setLevel(logging.WARNING)      # httpx INFO lines are not needed
PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
FREE_SUFFIX = ":free"


@lru_cache
def system_prompt(task: str) -> str:
    schema_model = {"translate": AITranslation, "word_details": AIWordDetails, "resolve_diacritics": AIDiacritization,
                    "check_input": AIInputCheck}[task]
    common = (PROMPTS / "common.md").read_text(encoding="utf8")
    body = (PROMPTS / f"{task}.md").read_text(encoding="utf8")
    schema = json.dumps(schema_model.model_json_schema(), ensure_ascii=False, separators=(",", ":"))
    return body.replace("{{COMMON}}", common).replace("{{SCHEMA}}", schema)


def extract_json(text: str | None) -> dict:
    """Parse the JSON object from a model reply (tolerates <think> blocks, code fences, stray prose)."""
    if not text:
        raise ProviderError("AI provider returned an empty reply")
    t = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S).strip()
    try:
        v = json.loads(t)
    except json.JSONDecodeError:
        s, e = t.find("{"), t.rfind("}")
        if s < 0 or e <= s:
            raise ProviderError("AI provider reply contains no JSON object")
        try:
            v = json.loads(t[s:e + 1])
        except json.JSONDecodeError as exc:
            raise ProviderError(f"AI provider reply is not valid JSON ({exc.msg})")
    if not isinstance(v, dict):
        raise ProviderError("AI provider reply is JSON but not an object")
    return v


class OpenAICompatibleProvider(AIProvider):
    mode = "live"

    def __init__(self, *, base_url: str, api_key: str, model: str, name: str = "openrouter", timeout: float = 45.0,
                 max_output_tokens: int = 1800, temperature: float | None = 0.0, json_mode: bool = False,
                 require_free: bool = True, data_collection: str = "", transport: httpx.BaseTransport | None = None):
        if not base_url:
            raise ValueError("AI_PROVIDER_URL is empty")
        if not api_key:
            raise ValueError("AI_API_KEY is not set")
        if not model:
            raise ValueError("AI_MODEL is not set — choose a model explicitly (see docs/AI_INTEGRATION.md)")
        if require_free and not model.endswith(FREE_SUFFIX):
            raise ValueError(f"AI_MODEL must end with '{FREE_SUFFIX}' while AI_REQUIRE_FREE_MODEL is true")
        if data_collection not in ("", "allow", "deny"):
            raise ValueError("AI_DATA_COLLECTION must be empty, 'allow' or 'deny'")
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.max_output_tokens = int(max_output_tokens)
        self.temperature = temperature
        self.json_mode = json_mode
        self.require_free = require_free
        self.data_collection = data_collection
        self._client = httpx.Client(timeout=timeout, transport=transport,
                                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"})

    # ------------------------------------------------------------------ request
    def build_body(self, task: str, request_json: str) -> dict:
        body: dict = {
            "model": self.model,                      # exactly one model — no "models" fallback list
            "messages": [{"role": "system", "content": system_prompt(task)},
                         {"role": "user", "content": request_json}],
            "max_tokens": self.max_output_tokens,
        }
        if self.temperature is not None:
            body["temperature"] = self.temperature
        if self.json_mode:                            # off by default: only for models that list "response_format"
            body["response_format"] = {"type": "json_object"}
        provider: dict = {}
        if self.require_free:
            provider["max_price"] = {"prompt": 0, "completion": 0, "request": 0, "image": 0}
        if self.data_collection:
            provider["data_collection"] = self.data_collection
        if provider:
            body["provider"] = provider
        return body

    def _chat(self, task: str, req, schema, timeout: float | None = None):
        body = self.build_body(task, req.model_dump_json(exclude_none=True))
        t0 = time.perf_counter()
        try:
            kw = {"timeout": timeout} if timeout else {}
            r = self._client.post(f"{self.base_url}/chat/completions", content=json.dumps(body, ensure_ascii=False).encode("utf8"), **kw)
        except httpx.TimeoutException as exc:
            raise ProviderError("AI provider timed out (free models can be slow — consider AI_TIMEOUT_SECONDS=90)") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"AI provider unreachable ({exc.__class__.__name__})") from exc
        ms = (time.perf_counter() - t0) * 1000
        if r.status_code != 200:
            raise ProviderError(self._error_message(r))
        try:
            j = r.json()
        except ValueError as exc:
            raise ProviderError("AI provider returned a non-JSON HTTP body") from exc
        if isinstance(j, dict) and j.get("error"):
            raise ProviderError(f"AI provider error: {str((j['error'] or {}).get('message', ''))[:160]}")
        try:
            choice = j["choices"][0]
            content = choice["message"].get("content")
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("AI provider reply has an unexpected shape") from exc
        u = j.get("usage") or {}
        log.info("ai task=%s model=%s served_by=%s latency_ms=%.0f prompt_tokens=%s completion_tokens=%s finish=%s",
                 task, self.model, j.get("model"), ms, u.get("prompt_tokens"), u.get("completion_tokens"),
                 choice.get("finish_reason"))
        if choice.get("finish_reason") == "length":
            raise ProviderError("AI reply was cut off (AI_MAX_OUTPUT_TOKENS too low for this answer)")
        data = extract_json(content)
        try:
            return schema.model_validate(data)
        except ValidationError as exc:
            raise ProviderError(f"AI provider reply does not match the schema: {exc.error_count()} error(s)") from exc

    @staticmethod
    def _error_message(r: httpx.Response) -> str:
        try:
            detail = str(((r.json() or {}).get("error") or {}).get("message", ""))[:160]
        except ValueError:
            detail = ""
        hints = {400: "bad request", 401: "invalid or missing API key", 402: "insufficient credits — the request would not be free",
                 403: "request refused (moderation or permission)", 404: "model or route not found (no free endpoint matched?)",
                 408: "provider timed out", 429: "rate limited — free-model limits reached (per minute / per day)",
                 502: "upstream model error", 503: "no available provider for this model"}
        return f"AI provider returned HTTP {r.status_code}: {hints.get(r.status_code, 'error')}" + (f" — {detail}" if detail else "")

    # ------------------------------------------------------------------ interface
    def translate(self, req):
        return self._chat("translate", req, AITranslation)

    def word_details(self, req):
        return self._chat("word_details", req, AIWordDetails)

    def resolve_diacritics(self, req):
        return self._chat("resolve_diacritics", req, AIDiacritization)

    def check_input(self, req, timeout=None):
        return self._chat("check_input", req, AIInputCheck, timeout)

    def health(self) -> dict:
        return {"name": self.name, "mode": self.mode, "model": self.model, "free_only": self.require_free,
                "json_mode": self.json_mode, "url": self.base_url}
