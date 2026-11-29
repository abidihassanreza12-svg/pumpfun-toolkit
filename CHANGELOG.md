# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - unreleased

### Added

- Event decoding for `CreateEvent`, `TradeEvent` and `CompleteEvent`, with
  invocation-stack tracking against forged `Program data` lines.
- Bonding curve account decoding, PDA derivation and constant-product curve math.
- SPL Token and Token-2022 mint parsing, including extension detection.
- Heuristic token risk assessment (`pumpfun_toolkit.risk`).
- Read-only async Solana JSON-RPC client with retries and URL redaction.
- Fee arithmetic and unit conversion helpers.
- Layouts checked against Pump.fun IDL commit `e244b35` (2026-11-27).
