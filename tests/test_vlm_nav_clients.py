# SPDX-License-Identifier: Apache-2.0
"""The VLM message shapes, reply parsing and settings, with no SDK and no network."""

import base64
import json
import subprocess
import sys
from collections.abc import Callable
from types import SimpleNamespace

import pytest

from waymark_sim.policy.vlm_nav.clients import (
    ContentPart,
    OpenAIClient,
    QwenClient,
    TokenUsage,
    VLMError,
    VLMReply,
    build_client,
    chat_content,
    openai_reply,
    parsed_answer,
    qwen_reply,
    responses_content,
    strict_schema_text,
    transient_errors,
    with_retries,
)
from waymark_sim.policy.vlm_nav.settings import (
    Thinking,
    VLMBackend,
    VLMConfigError,
    VLMSettings,
    load_vlm_settings,
)

PNG = b"\x89PNG-frame"
PNG_URL = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")
PARTS = [ContentPart(text="look"), ContentPart(image_png=PNG)]
ANSWER = {"rationale": "ahead", "x": 1.0, "y": 0.0, "theta": 0.0, "arrived": False}
TRANSIENT = (ConnectionError,)
PERMANENT = (PermissionError,)


def test_chat_content_shape():
    assert chat_content(PARTS) == [
        {"type": "text", "text": "look"},
        {"type": "image_url", "image_url": {"url": PNG_URL}},
    ]


def test_responses_content_shape():
    assert responses_content(PARTS) == [
        {"type": "input_text", "text": "look"},
        {"type": "input_image", "image_url": PNG_URL},
    ]


def test_qwen_reply_reads_either_reasoning_field():
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=3)
    message = SimpleNamespace(content=json.dumps(ANSWER), reasoning="because")
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)
    reply = qwen_reply(response, 0.5)
    assert reply.answer == ANSWER
    assert reply.reasoning == "because"
    assert reply.usage == TokenUsage(input=10, cached=0, output=3, reasoning=None)


def openai_usage_stub() -> SimpleNamespace:
    return SimpleNamespace(
        input_tokens=10,
        output_tokens=5,
        input_tokens_details=SimpleNamespace(cached_tokens=4),
        output_tokens_details=SimpleNamespace(reasoning_tokens=2),
    )


def test_the_strict_schema_text_is_the_responses_api_shape():
    assert strict_schema_text({"type": "object"}, "pose") == {
        "format": {
            "type": "json_schema",
            "name": "pose",
            "schema": {"type": "object"},
            "strict": True,
        }
    }


def test_openai_reply_joins_the_reasoning_summary():
    summaries = [SimpleNamespace(text="one"), SimpleNamespace(text="two")]
    output = [
        SimpleNamespace(type="reasoning", summary=summaries),
        SimpleNamespace(type="message", summary=None),
    ]
    response = SimpleNamespace(
        output_text=json.dumps(ANSWER), output=output, usage=openai_usage_stub()
    )
    reply = openai_reply(response, 0.5)
    assert reply.answer == ANSWER
    assert reply.reasoning == "one\n\ntwo"
    assert reply.usage == TokenUsage(input=10, cached=4, output=5, reasoning=2)


def sends_recorded(failure: Exception) -> tuple[list[int], Callable[[], VLMReply]]:
    """A `send` that always raises `failure`, and the list its calls land in."""
    calls: list[int] = []

    def send() -> VLMReply:
        calls.append(1)
        raise failure

    return calls, send


def test_with_retries_recovers_from_a_transient_failure():
    reply = VLMReply(ANSWER, None, TokenUsage(1, 0, 1, None), 0.1)
    failures = iter([ConnectionError("down")])

    def send() -> VLMReply:
        for failure in failures:
            raise failure
        return reply

    assert with_retries(send, TRANSIENT, PERMANENT, "vlm", 40) == reply._replace(sends=2)


def test_with_retries_gives_up_after_three_sends():
    calls, send = sends_recorded(ConnectionError("down"))
    with pytest.raises(VLMError, match="vlm failed after 3 sends: ConnectionError"):
        with_retries(send, TRANSIENT, PERMANENT, "vlm", 40)
    assert len(calls) == 3


def test_with_retries_never_sends_more_than_it_is_allowed():
    calls, send = sends_recorded(ConnectionError("down"))
    with pytest.raises(VLMError):
        with_retries(send, TRANSIENT, PERMANENT, "vlm", 1)
    assert len(calls) == 1


def test_with_retries_does_not_resend_a_permanent_failure():
    calls, send = sends_recorded(PermissionError("<provider text>"))
    with pytest.raises(VLMError, match="vlm failed: PermissionError") as caught:
        with_retries(send, TRANSIENT, PERMANENT, "vlm", 40)
    assert len(calls) == 1
    assert "<provider text>" not in str(caught.value)


def test_with_retries_does_not_swallow_other_errors():
    _calls, send = sends_recorded(KeyError("bug"))
    with pytest.raises(KeyError):
        with_retries(send, TRANSIENT, PERMANENT, "vlm", 40)


@pytest.mark.parametrize("error_type", [ConnectionError, PermissionError])
def test_provider_errors_are_escaped_in_terminal_output(error_type, capsys):
    message = "provider error\x1b[2J\r\nsecond line"
    _calls, send = sends_recorded(error_type(message))
    with pytest.raises(VLMError):
        with_retries(send, TRANSIENT, PERMANENT, "vlm", 1)
    output = capsys.readouterr().out

    assert repr(message) in output
    assert "\x1b" not in output
    assert "\r" not in output


def test_a_billed_reply_that_does_not_parse_shows_its_tokens_without_a_resend():
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=3)
    message = SimpleNamespace(content='{"rationale": "trunc', reasoning=None)
    response = SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)
    calls: list[int] = []

    def send() -> VLMReply:
        calls.append(1)
        return qwen_reply(response, 0.5)

    with pytest.raises(VLMError, match=r"10\+3 tokens"):
        with_retries(send, TRANSIENT, PERMANENT, "vlm", 40)
    assert len(calls) == 1


def test_a_reply_that_is_not_an_object_is_refused():
    with pytest.raises(VLMError, match="not an object"):
        parsed_answer("[1, 2]", TokenUsage(1, 0, 1, None))


@pytest.fixture
def env_dir(tmp_path):
    (tmp_path / "qwen.env").write_text(
        "# comment\nVLM_BASE_URL=http://file-host:8000/v1\nVLM_API_KEY=<file-key>\n\n"
        "VLM_MODEL=file-model\n"
    )
    (tmp_path / "openai.env").write_text("VLM_API_KEY=<openai-key>\nVLM_MODEL=gpt-test\n")
    return tmp_path


def test_the_backend_picks_its_own_file(env_dir):
    qwen = load_vlm_settings(VLMBackend.QWEN, env_dir)
    openai = load_vlm_settings(VLMBackend.OPENAI, env_dir)
    assert qwen == VLMSettings("http://file-host:8000/v1", "<file-key>", "file-model")
    assert openai == VLMSettings(None, "<openai-key>", "gpt-test")


def test_an_exported_key_never_reaches_the_backend(env_dir, monkeypatch):
    monkeypatch.setenv("VLM_API_KEY", "<other-backend-key>")
    monkeypatch.setenv("VLM_BASE_URL", "http://other-host/v1")
    monkeypatch.setenv("VLM_MODEL", "other-model")
    settings = load_vlm_settings(VLMBackend.QWEN, env_dir)
    assert settings == VLMSettings("http://file-host:8000/v1", "<file-key>", "file-model")


def test_an_exported_key_does_not_stand_in_for_a_missing_file(tmp_path, monkeypatch):
    monkeypatch.setenv("VLM_API_KEY", "<other-backend-key>")
    monkeypatch.setenv("VLM_MODEL", "other-model")
    with pytest.raises(VLMConfigError, match=r"qwen\.env"):
        load_vlm_settings(VLMBackend.QWEN, tmp_path)


def test_a_missing_key_names_the_file_to_write(tmp_path):
    with pytest.raises(VLMConfigError, match=r"VLM_API_KEY, VLM_MODEL.*qwen\.env"):
        load_vlm_settings(VLMBackend.QWEN, tmp_path)


def test_importing_the_policy_does_not_import_openai():
    # A fresh interpreter: another test in this process may have imported it already.
    code = "import sys; import waymark_sim.policy.vlm_nav.policy; sys.exit('openai' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_the_sdk_retries_only_failures_another_send_may_cure():
    openai = pytest.importorskip("openai")
    transient = transient_errors(openai)
    assert issubclass(openai.APITimeoutError, transient)
    assert issubclass(openai.RateLimitError, transient)
    assert issubclass(openai.InternalServerError, transient)
    assert not issubclass(openai.AuthenticationError, transient)
    assert not issubclass(openai.BadRequestError, transient)

    request = SimpleNamespace(method="POST", url="https://example.test")
    timeout = openai.APITimeoutError(request=request)
    calls, send = sends_recorded(timeout)
    with pytest.raises(VLMError, match="failed after 2 sends: APITimeoutError"):
        with_retries(send, transient, (openai.APIError,), "vlm", 2)
    assert len(calls) == 2


class FakePermanent(Exception):
    """The fake SDK's base API error."""


class FakeTransient(FakePermanent):
    """A retryable error that also matches the SDK's base API error."""


SDK_ERRORS = {
    "APIConnectionError": FakeTransient,
    "RateLimitError": FakeTransient,
    "InternalServerError": FakeTransient,
    "APIError": FakePermanent,
}


def chat_response() -> SimpleNamespace:
    message = SimpleNamespace(content=json.dumps(ANSWER))
    usage = SimpleNamespace(prompt_tokens=1, completion_tokens=1)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def responses_response() -> SimpleNamespace:
    usage = SimpleNamespace(
        input_tokens=1,
        output_tokens=1,
        input_tokens_details=SimpleNamespace(cached_tokens=0),
        output_tokens_details=SimpleNamespace(reasoning_tokens=0),
    )
    return SimpleNamespace(output_text=json.dumps(ANSWER), output=[], usage=usage)


def recording_create(sent: list[dict], failure: Exception | None, response) -> Callable:
    """An SDK `create` call that keeps its request, then fails or returns `response()`."""

    def create(**request) -> SimpleNamespace:
        sent.append(request)
        if failure is not None:
            raise failure
        return response()

    return create


def sdk_endpoints(sent: list[dict], failure: Exception | None) -> dict[str, SimpleNamespace]:
    """The two SDK surfaces the clients call, each answering with its response shape."""
    chat_create = recording_create(sent, failure, chat_response)
    responses_create = recording_create(sent, failure, responses_response)
    return {
        "chat": SimpleNamespace(completions=SimpleNamespace(create=chat_create)),
        "responses": SimpleNamespace(create=responses_create),
    }


def fake_sdk(failure: Exception | None = None) -> SimpleNamespace:
    """Stands in for the `openai` module, keeping what a client built it with and sent it."""
    built: dict = {}
    sent: list[dict] = []

    def client(**options) -> SimpleNamespace:
        built.update(options)
        return sdk

    endpoints = sdk_endpoints(sent, failure)
    sdk = SimpleNamespace(**SDK_ERRORS, **endpoints, OpenAI=client, built=built, sent=sent)
    return sdk


BACKENDS = [(VLMBackend.QWEN, QwenClient), (VLMBackend.OPENAI, OpenAIClient)]
ENDPOINT = VLMSettings("http://vlm.example/v1", "key", "model")


def client_on(monkeypatch, sdk: SimpleNamespace, backend: VLMBackend, thinking=Thinking.OFF):
    monkeypatch.setitem(sys.modules, "openai", sdk)
    return build_client(backend, ENDPOINT, thinking)


@pytest.mark.parametrize(("backend", "client_type"), BACKENDS)
def test_the_backend_picks_its_client_on_the_configured_endpoint(monkeypatch, backend, client_type):
    sdk = fake_sdk()
    assert isinstance(client_on(monkeypatch, sdk, backend), client_type)
    assert sdk.built["base_url"] == ENDPOINT.base_url
    assert sdk.built["api_key"] == ENDPOINT.api_key


@pytest.mark.parametrize(("backend", "_client_type"), BACKENDS)
def test_the_sdk_never_resends_behind_the_request_cap(monkeypatch, backend, _client_type):
    sdk = fake_sdk()
    client_on(monkeypatch, sdk, backend)
    assert sdk.built["max_retries"] == 0


def test_qwen_requires_an_explicit_endpoint(monkeypatch):
    sdk = fake_sdk()
    monkeypatch.setitem(sys.modules, "openai", sdk)
    with pytest.raises(VLMConfigError, match="Qwen endpoint needs VLM_BASE_URL"):
        build_client(VLMBackend.QWEN, ENDPOINT._replace(base_url=None), Thinking.OFF)
    assert sdk.built == {}


@pytest.mark.parametrize(("backend", "_client_type"), BACKENDS)
def test_a_client_sends_no_more_than_it_is_allowed(monkeypatch, backend, _client_type):
    sdk = fake_sdk(FakeTransient("down"))
    client = client_on(monkeypatch, sdk, backend)
    with pytest.raises(VLMError):
        client.ask(PARTS, {}, "pose", max_sends=2)
    assert len(sdk.sent) == 2


@pytest.mark.parametrize(("backend", "_client_type"), BACKENDS)
def test_a_client_does_not_resend_a_permanent_failure(monkeypatch, backend, _client_type):
    sdk = fake_sdk(FakePermanent("no such model"))
    client = client_on(monkeypatch, sdk, backend)
    with pytest.raises(VLMError):
        client.ask(PARTS, {}, "pose", max_sends=3)
    assert len(sdk.sent) == 1


@pytest.mark.parametrize(("backend", "_client_type"), BACKENDS)
def test_a_client_returns_the_parsed_answer(monkeypatch, backend, _client_type):
    client = client_on(monkeypatch, fake_sdk(), backend)
    assert client.ask(PARTS, {}, "pose", max_sends=1).answer == ANSWER


@pytest.mark.parametrize(("thinking", "enabled"), [(Thinking.ON, True), (Thinking.OFF, False)])
def test_qwen_thinking_is_its_on_off_switch(monkeypatch, thinking, enabled):
    sdk = fake_sdk()
    client_on(monkeypatch, sdk, VLMBackend.QWEN, thinking).ask(PARTS, {}, "pose", max_sends=1)
    assert sdk.sent[0]["extra_body"]["chat_template_kwargs"]["enable_thinking"] is enabled
    assert sdk.sent[0]["max_tokens"] == (16384 if enabled else 1024)


@pytest.mark.parametrize(
    ("thinking", "reasoning"),
    [
        (Thinking.ON, {"effort": "medium", "summary": "auto"}),
        (Thinking.OFF, {"effort": "low"}),
    ],
)
def test_openai_thinking_sets_effort_with_its_summary(monkeypatch, thinking, reasoning):
    sdk = fake_sdk()
    client_on(monkeypatch, sdk, VLMBackend.OPENAI, thinking).ask(PARTS, {}, "pose", max_sends=1)
    assert sdk.sent[0]["reasoning"] == reasoning
    assert sdk.sent[0]["max_output_tokens"] == (32000 if thinking == Thinking.ON else 4000)


def test_both_backends_ask_for_the_schema(monkeypatch):
    schema = {"type": "object"}
    qwen, openai = fake_sdk(), fake_sdk()
    client_on(monkeypatch, qwen, VLMBackend.QWEN).ask(PARTS, schema, "pose", max_sends=1)
    client_on(monkeypatch, openai, VLMBackend.OPENAI).ask(PARTS, schema, "pose", max_sends=1)
    assert qwen.sent[0]["response_format"]["json_schema"] == {"name": "pose", "schema": schema}
    assert openai.sent[0]["text"]["format"]["schema"] == schema
    assert qwen.sent[0]["model"] == openai.sent[0]["model"] == ENDPOINT.model
    assert qwen.sent[0]["messages"] == [{"role": "user", "content": chat_content(PARTS)}]
    assert openai.sent[0]["input"] == [{"role": "user", "content": responses_content(PARTS)}]


@pytest.mark.parametrize(
    "response",
    [
        pytest.param(SimpleNamespace(choices=[], usage=None), id="no-choices"),
        pytest.param(SimpleNamespace(choices=None, usage=None), id="null-choices"),
        pytest.param(
            SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))], usage=None
            ),
            id="null-usage",
        ),
    ],
)
def test_a_qwen_response_with_no_answer_or_usage_is_a_vlm_error(response):
    with pytest.raises(VLMError, match="incomplete response"):
        qwen_reply(response, 0.5)


def test_an_openai_response_with_no_usage_is_a_vlm_error():
    response = SimpleNamespace(output_text="{}", output=[], usage=None)
    with pytest.raises(VLMError, match="incomplete response"):
        openai_reply(response, 0.5)


def test_openai_accepts_usage_without_optional_token_details():
    response = responses_response()
    response.usage.input_tokens_details = None
    response.usage.output_tokens_details = None

    assert openai_reply(response, 0.5).usage == TokenUsage(1, 0, 1, None)


@pytest.mark.parametrize(
    ("backend", "response", "required_count"),
    [
        (VLMBackend.QWEN, chat_response, "prompt_tokens"),
        (VLMBackend.OPENAI, responses_response, "input_tokens"),
    ],
)
def test_an_invalid_required_count_is_a_vlm_error_without_retry(
    monkeypatch, backend, response, required_count
):
    sdk = fake_sdk()
    malformed = response()
    setattr(malformed.usage, required_count, None)
    endpoint = sdk.chat.completions if backend == VLMBackend.QWEN else sdk.responses
    endpoint.create = recording_create(sdk.sent, None, lambda: malformed)
    client = client_on(monkeypatch, sdk, backend)

    with pytest.raises(VLMError, match=f"invalid response usage: {required_count}"):
        client.ask(PARTS, {}, "pose", max_sends=3)
    assert len(sdk.sent) == 1


def test_an_unusable_message_is_a_vlm_error_without_retry(monkeypatch):
    sdk = fake_sdk()
    response = chat_response()
    response.choices[0].message = None
    sdk.chat.completions.create = recording_create(sdk.sent, None, lambda: response)
    client = client_on(monkeypatch, sdk, VLMBackend.QWEN)

    with pytest.raises(VLMError, match="invalid response structure"):
        client.ask(PARTS, {}, "pose", max_sends=3)
    assert len(sdk.sent) == 1
