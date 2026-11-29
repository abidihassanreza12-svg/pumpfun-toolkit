"""A small, read-only asynchronous JSON-RPC client for Solana.

The client only knows reading and simulating methods. ``sendTransaction`` and
anything else that changes the state of the blockchain is not on the allowlist
and is rejected before a request leaves the process. This package never signs
or sends transactions.

The node URL may contain an API key. The client keeps it out of its error
messages, exception details, ``repr`` and log lines, and out of the log lines of
``httpx``:

- With the client's own HTTP client (no ``http`` argument), ``httpx`` only ever
  sees the redacted URL (``https://host/***``). A private transport puts the real
  URL in at the last step, just before the request goes to the network. Nothing
  in the logging configuration changes.
- With an ``httpx.AsyncClient`` you pass in, the request has to carry the real
  URL. The client then adds a filter to the ``httpx`` logger that masks this URL
  and its secret parts and leaves every other record untouched.

See :mod:`pumpfun_toolkit.redact` and the README section "API keys and logging".
"""

import asyncio
import base64
import logging
import time
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any

import httpx

from pumpfun_toolkit.constants import TOKEN_2022_PROGRAM_ID, TOKEN_PROGRAM_ID
from pumpfun_toolkit.errors import InvalidRpcUrlError, MethodNotAllowedError, SolanaRpcError
from pumpfun_toolkit.redact import mask, protect_httpx_log, redact_url, secret_replacements

logger = logging.getLogger(__name__)

# Documented methods of the Solana JSON-RPC API (https://solana.com/developers/docs/rpc) that
# do not change chain state.
READ_ONLY_METHODS = frozenset(
    {
        "getHealth",
        "getSlot",
        "getBalance",
        "getAccountInfo",
        "getSignaturesForAddress",
        "getTransaction",
        "getTokenAccountsByOwner",
        "getLatestBlockhash",
        "getFeeForMessage",
        "getRecentPrioritizationFees",
        "simulateTransaction",
        "getSignatureStatuses",
        "getBlockHeight",
    }
)

_RETRY_STATUS = {429, 500, 502, 503, 504}

# Nodes reject queries for transactions newer than the version given here. Mainnet
# has carried version-1 transactions since 2026.
MAX_TRANSACTION_VERSION = 1


@dataclass(frozen=True)
class TokenBalance:
    mint: str
    amount: int  # base units
    decimals: int

    @property
    def ui_amount(self) -> str:
        """The amount as a decimal string without trailing zeros."""
        if self.decimals == 0:
            return str(self.amount)
        whole, frac = divmod(self.amount, 10**self.decimals)
        return f"{whole}.{frac:0{self.decimals}d}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class SimulationResult:
    ok: bool
    error: Any
    logs: list[str] = field(default_factory=list)
    units_consumed: int | None = None


@dataclass(frozen=True)
class SignatureStatus:
    confirmed: bool
    error: Any


def _parse_endpoint(url: str) -> tuple[httpx.URL, httpx.Auth | None]:
    """Validate the endpoint and move ``user:password@`` into a Basic auth header.

    Errors never repeat the URL, and their exception context is suppressed,
    because ``httpx`` messages may quote parts of it.
    """
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, TypeError):
        raise InvalidRpcUrlError("The RPC URL is not a valid URL.") from None
    if parsed.scheme not in ("http", "https") or not parsed.host:
        raise InvalidRpcUrlError("The RPC URL must be an absolute http:// or https:// URL.")
    if not parsed.userinfo:
        return parsed, None
    auth = httpx.BasicAuth(parsed.username, parsed.password)
    return parsed.copy_with(userinfo=b""), auth


class _EndpointTransport(httpx.AsyncBaseTransport):
    """Transport of the HTTP client that ``SolanaRpcClient`` creates itself.

    That HTTP client only ever sees the redacted URL, so ``httpx`` log lines,
    exceptions and ``response.request`` never contain the API key. The request
    is pointed at the real endpoint here, at the last step.
    """

    def __init__(self, endpoint: httpx.URL) -> None:
        self._endpoint = endpoint
        self._network = httpx.AsyncHTTPTransport()

    def __repr__(self) -> str:
        return f"{type(self).__name__}({redact_url(self._endpoint)!r})"

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        forwarded = httpx.Request(
            request.method,
            self._endpoint,
            headers=request.headers,
            stream=request.stream,
            extensions=request.extensions,
        )
        return await self._network.handle_async_request(forwarded)

    async def aclose(self) -> None:
        await self._network.aclose()


class SolanaRpcClient:
    """Read-only Solana RPC client.

    Pass your own ``httpx.AsyncClient`` to share a connection pool, or omit it and
    use the client as an async context manager::

        async with SolanaRpcClient("https://api.mainnet-beta.solana.com") as rpc:
            slot = await rpc.get_slot()

    Transient failures (timeouts, connection errors, HTTP 429/5xx) are retried
    with exponential backoff. RPC-level errors are not retried.

    The URL may contain an API key; it is kept out of errors, ``repr`` and logs
    (see the module docstring). ``user:password@`` in the URL is sent as a Basic
    auth header. The client's own HTTP client ignores proxy environment
    variables; pass your own ``httpx.AsyncClient(proxy=...)`` if you need one.
    Raises :class:`InvalidRpcUrlError` for anything but an absolute http(s) URL.
    """

    def __init__(
        self,
        url: str,
        http: httpx.AsyncClient | None = None,
        *,
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.3,
    ) -> None:
        endpoint, auth = _parse_endpoint(url)
        self._endpoint = redact_url(endpoint)
        self._secrets = secret_replacements(url)
        self._auth = auth if auth is not None else httpx.USE_CLIENT_DEFAULT
        self._owns_http = http is None
        if http is None:
            # httpx only ever sees the redacted URL; the transport adds the real one.
            self._request_url = httpx.URL(self._endpoint)
            self._http = httpx.AsyncClient(transport=_EndpointTransport(endpoint))
        else:
            # A caller's client must receive the real URL, so mask it in httpx's log.
            self._request_url = endpoint
            self._http = http
            protect_httpx_log(self._secrets)
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._next_id = 0

    @property
    def endpoint(self) -> str:
        """The endpoint with API keys masked, safe to log (``https://host/***``)."""
        return self._endpoint

    def __repr__(self) -> str:  # only the redacted endpoint: the URL may contain an API key
        return f"{type(self).__name__}(url={self._endpoint!r})"

    async def aclose(self) -> None:
        """Close the HTTP client if this instance created it."""
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> "SolanaRpcClient":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def call(self, method: str, params: list[Any] | None = None) -> Any:
        """Call an allowed method and return its ``result`` field."""
        if method not in READ_ONLY_METHODS:
            raise MethodNotAllowedError(f"RPC method '{method}' is not allowed.")

        self._next_id += 1
        payload = {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params or []}
        last_problem = "unknown"

        for attempt in range(self._max_retries + 1):
            if attempt:
                await asyncio.sleep(self._backoff * 2 ** (attempt - 1))
            try:
                response = await self._http.post(
                    self._request_url, json=payload, timeout=self._timeout, auth=self._auth
                )
            except httpx.TimeoutException:
                last_problem = "timeout"
                continue
            except httpx.HTTPError as exc:
                last_problem = f"connection error ({type(exc).__name__})"
                continue

            if response.status_code in _RETRY_STATUS:
                last_problem = f"HTTP {response.status_code}"
                continue
            if response.status_code != 200:
                raise SolanaRpcError(
                    f"The RPC node answered with HTTP {response.status_code}.",
                    details={"method": method},
                )
            try:
                body = response.json()
            except ValueError:
                # No exception chaining: the decode error carries the response body,
                # and an error page may quote the requested URL.
                raise SolanaRpcError(
                    "The RPC node did not return a valid response.",
                    details={"method": method},
                ) from None

            if "error" in body:
                error = body["error"] or {}
                # The node knows the full URL and might echo it; mask it in its message.
                message = mask(str(error.get("message", "no message")), self._secrets)
                raise SolanaRpcError(
                    f"RPC error in {method}: {message}",
                    details={"method": method, "rpc_code": error.get("code")},
                )
            return body.get("result")

        logger.warning("RPC %s failed: %s", method, last_problem)
        raise SolanaRpcError(
            f"The RPC node is unreachable ({last_problem}).",
            details={"method": method, "attempts": self._max_retries + 1},
        )

    # ---------- Read-only queries ----------

    async def get_slot(self) -> int:
        return int(await self.call("getSlot", [{"commitment": "confirmed"}]))

    async def ping(self) -> tuple[int, float]:
        """Return the current slot and the round-trip time in milliseconds."""
        started = time.perf_counter()
        slot = await self.get_slot()
        return slot, round((time.perf_counter() - started) * 1000, 1)

    async def get_balance(self, address: str) -> int:
        """SOL balance in lamports."""
        result = await self.call("getBalance", [address, {"commitment": "confirmed"}])
        return int(result["value"])

    async def get_account_data(self, address: str) -> tuple[str, bytes] | None:
        """Owner program and raw data of an account; ``None`` if it does not exist."""
        result = await self.call(
            "getAccountInfo", [address, {"encoding": "base64", "commitment": "confirmed"}]
        )
        value = result.get("value")
        if value is None:
            return None
        return str(value["owner"]), base64.b64decode(value["data"][0])

    async def get_account_lamports(self, address: str) -> int | None:
        """Balance of an account; ``None`` if it does not exist."""
        result = await self.call(
            "getAccountInfo", [address, {"encoding": "base64", "commitment": "confirmed"}]
        )
        value = result.get("value")
        return None if value is None else int(value["lamports"])

    async def get_signatures_for_address(self, address: str, limit: int = 25) -> list[dict]:
        """The latest transactions of an address, newest first (``limit`` 1-1000)."""
        result = await self.call(
            "getSignaturesForAddress",
            [address, {"limit": max(1, min(limit, 1000)), "commitment": "confirmed"}],
        )
        return list(result or [])

    async def get_transaction(self, signature: str) -> dict[str, Any] | None:
        """The confirmed transaction including balances before and after."""
        return await self.call(
            "getTransaction",
            [
                signature,
                {
                    "encoding": "json",
                    "maxSupportedTransactionVersion": MAX_TRANSACTION_VERSION,
                    "commitment": "confirmed",
                },
            ],
        )

    async def get_transaction_logs(self, signature: str) -> list[str] | None:
        """Log lines of a transaction; ``None`` if it is unknown or failed."""
        result = await self.get_transaction(signature)
        meta = (result or {}).get("meta") or {}
        if meta.get("err") is not None:
            return None
        return meta.get("logMessages")

    async def get_token_balances(self, owner: str) -> list[TokenBalance]:
        """Token balances from both token programs, merged per mint."""
        totals: dict[str, tuple[int, int]] = {}
        for program_id in (TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID):
            result = await self.call(
                "getTokenAccountsByOwner",
                [owner, {"programId": program_id}, {"encoding": "jsonParsed"}],
            )
            for entry in result.get("value", []):
                try:
                    info = entry["account"]["data"]["parsed"]["info"]
                    mint = str(info["mint"])
                    amount = int(info["tokenAmount"]["amount"])
                    decimals = int(info["tokenAmount"]["decimals"])
                except (KeyError, TypeError, ValueError):
                    logger.warning("Skipped a token account with an unexpected layout")
                    continue
                previous = totals.get(mint, (0, decimals))[0]
                totals[mint] = (previous + amount, decimals)
        return sorted(
            (
                TokenBalance(mint, amount, decimals)
                for mint, (amount, decimals) in totals.items()
                if amount > 0
            ),
            key=lambda t: t.mint,
        )

    async def get_latest_blockhash(self) -> str:
        return (await self.get_blockhash_with_expiry())[0]

    async def get_blockhash_with_expiry(self) -> tuple[str, int]:
        """Blockhash and the block height up to which a transaction using it stays valid."""
        result = await self.call("getLatestBlockhash", [{"commitment": "confirmed"}])
        value = result["value"]
        return str(value["blockhash"]), int(value["lastValidBlockHeight"])

    async def get_block_height(self) -> int:
        return int(await self.call("getBlockHeight", [{"commitment": "confirmed"}]))

    async def get_signature_status(self, signature: str) -> SignatureStatus | None:
        """Status of a transaction; ``None`` while the node does not know it."""
        result = await self.call(
            "getSignatureStatuses", [[signature], {"searchTransactionHistory": False}]
        )
        value = (result.get("value") or [None])[0]
        if value is None:
            return None
        return SignatureStatus(
            confirmed=value.get("confirmationStatus") in ("confirmed", "finalized"),
            error=value.get("err"),
        )

    async def get_fee_for_message(self, message_base64: str) -> int | None:
        """Base fee of a message in lamports; ``None`` for an unknown blockhash."""
        result = await self.call("getFeeForMessage", [message_base64, {"commitment": "confirmed"}])
        value = result.get("value")
        return None if value is None else int(value)

    async def get_recent_prioritization_fees(self) -> list[int]:
        """Priority fees of recent slots in micro-lamports per compute unit."""
        result = await self.call("getRecentPrioritizationFees", [[]])
        return [int(entry["prioritizationFee"]) for entry in result or []]

    async def simulate_transaction(self, transaction_base64: str) -> SimulationResult:
        """Simulate a transaction without sending it.

        ``sigVerify`` is off, so unsigned transactions can be simulated;
        ``replaceRecentBlockhash`` keeps the blockhash from going stale.
        """
        result = await self.call(
            "simulateTransaction",
            [
                transaction_base64,
                {
                    "encoding": "base64",
                    "sigVerify": False,
                    "replaceRecentBlockhash": True,
                    "commitment": "confirmed",
                },
            ],
        )
        value = result["value"]
        return SimulationResult(
            ok=value.get("err") is None,
            error=value.get("err"),
            logs=list(value.get("logs") or []),
            units_consumed=value.get("unitsConsumed"),
        )
