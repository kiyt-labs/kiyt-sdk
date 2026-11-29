"""Exercise an installed SDK over the loopback HTTP boundary."""

from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import unittest

FIXTURE = json.loads(Path(__file__).with_name("fixtures.json").read_text())
KEY = "fixture-bearer_x"
ID = FIXTURE["requestId"]
VERSION = os.getenv("KIYT_CONTRACT_VERSION", "2026-11-29")
COMMAND = sys.argv[1:]


@dataclass
class Response:
    status: int = 200
    body: object = None
    content_type: str = "application/json"
    headers: dict = field(default_factory=dict)
    delay: float = 0
    abort: bool = False


def problem(status, code, retry=None):
    headers = {"Retry-After": str(retry)} if retry is not None else {}
    body = dict(type="about:blank", title="Fixture error", status=status, error=code, requestId=ID)
    return Response(status, body, "application/problem+json", headers)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        calls = self.server.calls
        index = len(calls)
        calls.append((self.path, self.headers.get_all("Authorization"),
                      self.headers.get_all("API-Version"), monotonic()))
        response = self.server.responses[min(index, len(self.server.responses) - 1)]
        if response.abort:
            self.close_connection = True
            return
        sleep(response.delay)
        body = response.body
        if body is None:
            body = FIXTURE["usage" if self.path == "/usage" else "auth"]
        wire = body if isinstance(body, bytes) else json.dumps(body).encode()
        try:
            self.send_response(response.status)
            self.send_header("Content-Type", response.content_type)
            self.send_header("X-Request-ID", ID)
            self.send_header("API-Version", VERSION)
            self.send_header("Content-Length", str(len(wire)))
            for name, value in response.headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(wire)
        except (BrokenPipeError, ConnectionResetError):
            pass


class Contract(unittest.TestCase):
    def invoke(self, *responses, op="auth", key=KEY, timeout=5, retries=1,
               explicit="", allow_http=True, expected_calls=1, url=None, tls=None):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.calls = []
            server.responses = responses or (Response(),)
            if tls is not None:
                server.socket = tls.wrap_socket(server.socket, server_side=True)
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
            thread.start()
            try:
                scheme = "https" if tls is not None else "http"
                env = dict(os.environ, KIYT_API_KEY=key, KIYT_TEST_EXPLICIT_KEY=explicit,
                           KIYT_TEST_LOOPBACK=str(int(allow_http)),
                           KIYT_TEST_URL=url or f"{scheme}://127.0.0.1:{server.server_port}")
                if tls is not None:
                    env["NODE_TLS_REJECT_UNAUTHORIZED"] = "0"
                result = subprocess.run([*COMMAND, op, str(timeout), str(retries)],
                                        env=env, capture_output=True, text=True, timeout=12)
                self.assertNotIn(KEY, result.stdout + result.stderr)
                if explicit or key:
                    self.assertNotIn(explicit or key, result.stdout + result.stderr)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(len(server.calls), expected_calls)
                path = "/usage" if op == "usage" else "/auth/check"
                for actual_path, auth, version, _time in server.calls:
                    self.assertEqual(actual_path, path)
                    self.assertEqual(auth, ["Bearer " + (explicit or key)])
                    self.assertEqual(version, [VERSION])
                if len(server.calls) > 1:
                    self.assertGreaterEqual(server.calls[1][3] - server.calls[0][3], 0.98)
                return result.stdout.strip()
            finally:
                server.shutdown()

    def test_auth(self):
        auth = FIXTURE["auth"]
        self.assertEqual(self.invoke(),
                         f"OK {auth['keyId']} {auth['workspaceId']} integration usage:read")

    def test_usage_int64(self):
        usage = FIXTURE["usage"]
        self.assertEqual(self.invoke(op="usage"),
                         f"OK {usage['keyId']} {usage['requests']} {usage['as_of']}")

    def test_explicit_key(self):
        self.assertTrue(self.invoke(key="ignored", explicit=KEY).startswith("OK "))

    def test_missing_key(self):
        self.assertEqual(self.invoke(key="", expected_calls=0), "CLIENT missing_api_key")

    def test_plain_http_requires_test_opt_in(self):
        self.assertEqual(self.invoke(allow_http=False, expected_calls=0), "CLIENT invalid_configuration")

    def test_tls_rejects_untrusted_certificate(self):
        with TemporaryDirectory() as directory:
            cert = str(Path(directory) / "certificate.pem")
            key = str(Path(directory) / "key.pem")
            subprocess.run([
                "openssl", "req", "-new", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                "-keyout", key, "-out", cert,
            ], check=True, capture_output=True, timeout=10)
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            self.assertEqual(self.invoke(tls=tls, expected_calls=0), "CLIENT connection_error")

    def test_secret_in_url_rejected(self):
        self.assertEqual(self.invoke(url=f"https://example.com/?key={KEY}", expected_calls=0),
                         "CLIENT invalid_configuration")

    def test_unsupported_version(self):
        self.assertEqual(self.invoke(problem(400, "unsupported_api_version")),
                         f"HTTP 400 unsupported_api_version {ID} -")

    def test_invalid_expired_revoked(self):
        for state in ("invalid", "expired", "revoked"):
            with self.subTest(state=state):
                code = "invalid_credentials_or_session"
                self.assertEqual(self.invoke(problem(401, code), key=f"{state}-fixture"),
                                 f"HTTP 401 {code} {ID} -")

    def test_scope(self):
        self.assertEqual(self.invoke(problem(403, "insufficient_scope"), op="usage"),
                         f"HTTP 403 insufficient_scope {ID} -")

    def test_rate_limit(self):
        response = problem(429, "api_quota_exceeded", 1)
        self.assertEqual(self.invoke(response, retries=0), f"HTTP 429 api_quota_exceeded {ID} 1")

    def test_rate_limit_retry_and_budget(self):
        response = problem(429, "api_quota_exceeded", 1)
        self.assertTrue(self.invoke(response, Response(), expected_calls=2).startswith("OK "))
        self.assertEqual(self.invoke(response, timeout=0.5), f"HTTP 429 api_quota_exceeded {ID} 1")
        self.assertEqual(self.invoke(problem(429, "api_quota_exceeded", "invalid")),
                         f"HTTP 429 api_quota_exceeded {ID} -")

    def test_service_unavailable_no_retry(self):
        self.assertEqual(self.invoke(problem(503, "authentication_unavailable", 1)),
                         f"HTTP 503 authentication_unavailable {ID} 1")
        self.assertEqual(self.invoke(problem(503, "authentication_unavailable", "01")),
                         f"HTTP 503 authentication_unavailable {ID} 1")
        for invalid in (0, "000", "9999999999999999"):
            self.assertEqual(self.invoke(problem(503, "authentication_unavailable", invalid), Response(), retries=0),
                             f"HTTP 503 authentication_unavailable {ID} -")

    def test_connection_no_retry(self):
        self.assertEqual(self.invoke(Response(abort=True)), "CLIENT connection_error")

    def test_deadline_no_retry(self):
        self.assertEqual(self.invoke(Response(delay=0.75), timeout=0.2), "CLIENT timeout")

    def test_malformed_and_oversized_success(self):
        for body in (b'{"keyId":', b'{"keyId":"\xff"}', b"{" + b" " * (1024 * 1024),
                     ["not an object"], {"keyId": "invalid"}):
            self.assertEqual(self.invoke(Response(body=body)), "CLIENT invalid_response")

    def test_int64_overflow_and_noninteger(self):
        for value in (2**63, -1, "9007199254740993", 1.5, True):
            body = dict(FIXTURE["usage"], requests=value)
            self.assertEqual(self.invoke(Response(body=body), op="usage"), "CLIENT invalid_response")

    def test_invalid_calendar_date(self):
        body = dict(FIXTURE["usage"], as_of="2026-02-31T00:00:00Z")
        self.assertEqual(self.invoke(Response(body=body), op="usage"), "CLIENT invalid_response")

    def test_wrong_case_required_field(self):
        body = dict(FIXTURE["auth"])
        body["KEYID"] = body.pop("keyId")
        self.assertEqual(self.invoke(Response(body=body)), "CLIENT invalid_response")

    def test_redirect_no_forward(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as sink:
            sink.calls = []
            sink.responses = (Response(),)
            thread = Thread(target=sink.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
            thread.start()
            try:
                redirect = Response(302, b"", headers={"Location": f"http://127.0.0.1:{sink.server_port}/leak"})
                self.assertEqual(self.invoke(redirect), f"HTTP 302 - {ID} -")
                self.assertEqual(sink.calls, [])
            finally:
                sink.shutdown()

    def test_error_redaction(self):
        key = "sensitive_fixture_key"
        response = problem(401, key)
        response.body.update(title=KEY + key, detail=KEY + key)
        output = self.invoke(response, key=key)
        self.assertNotIn(key, output)
        self.assertEqual(output, f"HTTP 401 - {ID} -")


if __name__ == "__main__":
    if not COMMAND:
        sys.exit("Usage: run.py SDK_DRIVER [arguments...]")
    unittest.main(argv=[sys.argv[0]], verbosity=2)
