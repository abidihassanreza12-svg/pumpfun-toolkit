"""Parse a mint account (SPL Token and Token-2022), including its extensions.

Layout according to ``solana-program/token`` and ``solana-program/token-2022``:

- The first 82 bytes are identical in both programs: mint authority, supply,
  decimals, initialized flag, freeze authority.
- Token-2022 pads with zeros up to byte 165, stores the account type at byte 165
  (1 = mint) and from byte 166 the extensions as a sequence of type (u16),
  length (u16) and value.

Extensions can make a token unsellable or give the issuer access to other
people's balances. Hence the rule: anything not explicitly known to be harmless
is reported.
"""

import struct
from dataclasses import dataclass, field

from solders.pubkey import Pubkey

from pumpfun_toolkit.constants import TOKEN_2022_PROGRAM_ID, TOKEN_PROGRAM_ID
from pumpfun_toolkit.errors import MintDecodeError

MINT_BASE_LENGTH = 82
_ACCOUNT_TYPE_OFFSET = 165
_ACCOUNT_TYPE_MINT = 1

# Numbers from ``ExtensionType`` in token-2022 (interface/src/extension/mod.rs).
EXTENSION_NAMES = {
    1: "TransferFeeConfig",
    3: "MintCloseAuthority",
    4: "ConfidentialTransferMint",
    6: "DefaultAccountState",
    9: "NonTransferable",
    10: "InterestBearingConfig",
    12: "PermanentDelegate",
    14: "TransferHook",
    16: "ConfidentialTransferFeeConfig",
    18: "MetadataPointer",
    19: "TokenMetadata",
    20: "GroupPointer",
    21: "TokenGroup",
    22: "GroupMemberPointer",
    23: "TokenGroupMember",
    24: "ConfidentialMintBurn",
    25: "ScaledUiAmount",
    26: "Pausable",
    28: "PermissionedBurn",
}

# Metadata only: they do not change who may move or freeze tokens.
HARMLESS_EXTENSIONS = frozenset({18, 19})

# Can block selling, seize balances, divert fees or change the supply.
DANGEROUS_EXTENSIONS = {
    1: "The issuer can withhold a fee on every transfer.",
    3: "The issuer can close the mint account.",
    4: "Confidential transfers: balances cannot be audited.",
    6: "New accounts can be created frozen; selling may be impossible.",
    9: "The token cannot be transferred.",
    10: "Displayed balances change through an interest rate.",
    12: "A permanent delegate can move tokens out of any account.",
    14: "Every transfer calls a third-party program that can reject it.",
    16: "Confidential fees: withheld amounts cannot be audited.",
    24: "Tokens can be minted and burned invisibly.",
    25: "The issuer can scale displayed balances.",
    26: "The issuer can pause all transfers.",
    28: "Burning requires the issuer's approval.",
}


@dataclass(frozen=True)
class MintInfo:
    """The security-relevant fields of a mint account."""

    program: str
    mint_authority: str | None
    freeze_authority: str | None
    supply: int
    decimals: int
    extensions: list[int] = field(default_factory=list)

    @property
    def is_token_2022(self) -> bool:
        return self.program == TOKEN_2022_PROGRAM_ID


def _optional_key(data: bytes, offset: int) -> str | None:
    tag = struct.unpack_from("<I", data, offset)[0]
    if tag == 0:
        return None
    if tag != 1:
        raise MintDecodeError("invalid option tag for an authority")
    return str(Pubkey.from_bytes(data[offset + 4 : offset + 36]))


def parse_mint(owner_program: str, data: bytes) -> MintInfo:
    """Decode the raw data of a mint account.

    ``owner_program`` is the account owner as returned by ``getAccountInfo``.
    Raises :class:`~pumpfun_toolkit.errors.MintDecodeError` for anything that is
    not an initialized mint of one of the two token programs.
    """
    if owner_program not in (TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID):
        raise MintDecodeError("account is not owned by a token program")
    if len(data) < MINT_BASE_LENGTH:
        raise MintDecodeError("account is too short for a mint")
    if data[45] != 1:
        raise MintDecodeError("mint is not initialized")

    extensions: list[int] = []
    if owner_program == TOKEN_2022_PROGRAM_ID and len(data) > _ACCOUNT_TYPE_OFFSET:
        if data[_ACCOUNT_TYPE_OFFSET] != _ACCOUNT_TYPE_MINT:
            raise MintDecodeError("account is not a mint")
        offset = _ACCOUNT_TYPE_OFFSET + 1
        while offset + 4 <= len(data):
            kind, length = struct.unpack_from("<HH", data, offset)
            if kind == 0:  # Uninitialized: only padding from here on
                break
            if offset + 4 + length > len(data):
                raise MintDecodeError("an extension extends beyond the account")
            extensions.append(kind)
            offset += 4 + length
    elif owner_program == TOKEN_PROGRAM_ID and len(data) != MINT_BASE_LENGTH:
        raise MintDecodeError("unexpected length for an SPL mint")

    return MintInfo(
        program=owner_program,
        mint_authority=_optional_key(data, 0),
        freeze_authority=_optional_key(data, 46),
        supply=struct.unpack_from("<Q", data, 36)[0],
        decimals=data[44],
        extensions=extensions,
    )
