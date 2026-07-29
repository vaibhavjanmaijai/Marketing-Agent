"""
OpenAI GPT implementation of LLMProviderPort.

VERIFICATION NOTE: requires the `openai` package, not installable in this
sandbox. Written against the documented OpenAI Python SDK (chat
completions with tools, and the embeddings endpoint) and reviewed by
hand; not executed. See claude_provider.py's module docstring for the
general verification caveat that applies to every file in this
directory.
"""
from __future__ import annotations

import json

import openai

from src.application.interfaces import (
    ChatRole,
    LLMCompletionResult,
    LLMProviderError,
    LLMProviderPort,
    LLMRequest,
    ToolCallRequest,
)
from src.domain.value_objects import ModelProvider

_DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"


class GptProvider(LLMProviderPort):

    def __init__(self, api_key: str, embedding_model: str = _DEFAULT_EMBEDDING_MODEL) -> None:
        self._client = openai.AsyncOpenAI(api_key=api_key)
        self._embedding_model = embedding_model

    async def complete(self, request: LLMRequest) -> LLMCompletionResult:
        messages = self._to_openai_messages(request)
        tools = self._to_openai_tools(request) if request.tools else openai.NOT_GIVEN

        try:
            response = await self._client.chat.completions.create(
                model=request.model_name,
                messages=messages,
                max_tokens=request.max_output_tokens,
                temperature=request.temperature,
                top_p=request.top_p,
                tools=tools,
            )
        except openai.RateLimitError as exc:
            raise LLMProviderError(ModelProvider.OPENAI, f"rate limited: {exc}", retryable=True) from exc
        except openai.APIStatusError as exc:
            retryable = exc.status_code >= 500
            raise LLMProviderError(ModelProvider.OPENAI, str(exc), retryable=retryable) from exc
        except openai.APIConnectionError as exc:
            raise LLMProviderError(ModelProvider.OPENAI, f"connection error: {exc}", retryable=True) from exc

        choice = response.choices[0]
        message = choice.message

        tool_calls: list[ToolCallRequest] = []
        if message.tool_calls:
            for tc in message.tool_calls:
                try:
                    tool_input = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    # A malformed tool-call argument string from the model
                    # must not crash the chat turn - surface it as an
                    # empty input dict so the tool executor's own
                    # validation (or absence of expected keys) produces a
                    # clear tool-error message back to the model, rather
                    # than this adapter raising and aborting the whole turn.
                    tool_input = {}
                tool_calls.append(ToolCallRequest(
                    tool_call_id=tc.id, tool_name=tc.function.name, tool_input=tool_input,
                ))

        return LLMCompletionResult(
            content=message.content or "",
            tool_calls=tuple(tool_calls),
            input_tokens=response.usage.prompt_tokens if response.usage else 0,
            output_tokens=response.usage.completion_tokens if response.usage else 0,
            model_used=response.model,
            finish_reason=choice.finish_reason or "stop",
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            response = await self._client.embeddings.create(model=self._embedding_model, input=texts)
        except openai.RateLimitError as exc:
            raise LLMProviderError(ModelProvider.OPENAI, f"rate limited: {exc}", retryable=True) from exc
        except openai.APIStatusError as exc:
            retryable = exc.status_code >= 500
            raise LLMProviderError(ModelProvider.OPENAI, str(exc), retryable=retryable) from exc
        # response.data is ordered to match the input list per OpenAI's
        # documented contract - no re-sorting needed.
        return [item.embedding for item in response.data]

    @staticmethod
    def _to_openai_messages(request: LLMRequest) -> list[dict]:
        messages: list[dict] = [{"role": "system", "content": request.system_prompt}]
        for turn in request.messages:
            if turn.role == ChatRole.USER:
                messages.append({"role": "user", "content": turn.content})
            elif turn.role == ChatRole.ASSISTANT:
                messages.append({"role": "assistant", "content": turn.content})
            elif turn.role == ChatRole.TOOL:
                # OpenAI's tool-result message DOES have a dedicated role
                # ("tool"), unlike Anthropic - this is exactly the kind of
                # per-provider quirk this adapter layer exists to absorb.
                messages.append({
                    "role": "tool", "tool_call_id": turn.tool_call_id, "content": turn.content,
                })
        return messages

    @staticmethod
    def _to_openai_tools(request: LLMRequest) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters_schema,
                },
            }
            for tool in request.tools
        ]
