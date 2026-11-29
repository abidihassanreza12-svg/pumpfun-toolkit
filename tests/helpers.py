"""Builds Pump.fun events and accounts following the layout of the official IDL."""

import base64
import json
import struct
from pathlib import Path
from typing import Any

from solders.keypair import Keypair
from solders.pubkey import Pubkey

from pumpfun_toolkit.constants import DEFAULT_PUBKEY, PUMP_PROGRAM_ID, TOKEN_2022_PROGRAM_ID
from pumpfun_toolkit.curve import BONDING_CURVE_DISCRIMINATOR, bonding_curve_address
from pumpfun_toolkit.events import COMPLETE_EVENT, CREATE_EVENT, TRADE_EVENT

TOKEN_2022 = TOKEN_2022_PROGRAM_ID
INITIAL_VIRTUAL_TOKENS = 1_073_000_000_000_000
INITIAL_VIRTUAL_SOL = 30_000_000_000
INITIAL_REAL_TOKENS = 793_100_000_000_000
TOTAL_SUPPLY = 1_000_000_000_000_000

REAL_LOGS: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures" / "pump_logs.json").read_text(encoding="utf-8")
)


def new_address() -> str:
    """A fresh random public key. Only the address is used; no key material is kept."""
    return str(Keypair().pubkey())


def _key(address: str) -> bytes:
    return bytes(Pubkey.from_string(address))


def _string(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("<I", len(raw)) + raw


def _u64(*values: int) -> bytes:
    return b"".join(struct.pack("<Q", v) for v in values)


def create_event(
    mint: str,
    creator: str,
    *,
    name: str = "Testcoin",
    symbol: str = "TEST",
    uri: str = "https://example.test/meta.json",
    timestamp: int = 1_000,
    quote_mint: str = DEFAULT_PUBKEY,
    mayhem: bool = False,
) -> bytes:
    return (
        CREATE_EVENT
        + _string(name)
        + _string(symbol)
        + _string(uri)
        + _key(mint)
        + _key(bonding_curve_address(mint))
        + _key(creator)  # user
        + _key(creator)
        + struct.pack("<q", timestamp)
        + _u64(INITIAL_VIRTUAL_TOKENS, INITIAL_VIRTUAL_SOL, INITIAL_REAL_TOKENS, TOTAL_SUPPLY)
        + _key(TOKEN_2022)
        + bytes([mayhem, False])
        + _key(quote_mint)
        + _u64(INITIAL_VIRTUAL_SOL, 0)  # virtual_quote_reserves, creator_fee_bps
        + bytes([False, 0])  # is_holder_reward, depth
    )


def trade_event(
    mint: str,
    user: str,
    *,
    lamports: int,
    is_buy: bool = True,
    timestamp: int = 1_010,
    reserves: tuple[int, int, int, int] | None = None,
    creator: str | None = None,
    quote_mint: str | None = DEFAULT_PUBKEY,
    token_amount: int = 1_000_000,
) -> bytes:
    """``reserves``: virtual_sol, virtual_token, real_sol, real_token after the trade.

    ``quote_mint=None`` builds the old, shorter layout that ends after ``creator``.
    """
    virtual_sol, virtual_token, real_sol, real_token = reserves or (
        INITIAL_VIRTUAL_SOL + lamports,
        INITIAL_VIRTUAL_TOKENS - token_amount,
        lamports,
        INITIAL_REAL_TOKENS - token_amount,
    )
    head = (
        TRADE_EVENT
        + _key(mint)
        + _u64(lamports, token_amount)
        + bytes([is_buy])
        + _key(user)
        + struct.pack("<q", timestamp)
        + _u64(virtual_sol, virtual_token, real_sol, real_token)
        + _key(new_address())  # fee_recipient
        + _u64(95, lamports // 100)
        + _key(creator or new_address())
    )
    if quote_mint is None:
        return head
    return (
        head
        + _u64(30, 0)  # creator_fee_basis_points, creator_fee
        + bytes([True])  # track_volume
        + _u64(0, 0, 0)  # unclaimed, claimed, current_sol_volume
        + struct.pack("<q", timestamp)
        + _string("buy" if is_buy else "sell")
        + bytes([False])  # mayhem_mode
        + _u64(0, 0, 0, 0)  # cashback and buyback
        + struct.pack("<I", 1)  # one shareholder
        + _key(new_address())
        + struct.pack("<H", 10_000)
        + _key(quote_mint)
        + _u64(lamports, virtual_sol, real_sol)
        + _u64(0, 0, 0)  # holder_rewards_bps, holder_rewards, creator_fee_unclaimed
    )


def complete_event(mint: str, timestamp: int = 2_000) -> bytes:
    return (
        COMPLETE_EVENT
        + _key(new_address())
        + _key(mint)
        + _key(bonding_curve_address(mint))
        + struct.pack("<q", timestamp)
        + _key(DEFAULT_PUBKEY)
    )


def bonding_curve_account(
    *,
    virtual_token: int = INITIAL_VIRTUAL_TOKENS,
    virtual_sol: int = INITIAL_VIRTUAL_SOL,
    real_token: int = INITIAL_REAL_TOKENS,
    real_sol: int = 0,
    complete: bool = False,
    creator: str | None = None,
    quote_mint: str | None = DEFAULT_PUBKEY,
) -> bytes:
    head = (
        BONDING_CURVE_DISCRIMINATOR
        + _u64(virtual_token, virtual_sol, real_token, real_sol, TOTAL_SUPPLY)
        + bytes([complete])
        + _key(creator or new_address())
    )
    if quote_mint is None:
        return head
    return head + bytes([False, False]) + _key(quote_mint) + _u64(30) + bytes(40)


def data_line(event: bytes) -> str:
    return "Program data: " + base64.b64encode(event).decode()


def pump_logs(*events: bytes) -> list[str]:
    """Log of a transaction in which the Pump.fun program writes the given events."""
    return [
        f"Program {PUMP_PROGRAM_ID} invoke [1]",
        "Program log: Instruction: Buy",
        *[data_line(event) for event in events],
        f"Program {PUMP_PROGRAM_ID} consumed 30000 of 200000 compute units",
        f"Program {PUMP_PROGRAM_ID} success",
    ]
