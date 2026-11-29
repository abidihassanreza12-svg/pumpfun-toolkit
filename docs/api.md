# API reference

Everything listed here is public API. Names starting with an underscore are
internal. The most common names are re-exported from the package root
(`from pumpfun_toolkit import decode_logs`).

Conventions: amounts are `int` in base units (lamports, raw token units); derived
values are `decimal.Decimal`; addresses are base58 `str`; data classes are frozen.

## `pumpfun_toolkit.events`

| Name | Description |
|---|---|
| `decode_logs(logs: list[str]) -> tuple[list[PumpEvent], int]` | Decode all Pump.fun events of one transaction log. Returns the events and the number of Pump.fun payloads that failed to decode. |
| `extract_program_data(logs: list[str], program_id: str = PUMP_PROGRAM_ID) -> list[bytes]` | Return the `Program data` payloads written by `program_id` itself, following the invocation stack. Invalid base64 is skipped. |
| `decode_event(data: bytes) -> PumpEvent \| None` | Decode one payload. Unknown event types return `None`; malformed known events raise `DecodeError`. |
| `event_discriminator(name: str) -> bytes` | `sha256("event:<name>")[:8]`. |
| `CREATE_EVENT`, `TRADE_EVENT`, `COMPLETE_EVENT` | The three discriminators. |
| `CreateEvent` | `name`, `symbol`, `uri`, `mint`, `bonding_curve`, `user`, `creator`, `timestamp`, `virtual_token_reserves`, `virtual_sol_reserves`, `real_token_reserves`, `token_total_supply`, `token_program`, `is_mayhem_mode`, `is_cashback_enabled`, `quote_mint`, `virtual_quote_reserves`; property `quote_is_sol`. |
| `TradeEvent` | `mint`, `sol_amount`, `token_amount`, `is_buy`, `user`, `timestamp`, `virtual_sol_reserves`, `virtual_token_reserves`, `real_sol_reserves`, `real_token_reserves`, `creator`, `quote_mint` (`None` for old events = SOL); property `quote_is_sol`. |
| `CompleteEvent` | `user`, `mint`, `bonding_curve`, `timestamp`. |
| `PumpEvent` | `CreateEvent \| TradeEvent \| CompleteEvent`. |

Token names, symbols and URIs are attacker-controlled. Use
`pumpfun_toolkit.text.clean_text` before printing them.

## `pumpfun_toolkit.curve`

| Name | Description |
|---|---|
| `bonding_curve_address(mint: str) -> str` | PDA of `["bonding-curve", mint]` under the Pump.fun program. Computed offline. |
| `decode_bonding_curve(data: bytes) -> BondingCurveAccount` | Decode raw account data. Raises `DecodeError` for other accounts or truncated data. |
| `BONDING_CURVE_DISCRIMINATOR` | Anchor account discriminator from the IDL. |
| `BondingCurveAccount` | `state: CurveState`, `creator`, `quote_mint` (`None` for old accounts), `is_cashback`; property `quote_is_sol`. |
| `CurveState` | `virtual_token_reserves`, `virtual_sol_reserves`, `real_token_reserves`, `real_sol_reserves`, `token_total_supply`, `complete`. |
| `CurveState.price_sol` | SOL per whole token, or `None` if virtual token reserves are zero. |
| `CurveState.market_cap_sol` | `price_sol × token_total_supply`, or `None`. |
| `CurveState.liquidity_lamports` | Real SOL in the curve. |
| `CurveState.progress(initial_real_token_reserves)` | Share of curve tokens sold, clamped to 0…1; `None` if the argument is not positive. |
| `CurveState.tokens_out_for_sol(lamports_in)` | Tokens for a buy, fees excluded, capped by real reserves; 0 if complete. |
| `CurveState.sol_out_for_tokens(tokens_in)` | Lamports for a sell, fees excluded, capped by real reserves; 0 if complete. |
| `CurveState.price_impact(lamports_in)` | Average price paid divided by curve price minus 1, or `None`. |

## `pumpfun_toolkit.mint`

| Name | Description |
|---|---|
| `parse_mint(owner_program: str, data: bytes) -> MintInfo` | Parse an SPL Token or Token-2022 mint. Raises `MintDecodeError` for anything else, uninitialized mints, wrong lengths or overlong extensions. |
| `MintInfo` | `program`, `mint_authority`, `freeze_authority` (`None` when revoked), `supply`, `decimals`, `extensions` (Token-2022 extension type numbers in on-chain order); property `is_token_2022`. |
| `EXTENSION_NAMES` | Extension number → name. |
| `HARMLESS_EXTENSIONS` | Extensions that only carry metadata (`MetadataPointer`, `TokenMetadata`). |
| `DANGEROUS_EXTENSIONS` | Extension number → explanation of the risk. |
| `MINT_BASE_LENGTH` | 82. |

## `pumpfun_toolkit.risk`

| Name | Description |
|---|---|
| `assess(inputs: SecurityInputs) -> Assessment` | Pure function; see the module docstring for the rules and caveats. |
| `SecurityInputs` | `mint`, `token: TokenFacts \| None`, `mint_info: MintInfo \| None`, `mint_error`, `curve: BondingCurveAccount \| None`, `curve_error`, `holders: HolderFacts \| None`, `creator_token_count`, `trade_lamports` (default 0.05 SOL). |
| `TokenFacts` | `mint`, `creator`, `quote_is_sol`, `is_mayhem_mode`, `creator_sold`, `token_total_supply`, `buy_volume_lamports`, `sell_volume_lamports`. |
| `HolderFacts` | `holders`, `top1_tokens`, `top10_tokens`, `creator_tokens`, `distinct_sellers`, `top_buyer_lamports`, `buyers_in_first_seconds`, `network_members`. |
| `Assessment` | `mint`, `score` (0…100), `verdict` (`"blocked"`, `"risky"`, `"passed"`), `findings`, `missing`; property `blocked`. |
| `Finding` | `code`, `severity` (`"critical"`, `"high"`, `"medium"`, `"low"`), `message`, `penalty`. |
| `PASS_THRESHOLD`, `MIN_DISTINCT_SELLERS` | 60 and 2. |

Finding codes: `MINT_AUTHORITY`, `FREEZE_AUTHORITY`, `TOKEN_EXTENSION`,
`SUPPLY_INFLATED`, `SUPPLY_BURNED`, `CREATOR_MISMATCH`, `NOT_SOL`, `CURVE_COMPLETE`,
`MAYHEM_MODE`, `CREATOR_SOLD`, `LOW_LIQUIDITY`, `PRICE_IMPACT`, `TOP_HOLDER`,
`TOP10_HOLDERS`, `CREATOR_SHARE`, `FEW_HOLDERS`, `VOLUME_CONCENTRATION`,
`SELL_PRESSURE`, `BUNDLED_LAUNCH`, `WALLET_NETWORK`, `SERIAL_CREATOR`.

## `pumpfun_toolkit.rpc`

`SolanaRpcClient(url, http=None, *, timeout_seconds=10.0, max_retries=2, backoff_seconds=0.3)`

Pass an `httpx.AsyncClient` to share a connection pool; otherwise the client
creates one and closes it in `aclose()` / `async with`. Timeouts, connection errors
and HTTP 429/500/502/503/504 are retried with exponential backoff; RPC errors are
not. All errors are `SolanaRpcError` with machine-readable `details`; the URL is
never included.

`url` must be an absolute `http://` or `https://` URL, otherwise
`InvalidRpcUrlError` is raised (without repeating the URL). `user:password@` in
the URL is sent as a Basic auth header. API keys in the URL are kept out of logs,
including the request log of `httpx`: the client's own HTTP client only sees the
redacted URL; for a client you pass in, a filter on the `httpx` logger masks it.
The client's own HTTP client ignores proxy environment variables. Details and
limits: README, section "API keys and logging".

| Member | Returns |
|---|---|
| `endpoint` (property) | The endpoint with secrets masked, safe to log: `https://host/***`, or the URL unchanged if it has no path, query or user info. `repr(rpc)` shows the same. |
| `call(method, params=None)` | The `result` field. Raises `MethodNotAllowedError` for methods outside `READ_ONLY_METHODS`. |
| `get_slot()` / `ping()` | Slot; slot and round-trip time in ms. |
| `get_balance(address)` | Lamports. |
| `get_account_data(address)` | `(owner, data)` or `None`. |
| `get_account_lamports(address)` | Lamports or `None`. |
| `get_signatures_for_address(address, limit=25)` | List of signature records, newest first (limit clamped to 1…1000). |
| `get_transaction(signature)` | Raw transaction dict or `None`. |
| `get_transaction_logs(signature)` | Log lines, or `None` if unknown or failed. |
| `get_token_balances(owner)` | `list[TokenBalance]` from both token programs, merged per mint. |
| `get_latest_blockhash()` / `get_blockhash_with_expiry()` | Blockhash; blockhash and last valid block height. |
| `get_block_height()` | Block height. |
| `get_signature_status(signature)` | `SignatureStatus` or `None`. |
| `get_fee_for_message(message_base64)` | Lamports or `None`. |
| `get_recent_prioritization_fees()` | Micro-lamports per compute unit for recent slots. |
| `simulate_transaction(transaction_base64)` | `SimulationResult(ok, error, logs, units_consumed)`; `sigVerify` off, `replaceRecentBlockhash` on. |

`TokenBalance(mint, amount, decimals)` has a `ui_amount` string property.

## `pumpfun_toolkit.redact`

| Name | Description |
|---|---|
| `redact_url(url: str \| httpx.URL) -> str` | Keep scheme, host and port, replace user info, path, query and fragment by `/***`. A URL without them is returned unchanged; anything that is not an absolute URL becomes `"<invalid URL>"`. Also exported from the package root. |
| `REDACTED`, `INVALID_URL` | `"***"` and `"<invalid URL>"`. |

The log filter used for caller-supplied HTTP clients is internal. It only rewrites
`httpx` log records that contain a URL, user name, password, path segment or query
value (8 characters or longer) of an endpoint registered by a `SolanaRpcClient`.

## `pumpfun_toolkit.fees`

| Name | Description |
|---|---|
| `estimate_fee(*, signatures=1, compute_unit_limit=200_000, compute_unit_price_micro_lamports=0) -> FeeEstimate` | Base fee plus priority fee (rounded up). |
| `FeeEstimate` | `base_fee_lamports`, `priority_fee_lamports`; property `total_lamports`. |
| `typical_priority_price(recent_fees) -> int` | Median, or 0 for an empty list. |
| `lamports_to_sol(lamports) -> Decimal` | Exact. |
| `sol_to_lamports(sol: Decimal) -> int` | Rounded half up. |
| `lamports_to_fiat(lamports, sol_price, places="0.01") -> Decimal` | Value at a given SOL price in any currency. |

## `pumpfun_toolkit.borsh`

`BorshReader(data, offset=0)` with `take(n)`, `u8()`, `bool()`, `u16()`, `u32()`,
`u64()`, `i64()`, `pubkey()`, `string()` and the property `remaining`. Every read
is bounds-checked; strings are limited to `MAX_STRING_BYTES` (2048).

## `pumpfun_toolkit.text`

`clean_text(value: str, max_length: int) -> str` removes non-printable characters,
strips whitespace and truncates.

## `pumpfun_toolkit.errors`

```
PumpfunToolkitError
├── DecodeError            (also a ValueError)
├── MintDecodeError        (also a ValueError)
├── SolanaRpcError         (.message, .details)
├── MethodNotAllowedError
└── InvalidRpcUrlError     (also a ValueError)
```

## `pumpfun_toolkit.constants`

`PUMP_PROGRAM_ID`, `IDL_SOURCE`, `IDL_COMMIT`, `TOKEN_PROGRAM_ID`,
`TOKEN_2022_PROGRAM_ID`, `TOKEN_DECIMALS` (6), `DEFAULT_PUBKEY`,
`WRAPPED_SOL_MINT`, `SOL_QUOTE_MINTS`, `LAMPORTS_PER_SOL`.
