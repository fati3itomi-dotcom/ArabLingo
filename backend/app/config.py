"""Runtime configuration — everything secret comes from environment variables (.env)."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ArabLingo API"
    database_url: str = "sqlite:///./arablingo.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # AI provider:
    #   "none"        (default) integration missing
    #   "demo"        labeled hand-written fixtures
    #   "http"        your own service implementing ArabLingo's contract (POST {url}/translate ...)
    #   "openrouter"  OpenRouter's OpenAI-compatible Chat Completions API (free ":free" models only by default)
    #   "anthropic"   Anthropic Claude API (Messages API), Claude Haiku 5.5 by default — paid per token
    ai_provider: str = "none"
    ai_provider_url: str = ""          # http: your service; openrouter: https://openrouter.ai/api/v1
    ai_api_key: str = ""               # sent as Authorization: Bearer <key>; never exposed to the browser or logs
    ai_timeout_seconds: float = 45.0

    # Chat-completions providers (openrouter)
    ai_model: str = ""                 # exact model id, e.g. a model ending in ":free" — never guessed by the app
    ai_require_free_model: bool = True # refuse model ids without ":free" and send provider.max_price = 0
    ai_max_output_tokens: int = 1800
    ai_temperature: float = 0.0
    ai_json_mode: bool = False         # true = send response_format {"type": "json_object"}; ONLY for models whose
                                       # supported_parameters list "response_format" (Nemotron 3 Ultra :free does not).
                                       # Replies are always parsed and schema-validated, with or without it.
    ai_data_collection: str = ""       # "" = account default, "deny" = only providers that do not store data

    # Input error detection before translation (typos, missing/substituted letters, keyboard layout, OCR errors)
    input_check_enabled: bool = True
    input_check_ai: str = "suspicious"             # off | suspicious (only when the local checker finds something,
                                                   # or for OCR/handwriting input) | always
    input_check_min_confidence: float = 0.70       # suggestions below this are not shown (no interruption)
    input_check_realword_min_confidence: float = 0.85  # AI flag on a word that exists (e.g. الطلب for الطلاب)
    input_check_ai_timeout_seconds: float = 25.0   # on timeout the local result is used; translation is never blocked

    # Anthropic Claude API (AI_PROVIDER=anthropic). The key is read only from ANTHROPIC_API_KEY.
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"      # Claude Haiku 5.5 (model id from Anthropic's docs)
    anthropic_max_tokens: int = 4000               # includes adaptive-thinking tokens
    anthropic_effort: str = "low"                  # low | medium | high — low = fastest and cheapest

    # Speech / vision providers: "none" | "http" ; OCR also supports "tesseract" (local)
    asr_provider: str = "none"
    asr_provider_url: str = ""
    asr_api_key: str = ""
    tts_provider: str = "none"
    tts_provider_url: str = ""
    tts_api_key: str = ""
    ocr_provider: str = "tesseract"
    ocr_provider_url: str = ""
    ocr_api_key: str = ""
    handwriting_provider: str = "none"
    handwriting_provider_url: str = ""
    handwriting_api_key: str = ""

    # Expert-feedback dashboard: team members must send this token (X-Dashboard-Token)
    dashboard_token: str = "change-me"

    max_upload_mb: int = 8
    max_text_chars: int = 2000
    enable_shakkala: bool = False
    preload_models: bool = True

    # Small servers (e.g. Render free, 512 MB RAM). LOW_MEMORY=true never loads CAMeL BERT / MLE, the CAMeL
    # morphology databases (~400 MB each) or the MADAR dialect model (~250 MB). Mishkal (~55 MB) is the local
    # MSA diacritizer; the AI provider resolves its ambiguous readings, identifies the dialect and vocalizes
    # dialect text. Keep it false on machines with enough memory (all local models are used).
    low_memory: bool = False

    # Public test deployments
    show_setup_hints: bool = True      # false on a public site: hide "how to enable" developer instructions

    @property
    def sqlalchemy_url(self) -> str:
        """Accept the plain postgres:// URLs that hosting providers (Neon, Supabase…) show."""
        u = self.database_url.strip()
        for prefix in ("postgres://", "postgresql://"):
            if u.startswith(prefix):
                return "postgresql+psycopg://" + u[len(prefix):]
        return u


@lru_cache
def get_settings() -> Settings:
    return Settings()
