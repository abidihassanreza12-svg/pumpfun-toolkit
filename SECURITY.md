# Security policy

## Supported versions

Only the latest released version receives security fixes while the project is in
alpha (`0.x`).

## Reporting a vulnerability

Please **do not** open a public issue for security problems. Use GitHub's
[private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
("Report a vulnerability" on the repository's Security tab).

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
