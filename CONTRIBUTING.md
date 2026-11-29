# Contributing

Thanks for your interest in improving pumpfun-toolkit. Bug reports, layout updates
after Pump.fun program upgrades, documentation fixes and new read-only features are
all welcome.

## Ground rules

- **Read-only by design.** This library does not sign, send or build transactions
  for submission, and it never touches private keys or seed phrases. Pull requests
  that add such functionality will not be accepted. `tests/test_package.py` enforces
  part of this.
- **Documented layouts only.** Every field layout must come from the official
  Pump.fun IDL (`pump-fun/pump-public-docs`) or the official SPL Token / Token-2022
  sources. Never guess a layout from observed bytes alone. Cite the IDL commit in the
  pull request and update `IDL_COMMIT` in `src/pumpfun_toolkit/constants.py` and
  `docs/idl-provenance.md` when you re-check against a newer IDL.
- **No network in tests.** Tests use the fake node in `tests/fakes.py`. Real data is
  welcome as fixtures, but only public on-chain data, and say where it came from.
- **No secrets.** Never commit API keys, RPC URLs with keys, keypairs or `.env`
  files. Use obviously fake values in tests.

## Development setup

```bash
git clone https://github.com/abidihassanreza12-svg/pumpfun-toolkit.git
cd pumpfun-toolkit
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Before you open a pull request

```bash
python -m pytest --cov           # all tests pass; keep coverage at 100 %
python -m ruff check .
python -m ruff format --check .
```

- Add tests for every behaviour change, including the failure paths.
- Keep public functions documented with docstrings.
- Add an entry to `CHANGELOG.md` under "Unreleased".
- Keep pull requests focused; one topic per pull request.

## Reporting bugs

Open an issue with the transaction signature or account address (public data), the
expected and the actual result, and the library version. For security problems,
follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

## License

By contributing you agree that your contributions are licensed under the
[MIT License](LICENSE).
