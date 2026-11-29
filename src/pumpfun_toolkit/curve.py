"""The Pump.fun bonding curve: decode the account and compute key figures.

The curve is a constant product of virtual reserves:
``virtual_sol * virtual_token = constant``. The price of one token is
``virtual_sol / virtual_token``. Real reserves are what actually sits in the curve;
once the real token reserves are sold out, the curve is complete and the coin
migrates to PumpSwap.

All arithmetic uses integers and :class:`~decimal.Decimal`. Fees are not included;
the values are raw curve prices.
"""

from dataclasses import dataclass
from decimal import Decimal

from solders.pubkey import Pubkey

from pumpfun_toolkit.borsh import BorshReader
from pumpfun_toolkit.constants import (
    LAMPORTS_PER_SOL,
    PUMP_PROGRAM_ID,
    SOL_QUOTE_MINTS,
    TOKEN_DECIMALS,
)
from pumpfun_toolkit.errors import DecodeError

# Anchor discriminator of the ``BondingCurve`` account according to the IDL.
BONDING_CURVE_DISCRIMINATOR = bytes([23, 183, 248, 55, 96, 216, 172, 96])

_TOKEN_UNIT = 10**TOKEN_DECIMALS


def bonding_curve_address(mint: str) -> str:
    """Address of the curve account: the PDA of ``"bonding-curve"`` and the mint."""
    address, _bump = Pubkey.find_program_address(
        [b"bonding-curve", bytes(Pubkey.from_string(mint))], Pubkey.from_string(PUMP_PROGRAM_ID)
    )
    return str(address)


@dataclass(frozen=True)
class CurveState:
    """Reserves of a curve. For SOL-quoted coins the quote side is in lamports."""

    virtual_token_reserves: int
    virtual_sol_reserves: int
    real_token_reserves: int
    real_sol_reserves: int
    token_total_supply: int
    complete: bool = False

    @property
    def price_sol(self) -> Decimal | None:
        """Price of one whole token in SOL."""
        if self.virtual_token_reserves <= 0:
            return None
        return (Decimal(self.virtual_sol_reserves) / LAMPORTS_PER_SOL) / (
            Decimal(self.virtual_token_reserves) / _TOKEN_UNIT
        )

    @property
    def market_cap_sol(self) -> Decimal | None:
        """Price times total supply, in SOL."""
        price = self.price_sol
        if price is None:
            return None
        return price * Decimal(self.token_total_supply) / _TOKEN_UNIT

    @property
    def liquidity_lamports(self) -> int:
        """SOL that actually sits in the curve."""
        return self.real_sol_reserves

    def progress(self, initial_real_token_reserves: int) -> Decimal | None:
        """Share of the curve's tokens already sold, from 0 to 1."""
        if initial_real_token_reserves <= 0:
            return None
        sold = initial_real_token_reserves - self.real_token_reserves
        return max(Decimal(0), min(Decimal(1), Decimal(sold) / initial_real_token_reserves))

    def tokens_out_for_sol(self, lamports_in: int) -> int:
        """Tokens (base units) received for a buy, excluding fees."""
        if lamports_in <= 0 or self.complete:
            return 0
        out = self.virtual_token_reserves * lamports_in // (self.virtual_sol_reserves + lamports_in)
        return min(out, self.real_token_reserves)

    def sol_out_for_tokens(self, tokens_in: int) -> int:
        """Lamports received for a sell, excluding fees."""
        if tokens_in <= 0 or self.complete:
            return 0
        out = self.virtual_sol_reserves * tokens_in // (self.virtual_token_reserves + tokens_in)
        return min(out, self.real_sol_reserves)

    def price_impact(self, lamports_in: int) -> Decimal | None:
        """How far a buy lifts the average price above the curve price (0.02 = 2 %)."""
        tokens = self.tokens_out_for_sol(lamports_in)
        price = self.price_sol
        if tokens <= 0 or not price:
            return None
        paid = (Decimal(lamports_in) / LAMPORTS_PER_SOL) / (Decimal(tokens) / _TOKEN_UNIT)
        return paid / price - 1


@dataclass(frozen=True)
class BondingCurveAccount:
    """A decoded ``BondingCurve`` account."""

    state: CurveState
    creator: str
    quote_mint: str | None
    is_cashback: bool = False

    @property
    def quote_is_sol(self) -> bool:
        return self.quote_mint is None or self.quote_mint in SOL_QUOTE_MINTS


def decode_bonding_curve(data: bytes) -> BondingCurveAccount:
    """Decode the raw data of a curve account.

    Raises :class:`~pumpfun_toolkit.errors.DecodeError` if the data is not a
    bonding curve or is truncated.
    """
    if data[:8] != BONDING_CURVE_DISCRIMINATOR:
        raise DecodeError("account is not a bonding curve")
    reader = BorshReader(data, 8)
    state = CurveState(
        virtual_token_reserves=reader.u64(),
        virtual_sol_reserves=reader.u64(),
        real_token_reserves=reader.u64(),
        real_sol_reserves=reader.u64(),
        token_total_supply=reader.u64(),
        complete=reader.bool(),
    )
    creator = reader.pubkey()
    quote_mint: str | None = None
    is_cashback = False
    try:  # fields that older accounts do not have yet
        reader.bool()  # is_mayhem_mode
        is_cashback = reader.bool()
        quote_mint = reader.pubkey()
    except DecodeError:
        pass
    return BondingCurveAccount(
        state=state, creator=creator, quote_mint=quote_mint, is_cashback=is_cashback
    )
