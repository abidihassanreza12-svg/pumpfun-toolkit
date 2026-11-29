# Layout sources and provenance

## Pump.fun program

- Program ID: `6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P`
- Source of every field layout and discriminator: the official IDL
  [`idl/pump.json`](https://github.com/pump-fun/pump-public-docs/blob/main/idl/pump.json)
  in the public repository `pump-fun/pump-public-docs`.
- Last checked against commit
  [`e244b35ba70864c029411e81ed1bbd4dee4d2926`](https://github.com/pump-fun/pump-public-docs/commit/e244b35ba70864c029411e81ed1bbd4dee4d2926)
  (2026-11-27).

The IDL file itself is **not** included in this repository. The
`pump-fun/pump-public-docs` repository carries no license file (checked
2026-11-29), so this project does not redistribute it. The decoders are an
independent implementation that reads the documented byte layout; event
discriminators are computed from the event names (`sha256("event:<Name>")[:8]`).

### What the decoders read

| Item | Fields read | Tolerates |
|---|---|---|
| `CreateEvent` | `name` … `virtual_quote_reserves` (17 fields) | trailing fields (`creator_fee_bps`, `is_holder_reward`, `depth`, …) |
| `TradeEvent` | `mint` … `creator`, then the tail up to `quote_mint` | older events that end after `creator` (quote = SOL); trailing fields (`quote_amount` … `block0_fee`) |
| `CompleteEvent` | `user`, `mint`, `bonding_curve`, `timestamp` | trailing fields |
| `BondingCurve` account | reserves, `token_total_supply`, `complete`, `creator`, `is_mayhem_mode`, `is_cashback_coin`, `quote_mint` | older accounts without the last three fields; trailing fields (`creator_fee_bps` … `tax_exempt_creator`) |

### Changes since the previous check

Between commit `639b87fb45c3` (2026-10-13) and `e244b35` (2026-11-27) the IDL only
**appended** fields:

- `TradeEvent`: `quote_transfer_fee` (u64), `block0_fee` (u64)
- `BondingCurve`: `created_at_slot` (u64), `tax_exempt_creator` (pubkey)

Discriminators, the program ID and all fields read by this library are unchanged.
Tests in `tests/test_events.py` and `tests/test_curve.py` cover the appended
layouts.

### Re-checking after a program upgrade

1. Download the new `idl/pump.json` and note its commit.
2. Compare the field lists of `CreateEvent`, `TradeEvent`, `CompleteEvent`,
   `Shareholder` and `BondingCurve`, and the event/account discriminators.
3. If only fields were appended, update `IDL_COMMIT` and this document.
   If fields were inserted, reordered or retyped, update the decoders and add a
   test with the new layout, ideally with a real captured log.

## SPL Token and Token-2022

The mint layout (82-byte base, account type at byte 165, TLV extensions from byte
166) and the `ExtensionType` numbers follow the official sources in
[`solana-program/token`](https://github.com/solana-program/token) and
[`solana-program/token-2022`](https://github.com/solana-program/token-2022)
(`interface/src/extension/mod.rs`). Only numbers and the byte layout are used; no
code is copied.

## Solana JSON-RPC

Method names and parameters follow the public documentation at
<https://solana.com/developers/docs/rpc>.

## Test fixture

`tests/fixtures/pump_logs.json` contains three transaction logs captured via
`logsSubscribe` from Solana mainnet on 2026-11-14. They are public blockchain data.
