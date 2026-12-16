"""Google's batchexecute protocol, used by Boq web apps such as Flow and NotebookLM."""

import itertools
import json
import random
import re
from typing import Any
from urllib.parse import quote, urlencode, urlparse

from gcreative.errors import RpcError
from gcreative.session import GoogleSession

_TOKEN_PATTERNS = {
    "at": r'"SNlM0e":"([^"]+)"',
    "fsid": r'"FdrFJe":"(-?\d+)"',
    "bl": r'"cfb2h":"([^"]+)"',
}


def parse_page_tokens(html: str) -> dict[str, str]:
    found = {}
    for key, pattern in _TOKEN_PATTERNS.items():
        match = re.search(pattern, html)
        if match:
            found[key] = match.group(1)
    return found


def decode_response(text: str) -> list[list]:
    """Return every envelope (wrb.fr / er / di …) found in a batchexecute response body."""
    body = text[text.index("\n") + 1 :] if text.startswith(")]}'") else text
    envelopes: list[list] = []
    decoder = json.JSONDecoder()
    pos = 0
    while pos < len(body):
        while pos < len(body) and body[pos] in " \r\n\t":
            pos += 1
        if pos >= len(body):
            break
        if body[pos].isdigit():
            end = body.index("\n", pos)
            pos = end + 1
            continue
        chunk, pos = decoder.raw_decode(body, pos)
        if isinstance(chunk, list):
            envelopes.extend(e for e in chunk if isinstance(e, list))
    return envelopes


class BatchExecute:
    def __init__(self, session: GoogleSession, app_url: str, app_path: str, hl: str = "en"):
        self.session = session
        self.app_url = app_url
        parsed = urlparse(app_url)
        self.origin = f"{parsed.scheme}://{parsed.netloc}"
        self.app_path = app_path.rstrip("/")
        self.hl = hl
        self.tokens: dict[str, str] = {}
        self._reqid = itertools.count(random.randint(100000, 900000), 100000)
        session.on_refresh(self.tokens.clear)

    def load_tokens(self) -> dict[str, str]:
        r = self.session.request("GET", self.app_url)
        tokens = parse_page_tokens(r.text)
        if "at" not in tokens:
            raise RpcError(f"{self.origin} served no session token; the login may be missing for this app.")
        self.tokens = tokens
        return tokens

    def call(self, rpcid: str, payload: Any, source_path: str = "/") -> Any:
        return self.call_many([(rpcid, payload)], source_path)[0]

    def call_many(self, calls: list[tuple[str, Any]], source_path: str = "/") -> list[Any]:
        for attempt in range(2):
            if not self.tokens:
                self.load_tokens()
            response = self._post(calls, source_path)
            if response.status_code in (400, 401) and attempt == 0:
                self.tokens.clear()
                continue
            break
        if response.status_code != 200:
            raise RpcError(
                f"batchexecute {','.join(c[0] for c in calls)} failed with HTTP {response.status_code}",
                response.status_code,
                response.text[:2000],
            )
        return self._results(calls, response.text)

    def _post(self, calls: list[tuple[str, Any]], source_path: str):
        freq = json.dumps(
            [[[rpcid, json.dumps(payload, separators=(",", ":")), None, "generic"] for rpcid, payload in calls]],
            separators=(",", ":"),
        )
        params = {
            "rpcids": ",".join(rpcid for rpcid, _ in calls),
            "source-path": source_path,
            "bl": self.tokens.get("bl", ""),
            "f.sid": self.tokens.get("fsid", ""),
            "hl": self.hl,
            "_reqid": str(next(self._reqid)),
            "rt": "c",
        }
        url = f"{self.origin}{self.app_path}/data/batchexecute?{urlencode(params)}"
        body = f"f.req={quote(freq)}&at={quote(self.tokens['at'])}&"
        return self.session.request(
            "POST",
            url,
            content=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                "X-Same-Domain": "1",
                "Origin": self.origin,
                "Referer": self.origin + "/",
            },
        )

    @staticmethod
    def _results(calls: list[tuple[str, Any]], text: str) -> list[Any]:
        by_id: dict[str, Any] = {}
        errors: dict[str, Any] = {}
        for env in decode_response(text):
            if env and env[0] == "wrb.fr" and len(env) > 2:
                rpcid = env[1]
                if env[2] is not None:
                    by_id[rpcid] = json.loads(env[2])
                else:
                    errors[rpcid] = env[5] if len(env) > 5 else env
            elif env and env[0] == "er":
                errors["*"] = env
        out = []
        for rpcid, _ in calls:
            if rpcid in by_id:
                out.append(by_id[rpcid])
            else:
                detail = errors.get(rpcid, errors.get("*"))
                raise RpcError(f"batchexecute {rpcid} returned an error: {json.dumps(detail)[:500]}", body=text[:2000])
        return out
