"""OpenAI and Anthropic adapters. Both request JSON that matches the caller's schema."""

import anthropic
import openai
from openai import OpenAI

from app.core.errors import ProviderRejected, RetryableError
from app.modules.ai.provider import Embeddings, ModelRequest, ModelResult
from app.modules.ai.schema import InvalidModelOutput

TIMEOUT_SECONDS = 60
# Timeouts, conflicts, rate limits and every server fault are worth another try.
_TRANSIENT = {408, 409, 429}


def provider_error(provider: str, status: int) -> Exception:
    """Map an HTTP status by number, so new SDK exception classes cannot change the outcome."""
    if status in _TRANSIENT or status >= 500:
        return RetryableError(f"{provider}_unavailable")
    return ProviderRejected("The AI provider rejected the request", code=f"{provider}_{status}")


class OpenAIModel:
    is_mock = False

    def __init__(self, api_key: str, default_model: str) -> None:
        # Celery owns retries, so the SDK's own are turned off.
        self._client = OpenAI(api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=0)
        self._default = default_model

    def generate(self, request: ModelRequest) -> ModelResult:
        try:
            response = self._client.responses.create(
                model=request.model or self._default,
                instructions=request.system,
                input=request.user_text(),
                max_output_tokens=request.max_output_tokens,
                store=False,
                text={
                    "format": {
                        "type": "json_schema", "name": request.schema_name, "strict": True,
                        "schema": request.json_schema,
                    }
                },
            )
        except openai.APIConnectionError as exc:  # also covers timeouts
            raise RetryableError("openai_unavailable") from exc
        except openai.APIStatusError as exc:
            raise provider_error("openai", exc.status_code) from exc
        if response.status != "completed" or not response.output_text:
            raise InvalidModelOutput("The AI response was incomplete")
        usage = response.usage
        return ModelResult(
            text=response.output_text, model=response.model,
            input_tokens=usage.input_tokens if usage else 0, output_tokens=usage.output_tokens if usage else 0,
        )


class AnthropicModel:
    is_mock = False

    def __init__(self, api_key: str, default_model: str) -> None:
        self._client = anthropic.Anthropic(api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=0)
        self._default = default_model

    def generate(self, request: ModelRequest) -> ModelResult:
        try:
            response = self._client.messages.create(
                model=request.model or self._default,
                system=request.system,
                messages=[{"role": "user", "content": request.user_text()}],
                max_tokens=request.max_output_tokens,
                output_config={"format": {"type": "json_schema", "schema": request.json_schema}},
            )
        except anthropic.APIConnectionError as exc:  # also covers timeouts
            raise RetryableError("anthropic_unavailable") from exc
        except anthropic.APIStatusError as exc:
            raise provider_error("anthropic", exc.status_code) from exc
        text = "".join(block.text for block in response.content if block.type == "text")
        if response.stop_reason != "end_turn" or not text:
            raise InvalidModelOutput("The AI response was incomplete")
        return ModelResult(
            text=text, model=response.model, input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )


class OpenAIEmbedder:
    def __init__(self, api_key: str, model: str, dimensions: int) -> None:
        self._client = OpenAI(api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=0)
        self._model = model
        self._dimensions = dimensions

    def embed(self, texts: list[str]) -> Embeddings:
        try:
            result = self._client.embeddings.create(model=self._model, input=texts, dimensions=self._dimensions)
        except openai.APIConnectionError as exc:
            raise RetryableError("openai_unavailable") from exc
        except openai.APIStatusError as exc:
            raise provider_error("openai", exc.status_code) from exc
        return Embeddings([row.embedding for row in result.data], result.usage.total_tokens)
