"""Bonding curve account decoding and curve arithmetic."""

from decimal import Decimal

import pytest

from pumpfun_toolkit.constants import LAMPORTS_PER_SOL
from pumpfun_toolkit.curve import CurveState, decode_bonding_curve
from pumpfun_toolkit.errors import DecodeError
from tests.helpers import (
    INITIAL_REAL_TOKENS,
    INITIAL_VIRTUAL_SOL,
    INITIAL_VIRTUAL_TOKENS,
    TOTAL_SUPPLY,
    bonding_curve_account,
    new_address,
)

INITIAL = CurveState(
    INITIAL_VIRTUAL_TOKENS, INITIAL_VIRTUAL_SOL, INITIAL_REAL_TOKENS, 0, TOTAL_SUPPLY
)


def test_initial_price_and_market_cap() -> None:
    assert INITIAL.price_sol == Decimal(30) / Decimal(1_073_000_000)
    assert INITIAL.market_cap_sol.quantize(Decimal("0.0001")) == Decimal("27.9590")
    assert INITIAL.liquidity_lamports == 0
    assert INITIAL.progress(INITIAL_REAL_TOKENS) == 0


def test_progress_and_completion() -> None:
    half = CurveState(1, 1, INITIAL_REAL_TOKENS // 2, 10, TOTAL_SUPPLY)
    assert half.progress(INITIAL_REAL_TOKENS) == Decimal("0.5")
    done = CurveState(1, 1, 0, 85 * LAMPORTS_PER_SOL, TOTAL_SUPPLY, complete=True)
    assert done.progress(INITIAL_REAL_TOKENS) == 1
    assert done.tokens_out_for_sol(1_000_000) == 0 and done.sol_out_for_tokens(1_000_000) == 0
    assert half.progress(0) is None
    assert CurveState(0, 0, 0, 0, 0).price_sol is None
    assert CurveState(0, 0, 0, 0, 0).market_cap_sol is None


def test_buy_then_sell_never_creates_money() -> None:
    lamports = 1 * LAMPORTS_PER_SOL
    tokens = INITIAL.tokens_out_for_sol(lamports)
    after = CurveState(
        INITIAL_VIRTUAL_TOKENS - tokens,
        INITIAL_VIRTUAL_SOL + lamports,
        INITIAL_REAL_TOKENS - tokens,
        lamports,
        TOTAL_SUPPLY,
    )
    assert 0 < after.sol_out_for_tokens(tokens) <= lamports
    assert after.price_sol > INITIAL.price_sol
    assert INITIAL.tokens_out_for_sol(0) == 0


def test_price_impact_grows_with_size() -> None:
    small = INITIAL.price_impact(LAMPORTS_PER_SOL // 100)
    large = INITIAL.price_impact(3 * LAMPORTS_PER_SOL)
    assert small is not None and large is not None
    assert Decimal(0) < small < Decimal("0.001")
    assert Decimal("0.09") < large < Decimal("0.11")  # 3 SOL on 30 virtual SOL: about 10 %
    assert INITIAL.price_impact(0) is None


def test_sell_is_capped_by_real_reserves() -> None:
    thin = CurveState(1_000, 10_000, 500, 7, TOTAL_SUPPLY)
    assert thin.sol_out_for_tokens(10**9) == 7
    assert thin.tokens_out_for_sol(10**12) == 500


def test_bonding_curve_account_decoding() -> None:
    creator = new_address()
    account = decode_bonding_curve(
        bonding_curve_account(real_sol=5, complete=True, creator=creator)
    )
    assert account.creator == creator and account.quote_is_sol
    assert account.state.real_sol_reserves == 5 and account.state.complete
    assert account.state.virtual_token_reserves == INITIAL_VIRTUAL_TOKENS

    old = decode_bonding_curve(bonding_curve_account(quote_mint=None))
    assert old.quote_mint is None and old.quote_is_sol

    other = decode_bonding_curve(bonding_curve_account(quote_mint=new_address()))
    assert not other.quote_is_sol

    with pytest.raises(DecodeError, match="not a bonding curve"):
        decode_bonding_curve(bytes(100))
    with pytest.raises(DecodeError):
        decode_bonding_curve(bonding_curve_account()[:20])


def test_newer_account_layout_with_appended_fields_decodes() -> None:
    """IDL e244b35 appended ``created_at_slot`` and ``tax_exempt_creator``."""
    account = decode_bonding_curve(bonding_curve_account(real_sol=7) + bytes(8 + 32))
    assert account.state.real_sol_reserves == 7 and account.quote_is_sol


def test_curve_state_used_by_the_tests_is_plausible() -> None:
    assert CurveState(1, 1, 1, 1, 1).price_sol is not None
