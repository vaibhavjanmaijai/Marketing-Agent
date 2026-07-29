"""
Anthropic Claude implementation of LLMProviderPort.

VERIFICATION NOTE: requires the `anthropic` package, not installable in
this sandbox (no network access). Written against the documented
Anthropic Python SDK (messages.create, tool_use content blocks) and
reviewed by hand; not executed. LLMProviderPort itself IS executed and
tested via ScriptedLLMProvider (see
tests/unit/application/test_chat_orchestration.py) - this adapter is a
drop-in replacement requiring no use-case changes.
"""
from __future__ import annotations

import anthropic

from src.application.interfaces import (
    ChatRole,
    LLMCompletionResult,
    LLMProviderError,
    LLMProviderPort,
    LLMRequest,
    ToolCallRequest,
)
from src.domain.value_objects import ModelProvider

# Anthropic's embeddings are not offered via the Messages API - Claude
# itself has no first-party embedding endpoint. Voyage AI is Anthropic's
# recommended embedding partner. Rather than silently degrading RAG to
# garbage vectors, this adapter raises clearly if embed() is called and
# no fallback is configured, forcing an explicit choice at the
# composition-root level (e.g. route embeddings through OpenAI's adapter
# regardless of which provider drives chat completions for a given agent
# - LLMProviderFactory makes this trivial since embed() is requested via
# the SAME factory.get_provider() call as complete(), so a composition
# root can construct ClaudeProvider with an injected embedding delegate).
class ClaudeProvider(LLMProviderPort):

    def __init__(self, api_key: str, embedding_delegate: LLMProviderPort | None = None) -> None:
        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        self._embedding_delegate = embedding_delegate

    async def complete(self, request: LLMRequest) -> LLMCompletionResult:
        messages = self._to_anthropic_messages(request)
        tools = self._to_anthropic_tools(request) if request.tools else anthropic.NOT_GIVEN

        try:
            response = await self._client.messages.create(
                model=request.model_name,
                system=request.system_prompt,
                messages=messages,
                max_tokens=request.max_output_tokens,
                temperature=request.temperature,
                top_p=request.top_p,
                tools=tools,
            )
        except anthropic.RateLimitError as exc:
            raise LLMProviderError(ModelProvider.CLAUDE, f"rate limited: {exc}", retryable=True) from exc
        except anthropic.APIStatusError as exc:
            # 5xx is retryable (transient), 4xx (bad request, auth) is not -
            # this distinction is what drives whether ChatOrchestrationUseCase's
            # fallback logic even helps (retrying the SAME malformed
            # request against a different provider could still fail the
            # same way for a different reason, but a transient 5xx
            # genuinely benefits from failover).
            retryable = exc.status_code >= 500
            raise LLMProviderError(ModelProvider.CLAUDE, str(exc), retryable=retryable) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMProviderError(ModelProvider.CLAUDE, f"connection error: {exc}", retryable=True) from exc

        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(ToolCallRequest(
                    tool_call_id=block.id, tool_name=block.name, tool_input=block.input,
                ))

        return LLMCompletionResult(
            content="".join(text_parts),
            tool_calls=tuple(tool_calls),
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            model_used=response.model,
            finish_reason=response.stop_reason or "stop",
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if self._embedding_delegate is not None:
            return await self._embedding_delegate.embed(texts)
        raise LLMProviderError(
            ModelProvider.CLAUDE,
            "Claude has no first-party embeddings endpoint. Configure an "
            "embedding_delegate (e.g. the OpenAI adapter) for this provider "
            "in the composition root, or use a dedicated embedding provider "
            "like Voyage AI.",
            retryable=False,
        )

    @staticmethod
    def _to_anthropic_messages(request: LLMRequest) -> list[dict]:
        """
        Anthropic's Messages API has no standalone 'tool' role - a tool
        result is a user-turn content block of type tool_result. This
        translation is exactly why ChatTurn.role/tool_call_id exist as
        provider-agnostic fields: ChatOrchestrationUseCase never needs to
        know this quirk, only this adapter does.
        """
        messages: list[dict] = []
        for turn in request.messages:
            if turn.role == ChatRole.USER:
                messages.append({"role": "user", "content": turn.content})
            elif turn.role == ChatRole.ASSISTANT:
                messages.append({"role": "assistant", "content": turn.content})
            elif turn.role == ChatRole.TOOL:
                messages.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": turn.tool_call_id,
                        "content": turn.content,
                    }],
                })
            # ChatRole.SYSTEM turns are never expected mid-conversation -
            # system prompt is passed via the dedicated `system` param,
            # consistent with how SystemPromptAssembler produces exactly
            # one system string per request.
        return messages

    @staticmethod
    def _to_anthropic_tools(request: LLMRequest) -> list[dict]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.parameters_schema,
            }
            for tool in request.tools
        ]
