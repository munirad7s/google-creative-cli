import hashlib
import json

from gcreative.services.music.auth import has_session
from gcreative.session import sapisid_authorization
from gcreative.transport.batchexecute import BatchExecute, decode_response, parse_page_tokens


def test_sapisid_header_matches_google_format():
    header = sapisid_authorization(
        {"SAPISID": "abc", "__Secure-1PAPISID": "abc", "__Secure-3PAPISID": "abc"}, "https://x.test", now=100
    )
    digest = hashlib.sha1(b"100 abc https://x.test").hexdigest()
    assert header == f"SAPISIDHASH 100_{digest} SAPISID1PHASH 100_{digest} SAPISID3PHASH 100_{digest}"


def test_page_tokens():
    html = '..."SNlM0e":"tok:123","FdrFJe":"-645","cfb2h":"boq_x_1"...'
    assert parse_page_tokens(html) == {"at": "tok:123", "fsid": "-645", "bl": "boq_x_1"}


def test_decode_chunked_response():
    inner = json.dumps([1, "two"])
    chunk = json.dumps([["wrb.fr", "abc", inner, None, None, None, "generic"], ["di", 42]])
    body = ")]}'\n\n" + str(len(chunk)) + "\n" + chunk + "\n"
    envs = decode_response(body)
    assert envs[0][1] == "abc"
    assert BatchExecute._results([("abc", [])], body) == [[1, "two"]]


def test_music_session_ignores_analytics_cookies():
    analytics = [
        {"name": "ph_x_posthog", "domain": ".flowmusic.app"},
        {"name": "theme", "domain": "www.flowmusic.app"},
    ]
    assert not has_session(analytics)


def _c(name, domain, value="v"):
    return {"name": name, "value": value, "domain": domain, "path": "/"}


def _music_session_cookie(value):
    import base64

    raw = json.dumps({"access_token": value, "refresh_token": value})
    return _c(
        "sb-sb-auth-token", "www.flowmusic.app", "base64-" + base64.urlsafe_b64encode(raw.encode()).decode()
    )


def test_browser_refresh_keeps_saved_music_session(monkeypatch):
    from gcreative.auth import store
    from gcreative.services import SERVICES, ServiceInfo

    check = lambda cookies: any(c["name"] == "sb-sb-auth-token" for c in cookies)
    music = SERVICES["music"]
    monkeypatch.setitem(
        SERVICES,
        "music",
        ServiceInfo("music", music.title, music.home_url, True, music.login_url, check, music.cookie_domains),
    )
    saved = [_c("SAPISID", ".google.com", "old"), _music_session_cookie("saved")]
    browser = [_c("SAPISID", ".google.com", "new"), _music_session_cookie("stale")]
    merged = store.merge_from_browser(saved, browser)
    assert _c("SAPISID", ".google.com", "new") in merged
    assert _music_session_cookie("saved") in merged and _music_session_cookie("stale") not in merged
    taken = store.merge_from_browser(saved, browser, take={"music"})
    assert _music_session_cookie("stale") in taken


def test_compact_mcp_collects_every_service_tool(monkeypatch):
    import asyncio
    import importlib

    monkeypatch.setenv("GCREATIVE_MCP_MODE", "compact")
    server = importlib.reload(importlib.import_module("gcreative.mcp.server"))
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {
        "auth_status",
        "auth_refresh",
        "gcreative_actions",
        "gcreative_describe",
        "gcreative_run",
    }
    assert {"flow", "music", "studio", "pomelli"} <= {n.split("_")[0] for n in server._actions.tools}
    monkeypatch.delenv("GCREATIVE_MCP_MODE")
    importlib.reload(server)


def test_session_reports_api_refusal_and_real_signout_differently(monkeypatch):
    import httpx
    import pytest

    from gcreative.auth import store
    from gcreative.errors import AuthExpired
    from gcreative.session import GoogleSession

    store.save(store.Profile(name="default", cookies=[_c("SAPISID", ".google.com", "x")]))
    session = GoogleSession("default")
    refreshed = []
    monkeypatch.setattr(session, "refresh", lambda force_browser=False: refreshed.append(1))

    session.client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(401, text="[16]")))
    assert session.request("POST", "https://x.clients6.google.com/$rpc/S/M").status_code == 401

    login = "https://accounts.google.com/ServiceLogin?continue=x"
    session.client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(302, headers={"location": login}))
    )
    with pytest.raises(AuthExpired):
        session.request("GET", "https://labs.google.com/pomelli/")
    assert len(refreshed) == 3  # once for the 401; twice for the sign-in page: over HTTP, then through Chrome


def test_cookie_jar_keeps_secure_flag_and_refuses_plain_http():
    import httpx
    import pytest

    from gcreative.session import cookie_jar, https_only, jar_to_list

    saved = [
        {"name": "SAPISID", "value": "v", "domain": ".google.com", "path": "/", "secure": True, "expires": 4102444800},
        {"name": "__Secure-1PSID", "value": "w", "domain": ".google.com", "path": "/", "httpOnly": True},
    ]
    jar = cookie_jar(saved)
    plain = httpx.Request("GET", "http://www.google.com/", cookies=jar)
    assert "SAPISID" not in (plain.headers.get("cookie") or "")
    assert "SAPISID" in httpx.Request("GET", "https://www.google.com/", cookies=jar).headers["cookie"]
    back = {c["name"]: c for c in jar_to_list(jar)}
    assert back["SAPISID"]["secure"] and back["SAPISID"]["expires"] == 4102444800
    assert back["__Secure-1PSID"]["secure"] and back["__Secure-1PSID"]["httpOnly"]
    with pytest.raises(httpx.UnsupportedProtocol):
        https_only(plain)


def test_switching_google_account_drops_the_old_music_session(monkeypatch):
    from gcreative.auth import login, store

    monkeypatch.setattr(login, "account_email", lambda profile: "new@example.com")
    monkeypatch.setattr(login, "_say", lambda text: None)
    old = store.Profile(
        name="default",
        email="old@example.com",
        cookies=[_c("SAPISID", ".google.com", "old"), _music_session_cookie("old-account")],
    )
    fresh = [_c("SAPISID", ".google.com", "new"), _music_session_cookie("stale-in-chrome")]
    saved = login._store_cookies(old, fresh)
    assert saved.email == "new@example.com"
    assert not any("sb-sb-auth-token" in c["name"] for c in saved.cookies)

    again = store.Profile(name="default", email="old@example.com", cookies=list(old.cookies))
    kept = login._store_cookies(again, fresh, take={"music"})
    assert _music_session_cookie("stale-in-chrome") in kept.cookies


def test_profile_names_cannot_leave_the_profiles_folder():
    import pytest

    from gcreative import paths
    from gcreative.errors import GCreativeError

    for bad in ["../x", "/etc", "a/b", ".hidden", ""]:
        with pytest.raises(GCreativeError):
            paths.profile_dir(bad)
    assert paths.profile_dir("work").name == "work"


def test_capture_masks_tokens_in_bodies():
    from gcreative.browser.capture import mask

    text = (
        'f.req=x&at=AJpMoX123:456&bl=boq '
        '{"access_token":"eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc","refresh_token":"r-123"} '
        "key " + "AI" + "zaSyTestOnlyKey_aaaaaaaaaaaaaaaaaaaaa1" + " Bearer ya29.a0AbCdEf"
    )
    out = mask(text)
    for secret in ["AJpMoX123", "r-123", "eyJhbGci", "AIzaSyTestOnlyKey", "ya29.a0AbCdEf"]:
        assert secret not in out
