"""
Production LLMProviderFactory: resolves ModelProvider enum values to the
real Claude/GPT/Gemini adapters, constructed once from config and cached.

This is the ONE place in the entire codebase where "if provider == X"
branching on ModelProvider exists for selecting an LLM implementation -
every use case and the orchestration layer call `factory.get_provider(p)`
and never branch on the provider themselves, which is what makes
"switching models is a config change" actually true rather than aspirational.
"""
from __future__ import annotations

from src.application.interfaces import LLMProviderFactory, LLMProviderPort
from src.domain.value_objects import ModelProvider
from src.infrastructure.llm.providers.claude_provider import ClaudeProvider
from src.infrastructure.llm.providers.gemini_provider import GeminiProvider
from src.infrastructure.llm.providers.gpt_provider import GptProvider


class ProductionLLMProviderFactory(LLMProviderFactory):
    """
    Lazily constructs and caches one provider instance per ModelProvider
    value actually requested - a tenant using only Claude agents never
    pays the cost (or requires the API key) of instantiating the Gemini
    client, and vice versa.

    `claude_embedding_fallback`: since Claude has no first-party
    embeddings endpoint (see ClaudeProvider's module docstring), agents
    configured to use Claude for chat still need *something* to call for
    embed() - by default this factory routes Claude's embed() calls
    through the OpenAI provider if an OpenAI API key is also configured,
    since that's the most common practical setup. Pass
    claude_embedding_fallback=False to disable this and have Claude's
    embed() raise instead (e.g. if you've configured a dedicated Voyage
    AI integration elsewhere and don't want silent OpenAI usage).
    """

    def __init__(
        self,
        anthropic_api_key: str | None = None,
        openai_api_key: str | None = None,
        google_api_key: str | None = None,
        *,
        claude_embedding_fallback: bool = True,
    ) -> None:
        self._anthropic_api_key = anthropic_api_key
        self._openai_api_key = openai_api_key
        self._google_api_key = google_api_key
        self._claude_embedding_fallback = claude_embedding_fallback
        self._cache: dict[ModelProvider, LLMProviderPort] = {}

    def get_provider(self, provider: ModelProvider) -> LLMProviderPort:
        if provider in self._cache:
            return self._cache[provider]

        instance = self._build_provider(provider)
        self._cache[provider] = instance
        return instance

    def _build_provider(self, provider: ModelProvider) -> LLMProviderPort:
        if provider == ModelProvider.CLAUDE:
            if not self._anthropic_api_key:
                raise ValueError("ANTHROPIC_API_KEY is not configured but a Claude-backed agent was used.")
            embedding_delegate = None
            if self._claude_embedding_fallback and self._openai_api_key:
                # Reuse the cache so we don't construct two separate
                # OpenAI clients if an agent ALSO directly uses GPT.
                embedding_delegate = self.get_provider(ModelProvider.OPENAI)
            return ClaudeProvider(self._anthropic_api_key, embedding_delegate=embedding_delegate)

        if provider == ModelProvider.OPENAI:
            if not self._openai_api_key:
                raise ValueError("OPENAI_API_KEY is not configured but a GPT-backed agent was used.")
            return GptProvider(self._openai_api_key)

        if provider == ModelProvider.GEMINI:
            if not self._google_api_key:
                raise ValueError("GOOGLE_API_KEY is not configured but a Gemini-backed agent was used.")
            return GeminiProvider(self._google_api_key)

        raise ValueError(f"Unknown ModelProvider: {provider}")
