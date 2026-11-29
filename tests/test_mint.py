"""Mint account parsing for SPL Token and Token-2022."""

import struct

import pytest
from solders.pubkey import Pubkey

from pumpfun_toolkit.constants import TOKEN_2022_PROGRAM_ID, TOKEN_PROGRAM_ID
from pumpfun_toolkit.errors import MintDecodeError
from pumpfun_toolkit.mint import MintInfo, parse_mint
from tests.helpers import TOTAL_SUPPLY, new_address


def mint_account(
    *,
    mint_authority: str | None = None,
    freeze_authority: str | None = None,
    supply: int = TOTAL_SUPPLY,
    extensions: list[tuple[int, bytes]] | None = None,
    program: str = TOKEN_2022_PROGRAM_ID,
    account_type: int = 1,
    initialized: bool = True,
) -> tuple[str, bytes]:
    def optional(key: str | None) -> bytes:
        if key is None:
            return struct.pack("<I", 0) + bytes(32)
        return struct.pack("<I", 1) + bytes(Pubkey.from_string(key))

    base = (
        optional(mint_authority)
        + struct.pack("<Q", supply)
        + bytes([6, initialized])
        + optional(freeze_authority)
    )
    assert len(base) == 82
    if extensions is None:
        return program, base
    tlv = b"".join(struct.pack("<HH", kind, len(value)) + value for kind, value in extensions)
    return program, base + bytes(165 - 82) + bytes([account_type]) + tlv + bytes(8)


METADATA = [(18, bytes(64)), (19, b"name-symbol-uri")]


def test_plain_spl_mint() -> None:
    info = parse_mint(*mint_account(program=TOKEN_PROGRAM_ID))
    assert info == MintInfo(TOKEN_PROGRAM_ID, None, None, TOTAL_SUPPLY, 6, [])
    assert not info.is_token_2022


def test_mint_with_authorities() -> None:
    minter, freezer = new_address(), new_address()
    info = parse_mint(*mint_account(mint_authority=minter, freeze_authority=freezer, supply=7))
    assert (info.mint_authority, info.freeze_authority, info.supply) == (minter, freezer, 7)


def test_token_2022_extensions_are_listed_in_order() -> None:
    info = parse_mint(*mint_account(extensions=[*METADATA, (14, bytes(64)), (12, bytes(32))]))
    assert info.extensions == [18, 19, 14, 12]
    assert info.is_token_2022
    assert parse_mint(*mint_account(extensions=[])).extensions == []


@pytest.mark.parametrize(
    ("account", "reason"),
    [
        ((new_address(), bytes(82)), "not owned by a token program"),
        ((TOKEN_PROGRAM_ID, bytes(40)), "too short"),
        (mint_account(initialized=False), "not initialized"),
        (mint_account(extensions=METADATA, account_type=2), "not a mint"),
        ((TOKEN_PROGRAM_ID, mint_account()[1] + bytes(10)), "unexpected length"),
    ],
)
def test_unreadable_mints(account: tuple[str, bytes], reason: str) -> None:
    with pytest.raises(MintDecodeError, match=reason):
        parse_mint(*account)


def test_truncated_extension_and_bad_option_tag() -> None:
    program, data = mint_account(extensions=METADATA)
    broken = data[:170] + struct.pack("<HH", 14, 500)  # length extends beyond the account
    with pytest.raises(MintDecodeError, match="extends beyond"):
        parse_mint(program, broken)
    with pytest.raises(MintDecodeError, match="option tag"):
        parse_mint(program, struct.pack("<I", 7) + data[4:])
