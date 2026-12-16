"""AI provider for the Anthropic Claude API (Messages API), default model Claude Haiku 5.5.

    POST https://api.anthropic.com/v1/messages
    headers: x-api-key: <ANTHROPIC_API_KEY>, anthropic-version: 2026-10-21, content-type: application/json

It implements the same AIProvider interface, uses the same prompts (backend/app/ai/prompts/) and
returns the same validated schemas as every other provider. CAMeL Tools, Mishkal, the dialect
rules and the local checks run before the model is called and are not changed by this provider.

Claude Haiku 5.5 request rules (Anthropic docs): temperature / top_p / top_k are not sent (they
return a 400), the request never ends with an assistant prefill, and adaptive thinking is on by
default — thinking blocks are skipped and only `text` blocks are parsed. Thinking tokens count
toward max_tokens, so ANTHROPIC_MAX_TOKENS leaves room for both.

Security: the key is read from ANTHROPIC_API_KEY (backend/.env) and is only ever placed in the
x-api-key header. It is never logged, never put in an error message and never sent to the browser.
"""
from __future__ import annotations

import json
import logging
import time

import httpx
from pydantic import ValidationError

from ..base import AIProvider, ProviderError
from ..schemas import AIDiacritization, AIInputCheck, AITranslation, AIWordDetails
from .openai_compatible import extract_json, system_prompt

log = logging.getLogger("arablingo.ai")
ANTHROPIC_URL = "https://api.anthropic.com"
API_VERSION = "2026-10-21"
DEFAULT_MODEL = "claude-haiku-5-5"
EFFORTS = ("low", "medium", "high")


class AnthropicProvider(AIProvider):
    name = "anthropic"
    mode = "live"

    def __init__(self, *, api_key: str, model: str = DEFAULT_MODEL, base_url: str = ANTHROPIC_URL,
                 timeout: float = 45.0, max_tokens: int = 4000, effort: str = "low",
                 transport: httpx.BaseTransport | None = None):
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY is not set in backend/.env")
        if not model:
            raise ValueError("ANTHROPIC_MODEL is empty")
        if effort and effort not in EFFORTS:
            raise ValueError(f"ANTHROPIC_EFFORT must be one of {', '.join(EFFORTS)} (or empty)")
        self.model = model
        self.base_url = (base_url or ANTHROPIC_URL).rstrip("/")
        self.max_tokens = int(max_tokens)
        self.effort = effort
        self._key = api_key
        self._client = httpx.Client(timeout=timeout, transport=transport, headers={
            "x-api-key": api_key, "anthropic-version": API_VERSION, "content-type": "application/json"})

    # ------------------------------------------------------------------ request
    def build_body(self, task: str, request_json: str) -> dict:
        body: dict = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system_prompt(task),
            "messages": [{"role": "user", "content": request_json}],     # ends with a user turn: no prefill
        }
        if self.effort:
            body["output_config"] = {"effort": self.effort}
        return body

    def _chat(self, task: str, req, schema, timeout: float | None = None):
        body = self.build_body(task, req.model_dump_json(exclude_none=True))
        t0 = time.perf_counter()
        try:
            kw = {"timeout": timeout} if timeout else {}
            r = self._client.post(f"{self.base_url}/v1/messages",
                                  content=json.dumps(body, ensure_ascii=False).encode("utf8"), **kw)
        except httpx.TimeoutException as exc:
            raise ProviderError("Claude API timed out (raise AI_TIMEOUT_SECONDS if this repeats)") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Claude API unreachable ({exc.__class__.__name__})") from exc
        ms = (time.perf_counter() - t0) * 1000
        if r.status_code != 200:
            raise ProviderError(self._error_message(r).replace(self._key, "***"))
        try:
            j = r.json()
        except ValueError as exc:
            raise ProviderError("Claude API returned a non-JSON HTTP body") from exc
        blocks = j.get("content") if isinstance(j, dict) else None
        if not isinstance(blocks, list):
            raise ProviderError("Claude API reply has an unexpected shape")
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        u = j.get("usage") or {}
        stop = j.get("stop_reason")
        log.info("ai task=%s model=%s latency_ms=%.0f input_tokens=%s output_tokens=%s stop=%s",
                 task, j.get("model", self.model), ms, u.get("input_tokens"), u.get("output_tokens"), stop)
        if stop == "max_tokens":
            raise ProviderError("Claude reply was cut off (raise ANTHROPIC_MAX_TOKENS)")
        if stop == "refusal":
            raise ProviderError("Claude declined to answer this input")
        data = extract_json(text)
        try:
            return schema.model_validate(data)
        except ValidationError as exc:
            raise ProviderError(f"Claude reply does not match the schema: {exc.error_count()} error(s)") from exc

    @staticmethod
    def _error_message(r: httpx.Response) -> str:
        try:
            detail = str(((r.json() or {}).get("error") or {}).get("message", ""))[:160]
        except ValueError:
            detail = ""
        hints = {400: "bad request (check the model id, or the account's credit balance)",
                 401: "invalid or missing ANTHROPIC_API_KEY", 403: "the key has no permission for this request",
                 404: "model not found (check ANTHROPIC_MODEL)", 413: "request too large",
                 429: "rate limit reached — wait and retry", 500: "Claude API internal error",
                 529: "Claude API is overloaded — retry shortly"}
        return f"Claude API returned HTTP {r.status_code}: {hints.get(r.status_code, 'error')}" + (f" — {detail}" if detail else "")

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
        return {"name": self.name, "mode": self.mode, "model": self.model, "effort": self.effort or "default",
                "url": self.base_url}
