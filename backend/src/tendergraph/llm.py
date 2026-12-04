"""LLM provider selection for Pydantic AI agents.

* ``xai``: Grok through xAI, key from ``XAI_API_KEY`` (or ``LLM_API_KEY``).
* ``openai``: any OpenAI-compatible endpoint (``LLM_BASE_URL``, ``LLM_API_KEY``).
* ``test``: Pydantic AI's offline TestModel, for deterministic automated tests.
* empty: AI features disabled; the rest of the application keeps working.
"""

from __future__ import annotations

from tendergraph.config import Settings, get_settings


def build_model(s: Settings | None = None):
    s = s or get_settings()
    if s.llm_provider == "test":
        from pydantic_ai.models.test import TestModel

        return TestModel()
    if s.llm_provider == "xai":
        key = s.xai_api_key or s.llm_api_key
        if not key:
            return None
        from pydantic_ai.models.xai import XaiModel
        from pydantic_ai.providers.xai import XaiProvider

        return XaiModel(s.llm_model, provider=XaiProvider(api_key=key))
    if s.llm_provider == "openai":
        if not s.llm_api_key:
            return None
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider

        return OpenAIChatModel(s.llm_model, provider=OpenAIProvider(api_key=s.llm_api_key,
                                                                    base_url=s.llm_base_url or None))
    return None


def model_name(s: Settings | None = None) -> str | None:
    s = s or get_settings()
    if build_model(s) is None:
        return None
    return "test" if s.llm_provider == "test" else f"{s.llm_provider}:{s.llm_model}"
