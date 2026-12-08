import asyncio
import importlib
import os
import sys
import types
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

SERVER_DIR = Path(__file__).resolve().parent.parent / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))


def _ensure_optional_stubs():
    """Stub heavy runtime-only dependencies when not installed in the test environment."""
    if "edge_tts" not in sys.modules:
        try:
            importlib.import_module("edge_tts")
        except ImportError:
            edge_tts_stub = types.ModuleType("edge_tts")
            edge_tts_stub.Communicate = MagicMock()
            sys.modules["edge_tts"] = edge_tts_stub

    if "faster_whisper" not in sys.modules:
        try:
            importlib.import_module("faster_whisper")
        except ImportError:
            fw_stub = types.ModuleType("faster_whisper")
            fw_stub.WhisperModel = MagicMock()
            sys.modules["faster_whisper"] = fw_stub


def load_main(monkeypatch, **env_overrides):
    _ensure_optional_stubs()
    for key in (
        "LLM_BACKEND",
        "OLLAMA_HOST",
        "OLLAMA_MODEL",
        "LLAMACPP_HOST",
        "LLAMACPP_MODEL",
        "LLAMACPP_TEMPERATURE",
        "LLAMACPP_TOP_P",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, value in env_overrides.items():
        monkeypatch.setenv(key, value)

    if "main" in sys.modules:
        return importlib.reload(sys.modules["main"])
    return importlib.import_module("main")


class _MockResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_extract_mood_and_clean_text(monkeypatch):
    main = load_main(monkeypatch)

    mood, text = main.extract_mood_and_clean_text("[mood: happy] Hello *waves* world!")
    assert mood == "happy"
    assert text == "Hello  world!"

    mood, text = main.extract_mood_and_clean_text("   [MOOD: Excited]   All systems go.")
    assert mood == "excited"
    assert text == "All systems go."

    mood, text = main.extract_mood_and_clean_text("No mood tag here.")
    assert mood == "neutral"
    assert text == "No mood tag here."


@pytest.mark.parametrize("raw_backend", ["llamacpp", "llama.cpp", "llama-cpp", "LLAMA.CPP"])
def test_llamacpp_backend_normalization_and_request(monkeypatch, raw_backend):
    main = load_main(
        monkeypatch,
        LLM_BACKEND=raw_backend,
        LLAMACPP_HOST="http://llamacpp:8080/",
        LLAMACPP_MODEL="hermes3-8b",
        LLAMACPP_TEMPERATURE="0.5",
        LLAMACPP_TOP_P="0.85",
    )
    assert main.LLM_BACKEND == "llamacpp"

    captured = {}

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, json=None):
            captured["url"] = url
            captured["json"] = json
            return _MockResponse(
                {"choices": [{"message": {"content": "[mood: thinking] Checking sensors."}}]}
            )

    with patch.object(main.httpx, "AsyncClient", MockAsyncClient):
        reply = asyncio.run(main.query_llm("Status report"))

    assert reply == "[mood: thinking] Checking sensors."
    assert captured["url"] == "http://llamacpp:8080/v1/chat/completions"
    assert captured["json"]["model"] == "hermes3-8b"
    assert captured["json"]["temperature"] == 0.5
    assert captured["json"]["top_p"] == 0.85
    assert captured["json"]["stream"] is False
    assert captured["json"]["messages"][0]["role"] == "system"
    assert "[mood: neutral]" in captured["json"]["messages"][0]["content"]
    assert captured["json"]["messages"][1] == {"role": "user", "content": "Status report"}


def test_ollama_backend_request(monkeypatch):
    main = load_main(
        monkeypatch,
        LLM_BACKEND="ollama",
        OLLAMA_HOST="http://ollama:11434/",
        OLLAMA_MODEL="s3neo-hermes",
    )
    assert main.LLM_BACKEND == "ollama"

    captured = {}

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, json=None):
            captured["url"] = url
            captured["json"] = json
            return _MockResponse({"message": {"content": "[mood: happy] Ready to help!"}})

    with patch.object(main.httpx, "AsyncClient", MockAsyncClient):
        reply = asyncio.run(main.query_llm("Hello"))

    assert reply == "[mood: happy] Ready to help!"
    assert captured["url"] == "http://ollama:11434/api/chat"
    assert captured["json"]["model"] == "s3neo-hermes"
    assert captured["json"]["stream"] is False


def test_backend_error_fallback(monkeypatch):
    main = load_main(monkeypatch, LLM_BACKEND="llamacpp")

    class FailingAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, json=None):
            raise RuntimeError("connection refused")

    with patch.object(main.httpx, "AsyncClient", FailingAsyncClient):
        reply = asyncio.run(main.query_llm("Are you there?"))

    mood, text = main.extract_mood_and_clean_text(reply)
    assert mood == "skeptical"
    assert "could not reach" in text


def test_text_and_voice_endpoints(monkeypatch):
    fastapi_testclient = pytest.importorskip("fastapi.testclient")
    main = load_main(monkeypatch, LLM_BACKEND="llamacpp")

    fake_segment = types.SimpleNamespace(text="hello hermes")
    fake_whisper = MagicMock()
    fake_whisper.transcribe.return_value = ([fake_segment], None)
    main.whisper_model = fake_whisper

    with (
        patch.object(main, "query_llm", new=AsyncMock(return_value="[mood: excited] Hi there!")),
        patch.object(main, "synthesize_speech_base64", new=AsyncMock(return_value="ZmFrZQ==")),
    ):
        client = fastapi_testclient.TestClient(main.app)

        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json() == {
            "status": "ok",
            "llm_backend": "llamacpp",
            "whisper_loaded": True,
        }

        index_resp = client.get("/")
        assert index_resp.status_code == 200
        assert "S3 Neo AI Companion" in index_resp.text

        text_resp = client.post("/api/text", data={"prompt": "hi"})
        assert text_resp.status_code == 200
        assert text_resp.json() == {
            "transcript": "hi",
            "reply": "Hi there!",
            "mood": "excited",
            "audio": "ZmFrZQ==",
        }

        voice_resp = client.post(
            "/api/voice",
            files={"audio": ("clip.webm", b"fake-audio-bytes", "audio/webm")},
        )
        assert voice_resp.status_code == 200
        assert voice_resp.json() == {
            "transcript": "hello hermes",
            "reply": "Hi there!",
            "mood": "excited",
            "audio": "ZmFrZQ==",
        }


def test_synthesize_speech_base64_success_and_error_fallback(monkeypatch):
    main = load_main(monkeypatch)

    class SuccessCommunicate:
        def __init__(self, text, voice):
            self.text = text
            self.voice = voice

        async def stream(self):
            yield {"type": "WordBoundary", "offset": 0}
            yield {"type": "audio", "data": b"abc"}
            yield {"type": "audio", "data": b"123"}

    with patch.object(main.edge_tts, "Communicate", SuccessCommunicate):
        encoded = asyncio.run(main.synthesize_speech_base64("Hello world"))
    assert encoded == "YWJjMTIz"

    assert asyncio.run(main.synthesize_speech_base64("   ")) == ""

    class FailingCommunicate:
        def __init__(self, text, voice):
            pass

        async def stream(self):
            raise RuntimeError("403, message='Invalid response status'")
            yield  # pragma: no cover

    with patch.object(main.edge_tts, "Communicate", FailingCommunicate):
        fallback = asyncio.run(main.synthesize_speech_base64("Hello world"))
    assert fallback == ""


def test_voice_endpoint_survives_tts_error(monkeypatch):
    fastapi_testclient = pytest.importorskip("fastapi.testclient")
    main = load_main(monkeypatch, LLM_BACKEND="llamacpp")

    fake_segment = types.SimpleNamespace(text="hello hermes")
    fake_whisper = MagicMock()
    fake_whisper.transcribe.return_value = ([fake_segment], None)
    main.whisper_model = fake_whisper

    class FailingCommunicate:
        def __init__(self, text, voice):
            pass

        async def stream(self):
            raise RuntimeError("403 Forbidden")
            yield  # pragma: no cover

    with (
        patch.object(main, "query_llm", new=AsyncMock(return_value="[mood: happy] Still working!")),
        patch.object(main.edge_tts, "Communicate", FailingCommunicate),
    ):
        client = fastapi_testclient.TestClient(main.app)
        voice_resp = client.post(
            "/api/voice",
            files={"audio": ("clip.webm", b"fake-audio-bytes", "audio/webm")},
        )

    assert voice_resp.status_code == 200
    assert voice_resp.json() == {
        "transcript": "hello hermes",
        "reply": "Still working!",
        "mood": "happy",
        "audio": "",
    }

