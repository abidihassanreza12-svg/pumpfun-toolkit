## What and why

## Checklist

- [ ] Tests added or updated; `python -m pytest --cov` passes with 100 % coverage
- [ ] `python -m ruff check .` and `python -m ruff format --check .` pass
- [ ] Layout changes cite the IDL commit and update `IDL_COMMIT` / `docs/idl-provenance.md`
- [ ] `CHANGELOG.md` updated
- [ ] No secrets, keys or RPC URLs with API keys in code, tests or logs
- [ ] The library stays read-only (no signing, no sending)
