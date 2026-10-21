import asyncio
import io
import json
import os
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from timeglass.ai import AIRateLimited, AISettings, AIUnavailable, Explainer
from timeglass.demo import capture_demo
from timeglass.export import export_pytest
from timeglass.storage import MAX_CAPSULE_BYTES, ArtifactStore, load_capsule


def test_storage_round_trip_and_integrity(tmp_path: Path) -> None:
    capsule = asyncio.run(capture_demo())
    store = ArtifactStore(tmp_path)
    checksum = store.put(capsule)
    assert store.get(checksum) == capsule
    assert store.put(capsule) == checksum
    assert len(list(tmp_path.glob("*.zlib"))) == 1
    store.path(checksum).write_bytes(zlib.compress(b"{}"))
    with pytest.raises(ValueError, match="integrity"):
        store.get(checksum)


def test_storage_rejects_paths_and_compression_bombs(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    with pytest.raises(ValueError):
        store.get("../secret")
    checksum = "a" * 64
    store.path(checksum).write_bytes(zlib.compress(b" " * (MAX_CAPSULE_BYTES + 1)))
    with pytest.raises(ValueError, match="oversized"):
        store.get(checksum)
    with pytest.raises(ValueError, match="limit"):
        load_capsule(b" " * (MAX_CAPSULE_BYTES + 1))


def test_export_runs_without_api_faulty_fails_fixed_passes(tmp_path: Path) -> None:
    capsule = asyncio.run(capture_demo())
    with zipfile.ZipFile(io.BytesIO(export_pytest(capsule))) as archive:
        archive.extractall(tmp_path)
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    env.pop("TIMEGLASS_REVISION", None)
    # Only explicit asyncio plugin; this isolated subprocess cannot use the Timeglass API.
    command = [sys.executable, "-m", "pytest", "-p", "pytest_asyncio.plugin", "-q", "test_regression.py"]
    bad = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert bad.returncode == 1, bad.stdout + bad.stderr
    assert "same_failure" in bad.stdout
    fixed = subprocess.run(
        command,
        cwd=tmp_path,
        env={**env, "TIMEGLASS_REVISION": "fixed"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert fixed.returncode == 0, fixed.stdout + fixed.stderr


def report(event_id: str = "audit") -> dict:
    return {
        "facts": [{"text": "Audit records duplicate order", "event_ids": [event_id]}],
        "hypotheses": ["Webhook lacks idempotency"],
        "missing_evidence": [],
        "suggested_checks": ["Replay fixed revision"],
    }


@pytest.mark.parametrize("provider", ["groq", "ollama"])
async def test_provider_contract_and_cache(provider: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key-not-real")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path.endswith("/tags"):
            assert provider == "ollama" and request.url.path == "/api/tags"
            return httpx.Response(200, json={"models": [{"name": "test-model"}]})
        if request.url.path.endswith("/models"):
            assert provider == "groq"
            return httpx.Response(200, json={"data": [{"id": "test-model"}]})
        payload = json.loads(request.content)
        assert payload["stream"] is False
        if provider == "ollama":
            assert request.url.path == "/api/chat"
            assert payload["options"] == {"temperature": 0, "num_predict": 1200}
            assert "response_format" not in payload
            schema = payload["format"]
        else:
            assert request.url.path == "/openai/v1/chat/completions"
            assert payload["max_tokens"] == 1200
            assert payload["response_format"]["type"] == "json_schema"
            schema = payload["response_format"]["json_schema"]["schema"]
        assert "audit" in schema["$defs"]["EvidenceClaim"]["properties"]["event_ids"]["items"]["enum"]
        assert "test-key-not-real" not in request.content.decode()
        if provider == "ollama":
            return httpx.Response(200, json={"message": {"content": json.dumps(report())}, "done": True})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(report())}}]})

    explainer = Explainer(
        AISettings.model_validate({"provider": provider, "model": "test-model"}),
        transport=httpx.MockTransport(handler),
    )
    assert await explainer.models() == ["test-model"]
    capsule = await capture_demo()
    first = await explainer.explain(capsule)
    assert await explainer.explain(capsule) == first
    assert len(calls) == 2
    if provider == "groq":
        assert calls[1].headers["authorization"] == "Bearer test-key-not-real"
        assert calls[1].url.host == "api.groq.com"
    else:
        assert "authorization" not in calls[1].headers
        assert calls[1].url.host == "127.0.0.1"


async def test_ai_off_never_calls_transport() -> None:
    def forbidden(request: httpx.Request) -> httpx.Response:
        raise AssertionError("AI-off must not call network")

    with pytest.raises(AIUnavailable, match="disabled"):
        await Explainer(AISettings(), transport=httpx.MockTransport(forbidden)).explain(await capture_demo())


@pytest.mark.parametrize("mode", ["invented", "rate_limit", "malformed", "oversized"])
async def test_ai_rejects_invalid_reports_and_throttling(mode: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if mode == "rate_limit":
            return httpx.Response(429)
        if mode == "oversized":
            return httpx.Response(200, content=b"x" * 128001)
        content = "not json" if mode == "malformed" else json.dumps(report("imaginary-id"))
        return httpx.Response(200, json={"message": {"content": content}, "done": True})

    with pytest.raises((AIUnavailable, ValidationError)):
        await Explainer(
            AISettings(provider="ollama", model="test"), transport=httpx.MockTransport(handler)
        ).explain(await capture_demo())


@pytest.mark.parametrize(
    "url",
    [
        "https://ollama.com",
        "http://example.com",
        "http://localhost@remote.example",
        "http://localhost/path",
        "file:///etc/passwd",
    ],
)
def test_local_provider_rejects_cloud_and_ambiguous_urls(url: str) -> None:
    with pytest.raises(ValueError, match="loopback"):
        AISettings(provider="ollama", ollama_url=url).endpoint()


@pytest.mark.parametrize("delay,expected,retryable", [(25, 25, True), (120, 120, False), (float("nan"), 2, True)])
def test_rate_limit_does_not_retry_before_provider_delay(delay: float, expected: float, retryable: bool) -> None:
    error = AIRateLimited(delay)
    assert error.retry_after == expected
    assert error.retryable is retryable
