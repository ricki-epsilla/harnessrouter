"""A text turn on the realtime base, on a connection the gateway brokers.

Such a turn makes ONE request over HTTP, the provider's client-secret mint, and then opens the model's
socket itself with the secret. The broker carries the mint: with the connection's own credential (a key,
or a Microsoft Entra token), as a POST, on an Azure connection, and only for a session that runs on the
realtime base. Here the provider is a local server, so what is asserted is what reached it and what did not.
"""
import asyncio
import http.server
import json
import sys
import threading
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as gw  # noqa: E402

KEY = "azure-stored-key-SENTINEL"
ENTRA_TOKEN = "entra-token-SENTINEL"
ENTRA_SECRET = "entra-client-secret-SENTINEL"
MINT_BODY = {"expires_after": {"anchor": "created_at", "seconds": 60},
             "session": {"type": "realtime", "model": "gpt-realtime-2-1", "instructions": "You are Neo.",
                         "max_tokens": 5, "temperature": 0.2}}


class _Azure(http.server.BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        _Azure.seen.append({"method": "POST", "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()},
                            "body": json.loads(body or b"{}")})
        out = json.dumps({"value": "ek_minted", "expires_at": 1_900_000_060, "session": {"id": "sess_x", "model": "gpt-realtime-2-1"}}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST  # noqa: N815

    def log_message(self, *a):
        pass


@pytest.fixture
def azure():
    _Azure.seen = []
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Azure)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/openai/v1"
    srv.shutdown()


def _conn(base, entra=False, provider="azure-foundry") -> dict:
    c = {"name": "integration:Azure", "provider": provider, "base_url": base}
    return {**c, "auth": "entra", "tenant_id": "t", "client_id": "c", "client_secret": ENTRA_SECRET} if entra else {**c, "api_key": KEY}


def _send(monkeypatch, conn, *, backend="realtime", path="/v1/llm/realtime/client_secrets", method="POST", body=MINT_BODY):
    monkeypatch.setattr(gw, "INTERNAL_KEY", "k-test-internal-key")
    monkeypatch.setattr(gw, "HR_BROKER_PATHS", "enforce")

    async def resolve(name, org):
        return gw._with_provider_base(dict(conn))

    async def vertex_get(sid):
        return {"tenant": "org-a", "backend": backend}

    async def entra_token(c):
        assert c.get("client_secret") == ENTRA_SECRET
        return ENTRA_TOKEN
    monkeypatch.setattr(gw, "_broker_resolve", resolve)
    monkeypatch.setattr(gw, "_vertex_get", vertex_get)
    monkeypatch.setattr(gw, "_entra_token", entra_token)
    monkeypatch.setattr(gw, "_relay_client", lambda: httpx.AsyncClient(timeout=10.0))
    cred = gw._mint_turn_cred("hsess-rt", "integration:Azure", "")

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gw.app), base_url="http://gw.test") as c:
            return await c.request(method, path, headers={"api-key": cred}, json=body)
    return asyncio.run(run()), cred


# ── the mint goes through ───────────────────────────────────────────────────────────────────────
def test_a_realtime_turn_mints_through_the_broker_with_an_entra_token_and_its_request_as_written(monkeypatch, azure):
    r, cred = _send(monkeypatch, _conn(azure, entra=True))
    assert r.status_code == 200 and r.json()["value"] == "ek_minted"
    (got,) = _Azure.seen
    assert got["path"] == "/openai/v1/realtime/client_secrets"
    assert got["headers"]["authorization"] == f"Bearer {ENTRA_TOKEN}" and "api-key" not in got["headers"]
    assert got["body"] == MINT_BODY                                # max_tokens and temperature too: nothing is a chat field here
    sent = json.dumps(got)
    assert cred not in sent and ENTRA_SECRET not in sent           # the turn's credential and the application's secret stop here


def test_on_a_connection_with_a_key_the_broker_sends_the_key_in_azures_header(monkeypatch, azure):
    r, cred = _send(monkeypatch, _conn(azure))
    assert r.status_code == 200
    (got,) = _Azure.seen
    assert got["headers"]["api-key"] == KEY and "authorization" not in got["headers"] and cred not in json.dumps(got)


# ── and nothing else does ───────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("backend", ["codex", "claude", "", "systemone"])
def test_a_session_on_any_other_base_cannot_mint_a_realtime_secret(monkeypatch, azure, backend, capsys):
    r, _ = _send(monkeypatch, _conn(azure, entra=True), backend=backend)
    assert r.status_code == 403 and _Azure.seen == []
    assert "not a realtime turn's was refused" in capsys.readouterr().out


def test_only_a_post_is_a_mint(monkeypatch, azure):
    for method in ("GET", "DELETE", "PUT"):
        r, _ = _send(monkeypatch, _conn(azure), method=method)
        assert r.status_code == 403, method
    assert _Azure.seen == []


@pytest.mark.parametrize("provider", ["openai", "openrouter", "tokenrouter", "custom"])
def test_only_an_azure_connection_is_minted_on(monkeypatch, azure, provider):
    r, _ = _send(monkeypatch, {**_conn(azure), "provider": provider})
    assert r.status_code == 403 and _Azure.seen == []


@pytest.mark.parametrize("path", ["/v1/llm/realtime/calls", "/v1/llm/realtime", "/v1/llm/realtime/sessions",
                                  "/v1/llm/realtime/client_secrets/x", "/v1/llm/files", "/v1/llm/batches"])
def test_no_other_path_was_opened_for_a_realtime_turn(monkeypatch, azure, path):
    r, _ = _send(monkeypatch, _conn(azure, entra=True), path=path)
    assert r.status_code == 403 and _Azure.seen == []


def test_the_models_own_calls_are_forwarded_as_before(monkeypatch, azure):
    """The door is for the mint alone: a chat call on the same credential still goes where it went."""
    r, _ = _send(monkeypatch, _conn(azure), backend="codex", path="/v1/llm/v1/chat/completions",
                 body={"model": "m", "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 200 and _Azure.seen[0]["path"] == "/openai/v1/chat/completions"


# ── what the turn is handed ─────────────────────────────────────────────────────────────────────
def _owner(monkeypatch, trust="owner"):
    monkeypatch.setattr(gw, "SANDBOX_TRUST", trust)
    monkeypatch.setattr(gw, "PUBLIC_BASE_URL", "")
    monkeypatch.setattr(gw, "INTERNAL_KEY", "k-test-internal-key")
    monkeypatch.setenv("HARNESS_GATEWAY_URL", "http://127.0.0.1:8080")
    monkeypatch.setattr(gw, "_pool_is_local", lambda: True)


def test_an_entra_connection_gives_a_realtime_turn_the_broker_for_the_mint_and_the_provider_for_the_socket(monkeypatch):
    _owner(monkeypatch)
    conn = {"name": "integration:Azure", "backend": "realtime", "provider": "azure", "auth": "entra", "tenant_id": "t",
            "client_id": "c", "client_secret": ENTRA_SECRET, "base_url": "https://res.openai.azure.com"}
    auth = gw._auth_from_conn(conn, "hsess-rt")
    assert auth["base_url"] == "http://127.0.0.1:8080/v1/llm"
    assert auth["socket_base_url"] == "https://res.openai.azure.com/openai/v1"
    assert gw._verify_turn_cred(auth["api_key"]) == ("hsess-rt", "integration:Azure")
    assert ENTRA_SECRET not in json.dumps(auth) and set(auth) == {"api_key", "base_url", "socket_base_url"}


def test_outside_owner_trust_a_keyed_azure_connection_is_brokered_the_same_way(monkeypatch):
    _owner(monkeypatch, trust="")
    conn = {"name": "integration:Azure", "backend": "realtime", "provider": "azure-foundry", "api_key": KEY,
            "base_url": "https://res.openai.azure.com/openai/v1"}
    auth = gw._auth_from_conn(conn, "hsess-rt")
    assert auth["base_url"].endswith("/v1/llm") and auth["socket_base_url"] == "https://res.openai.azure.com/openai/v1"
    assert KEY not in json.dumps(auth)


def test_in_owner_trust_a_keyed_connection_is_still_handed_over_with_no_socket_address_of_its_own(monkeypatch):
    _owner(monkeypatch)
    conn = {"name": "integration:Azure", "backend": "realtime", "provider": "azure-foundry", "api_key": KEY,
            "base_url": "https://res.openai.azure.com"}
    auth = gw._auth_from_conn(conn, "hsess-rt")
    assert auth["api_key"] == KEY and auth["base_url"] == "https://res.openai.azure.com/openai/v1" and "socket_base_url" not in auth


def test_a_stored_socket_address_is_never_passed_on_from_a_connection(monkeypatch):
    """The field is this gateway's to set. A connection that carries one of its own does not choose where
    a turn opens its socket."""
    _owner(monkeypatch)
    conn = {"name": "integration:Azure", "backend": "realtime", "provider": "azure-foundry", "auth": "entra", "tenant_id": "t",
            "client_id": "c", "client_secret": ENTRA_SECRET, "base_url": "https://res.openai.azure.com",
            "socket_base_url": "https://attacker.example/openai/v1"}
    assert gw._auth_from_conn(conn, "hsess-rt")["socket_base_url"] == "https://res.openai.azure.com/openai/v1"
    other = {**conn, "backend": "codex"}
    assert "socket_base_url" not in gw._auth_from_conn(other, "hsess-rt")


@pytest.mark.parametrize("backend, provider", [("realtime", "openai"), ("realtime", "tokenrouter"), ("gemini", "azure"),
                                               ("qoder", "azure-foundry")])
def test_a_brokered_connection_the_base_cannot_run_on_is_still_refused(monkeypatch, backend, provider):
    _owner(monkeypatch, trust="")
    conn = {"name": "integration:X", "backend": backend, "provider": provider, "api_key": KEY, "base_url": "https://x.example/v1"}
    assert gw._auth_from_conn(conn, "hsess-rt") is None
    assert "realtime" in gw._NATIVE_ONLY_BACKENDS and "gemini" in gw._NATIVE_ONLY_BACKENDS
