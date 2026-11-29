"""Transaction fee arithmetic and unit conversions.

A Solana transaction costs

- a base fee of 5000 lamports per signature, and
- optionally a priority fee: compute unit limit times price per compute unit
  (in micro-lamports), rounded up to whole lamports.
"""

import math
import statistics
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from pumpfun_toolkit.constants import LAMPORTS_PER_SOL

BASE_FEE_LAMPORTS_PER_SIGNATURE = 5000
DEFAULT_COMPUTE_UNIT_LIMIT = 200_000
MICRO_LAMPORTS_PER_LAMPORT = 1_000_000


@dataclass(frozen=True)
class FeeEstimate:
    base_fee_lamports: int
    priority_fee_lamports: int

    @property
    def total_lamports(self) -> int:
        return self.base_fee_lamports + self.priority_fee_lamports


def estimate_fee(
    *,
    signatures: int = 1,
    compute_unit_limit: int = DEFAULT_COMPUTE_UNIT_LIMIT,
    compute_unit_price_micro_lamports: int = 0,
) -> FeeEstimate:
    """Estimate the fee of a transaction. Raises ``ValueError`` for invalid inputs."""
    if signatures < 1 or compute_unit_limit < 0 or compute_unit_price_micro_lamports < 0:
        raise ValueError("signatures must be at least 1; limit and price must not be negative.")
    priority = math.ceil(
        compute_unit_limit * compute_unit_price_micro_lamports / MICRO_LAMPORTS_PER_LAMPORT
    )
    return FeeEstimate(BASE_FEE_LAMPORTS_PER_SIGNATURE * signatures, priority)


def typical_priority_price(recent_fees: list[int]) -> int:
    """Median of recently paid priority prices (micro-lamports per compute unit)."""
    return int(statistics.median(recent_fees)) if recent_fees else 0


def lamports_to_sol(lamports: int) -> Decimal:
    return Decimal(lamports) / LAMPORTS_PER_SOL


def sol_to_lamports(sol: Decimal) -> int:
    """Convert SOL to lamports, rounding half up."""
    return int((sol * LAMPORTS_PER_SOL).to_integral_value(rounding=ROUND_HALF_UP))


def lamports_to_fiat(lamports: int, sol_price: Decimal, places: str = "0.01") -> Decimal:
    """Value of ``lamports`` at ``sol_price`` (any currency), rounded to ``places``."""
    value = lamports_to_sol(lamports) * sol_price
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)
