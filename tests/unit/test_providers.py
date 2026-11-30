"""Unit tests for inference providers and KILN client."""

import http.server
import json
import threading
import pytest

from aletheia.providers import CompletionMessage, KILNClient, KILNConnectionError


class MockKILNServer(http.server.HTTPServer):
    def __init__(self, server_address, RequestHandlerClass):
        super().__init__(server_address, RequestHandlerClass)
        self.request_count = 0


class MockKILNHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Suppress server logging during tests

    def do_GET(self):
        if self.path == "/api/version":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"version": "0.1.0"}')
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        self.server.request_count += 1
        if self.path == "/api/chat":
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length)
            req = json.loads(body.decode("utf-8"))

            resp = {
                "model": req.get("model", "kiln-local"),
                "message": {"role": "assistant", "content": "I am the local advisor."},
                "prompt_eval_count": 12,
                "eval_count": 8,
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(resp).encode("utf-8"))
        else:
            self.send_response(404)
            self.end_headers()


@pytest.fixture
def mock_kiln():
    server = MockKILNServer(("127.0.0.1", 0), MockKILNHandler)
    host, port = server.server_address
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    yield f"http://{host}:{port}"
    server.shutdown()


def test_kiln_availability(mock_kiln):
    """Test health check / availability verification."""
    client = KILNClient(base_url=mock_kiln)
    assert client.is_available() is True

    # Bad url should return False
    bad_client = KILNClient(base_url="http://127.0.0.1:59999")
    assert bad_client.is_available() is False


def test_kiln_generate(mock_kiln):
    """Test successful chat generation from local KILN endpoint."""
    client = KILNClient(base_url=mock_kiln)
    messages = [
        CompletionMessage(role="system", content="You are a personal advisor."),
        CompletionMessage(role="user", content="What did I note yesterday?"),
    ]
    resp = client.generate(messages, model="custom-advisor")
    assert resp.model == "custom-advisor"
    assert resp.content == "I am the local advisor."
    assert resp.prompt_tokens == 12
    assert resp.completion_tokens == 8


def test_kiln_connection_failure():
    """Verify that connection failure raises KILNConnectionError after retries."""
    client = KILNClient(base_url="http://127.0.0.1:59998", max_retries=2, backoff_factor=0.01)
    with pytest.raises(KILNConnectionError):
        client.generate([CompletionMessage(role="user", content="ping")])
