# pumpfun-toolkit

[![CI](https://github.com/abidihassanreza12-svg/pumpfun-toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/abidihassanreza12-svg/pumpfun-toolkit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/abidihassanreza12-svg/pumpfun-toolkit/blob/main/LICENSE)
![Python 3.10–3.13](https://img.shields.io/badge/python-3.10%E2%80%933.13-blue.svg)

Read-only Python tools for the [Pump.fun](https://pump.fun) program on Solana.

- **Decode program events** (`CreateEvent`, `TradeEvent`, `CompleteEvent`) from
  transaction logs, with protection against events forged by other programs.
- **Decode bonding curve accounts** and compute price, market cap, progress,
  buy/sell quotes and price impact with exact integer arithmetic.
- **Inspect SPL Token and Token-2022 mints** for active mint/freeze authorities
  and dangerous extensions (transfer hooks, permanent delegates, pausable, …).
- **Run a heuristic risk check** over facts you collect.
- **A small async Solana RPC client** that only allows read-only methods and
  keeps the API key in your endpoint URL out of errors and log lines, including
  the request log of `httpx` (see [API keys and logging](#api-keys-and-logging)).

The package **never signs or sends transactions** and never handles private keys.

> **Disclaimer.** This project is not affiliated with, endorsed by or sponsored by
> Pump.fun. It is a technical library, not financial advice. Most tokens launched
> on Pump.fun lose value; a clean result from the risk check does **not** mean a
> token is safe to buy.

## Status

Alpha (`0.1.1`). The public API may still change. Field layouts follow the official
Pump.fun IDL at commit
[`e244b35`](https://github.com/pump-fun/pump-public-docs/blob/e244b35ba70864c029411e81ed1bbd4dee4d2926/idl/pump.json)
(2026-11-27). See [docs/idl-provenance.md](https://github.com/abidihassanreza12-svg/pumpfun-toolkit/blob/main/docs/idl-provenance.md).

## Installation

Requires Python 3.10 or newer. Install the release from PyPI:

```bash
python -m pip install pumpfun-toolkit
```

or a tagged release straight from GitHub:

```bash
python -m pip install "pumpfun-toolkit @ git+https://github.com/abidihassanreza12-svg/pumpfun-toolkit.git@v0.1.1"
```

or from a local clone:

```bash
git clone https://github.com/abidihassanreza12-svg/pumpfun-toolkit.git
cd pumpfun-toolkit
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
python -m pip install .
```

Runtime dependencies: [`solders`](https://github.com/kevinheavey/solders) (public
key handling and PDA derivation) and [`httpx`](https://www.python-httpx.org/)
(HTTP client for the RPC module).

## Quick start

### Decode the events of a transaction

```python
import asyncio

from pumpfun_toolkit import CreateEvent, SolanaRpcClient, TradeEvent, decode_logs


async def main() -> None:
    async with SolanaRpcClient("https://api.mainnet-beta.solana.com") as rpc:
        logs = await rpc.get_transaction_logs("<transaction signature>")
    events, failures = decode_logs(logs or [])
    for event in events:
        if isinstance(event, CreateEvent):
            print("created", event.name, event.mint)
        elif isinstance(event, TradeEvent):
            print("buy" if event.is_buy else "sell", event.sol_amount, "lamports")


asyncio.run(main())
```

You can also feed log lines from a `logsSubscribe` WebSocket notification straight
into `decode_logs`; no RPC client is needed for decoding.

### Price a bonding curve

```python
from pumpfun_toolkit import bonding_curve_address, decode_bonding_curve

curve_address = bonding_curve_address(mint)  # PDA, computed offline
owner, data = await rpc.get_account_data(curve_address)
curve = decode_bonding_curve(data)

state = curve.state
state.price_sol  # Decimal, SOL per whole token
state.market_cap_sol  # Decimal
state.tokens_out_for_sol(100_000_000)  # quote for 0.1 SOL, fees excluded
state.price_impact(1_000_000_000)  # about 0.0333 (3.3 %) on a fresh curve
```

### Inspect a mint

```python
from pumpfun_toolkit import parse_mint
from pumpfun_toolkit.mint import DANGEROUS_EXTENSIONS, EXTENSION_NAMES

owner, data = await rpc.get_account_data(mint)
info = parse_mint(owner, data)

info.mint_authority  # None once revoked
info.freeze_authority  # None once revoked
for kind in info.extensions:
    print(EXTENSION_NAMES.get(kind, kind), DANGEROUS_EXTENSIONS.get(kind, ""))
```

### Heuristic risk check

```python
from pumpfun_toolkit import SecurityInputs, assess

result = assess(SecurityInputs(mint=mint, mint_info=info, curve=curve, token=..., holders=...))
result.verdict  # "blocked", "risky" or "passed"
result.score  # 0..100
result.findings  # list of Finding(code, severity, message, penalty)
result.missing  # information that was not available (blocks the verdict)
```

`TokenFacts` and `HolderFacts` describe trading activity you observed yourself,
for example by decoding `TradeEvent`s since the token's creation. The rules,
penalties and thresholds are documented assumptions and **have not been validated
against market data**. Missing information always blocks.

Runnable versions of these snippets live in [`examples/`](https://github.com/abidihassanreza12-svg/pumpfun-toolkit/tree/main/examples).

## API overview

| Module | Main objects | Purpose |
|---|---|---|
| `pumpfun_toolkit.events` | `decode_logs`, `decode_event`, `extract_program_data`, `CreateEvent`, `TradeEvent`, `CompleteEvent` | Event decoding from log lines |
| `pumpfun_toolkit.curve` | `decode_bonding_curve`, `bonding_curve_address`, `CurveState`, `BondingCurveAccount` | Curve account and constant-product math |
| `pumpfun_toolkit.mint` | `parse_mint`, `MintInfo`, `EXTENSION_NAMES`, `DANGEROUS_EXTENSIONS` | SPL Token / Token-2022 mint parsing |
| `pumpfun_toolkit.risk` | `assess`, `SecurityInputs`, `TokenFacts`, `HolderFacts`, `Assessment`, `Finding` | Heuristic risk rules (pure function) |
| `pumpfun_toolkit.rpc` | `SolanaRpcClient`, `READ_ONLY_METHODS` | Read-only async JSON-RPC client |
| `pumpfun_toolkit.redact` | `redact_url` | Mask API keys in endpoint URLs |
| `pumpfun_toolkit.fees` | `estimate_fee`, `typical_priority_price`, `lamports_to_sol`, `sol_to_lamports`, `lamports_to_fiat` | Fee arithmetic and unit conversion |
| `pumpfun_toolkit.borsh` | `BorshReader` | Bounds-checked Borsh reader |
| `pumpfun_toolkit.text` | `clean_text` | Strip control characters from untrusted token names |
| `pumpfun_toolkit.errors` | `PumpfunToolkitError`, `DecodeError`, `MintDecodeError`, `SolanaRpcError`, `MethodNotAllowedError`, `InvalidRpcUrlError` | Exception hierarchy |

All amounts are integers in base units (lamports, raw token units); derived values
are `decimal.Decimal`. All data classes are frozen. The full reference with every
function signature is in [docs/api.md](https://github.com/abidihassanreza12-svg/pumpfun-toolkit/blob/main/docs/api.md).

## Design notes

**Forged events.** Any Solana program can write a `Program data:` line. If a
decoder accepts every such line, another program in the same transaction can fake
a Pump.fun `CreateEvent`. `extract_program_data` follows the
`invoke [n]` / `success` / `failed` lines of the runtime and only returns data
written while the Pump.fun program itself is executing.

**Forward compatibility.** Pump.fun appends fields to its events and accounts. The
decoders read the fields they need and ignore trailing bytes, so newer layouts keep
decoding. Older, shorter layouts are recognised as well (for example trade events
without a quote mint, which means SOL).

**Untrusted input.** Strings are length-limited (2 KiB), booleans must be 0 or 1,
vectors have plausibility bounds, and every read is bounds-checked. Malformed data
raises `DecodeError` instead of returning partial results. Token names and symbols
are chosen by token creators; pass them through `clean_text` before printing them
to a terminal or log.

**Read-only RPC client.** Methods that change chain state (`sendTransaction`,
`requestAirdrop`, …) are rejected before any request is made.

## API keys and logging

RPC providers put API keys into the endpoint URL: into the query
(`https://mainnet.helius-rpc.com/?api-key=…`), into the path
(`…/v2/<key>`) or into the user info (`https://user:token@host`).
`SolanaRpcClient` protects such URLs as follows:

| Where | What you see |
|---|---|
| `SolanaRpcError` messages and `details`, exception chains, tracebacks | no URL at all |
| `repr(rpc)`, `rpc.endpoint` | the redacted form, e.g. `https://mainnet.helius-rpc.com/***` |
| log lines of `pumpfun_toolkit` | no URL at all |
| request log of `httpx` (`HTTP Request: POST …`, level INFO) | the redacted form |
| error messages returned by the node | URL and key masked if the node echoes them |
| an invalid URL | `InvalidRpcUrlError`, which does not repeat the URL |

How this works depends on who creates the HTTP client:

- **No `http` argument (recommended).** The client creates its own
  `httpx.AsyncClient`, and that client only ever sees the redacted URL. A private
  transport puts the real URL in at the last step, just before the request goes
  to the network. Your logging configuration is not touched. `user:password@` in
  the URL is sent as a Basic auth header. This HTTP client does not read proxy
  environment variables (`HTTPS_PROXY`, …); pass your own client if you need a
  proxy.
- **Your own `httpx.AsyncClient`.** Your client has to receive the real URL, so
  `httpx` would log it. The RPC client therefore adds one filter to the `httpx`
  logger. It only rewrites records that contain a URL or key registered by a
  `SolanaRpcClient` and leaves all other records, levels and handlers as they
  are. Your own event hooks, transports and middleware still see the real URL.

Use `rpc.endpoint` or `pumpfun_toolkit.redact_url(url)` when you want to log
which endpoint is in use; never log the URL itself.

Recommended logging settings for applications:

```python
import logging

logging.basicConfig(level=logging.INFO)
# Request logs are noisy and rarely needed in production. The key is masked
# either way; this only reduces volume.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
```

Limits: the host name is shown, so an endpoint whose host name itself is secret
is not masked. Error trackers that record the local variables of stack frames
(for example Sentry with `include_local_variables`) can still capture the URL
from inside the transport; turn that off or scrub it there. Keep the key in an
environment variable or a secret store, not in source code.

## Development

```bash
python -m venv .venv
python -m pip install -e ".[dev]"
python -m pytest                 # tests, no network access
python -m pytest --cov           # with coverage
python -m ruff check .
python -m ruff format --check .
```

The tests run entirely offline: RPC calls go to an in-process fake node or to a
small HTTP server on `127.0.0.1` started by the tests, and the decoder is also
checked against real mainnet log captures stored in
`tests/fixtures/pump_logs.json`.

See [CONTRIBUTING.md](https://github.com/abidihassanreza12-svg/pumpfun-toolkit/blob/main/CONTRIBUTING.md) for guidelines and
[SECURITY.md](https://github.com/abidihassanreza12-svg/pumpfun-toolkit/blob/main/SECURITY.md) for reporting vulnerabilities.

## License

[MIT](https://github.com/abidihassanreza12-svg/pumpfun-toolkit/blob/main/LICENSE).

The Pump.fun IDL is not redistributed in this repository; the decoders are an
independent implementation of the published layout. "Pump.fun" is used only to
describe compatibility.
