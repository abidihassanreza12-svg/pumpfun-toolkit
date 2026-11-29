"""Fee arithmetic, unit conversions and text sanitising."""

from decimal import Decimal

import pytest

from pumpfun_toolkit.fees import (
    estimate_fee,
    lamports_to_fiat,
    lamports_to_sol,
    sol_to_lamports,
    typical_priority_price,
)
from pumpfun_toolkit.text import clean_text


def test_base_fee_only() -> None:
    fee = estimate_fee()
    assert (fee.base_fee_lamports, fee.priority_fee_lamports, fee.total_lamports) == (5000, 0, 5000)


def test_priority_fee_is_rounded_up() -> None:
    fee = estimate_fee(
        signatures=2, compute_unit_limit=200_000, compute_unit_price_micro_lamports=1000
    )
    assert fee.base_fee_lamports == 10_000
    assert fee.priority_fee_lamports == 200
    assert (
        estimate_fee(compute_unit_limit=1, compute_unit_price_micro_lamports=1).total_lamports
        == 5001
    )


def test_invalid_fee_inputs() -> None:
    with pytest.raises(ValueError):
        estimate_fee(signatures=0)
    with pytest.raises(ValueError):
        estimate_fee(compute_unit_price_micro_lamports=-1)


def test_typical_priority_price() -> None:
    assert typical_priority_price([0, 1000, 5000]) == 1000
    assert typical_priority_price([]) == 0


def test_conversions_are_exact() -> None:
    assert lamports_to_sol(1) == Decimal("0.000000001")
    assert sol_to_lamports(Decimal("0.5")) == 500_000_000
    assert sol_to_lamports(Decimal("0.6655574043")) == 665_557_404
    assert lamports_to_fiat(1_000_000_000, Decimal("150.25")) == Decimal("150.25")
    assert lamports_to_fiat(5000, Decimal("150.25"), "0.000001") == Decimal("0.000751")


def test_clean_text() -> None:
    assert clean_text("  Coin\x00\n\tName\x1b[31m  ", 64) == "CoinName[31m"
    assert clean_text("x" * 100, 10) == "x" * 10
