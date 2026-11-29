# Security policy

## Supported versions

Only the latest released version receives security fixes while the project is in
alpha (`0.x`).

## Reporting a vulnerability

Please **do not** open a public issue for security problems. Use GitHub's
[private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
("Report a vulnerability" on the repository's Security tab, or directly:
<https://github.com/abidihassanreza12-svg/pumpfun-toolkit/security/advisories/new>).

Please include a description of the issue and its impact, steps or input to
reproduce it, and the affected version. You can expect an acknowledgement within
seven days. Fixes are released as soon as practical, and reporters are credited
unless they prefer otherwise.

## Scope

In scope, for example:

- decoding errors that let a third-party program forge Pump.fun events,
- crashes, hangs or excessive memory use on malformed input,
- an RPC endpoint URL (which may contain an API key) leaking into errors, logs or
  `repr` output,
- any path by which the library could send a state-changing RPC request.

Out of scope:

- the accuracy of the heuristic risk check (`pumpfun_toolkit.risk`): its rules are
  documented assumptions, not guarantees;
- vulnerabilities in Pump.fun itself, in Solana, or in RPC providers. Report those
  to the respective project.

## Design choices relevant to security

- The library never signs or sends transactions and never handles private keys.
- `SolanaRpcClient` rejects every method that is not on a read-only allowlist
  before any request is made.
- All decoders are bounds-checked and raise exceptions instead of returning
  partial data.

## How API keys in RPC URLs are protected

The full description is in the README section
[API keys and logging](README.md#api-keys-and-logging). In short:

- Errors raised by the library (`SolanaRpcError`, `InvalidRpcUrlError`) never
  contain the URL, and they are raised without exception chaining where an
  underlying `httpx` or JSON error could quote it.
- `repr(rpc)` and `rpc.endpoint` show only scheme, host and port
  (`https://host/***`).
- With the client's own HTTP client, `httpx` only ever sees the redacted URL; the
  real one is inserted by a private transport just before the request goes to the
  network. No logging configuration is changed.
- With an `httpx.AsyncClient` passed in by the caller, one filter on the `httpx`
  logger masks the URLs and keys registered by `SolanaRpcClient`. It rewrites no
  other record and changes no level or handler.
- Error messages returned by the node are masked in case they echo the URL.

Recommended settings: set the `httpx` and `httpcore` loggers to `WARNING` in
production, log `rpc.endpoint` or `redact_url(url)` instead of the URL, and keep
the key in an environment variable or secret store.

Known limits:

- The host name is not masked.
- Your own `httpx` event hooks, transports or middleware see the real URL.
- Tools that capture local variables of stack frames (error trackers, debuggers,
  "rich" tracebacks with locals) can capture the URL from inside the transport.
