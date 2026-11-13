from types import SimpleNamespace

import httpx
import pytest

from kb.config import load_config
from kb.doctor import Check, run_doctor


@pytest.fixture
def cfg():
    from pathlib import Path

    return load_config(Path(__file__).parents[2] / "config/kb.yaml")


@pytest.fixture(autouse=True)
def isolated_dependencies(monkeypatch):
    monkeypatch.setattr("kb.doctor.check_database", lambda cfg: [Check("database", True, "test")])
    monkeypatch.setattr(
        "kb.doctor.subprocess.run", lambda *args, **kw: SimpleNamespace(stdout="8.30.1")
    )


def response_map(cfg, *, vector=None, names=None, generated=None):
    seen = []
    if names is None:
        names = [cfg.embed.active, cfg.generate.model]

    def handler(request):
        import json

        seen.append(request.url.path)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": name} for name in names]})
        body = json.loads(request.content)
        if request.url.path == "/api/embed":
            assert body["truncate"] is False
            assert body["dimensions"] == 1024
            assert body["options"]["num_ctx"] == 8192
            return httpx.Response(200, json={"embeddings": [vector or [0.1] * 1024]})
        if request.url.path == "/api/generate":
            assert body["options"]["num_ctx"] == 8192
            assert body["stream"] is False
            return httpx.Response(200, json=generated or {"done": True, "response": "OK"})
        raise AssertionError(f"Unexpected endpoint: {request.url.path}")

    return handler, seen


def test_all_required_services_are_actually_probed(cfg):
    handler, seen = response_map(cfg)
    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        checks = run_doctor(cfg, http_client=client)
        assert not client.is_closed
    assert all(check.ok for check in checks)
    assert seen == ["/api/tags", "/api/embed", "/api/generate"]


def test_missing_model_is_not_pulled_or_called(cfg):
    handler, seen = response_map(cfg, names=[cfg.generate.model])
    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        checks = run_doctor(cfg, http_client=client)
    assert not next(c for c in checks if c.name == "embedding").ok
    assert "/api/embed" not in seen
    assert "/api/pull" not in seen


@pytest.mark.parametrize("vector", [[0.1] * 512, [0.0] * 1024, [True] * 1024, ["0.1"] * 1024])
def test_bad_embedding_is_failure(cfg, vector):
    handler, _ = response_map(cfg, vector=vector)
    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        checks = run_doctor(cfg, http_client=client)
    assert not next(c for c in checks if c.name == "embedding").ok


@pytest.mark.parametrize(
    "generated",
    [
        {"done": False, "response": "partial"},
        {"done": True, "response": ""},
        {"done": True, "response": "  "},
    ],
)
def test_incomplete_generation_is_failure(cfg, generated):
    handler, _ = response_map(cfg, generated=generated)
    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        checks = run_doctor(cfg, http_client=client)
    assert not next(c for c in checks if c.name == "generator").ok


def test_remote_errors_do_not_disclose_payloads(cfg):
    def handler(request):
        return httpx.Response(500, text="private-password source-content")

    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        checks = run_doctor(cfg, http_client=client)
    assert not all(c.ok for c in checks)
    assert "private-password" not in repr(checks)
    assert "source-content" not in repr(checks)


def test_scanner_failure_is_visible(cfg, monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("scanner not found")

    monkeypatch.setattr("kb.doctor.subprocess.run", missing)
    handler, _ = response_map(cfg)
    with httpx.Client(base_url=cfg.ollama_url, transport=httpx.MockTransport(handler)) as client:
        checks = run_doctor(cfg, http_client=client)
    assert not next(c for c in checks if c.name == "gitleaks").ok
