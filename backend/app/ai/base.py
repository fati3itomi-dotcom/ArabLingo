"""AI provider interface. Implement `AIProvider` (or point the HTTP provider at your service)."""
from __future__ import annotations

from abc import ABC, abstractmethod

from .schemas import (AIDiacritization, AIInputCheck, AITranslation, AIWordDetails, DiacritizeRequest,
                      InputCheckRequest, TranslateRequest, WordDetailsRequest)


class IntegrationMissing(Exception):
    """Raised when a feature needs an external AI / speech / vision service that is not connected."""

    def __init__(self, service: str, message: str, how_to_enable: str):
        super().__init__(message)
        self.service = service
        self.message = message
        self.how_to_enable = how_to_enable

    def as_dict(self):
        from ..config import get_settings
        hint = self.how_to_enable if get_settings().show_setup_hints else ""
        return {"status": "missing_integration", "service": self.service, "message": self.message,
                "how_to_enable": hint}


class ProviderError(Exception):
    pass


class AIProvider(ABC):
    name = "base"
    mode = "live"          # live | demo | none

    @abstractmethod
    def translate(self, req: TranslateRequest) -> AITranslation: ...

    @abstractmethod
    def word_details(self, req: WordDetailsRequest) -> AIWordDetails: ...

    @abstractmethod
    def resolve_diacritics(self, req: DiacritizeRequest) -> AIDiacritization: ...

    def check_input(self, req: InputCheckRequest, timeout: float | None = None) -> AIInputCheck:
        """Review the user's input for typing / OCR / keyboard errors before translation (optional capability)."""
        raise IntegrationMissing("ai", f"The AI provider '{self.name}' does not review input.",
                                 "Use AI_PROVIDER=openrouter or an HTTP service that implements POST /check-input.")

    def health(self) -> dict:
        return {"name": self.name, "mode": self.mode}
