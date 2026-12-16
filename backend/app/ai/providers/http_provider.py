"""Generic HTTP adapter: ArabLingo POSTs the request schema to your service and validates the reply.

    POST {AI_PROVIDER_URL}/translate            body: TranslateRequest   -> AITranslation
    POST {AI_PROVIDER_URL}/word-details         body: WordDetailsRequest -> AIWordDetails
    POST {AI_PROVIDER_URL}/resolve-diacritics   body: DiacritizeRequest  -> AIDiacritization
    POST {AI_PROVIDER_URL}/check-input          body: InputCheckRequest  -> AIInputCheck   (optional; 404 = not supported)

Headers: Authorization: Bearer <AI_API_KEY>, Content-Type: application/json
JSON Schemas for all bodies: GET /api/ai/schema on the ArabLingo backend.
"""
from __future__ import annotations

import httpx
from pydantic import ValidationError

from ..base import AIProvider, IntegrationMissing, ProviderError
from ..schemas import AIDiacritization, AIInputCheck, AITranslation, AIWordDetails


class HTTPProvider(AIProvider):
    name = "http"
    mode = "live"

    def __init__(self, base_url: str, api_key: str = "", timeout: float = 45.0, transport: httpx.BaseTransport | None = None):
        if not base_url:
            raise ValueError("AI_PROVIDER_URL is empty")
        self.base_url = base_url.rstrip("/")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self.client = httpx.Client(timeout=timeout, headers=headers, transport=transport)

    def _post(self, path: str, body, model, timeout: float | None = None):
        try:
            kw = {"timeout": timeout} if timeout else {}
            r = self.client.post(f"{self.base_url}{path}", content=body.model_dump_json(), **kw)
            if r.status_code == 404 and path == "/check-input":
                raise IntegrationMissing("ai", "The connected AI service does not implement /check-input.",
                                         "Add POST /check-input to your service (schema: GET /api/ai/schema).")
            r.raise_for_status()
            return model.model_validate(r.json())
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"AI provider returned HTTP {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"AI provider unreachable: {exc.__class__.__name__}") from exc
        except ValidationError as exc:
            raise ProviderError(f"AI provider reply does not match the schema: {exc.error_count()} error(s)") from exc

    def translate(self, req):
        return self._post("/translate", req, AITranslation)

    def word_details(self, req):
        return self._post("/word-details", req, AIWordDetails)

    def resolve_diacritics(self, req):
        return self._post("/resolve-diacritics", req, AIDiacritization)

    def check_input(self, req, timeout=None):
        return self._post("/check-input", req, AIInputCheck, timeout)

    def health(self):
        return {"name": self.name, "mode": self.mode, "url": self.base_url}
