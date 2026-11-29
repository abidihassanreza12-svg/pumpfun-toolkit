# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.1] - 2026-11-29

First release on PyPI. The library code is unchanged from 0.1.0.

### Added

- Release workflow that builds the package once and publishes it to TestPyPI and
  PyPI with Trusted Publishing (OIDC), without a stored API token.

### Changed

- README links are absolute, so they also work on the PyPI project page.
- Installation instructions now use `pip install pumpfun-toolkit`.

## [0.1.0] - 2026-11-29

### Added

- Event decoding for `CreateEvent`, `TradeEvent` and `CompleteEvent`, with
  invocation-stack tracking against forged `Program data` lines.
- Bonding curve account decoding, PDA derivation and constant-product curve math.
- SPL Token and Token-2022 mint parsing, including extension detection.
- Heuristic token risk assessment (`pumpfun_toolkit.risk`).
- Read-only async Solana JSON-RPC client with retries and URL redaction.
- API keys in RPC URLs are kept out of the request log of `httpx`: the client's own
  HTTP client only sees the redacted URL, and a caller's HTTP client gets a narrow
  log filter (`pumpfun_toolkit.redact`, `redact_url`, `SolanaRpcClient.endpoint`).
- `InvalidRpcUrlError` for endpoints that are not absolute http(s) URLs;
  `user:password@` in the URL is sent as a Basic auth header.
- Fee arithmetic and unit conversion helpers.
- Layouts checked against Pump.fun IDL commit `e244b35` (2026-11-27).

[Unreleased]: https://github.com/abidihassanreza12-svg/pumpfun-toolkit/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/abidihassanreza12-svg/pumpfun-toolkit/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/abidihassanreza12-svg/pumpfun-toolkit/releases/tag/v0.1.0
