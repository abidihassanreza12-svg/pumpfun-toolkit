"""Decode the Pump.fun events of one transaction.

Usage::

    python examples/decode_transaction.py <signature>

The RPC endpoint is read from the ``SOLANA_RPC_URL`` environment variable and
defaults to the public mainnet endpoint, which is heavily rate limited. Use your
own provider for anything beyond a quick try.
"""

import asyncio
import os
import sys

from pumpfun_toolkit import CreateEvent, SolanaRpcClient, TradeEvent, decode_logs
from pumpfun_toolkit.fees import lamports_to_sol
from pumpfun_toolkit.text import clean_text

DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"


async def describe_transaction(rpc: SolanaRpcClient, signature: str) -> list[str]:
    """Return one human-readable line per Pump.fun event in the transaction."""
    logs = await rpc.get_transaction_logs(signature)
    if logs is None:
        return ["Transaction not found or failed."]
    events, failures = decode_logs(logs)
    lines = []
    for event in events:
        if isinstance(event, CreateEvent):
            name = clean_text(event.name, 64)
            symbol = clean_text(event.symbol, 16)
            lines.append(f"CREATE  {name} ({symbol})  mint={event.mint}")
        elif isinstance(event, TradeEvent):
            side = "BUY " if event.is_buy else "SELL"
            sol = lamports_to_sol(event.sol_amount)
            lines.append(f"{side}    {sol} SOL  mint={event.mint}  user={event.user}")
        else:
            lines.append(f"COMPLETE  mint={event.mint}")
    if failures:
        lines.append(f"{failures} Pump.fun payload(s) could not be decoded.")
    return lines or ["No Pump.fun events in this transaction."]


async def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    url = os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC_URL)
    async with SolanaRpcClient(url) as rpc:
        for line in await describe_transaction(rpc, sys.argv[1]):
            print(line)


if __name__ == "__main__":
    asyncio.run(main())
