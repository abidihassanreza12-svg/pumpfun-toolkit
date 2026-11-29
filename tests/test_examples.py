"""The examples run against the fake node, so they cannot silently rot."""

import importlib.util
import struct
from pathlib import Path
from types import ModuleType

from solders.pubkey import Pubkey

from pumpfun_toolkit.constants import PUMP_PROGRAM_ID, TOKEN_2022_PROGRAM_ID
from pumpfun_toolkit.curve import bonding_curve_address
from pumpfun_toolkit.rpc import SolanaRpcClient
from tests.fakes import FakeChain
from tests.helpers import (
    REAL_LOGS,
    TOTAL_SUPPLY,
    bonding_curve_account,
    create_event,
    new_address,
    pump_logs,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_decode_transaction_example(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    example = load("decode_transaction")
    chain.transactions["real"] = REAL_LOGS["create_with_first_buy"]["logs"]
    chain.transactions["evil"] = pump_logs(
        create_event(new_address(), new_address(), name="Evil\x1b[2J\x00Name")
    )
    lines = await example.describe_transaction(rpc, "real")
    assert lines[0].startswith("CREATE  cow Snoopy (snoopy)")
    assert lines[1].startswith("BUY     0.234695646 SOL")
    evil = await example.describe_transaction(rpc, "evil")
    assert "\x1b" not in evil[0] and "\x00" not in evil[0]
    assert await example.describe_transaction(rpc, "missing") == [
        "Transaction not found or failed."
    ]


async def test_inspect_token_example(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    example = load("inspect_token")
    mint, freezer = new_address(), new_address()
    base = (
        struct.pack("<I", 0)
        + bytes(32)
        + struct.pack("<Q", TOTAL_SUPPLY)
        + bytes([6, 1])
        + struct.pack("<I", 1)
        + bytes(Pubkey.from_string(freezer))
    )
    tlv = struct.pack("<HH", 14, 64) + bytes(64)  # TransferHook
    chain.accounts[mint] = (TOKEN_2022_PROGRAM_ID, base + bytes(83) + bytes([1]) + tlv)
    chain.accounts[bonding_curve_address(mint)] = (
        PUMP_PROGRAM_ID,
        bonding_curve_account(real_sol=2_000_000_000),
    )
    lines = await example.inspect_token(rpc, mint)
    text = "\n".join(lines)
    assert f"Freeze authority: {freezer}" in text
    assert "WARNING  TransferHook" in text
    assert "Real SOL in curve: 2 SOL" in text

    unknown = await example.inspect_token(rpc, new_address())
    assert "Mint account not found." in unknown
    assert "Bonding curve not found (not a Pump.fun token?)." in unknown
