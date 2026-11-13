import httpx
import pytest
from pydantic import BaseModel, Field

from kb.config import load_config
from kb.generate.ollama import OllamaGenerator


class Answer(BaseModel):
    summary: str = Field(min_length=1)


def settings():
    from pathlib import Path

    return load_config(Path(__file__).parents[2] / "config/kb.yaml")


def test_generation_schema_options_and_borrowed_client():
    import json

    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": '{"summary":"Result."}'}})

    with httpx.Client(
        base_url="http://localhost", transport=httpx.MockTransport(respond)
    ) as client:
        with OllamaGenerator(settings(), client=client) as generator:
            assert generator.generate("evidence", Answer).summary == "Result."
        assert not client.is_closed
    payload = requests[0]
    assert payload["stream"] is False and payload["format"] == Answer.model_json_schema()
    assert payload["options"]["num_ctx"] == 8192
    assert payload["options"]["temperature"] == 0.1


@pytest.mark.parametrize("bad", [{}, {"message": {}}, {"message": {"content": "garbled"}}])
def test_bad_structured_output_retries_once_without_echoing_values(bad):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json=bad)

    with httpx.Client(
        base_url="http://localhost", transport=httpx.MockTransport(respond)
    ) as client:
        with pytest.raises(ValueError, match="^Invalid structured generation$"):
            OllamaGenerator(settings(), client=client).generate("private evidence", Answer)
    assert len(calls) == 2


def test_http_failure_is_not_retried_and_sanitized():
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(500, text="private evidence")

    with httpx.Client(
        base_url="http://localhost", transport=httpx.MockTransport(respond)
    ) as client:
        with pytest.raises(ValueError, match="^Local generation failed$"):
            OllamaGenerator(settings(), client=client).generate("private evidence", Answer)
    assert len(calls) == 1
