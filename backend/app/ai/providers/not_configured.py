from __future__ import annotations

from ..base import AIProvider, IntegrationMissing

HOW = ("Set AI_PROVIDER=http and AI_PROVIDER_URL (+ AI_API_KEY) in backend/.env to connect your model, "
       "or AI_PROVIDER=demo to see labeled prototype demonstrations. See docs/AI_INTEGRATION.md.")


class NotConfiguredProvider(AIProvider):
    name = "none"
    mode = "none"

    def _raise(self):
        from ...config import get_settings
        if not get_settings().show_setup_hints:      # public test site: plain wording for experts
            raise IntegrationMissing("ai", "الترجمة والمعاني بالذكاء الاصطناعي غير مفعّلة في هذه النسخة التجريبية. "
                                           "يمكنك مراجعة التشكيل والقراءات المختلفة للكلمات واقتراح التصحيحات. — "
                                           "AI translation and meanings are not enabled in this test version. You can "
                                           "review the diacritization and word readings and suggest corrections.", HOW)
        raise IntegrationMissing("ai", "No AI model is connected yet. Contextual translation, meanings, synonyms, "
                                       "regional usage and examples require your AI provider.", HOW)

    def translate(self, req):
        self._raise()

    def word_details(self, req):
        self._raise()

    def resolve_diacritics(self, req):
        self._raise()

    def check_input(self, req, timeout=None):
        self._raise()
