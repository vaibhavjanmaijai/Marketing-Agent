"""
Google Gemini implementation of LLMProviderPort.

VERIFICATION NOTE: requires the `google-generativeai` package, not
installable in this sandbox. Written against the documented
google.generativeai SDK (GenerativeModel, function calling via
FunctionDeclaration/Tool, embed_content) and reviewed by hand; not
executed. See claude_provider.py's module docstring for the general
verification caveat that applies to every file in this directory.
"""
from __future__ import annotations

import google.generativeai as genai

from src.application.interfaces import (
    ChatRole,
    LLMCompletionResult,
    LLMProviderError,
    LLMProviderPort,
    LLMRequest,
    ToolCallRequest,
)
from src.domain.value_objects import ModelProvider

_DEFAULT_EMBEDDING_MODEL = "models/text-embedding-004"


class GeminiProvider(LLMProviderPort):
    """
    Gemini's SDK models a conversation as a `history` list of `Content`
    objects with role "user" or "model" (note: "model", not "assistant" -
    yet another naming quirk this adapter absorbs) plus a final message
    sent via generate_content. Tool results in Gemini are represented as
    a "function_response" Part on a "user"-role turn, conceptually similar
    to Anthropic's tool_result-as-user-content-block pattern and unlike
    OpenAI's dedicated "tool" role.
    """

    def __init__(self, api_key: str) -> None:
        genai.configure(api_key=api_key)
        self._api_key = api_key

    async def complete(self, request: LLMRequest) -> LLMCompletionResult:
        model = genai.GenerativeModel(
            model_name=request.model_name,
            system_instruction=request.system_prompt,
            tools=self._to_gemini_tools(request) if request.tools else None,
        )
        history, final_message = self._split_history_and_final_message(request)
        chat = model.start_chat(history=history)

        generation_config = genai.types.GenerationConfig(
            temperature=request.temperature,
            top_p=request.top_p,
            max_output_tokens=request.max_output_tokens,
        )

        try:
            response = await chat.send_message_async(final_message, generation_config=generation_config)
        except genai.types.BlockedPromptException as exc:
            # Content-safety block is not a transient/retryable failure in
            # the usual sense, but retrying against a DIFFERENT provider
            # is still the correct fallback behavior (a different model's
            # safety filter may legitimately differ on borderline
            # content) - so retryable=True here is intentional.
            raise LLMProviderError(ModelProvider.GEMINI, f"prompt blocked: {exc}", retryable=True) from exc
        except Exception as exc:  # noqa: BLE001 - the google-generativeai
            # SDK does not expose as granular an exception hierarchy as
            # Anthropic/OpenAI's SDKs at the time of writing; catching
            # broadly here and classifying as retryable is the safer
            # default so a transient Gemini-side issue doesn't permanently
            # fail a chat turn when a fallback provider is configured.
            raise LLMProviderError(ModelProvider.GEMINI, str(exc), retryable=True) from exc

        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for part in response.candidates[0].content.parts:
            if hasattr(part, "text") and part.text:
                text_parts.append(part.text)
            if hasattr(part, "function_call") and part.function_call and part.function_call.name:
                fc = part.function_call
                tool_calls.append(ToolCallRequest(
                    # Gemini does not assign an explicit call id the way
                    # Anthropic/OpenAI do - synthesize one from the
                    # function name + position so downstream tool-result
                    # matching (ChatOrchestrationUseCase pairs each
                    # ToolCallRequest with one tool result message) still
                    # has a stable, unique identifier per call within the turn.
                    tool_call_id=f"{fc.name}_{len(tool_calls)}",
                    tool_name=fc.name,
                    tool_input=dict(fc.args) if fc.args else {},
                ))

        usage = response.usage_metadata
        return LLMCompletionResult(
            content="".join(text_parts),
            tool_calls=tuple(tool_calls),
            input_tokens=usage.prompt_token_count if usage else 0,
            output_tokens=usage.candidates_token_count if usage else 0,
            model_used=request.model_name,
            finish_reason=str(response.candidates[0].finish_reason) if response.candidates else "stop",
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        results: list[list[float]] = []
        # google-generativeai's embed_content does not offer a documented
        # batch-list endpoint the way OpenAI's does as a single call -
        # embedding one at a time here is the conservative, correct
        # choice over guessing at undocumented batch behavior. The
        # chunking utility already keeps each call's text count modest
        # (one document's worth of chunks at a time), so this is not a
        # meaningful throughput concern in practice.
        for text in texts:
            try:
                result = await genai.embed_content_async(model=_DEFAULT_EMBEDDING_MODEL, content=text)
            except Exception as exc:  # noqa: BLE001 - same SDK-exception-granularity caveat as above
                raise LLMProviderError(ModelProvider.GEMINI, str(exc), retryable=True) from exc
            results.append(result["embedding"])
        return results

    @staticmethod
    def _split_history_and_final_message(request: LLMRequest) -> tuple[list[dict], str]:
        """
        Gemini's chat.start_chat(history=...) takes every turn EXCEPT the
        newest one, which is then sent separately via
        send_message_async(final_message). This splits request.messages
        accordingly. The final message is always expected to be the most
        recent user turn (ChatOrchestrationUseCase always appends the new
        user message to history before calling complete()), so this
        method asserts that expectation explicitly rather than silently
        mishandling an unexpected shape.
        """
        if not request.messages:
            raise LLMProviderError(
                ModelProvider.GEMINI, "LLMRequest.messages must contain at least one turn.", retryable=False
            )

        *earlier_turns, last_turn = request.messages
        if last_turn.role != ChatRole.USER:
            raise LLMProviderError(
                ModelProvider.GEMINI,
                f"Expected the final turn to be a user message, got role={last_turn.role.value}. "
                "Gemini's chat API requires the new message to be sent as the final user turn.",
                retryable=False,
            )

        history = [GeminiProvider._turn_to_gemini_content(t) for t in earlier_turns]
        return history, last_turn.content

    @staticmethod
    def _turn_to_gemini_content(turn) -> dict:
        if turn.role == ChatRole.USER:
            return {"role": "user", "parts": [{"text": turn.content}]}
        if turn.role == ChatRole.ASSISTANT:
            return {"role": "model", "parts": [{"text": turn.content}]}
        if turn.role == ChatRole.TOOL:
            return {
                "role": "user",
                "parts": [{
                    "function_response": {
                        "name": turn.tool_name,
                        "response": {"result": turn.content},
                    },
                }],
            }
        raise LLMProviderError(
            ModelProvider.GEMINI, f"Unsupported chat role for Gemini: {turn.role}", retryable=False
        )

    @staticmethod
    def _to_gemini_tools(request: LLMRequest) -> list[dict]:
        return [{
            "function_declarations": [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters_schema,
                }
                for tool in request.tools
            ],
        }]
