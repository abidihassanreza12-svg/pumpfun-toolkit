"""API keys in RPC URLs never reach logs, errors, tracebacks or ``repr``.

All keys are made up. The tests that use a real ``httpx`` transport talk to a
small HTTP server on 127.0.0.1 inside the test process; nothing leaves the
machine.
"""

import base64
import json
import logging
import threading
import traceback
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from pumpfun_toolkit import InvalidRpcUrlError, redact_url
from pumpfun_toolkit.errors import SolanaRpcError
from pumpfun_toolkit.redact import (
    REDACTED,
    SecretLogFilter,
    mask,
    protect_httpx_log,
    secret_replacements,
)
from pumpfun_toolkit.rpc import SolanaRpcClient
from tests.fakes import RPC_SECRET, RPC_URL, FakeChain

QUERY_KEY = "fake-helius-key-0001"  # gitleaks:allow - made-up value
PATH_KEY = "fakePathKey0123456789"  # gitleaks:allow - made-up value
PASSWORD = "fake-password-42"  # gitleaks:allow - made-up value
SECRETS = (QUERY_KEY, PATH_KEY, PASSWORD, RPC_SECRET)

LEVELS = [logging.DEBUG, logging.INFO, logging.WARNING]


def assert_clean(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text


def full_traceback(exc: BaseException) -> str:
    return "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))


# ---------- A JSON-RPC node on the loopback interface ----------


class _Node(ThreadingHTTPServer):
    seen: list[tuple[str, str | None]]
    mode: str


class _Handler(BaseHTTPRequestHandler):
    server: _Node

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, self.headers.get("Authorization")))
        if self.server.mode == "echo-error":
            reply = {"code": -32000, "message": f"key rejected for {self.path}"}
            payload = {"jsonrpc": "2.0", "id": body["id"], "error": reply}
        else:
            payload = {"jsonrpc": "2.0", "id": body["id"], "result": 123}
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:  # keep stderr quiet
        pass


@pytest.fixture
def node() -> Iterator[_Node]:
    server = _Node(("127.0.0.1", 0), _Handler)
    server.seen, server.mode = [], "ok"
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def closed_port() -> int:
    probe = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = probe.server_address[1]
    probe.server_close()  # nothing listens on this port any more
    return int(port)


def node_url(node: _Node, *, userinfo: str = "") -> str:
    host, port = node.server_address[:2]
    return f"http://{userinfo}{host}:{port}/v2/{PATH_KEY}?api-key={QUERY_KEY}"


# ---------- redact_url and the masking helpers ----------


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            f"https://mainnet.helius-rpc.com/?api-key={QUERY_KEY}",
            "https://mainnet.helius-rpc.com/***",
        ),
        (
            f"https://solana-mainnet.g.alchemy.com/v2/{PATH_KEY}",
            "https://solana-mainnet.g.alchemy.com/***",
        ),
        (f"https://user:{PASSWORD}@rpc.example:8899", "https://rpc.example:8899/***"),
        ("https://rpc.example/#token", "https://rpc.example/***"),
        ("https://api.mainnet-beta.solana.com", "https://api.mainnet-beta.solana.com"),
        ("https://api.mainnet-beta.solana.com/", "https://api.mainnet-beta.solana.com/"),
        (f"not a url {QUERY_KEY}", "<invalid URL>"),
        (f"https://rpc.example:port{QUERY_KEY}/", "<invalid URL>"),
        ("", "<invalid URL>"),
    ],
)
def test_redact_url(url: str, expected: str) -> None:
    assert redact_url(url) == expected
    if expected != "<invalid URL>":
        assert redact_url(httpx.URL(url)) == expected


def test_redact_url_rejects_non_strings() -> None:
    assert redact_url(42) == "<invalid URL>"  # type: ignore[arg-type]


def test_secret_replacements_cover_every_spelling() -> None:
    url = f"https://user:{PASSWORD}@rpc.example/v2/{PATH_KEY}?api-key={QUERY_KEY}&x=a%20b"
    pairs = dict(secret_replacements(url))
    assert pairs[url] == "https://rpc.example/***"
    assert pairs[PASSWORD] == pairs[PATH_KEY] == pairs[QUERY_KEY] == REDACTED
    assert "v2" not in pairs and "x" not in pairs  # short, harmless parts stay readable
    lengths = [len(secret) for secret in pairs]
    assert lengths == sorted(lengths, reverse=True)
    text = f"GET {url} failed; key {QUERY_KEY}, path {PATH_KEY}, pw {PASSWORD}"
    assert_clean(mask(text, secret_replacements(url)))


def test_secret_replacements_for_harmless_or_invalid_urls() -> None:
    assert secret_replacements("https://api.mainnet-beta.solana.com") == ()
    assert secret_replacements("https://rpc.example:port/") == ()
    assert secret_replacements(42) == ()  # type: ignore[arg-type]


def test_log_filter_leaves_other_records_alone() -> None:
    log_filter = SecretLogFilter()
    record = logging.LogRecord("httpx", logging.INFO, "f", 1, "%s %s", ("a", "b"), None)
    assert log_filter.filter(record) and record.args == ("a", "b")  # nothing registered

    log_filter.register(secret_replacements(f"https://rpc.example/?api-key={QUERY_KEY}"))
    assert log_filter.filter(record)
    assert (record.msg, record.args) == ("%s %s", ("a", "b"))  # unrelated record untouched

    leaking = logging.LogRecord("httpx", logging.INFO, "f", 1, "key=%s", (QUERY_KEY,), None)
    assert log_filter.filter(leaking)
    assert leaking.getMessage() == f"key={REDACTED}"

    broken = logging.LogRecord("httpx", logging.INFO, "f", 1, "%d", ("not a number",), None)
    assert log_filter.filter(broken)  # never raises, never drops a record


def test_protect_httpx_log_installs_one_filter() -> None:
    logger = logging.getLogger("httpx")
    before = list(logger.filters)
    protect_httpx_log(())  # nothing to protect: no change
    assert logger.filters == before
    for _ in range(3):
        protect_httpx_log(secret_replacements(RPC_URL))
    added = [f for f in logger.filters if isinstance(f, SecretLogFilter)]
    assert len(added) == 1
    assert logger.level == logging.NOTSET and logger.handlers == []  # level and handlers kept


# ---------- The client with its own HTTP client: nothing to filter ----------


@pytest.mark.parametrize("level", LEVELS)
async def test_own_http_client_never_shows_the_key(
    node: _Node, caplog: pytest.LogCaptureFixture, level: int
) -> None:
    caplog.set_level(level)
    async with SolanaRpcClient(node_url(node)) as rpc:
        assert await rpc.call("getSlot") == 123
        assert_clean(repr(rpc) + repr(rpc._http._transport))
        assert rpc.endpoint.endswith("/***")
    # The node received the real URL ...
    assert node.seen == [(f"/v2/{PATH_KEY}?api-key={QUERY_KEY}", None)]
    # ... while httpx and httpcore only logged the redacted one.
    assert_clean(caplog.text)
    if level <= logging.INFO:
        assert f"{rpc.endpoint} " in caplog.text


async def test_own_http_client_sends_user_info_as_basic_auth(
    node: _Node, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    async with SolanaRpcClient(node_url(node, userinfo=f"user:{PASSWORD}@")) as rpc:
        await rpc.call("getSlot")
    path, authorization = node.seen[0]
    assert "@" not in path
    assert authorization == "Basic " + base64.b64encode(f"user:{PASSWORD}".encode()).decode()
    assert_clean(caplog.text)


async def test_own_http_client_changes_no_logging_configuration() -> None:
    logger = logging.getLogger("httpx")
    before = list(logger.filters)
    async with SolanaRpcClient(f"https://rpc.example/?api-key={QUERY_KEY}"):
        pass
    assert logger.filters == before  # the default path changes no logging configuration


# ---------- A caller's HTTP client: the filter masks httpx's log ----------


@pytest.mark.parametrize("level", LEVELS)
async def test_callers_http_client_with_real_transport(
    node: _Node, caplog: pytest.LogCaptureFixture, level: int
) -> None:
    caplog.set_level(level)
    async with httpx.AsyncClient(transport=httpx.AsyncHTTPTransport()) as http:
        rpc = SolanaRpcClient(node_url(node), http)
        assert await rpc.call("getSlot") == 123
    assert node.seen[0][0] == f"/v2/{PATH_KEY}?api-key={QUERY_KEY}"
    assert_clean(caplog.text)
    if level <= logging.INFO:
        assert "HTTP Request: POST http://127.0.0.1:" in caplog.text
        assert "/*** " in caplog.text


async def test_callers_http_client_keeps_its_own_auth(chain: FakeChain) -> None:
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("Authorization"))
        return chain.handle(request)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport, auth=("caller", "pw")) as http:
        await SolanaRpcClient(RPC_URL, http).get_slot()
    assert seen[0] is not None and seen[0].startswith("Basic ")


# ---------- Errors, exception chains and exception logs ----------


async def test_unreachable_node_error_and_exception_log(
    caplog: pytest.LogCaptureFixture, closed_port: int
) -> None:
    caplog.set_level(logging.DEBUG)
    url = f"http://127.0.0.1:{closed_port}/v2/{PATH_KEY}?api-key={QUERY_KEY}"
    async with SolanaRpcClient(url, max_retries=0) as rpc:
        with pytest.raises(SolanaRpcError, match="unreachable") as info:
            await rpc.get_slot()
    error = info.value
    assert error.__cause__ is None and error.__context__ is None
    assert_clean(str(error) + repr(error) + str(error.details) + full_traceback(error))
    logging.getLogger("app").exception("RPC failed", exc_info=error)
    assert "RPC failed" in caplog.text
    assert_clean(caplog.text)


async def test_echoed_url_in_node_error_is_masked(node: _Node) -> None:
    node.mode = "echo-error"
    async with SolanaRpcClient(node_url(node)) as rpc:
        with pytest.raises(SolanaRpcError, match="key rejected") as info:
            await rpc.get_slot()
    assert REDACTED in info.value.message
    assert_clean(str(info.value) + full_traceback(info.value))


async def test_invalid_json_error_has_no_exception_chain(chain: FakeChain) -> None:
    chain.invalid_json = True
    async with httpx.AsyncClient(transport=chain.transport()) as http:
        with pytest.raises(SolanaRpcError) as info:
            await SolanaRpcClient(RPC_URL, http).get_slot()
    assert info.value.__cause__ is None and info.value.__suppress_context__
    assert_clean(full_traceback(info.value))


async def test_http_errors_carry_only_the_redacted_url(closed_port: int) -> None:
    """httpx errors inside the client's own HTTP client reference the redacted URL.

    The client converts them into ``SolanaRpcError``; this matters for tools that
    inspect exceptions on the way, such as error trackers.
    """
    url = f"http://127.0.0.1:{closed_port}/?api-key={QUERY_KEY}"
    async with SolanaRpcClient(url) as rpc:
        with pytest.raises(httpx.ConnectError) as info:
            await rpc._http.post(rpc._request_url, json={})
    request = info.value.request
    assert_clean(str(request.url) + repr(request) + full_traceback(info.value))


@pytest.mark.parametrize(
    "url",
    [
        f"ftp://rpc.example/{QUERY_KEY}",
        f"rpc.example/?api-key={QUERY_KEY}",
        f"https://rpc.example:port{QUERY_KEY}/",
        "",
    ],
)
def test_invalid_urls_are_rejected_without_echo(url: str) -> None:
    with pytest.raises(InvalidRpcUrlError) as info:
        SolanaRpcClient(url)
    assert isinstance(info.value, ValueError)
    assert info.value.__cause__ is None
    assert info.value.__context__ is None or info.value.__suppress_context__
    assert_clean(str(info.value) + full_traceback(info.value))


def test_non_string_url_is_rejected() -> None:
    with pytest.raises(InvalidRpcUrlError):
        SolanaRpcClient(None)  # type: ignore[arg-type]
