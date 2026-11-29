"""Inspect a Pump.fun token's mint and bonding curve.

Usage::

    python examples/inspect_token.py <mint address>

Reads two accounts (the mint and its bonding curve) and prints the curve price,
the mint's authorities and any Token-2022 extensions that may be dangerous.
This is a technical inspection, not investment advice.

The RPC endpoint is read from the ``SOLANA_RPC_URL`` environment variable and
defaults to the public mainnet endpoint.
"""

import asyncio
import os
import sys

from pumpfun_toolkit import (
    DecodeError,
    MintDecodeError,
    SolanaRpcClient,
    bonding_curve_address,
    decode_bonding_curve,
    parse_mint,
)
from pumpfun_toolkit.fees import lamports_to_sol
from pumpfun_toolkit.mint import DANGEROUS_EXTENSIONS, EXTENSION_NAMES, HARMLESS_EXTENSIONS

DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"


async def inspect_token(rpc: SolanaRpcClient, mint: str) -> list[str]:
    """Return a short report about the token as a list of lines."""
    lines = [f"Mint: {mint}"]

    account = await rpc.get_account_data(mint)
    if account is None:
        lines.append("Mint account not found.")
    else:
        try:
            info = parse_mint(*account)
        except MintDecodeError as exc:
            lines.append(f"Mint account unreadable: {exc}")
        else:
            program = "Token-2022" if info.is_token_2022 else "SPL Token"
            lines.append(f"Program: {program}, decimals: {info.decimals}, supply: {info.supply}")
            lines.append(f"Mint authority: {info.mint_authority or 'none (revoked)'}")
            lines.append(f"Freeze authority: {info.freeze_authority or 'none (revoked)'}")
            for kind in info.extensions:
                if kind in HARMLESS_EXTENSIONS:
                    continue
                name = EXTENSION_NAMES.get(kind, f"unknown extension {kind}")
                reason = DANGEROUS_EXTENSIONS.get(kind, "effect unknown")
                lines.append(f"WARNING  {name}: {reason}")

    curve_account = await rpc.get_account_data(bonding_curve_address(mint))
    if curve_account is None:
        lines.append("Bonding curve not found (not a Pump.fun token?).")
        return lines
    try:
        curve = decode_bonding_curve(curve_account[1])
    except DecodeError as exc:
        lines.append(f"Bonding curve unreadable: {exc}")
        return lines
    state = curve.state
    lines.append(f"Creator: {curve.creator}")
    lines.append(f"Curve complete: {state.complete}")
    if state.price_sol is not None:
        lines.append(f"Curve price: {state.price_sol:.12f} SOL per token")
    lines.append(f"Real SOL in curve: {lamports_to_sol(state.liquidity_lamports)} SOL")
    return lines


async def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    url = os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC_URL)
    async with SolanaRpcClient(url) as rpc:
        for line in await inspect_token(rpc, sys.argv[1]):
            print(line)


if __name__ == "__main__":
    asyncio.run(main())
