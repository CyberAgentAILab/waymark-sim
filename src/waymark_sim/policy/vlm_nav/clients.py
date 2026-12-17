# SPDX-License-Identifier: Apache-2.0
"""The two VLM backends, behind one ``ask`` call.

Qwen is served by vLLM's Chat Completions API; the OpenAI model is called through
the Responses API, the one surface where image input, a strict JSON schema and a
reasoning summary were all confirmed to work together. Each backend returns the
same ``VLMReply``, so nothing downstream branches on which model answered.

"Thinking" means different knobs on the two models. Qwen is a hybrid-thinking
model with an on/off switch. The OpenAI models always reason, so "off" is effort
``low`` with no summary requested, and "on" is ``medium`` effort with the summary.

``openai`` is imported when a client is built, so importing this module (and the
policy logic above it) needs only the default environment.
"""

from __future__ import annotations

import base64
import io
import json
import time
from collections.abc import Callable
from typing import Any, Literal, NamedTuple, Protocol, TypedDict

import numpy as np
from PIL import Image

from waymark_sim.policy.vlm_nav.constants import DECODING_TEMPERATURE
from waymark_sim.policy.vlm_nav.settings import Thinking, VLMBackend, VLMConfigError, VLMSettings

QWEN_MAX_TOKENS = {Thinking.ON: 16384, Thinking.OFF: 1024}
OPENAI_MAX_OUTPUT_TOKENS = {Thinking.ON: 32000, Thinking.OFF: 4000}
OPENAI_REASONING = {
    Thinking.ON: {"effort": "medium", "summary": "auto"},
    Thinking.OFF: {"effort": "low"},
}
# Qwen with thinking on has been measured at 8.7k reasoning tokens for one pose at
# ~4 tok/s on a shared server: 38 minutes for a single answer. The timeout has to
# outlast that, and the SDK's own retries are off so a slow answer is not silently
# requested thrice over on top of `with_retries`, whose sends the request cap counts.
REQUEST_TIMEOUT_SECONDS = {Thinking.ON: 3600.0, Thinking.OFF: 600.0}
SDK_MAX_RETRIES = 0
MAX_TRANSPORT_RETRIES = 2
INCOMPLETE_RESPONSE = "incomplete response: no answer or no usage"
# The Responses API output item that carries the reasoning summary.
REASONING_ITEM_TYPE = "reasoning"

# A JSON object as the SDK takes and returns it: its keys are the provider's, so a
# dict is right, and its values are bounded by JSON until the proposer reads a record.
type JsonValue = str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]
JsonObject = dict[str, JsonValue]


class VLMError(RuntimeError):
    """A VLM backend could not produce a usable response."""


class ContentPart(NamedTuple):
    """One piece of the user message: text, or a PNG image."""

    text: str | None = None
    image_png: bytes | None = None


class TokenUsage(NamedTuple):
    """Token counts one response reported.

    `reasoning` is a subset of `output`, and `cached` a subset of `input`. None
    means the provider did not report that count.
    """

    input: int
    cached: int
    output: int
    reasoning: int | None


class JsonSchemaFormat(TypedDict):
    """The Responses API's strict JSON schema format."""

    type: Literal["json_schema"]
    name: str
    schema: JsonObject
    strict: bool


class ResponseTextConfig(TypedDict):
    """The Responses API ``text`` option."""

    format: JsonSchemaFormat


class VLMReply(NamedTuple):
    """The parsed answer, the usage reported for it, and the sends it took to get it."""

    answer: JsonObject
    reasoning: str | None
    usage: TokenUsage
    latency_seconds: float
    sends: int = 1


class PoseVLM(Protocol):
    """What the proposer needs of a VLM: its model name and one question."""

    @property
    def model(self) -> str: ...

    def ask(
        self, parts: list[ContentPart], schema: JsonObject, schema_name: str, max_sends: int
    ) -> VLMReply: ...


def png_bytes(rgb: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(np.asarray(rgb, dtype=np.uint8)).save(buffer, format="PNG")
    return buffer.getvalue()


def data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def chat_content(parts: list[ContentPart]) -> list[JsonObject]:
    """Parts in the Chat Completions message shape."""
    return [
        {"type": "text", "text": part.text}
        if part.image_png is None
        else {"type": "image_url", "image_url": {"url": data_url(part.image_png)}}
        for part in parts
    ]


def responses_content(parts: list[ContentPart]) -> list[JsonObject]:
    """Parts in the Responses API message shape."""
    return [
        {"type": "input_text", "text": part.text}
        if part.image_png is None
        else {"type": "input_image", "image_url": data_url(part.image_png)}
        for part in parts
    ]


def strict_schema_text(schema: JsonObject, schema_name: str) -> ResponseTextConfig:
    """The Responses API ``text`` option that holds the answer to `schema`."""
    response_format = JsonSchemaFormat(
        type="json_schema", name=schema_name, schema=schema, strict=True
    )
    return ResponseTextConfig(format=response_format)


def with_retries(
    send: Callable[[], VLMReply],
    transient: tuple[type[Exception], ...],
    permanent: tuple[type[Exception], ...],
    description: str,
    max_sends: int,
) -> VLMReply:
    """`send()`'s result, sending again only after a `transient` failure.

    Every send may be billed, so at most `max_sends` go out. The full error goes to the
    terminal; `VLMError` names only its type, since the provider wrote the rest.
    """
    allowed_sends = min(MAX_TRANSPORT_RETRIES + 1, max_sends)
    last_error: Exception | None = None
    for sends in range(1, allowed_sends + 1):
        try:
            return send()._replace(sends=sends)
        except transient as error:
            last_error = error
            print(f"[vlm] {description}: send {sends}/{allowed_sends}: {str(error)!r}", flush=True)
        except permanent as error:
            print(f"[vlm] {description}: {str(error)!r}", flush=True)
            raise VLMError(f"{description} failed: {type(error).__name__}") from error
    raise VLMError(
        f"{description} failed after {allowed_sends} sends: {type(last_error).__name__}"
    ) from last_error


def qwen_usage(usage: Any) -> TokenUsage:
    details = getattr(usage, "prompt_tokens_details", None)
    completion_details = getattr(usage, "completion_tokens_details", None)
    return TokenUsage(
        input=required_token_count(usage, "prompt_tokens"),
        cached=int(getattr(details, "cached_tokens", 0) or 0),
        output=required_token_count(usage, "completion_tokens"),
        reasoning=getattr(completion_details, "reasoning_tokens", None),
    )


def openai_usage(usage: Any) -> TokenUsage:
    input_details = getattr(usage, "input_tokens_details", None)
    output_details = getattr(usage, "output_tokens_details", None)
    return TokenUsage(
        input=required_token_count(usage, "input_tokens"),
        cached=int(getattr(input_details, "cached_tokens", 0) or 0),
        output=required_token_count(usage, "output_tokens"),
        reasoning=getattr(output_details, "reasoning_tokens", None),
    )


def required_token_count(usage: Any, field: str) -> int:
    count = getattr(usage, field, None)
    if type(count) is not int or count < 0:
        raise VLMError(f"invalid response usage: {field} must be a non-negative integer")
    return count


def reasoning_summary(output_items: Any) -> str | None:
    """The concatenated reasoning summary of a Responses API output, if any."""
    texts = [
        summary.text
        for item in output_items
        if item.type == REASONING_ITEM_TYPE
        for summary in (item.summary or [])
    ]
    if not texts:
        return None
    return "\n\n".join(texts)


def parsed_answer(text: str | None, usage: TokenUsage) -> JsonObject:
    """The JSON object a reply holds. The reply is already billed, so a bad one is not re-sent."""
    try:
        answer = json.loads(text or "")
    except ValueError as error:
        raise VLMError(f"unparseable reply ({usage.input}+{usage.output} tokens)") from error
    if not isinstance(answer, dict):
        raise VLMError(f"reply is not an object ({usage.input}+{usage.output} tokens)")
    return answer


def qwen_reply(response: Any, latency: float) -> VLMReply:
    """A Chat Completions response as a ``VLMReply``.

    vLLM versions differ in which field carries the reasoning, so both are read.
    """
    if not response.choices or response.usage is None:
        raise VLMError(INCOMPLETE_RESPONSE)
    message = response.choices[0].message
    reasoning = getattr(message, "reasoning_content", None) or getattr(message, "reasoning", None)
    usage = qwen_usage(response.usage)
    return VLMReply(parsed_answer(message.content, usage), reasoning, usage, latency)


def openai_reply(response: Any, latency: float) -> VLMReply:
    """A Responses API response as a ``VLMReply``, with the reasoning summary if any."""
    if response.usage is None:
        raise VLMError(INCOMPLETE_RESPONSE)
    usage = openai_usage(response.usage)
    summary = reasoning_summary(response.output)
    return VLMReply(parsed_answer(response.output_text, usage), summary, usage, latency)


def decode_reply(
    parse: Callable[[Any, float], VLMReply], response: Any, latency: float
) -> VLMReply:
    """Translate malformed provider data at the response parsing boundary."""
    try:
        return parse(response, latency)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError) as error:
        raise VLMError("invalid response structure") from error


def transient_errors(openai: Any) -> tuple[type[Exception], ...]:
    """The SDK's failures that another send may cure: not auth, bad requests or bad replies."""
    return (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError)


class QwenClient:
    """Qwen on the self-hosted vLLM endpoint (``configs/env/qwen.env``)."""

    def __init__(self, settings: VLMSettings, thinking: Thinking):
        if settings.base_url is None:
            raise VLMConfigError("the Qwen endpoint needs VLM_BASE_URL")
        import openai

        self.model = settings.model
        self.thinking = thinking
        self.transient = transient_errors(openai)
        self.permanent = (openai.APIError,)
        self.client = openai.OpenAI(
            base_url=settings.base_url,
            api_key=settings.api_key,
            timeout=REQUEST_TIMEOUT_SECONDS[thinking],
            max_retries=SDK_MAX_RETRIES,
        )

    def send(self, parts: list[ContentPart], schema: JsonObject, schema_name: str) -> VLMReply:
        started = time.perf_counter()
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": chat_content(parts)}],
            max_tokens=QWEN_MAX_TOKENS[self.thinking],
            temperature=DECODING_TEMPERATURE,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema},
            },
            extra_body={"chat_template_kwargs": {"enable_thinking": self.thinking == Thinking.ON}},
        )
        return decode_reply(qwen_reply, response, time.perf_counter() - started)

    def ask(
        self, parts: list[ContentPart], schema: JsonObject, schema_name: str, max_sends: int
    ) -> VLMReply:
        send = lambda: self.send(parts, schema, schema_name)  # noqa: E731
        description = f"Qwen ({self.model})"
        return with_retries(send, self.transient, self.permanent, description, max_sends)


class OpenAIClient:
    """The OpenAI model ``VLM_MODEL`` names, via the Responses API (``configs/env/openai.env``)."""

    def __init__(self, settings: VLMSettings, thinking: Thinking):
        import openai

        self.model = settings.model
        self.thinking = thinking
        self.transient = transient_errors(openai)
        self.permanent = (openai.APIError,)
        self.client = openai.OpenAI(
            base_url=settings.base_url,
            api_key=settings.api_key,
            timeout=REQUEST_TIMEOUT_SECONDS[thinking],
            max_retries=SDK_MAX_RETRIES,
        )

    def send(self, parts: list[ContentPart], schema: JsonObject, schema_name: str) -> VLMReply:
        started = time.perf_counter()
        response = self.client.responses.create(
            model=self.model,
            input=[{"role": "user", "content": responses_content(parts)}],
            reasoning=OPENAI_REASONING[self.thinking],
            max_output_tokens=OPENAI_MAX_OUTPUT_TOKENS[self.thinking],
            text=strict_schema_text(schema, schema_name),
        )
        return decode_reply(openai_reply, response, time.perf_counter() - started)

    def ask(
        self, parts: list[ContentPart], schema: JsonObject, schema_name: str, max_sends: int
    ) -> VLMReply:
        send = lambda: self.send(parts, schema, schema_name)  # noqa: E731
        description = f"OpenAI ({self.model})"
        return with_retries(send, self.transient, self.permanent, description, max_sends)


def build_client(backend: VLMBackend, settings: VLMSettings, thinking: Thinking) -> PoseVLM:
    """The client for `backend`, talking to the endpoint `settings` names."""
    if backend == VLMBackend.OPENAI:
        return OpenAIClient(settings, thinking)
    return QwenClient(settings, thinking)
