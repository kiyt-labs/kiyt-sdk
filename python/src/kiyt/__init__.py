"""Typed client for the KIYT Brain public API."""

from dataclasses import dataclass
from datetime import datetime
import http.client
import json
import math
import os
import queue
import random
import re
import socket
import threading
import time
from urllib.parse import urlsplit

__all__ = ["APIError", "AuthCheck", "ClientError", "KIYT", "Usage"]

_VERSION = "2026-11-29"
_MAX_BODY = 1024 * 1024
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
_CONNECT_SLOTS = threading.BoundedSemaphore(32)


class ClientError(Exception):
    """A configuration, connection, timeout, or response parsing failure."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class APIError(Exception):
    """An HTTP response outside the success contract."""

    def __init__(self, status_code: int, code: str | None,
                 request_id: str | None, retry_after: int | None) -> None:
        self.status_code = status_code
        self.code = code
        self.request_id = request_id
        self.retry_after = retry_after
        super().__init__(f"KIYT API returned HTTP {status_code}")


@dataclass(frozen=True)
class AuthCheck:
    key_id: str
    workspace_id: str
    kind: str
    scopes: tuple[str, ...]


@dataclass(frozen=True)
class Usage:
    key_id: str
    requests: int
    as_of: str


def _uuid(value: object) -> bool:
    return isinstance(value, str) and _UUID.fullmatch(value) is not None


def _timestamp(value: object) -> bool:
    if not isinstance(value, str) or "T" not in value:
        return False
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset() is not None
    except ValueError:
        return False


def _object(body: bytes) -> dict:
    try:
        value = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ClientError("invalid_response") from None
    if not isinstance(value, dict):
        raise ClientError("invalid_response")
    return value


class _Auth:
    def __init__(self, client: "KIYT") -> None:
        self._client = client

    def check(self) -> AuthCheck:
        data = self._client._get("/auth/check")
        key, workspace, kind, scopes = (data.get(name) for name in ("keyId", "workspaceId", "kind", "scopes"))
        if (not _uuid(key) or not _uuid(workspace) or kind not in ("integration", "member")
                or not isinstance(scopes, list) or any(scope != "usage:read" for scope in scopes)):
            raise ClientError("invalid_response")
        return AuthCheck(key, workspace, kind, tuple(scopes))


class _Usage:
    def __init__(self, client: "KIYT") -> None:
        self._client = client

    def get(self) -> Usage:
        data = self._client._get("/usage")
        key, count, as_of = (data.get(name) for name in ("keyId", "requests", "as_of"))
        if (not _uuid(key) or type(count) is not int or not 0 <= count <= 2**63 - 1
                or not _timestamp(as_of)):
            raise ClientError("invalid_response")
        return Usage(key, count, as_of)


class KIYT:
    """Reuse a client for configuration. Each request closes its HTTP connection."""

    def __init__(self, api_key: str | None = None, *,
                 base_url: str = "https://brain-api.kiyt.io",
                 timeout: float = 15, max_retries: int = 1,
                 allow_insecure_loopback: bool = False) -> None:
        key = os.getenv("KIYT_API_KEY") if api_key is None else api_key
        if not key:
            raise ClientError("missing_api_key")
        if not isinstance(key, str) or re.fullmatch(r"[A-Za-z0-9_.~+/-]+=*", key) is None:
            raise ClientError("invalid_configuration")
        try:
            url = urlsplit(base_url)
            port = url.port
        except (ValueError, TypeError):
            raise ClientError("invalid_configuration") from None
        loopback = allow_insecure_loopback and url.scheme == "http" and url.hostname == "127.0.0.1"
        if ((url.scheme != "https" and not loopback) or not url.hostname or url.username is not None
                or url.path not in ("", "/") or "?" in base_url or "#" in base_url
                or not re.fullmatch(r"[!-~]+", base_url) or "\\" in base_url or port == 0
                or not isinstance(timeout, (int, float)) or not math.isfinite(timeout)
                or not 0 < timeout <= 300 or type(max_retries) is not int or not 0 <= max_retries <= 3):
            raise ClientError("invalid_configuration")
        self.__key = key
        self._connection = http.client.HTTPConnection if loopback else http.client.HTTPSConnection
        self._host = url.hostname
        self._port = port
        self._timeout = timeout
        self._max_retries = max_retries
        self.auth = _Auth(self)
        self.usage = _Usage(self)

    def __reduce_ex__(self, protocol: int):
        raise TypeError("KIYT clients cannot be serialized")

    def _get(self, path: str) -> dict:
        deadline = time.monotonic() + self._timeout
        for attempt in range(self._max_retries + 1):
            status, headers, body = self._exchange(path, deadline)
            content_type = (headers.get("Content-Type") or "").partition(";")[0].strip().lower()
            if status == 200:
                if content_type != "application/json":
                    raise ClientError("invalid_response")
                return _object(body)
            error = self._api_error(status, headers, body, content_type)
            if status == 429 and attempt < self._max_retries and error.retry_after is not None:
                delay = max(error.retry_after, min(1.0, 0.25 * 2**attempt)) + random.uniform(0, 0.1)
                if time.monotonic() + delay < deadline:
                    time.sleep(delay)
                    continue
            raise error
        raise AssertionError("unreachable")

    def _api_error(self, status, headers, body, content_type) -> APIError:
        data = {}
        if content_type == "application/problem+json":
            try:
                data = _object(body)
            except ClientError:
                pass
        code = data.get("error")
        if not isinstance(code, str) or not re.fullmatch(r"[a-z0-9_]{1,80}", code) or self.__key in code:
            code = None
        request_id = headers.get("X-Request-ID")
        if not _uuid(request_id):
            request_id = data.get("requestId")
        if not _uuid(request_id) or self.__key in request_id:
            request_id = None
        retry = headers.get("Retry-After", "").strip()
        retry_after = int(retry) if re.fullmatch(r"[0-9]{1,2}", retry) and 1 <= int(retry) <= 60 else None
        return APIError(status, code, request_id, retry_after)

    def _exchange(self, path: str, deadline: float):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ClientError("timeout")
        conn = self._connection(self._host, self._port, timeout=remaining)
        watchdog = None
        try:
            self._connect(conn, deadline)
            transport = conn.sock
            if transport is None or deadline <= time.monotonic():
                raise ClientError("timeout")

            def interrupt() -> None:
                # A stalled header or body can outlive individual socket reads.
                try:
                    transport.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

            watchdog = threading.Timer(max(0, deadline - time.monotonic()), interrupt)
            watchdog.daemon = True
            watchdog.start()
            conn.request("GET", path, headers={
                "Authorization": "Bearer " + self.__key,
                "API-Version": _VERSION,
                "Accept": "application/json",
            })
            with conn.getresponse() as response:
                body = response.read(_MAX_BODY + 1)
                if time.monotonic() >= deadline:
                    raise ClientError("timeout")
                if len(body) > _MAX_BODY:
                    raise ClientError("invalid_response")
                return response.status, response.headers, body
        except TimeoutError:
            raise ClientError("timeout") from None
        except (OSError, http.client.HTTPException, ValueError):
            if time.monotonic() >= deadline:
                raise ClientError("timeout") from None
            raise ClientError("connection_error") from None
        finally:
            if watchdog is not None:
                watchdog.cancel()
            conn.close()

    @staticmethod
    def _connect(conn: http.client.HTTPConnection, deadline: float) -> None:
        # Native DNS resolution can outlive a socket timeout. Bound pending connections.
        if not _CONNECT_SLOTS.acquire(timeout=max(0, deadline - time.monotonic())):
            raise ClientError("timeout")
        result: queue.Queue[str | None] = queue.Queue(1)

        def connect() -> None:
            try:
                conn.connect()
            except TimeoutError:
                result.put("timeout")
            except (OSError, http.client.HTTPException, ValueError):
                result.put("connection_error")
            else:
                result.put(None)
            finally:
                if time.monotonic() >= deadline:
                    conn.close()
                _CONNECT_SLOTS.release()

        try:
            threading.Thread(target=connect, daemon=True).start()
        except RuntimeError:
            _CONNECT_SLOTS.release()
            raise ClientError("connection_error") from None
        try:
            failure = result.get(timeout=max(0, deadline - time.monotonic()))
        except queue.Empty:
            raise ClientError("timeout") from None
        if failure is not None:
            raise ClientError(failure)
