"""Unit tests for Milestone 2 Multi-Provider Flexibility & Governance."""

import http.server
import json
import threading
import pytest

from aletheia.ipp import Constraints, KeyPair, create_root_token
from aletheia.providers import (
    AnthropicProvider,
    CompletionMessage,
    FallbackProvider,
    GeminiProvider,
    KILNClient,
    LlamaCppProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderDriftChecker,
    ProviderGovernanceError,
    ProviderRegistry,
)


class MultiProviderMockHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path in ("/api/version", "/health"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "ok", "version": "1.0.0"}')
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        content_len = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_len).decode("utf-8")
        req_json = json.loads(body) if body else {}

        # 1. Ollama /api/chat
        if self.path == "/api/chat":
            resp = {
                "model": req_json.get("model", "llama3.1"),
                "message": {"role": "assistant", "content": "Response from Ollama."},
                "prompt_eval_count": 10,
                "eval_count": 5,
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(resp).encode("utf-8"))
            return

        # 2. llama.cpp & OpenAI /v1/chat/completions
        if self.path == "/v1/chat/completions":
            auth = self.headers.get("Authorization", "")
            # If path represents cloud openai and auth is invalid
            if "invalid_key" in auth:
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error": "Unauthorized"}')
                return

            resp = {
                "model": req_json.get("model", "mock-chat"),
                "choices": [{"message": {"role": "assistant", "content": "Response from ChatCompletions."}}],
                "usage": {"prompt_tokens": 15, "completion_tokens": 7},
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(resp).encode("utf-8"))
            return

        # 3. Anthropic /v1/messages
        if self.path == "/v1/messages":
            if self.headers.get("x-api-key") == "invalid":
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error": "Unauthorized"}')
                return

            resp = {
                "model": req_json.get("model", "claude-3-5-sonnet"),
                "content": [{"type": "text", "text": "Response from Claude."}],
                "usage": {"input_tokens": 20, "output_tokens": 10},
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(resp).encode("utf-8"))
            return

        # 4. Gemini generateContent
        if "generateContent" in self.path:
            resp = {
                "candidates": [
                    {"content": {"parts": [{"text": "Response from Gemini."}]}}
                ],
                "usageMetadata": {"promptTokenCount": 25, "candidatesTokenCount": 12},
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(resp).encode("utf-8"))
            return

        self.send_response(404)
        self.end_headers()


@pytest.fixture
def mock_server():
    server = http.server.HTTPServer(("127.0.0.1", 0), MultiProviderMockHandler)
    host, port = server.server_address
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    yield f"http://{host}:{port}"
    server.shutdown()


def test_ollama_provider(mock_server):
    provider = OllamaProvider(base_url=mock_server)
    assert provider.is_available() is True
    assert provider.is_local is True

    messages = [CompletionMessage(role="user", content="Hello Ollama")]
    resp = provider.generate(messages, model="llama3.1")
    assert resp.content == "Response from Ollama."
    assert resp.is_local is True
    assert resp.provider_id == "ollama"


def test_llamacpp_provider(mock_server):
    provider = LlamaCppProvider(base_url=mock_server)
    assert provider.is_available() is True
    assert provider.is_local is True

    messages = [CompletionMessage(role="user", content="Hello llama.cpp")]
    resp = provider.generate(messages, model="gguf-model")
    assert resp.content == "Response from ChatCompletions."
    assert resp.is_local is True
    assert resp.provider_id == "llamacpp"


def test_openai_compatible_provider(mock_server):
    provider = OpenAICompatibleProvider(
        provider_id="openai",
        api_key="sk-valid-key",
        base_url=mock_server,
    )
    assert provider.is_available() is True
    assert provider.is_local is False

    messages = [CompletionMessage(role="user", content="Hello OpenAI")]
    resp = provider.generate(messages, model="gpt-4o")
    assert resp.content == "Response from ChatCompletions."
    assert resp.is_local is False
    assert resp.provider_id == "openai"


def test_anthropic_provider(mock_server):
    provider = AnthropicProvider(
        api_key="ant-valid-key",
        base_url=mock_server,
    )
    assert provider.is_available() is True
    assert provider.is_local is False

    messages = [
        CompletionMessage(role="system", content="Act as an advisor"),
        CompletionMessage(role="user", content="Hello Anthropic"),
    ]
    resp = provider.generate(messages, model="claude-3-5-sonnet")
    assert resp.content == "Response from Claude."
    assert resp.is_local is False
    assert resp.provider_id == "anthropic"


def test_gemini_provider(mock_server):
    provider = GeminiProvider(
        api_key="valid-gemini-key",
        base_url=mock_server,
    )
    assert provider.is_available() is True
    assert provider.is_local is False

    messages = [CompletionMessage(role="user", content="Hello Gemini")]
    resp = provider.generate(messages, model="gemini-1.5-flash")
    assert resp.content == "Response from Gemini."
    assert resp.is_local is False
    assert resp.provider_id == "gemini"


def test_fallback_provider(mock_server):
    # Primary fails with bad URL, secondary succeeds
    failing_primary = KILNClient(base_url="http://127.0.0.1:59997", max_retries=1, backoff_factor=0.01)
    working_secondary = OllamaProvider(base_url=mock_server)

    chain = FallbackProvider(providers=[failing_primary, working_secondary])
    assert chain.is_available() is True

    messages = [CompletionMessage(role="user", content="Fallback test")]
    resp = chain.generate(messages, model="llama3.1")
    assert resp.content == "Response from Ollama."
    assert "fallback_history" in resp.raw_response
    assert resp.raw_response["fallback_history"][0]["provider_id"] == "kiln"


def test_provider_registry_and_mid_session_switching(mock_server):
    registry = ProviderRegistry()
    ollama = OllamaProvider(base_url=mock_server)
    openai = OpenAICompatibleProvider(api_key="sk-test", base_url=mock_server)

    registry.register(ollama, set_active=True)
    registry.register(openai)

    assert registry.get_active().provider_id == "ollama"

    # Mid-session switch
    registry.set_active("openai")
    assert registry.get_active().provider_id == "openai"


def test_provider_registry_ipp_governance_enforcement(mock_server):
    registry = ProviderRegistry()
    ollama = OllamaProvider(base_url=mock_server)
    openai = OpenAICompatibleProvider(api_key="sk-test", base_url=mock_server)

    registry.register(ollama)
    registry.register(openai)

    principal = KeyPair.generate()
    agent = KeyPair.generate()

    # 1. Sovereign token with S3 sensitivity
    sovereign_token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent.public_key_id,
        scopes=["query:advise"],
        constraints=Constraints(max_sensitivity="S3", spend_limit_cents=100),
    )

    # Local is allowed
    assert registry.resolve_for_token("ollama", token=sovereign_token).provider_id == "ollama"

    # Cloud is prohibited under S3
    with pytest.raises(ProviderGovernanceError, match="Token sensitivity is 'S3'"):
        registry.resolve_for_token("openai", token=sovereign_token)

    # 2. Token with 0 spend limit
    free_token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent.public_key_id,
        scopes=["query:advise"],
        constraints=Constraints(max_sensitivity="S1", spend_limit_cents=0),
    )

    # Local is allowed
    assert registry.resolve_for_token("ollama", token=free_token).provider_id == "ollama"

    # Cloud is prohibited when spend limit is 0
    with pytest.raises(ProviderGovernanceError, match="spend limit is 0 cents"):
        registry.resolve_for_token("openai", token=free_token)


def test_provider_drift_checker():
    provider = OllamaProvider()

    # 1. Compliant Deployer
    report = ProviderDriftChecker.audit(provider, model="llama3.1")
    assert report.status == "COMPLIANT_DEPLOYER"
    assert report.reclassified_as_provider is False

    # 2. Fine-tuned model -> Drift
    ft_report = ProviderDriftChecker.audit(provider, model="llama3.1", is_fine_tuned=True)
    assert ft_report.status == "DRIFT_DETECTED"
    assert ft_report.reclassified_as_provider is True

    # 3. Rebranded model -> Drift
    rb_report = ProviderDriftChecker.audit(
        provider, model="llama3.1", rebranded_name="AletheiaSmartBrain"
    )
    assert rb_report.status == "DRIFT_DETECTED"
    assert rb_report.reclassified_as_provider is True
