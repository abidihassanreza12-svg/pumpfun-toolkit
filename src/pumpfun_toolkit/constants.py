"""Program IDs, mints and unit constants.

Every field layout and discriminator in this package follows the official Pump.fun
IDL ``idl/pump.json`` in the public repository ``pump-fun/pump-public-docs``.
``IDL_COMMIT`` names the revision the layouts were last checked against. If Pump.fun
upgrades its program, ``events.py`` and ``curve.py`` must be re-checked against the
new IDL (see ``docs/idl-provenance.md``).
"""

PUMP_PROGRAM_ID = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
IDL_SOURCE = "https://github.com/pump-fun/pump-public-docs/blob/main/idl/pump.json"
IDL_COMMIT = "e244b35ba70864c029411e81ed1bbd4dee4d2926"

# SPL Token programs (https://github.com/solana-program/token and token-2022).
TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"  # noqa: S105 - public program ID
TOKEN_2022_PROGRAM_ID = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"  # noqa: S105 - public program ID

# Pump.fun tokens always use six decimals.
TOKEN_DECIMALS = 6

# SOL as the quote asset is encoded either as the all-zero key (older coins) or as
# Wrapped SOL.
DEFAULT_PUBKEY = "11111111111111111111111111111111"
WRAPPED_SOL_MINT = "So11111111111111111111111111111111111111112"
SOL_QUOTE_MINTS = frozenset({DEFAULT_PUBKEY, WRAPPED_SOL_MINT})

LAMPORTS_PER_SOL = 1_000_000_000
