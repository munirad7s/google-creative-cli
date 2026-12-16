"""JSON+protobuf calls to Google's *.clients6.google.com `$rpc` endpoints (AI Studio, Pomelli …)."""

import json
from typing import Any

from gcreative.errors import RpcError
from gcreative.session import GoogleSession


class ApiaryRpc:
    def __init__(
        self,
        session: GoogleSession,
        host: str,
        service: str,
        api_key: str,
        origin: str,
        extra_headers: dict[str, str] | None = None,
    ):
        self.session = session
        self.base = f"https://{host}/$rpc/{service}"
        self.api_key = api_key
        self.origin = origin
        self.extra_headers = extra_headers or {}

    def headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json+protobuf",
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-AuthUser": "0",
            "X-User-Agent": "grpc-web-javascript/0.1",
            "Origin": self.origin,
            "Referer": self.origin + "/",
            "Authorization": self.session.authorization(self.origin),
            **self.extra_headers,
        }

    def call(self, method: str, payload: list | None = None, timeout: float | None = None) -> Any:
        response = self.session.request(
            "POST",
            f"{self.base}/{method}",
            content=json.dumps(payload if payload is not None else [], separators=(",", ":")),
            headers_fn=self.headers,
            **({"timeout": timeout} if timeout else {}),
        )
        text = response.text
        if response.status_code != 200:
            raise RpcError(f"{method} failed with HTTP {response.status_code}: {text[:300]}", response.status_code, text)
        if text.startswith(")]}'"):
            text = text[text.index("\n") + 1 :]
        return json.loads(text) if text.strip() else None
