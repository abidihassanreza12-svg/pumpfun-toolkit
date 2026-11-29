"""Heuristic risk assessment of a Pump.fun token. A pure function over collected facts.

The result is a score from 0 to 100 (100 = no red flag found) and a verdict:

- ``blocked``: there is a critical finding, or required information is missing.
  The score is then irrelevant.
- ``risky``: no blocking reason, but the score is below the threshold.
- ``passed``: no blocking reason and the score is at or above the threshold.

.. warning::
   ``passed`` is **not** a buy signal and not financial advice. It only means
   that these particular checks found nothing. Many kinds of fraud are not
   detected by any of these rules. The penalties and thresholds are assumptions
   and have **not** been validated against market data.

The caller supplies the facts. On-chain facts (mint, bonding curve) can be read
with :mod:`pumpfun_toolkit.mint` and :mod:`pumpfun_toolkit.curve`; trading facts
(holders, volumes, sellers) must be derived by the caller, for example from
decoded :class:`~pumpfun_toolkit.events.TradeEvent` objects.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from pumpfun_toolkit.constants import LAMPORTS_PER_SOL
from pumpfun_toolkit.curve import BondingCurveAccount
from pumpfun_toolkit.mint import (
    DANGEROUS_EXTENSIONS,
    EXTENSION_NAMES,
    HARMLESS_EXTENSIONS,
    MintInfo,
)

Severity = Literal["critical", "high", "medium", "low"]
Verdict = Literal["blocked", "risky", "passed"]

PASS_THRESHOLD = 60
MIN_DISTINCT_SELLERS = 2

_SEVERITY_ORDER = ("critical", "high", "medium", "low")


@dataclass(frozen=True)
class Finding:
    """One red flag. ``penalty`` is subtracted from the score; critical findings block."""

    code: str
    severity: Severity
    message: str
    penalty: int = 0


@dataclass(frozen=True)
class TokenFacts:
    """What the caller observed about the token since its creation."""

    mint: str
    creator: str
    quote_is_sol: bool
    is_mayhem_mode: bool
    creator_sold: bool
    token_total_supply: int
    buy_volume_lamports: int
    sell_volume_lamports: int


@dataclass(frozen=True)
class HolderFacts:
    """Holdings and trading per wallet, as derived by the caller from observed trades.

    Transfers between wallets are not visible in trade events; the real
    distribution may differ.
    """

    holders: int
    top1_tokens: int
    top10_tokens: int
    creator_tokens: int
    distinct_sellers: int
    top_buyer_lamports: int
    buyers_in_first_seconds: int
    network_members: int


@dataclass(frozen=True)
class SecurityInputs:
    """All inputs of :func:`assess`. Missing parts are ``None`` and block the verdict."""

    mint: str
    token: TokenFacts | None = None
    mint_info: MintInfo | None = None
    mint_error: str | None = None
    curve: BondingCurveAccount | None = None
    curve_error: str | None = None
    holders: HolderFacts | None = None
    creator_token_count: int = 0
    trade_lamports: int = LAMPORTS_PER_SOL // 20


@dataclass(frozen=True)
class Assessment:
    """The result of :func:`assess`."""

    mint: str
    score: int
    verdict: Verdict
    findings: list[Finding] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return self.verdict == "blocked"


def _share(part: int, total: int) -> Decimal:
    return Decimal(part) / total if total > 0 else Decimal(0)


def _percent(value: Decimal) -> str:
    return f"{(value * 100).quantize(Decimal('0.1'))}%"


def _check_mint(info: MintInfo, token: TokenFacts | None) -> list[Finding]:
    findings = []
    if info.mint_authority is not None:
        findings.append(
            Finding(
                "MINT_AUTHORITY",
                "critical",
                "The mint authority is active: new tokens can be minted at any time.",
            )
        )
    if info.freeze_authority is not None:
        findings.append(
            Finding(
                "FREEZE_AUTHORITY",
                "critical",
                "The freeze authority is active: balances can be frozen.",
            )
        )
    for kind in info.extensions:
        if kind in HARMLESS_EXTENSIONS:
            continue
        name = EXTENSION_NAMES.get(kind, f"number {kind}")
        reason = DANGEROUS_EXTENSIONS.get(kind, "Unknown extension; its effect cannot be assessed.")
        findings.append(Finding("TOKEN_EXTENSION", "critical", f"Token extension {name}: {reason}"))
    if token and info.supply > token.token_total_supply:
        findings.append(
            Finding(
                "SUPPLY_INFLATED",
                "critical",
                "More tokens are in circulation than the bonding curve reports.",
            )
        )
    elif token and info.supply < token.token_total_supply:
        # Burned tokens reduce the supply. That does not harm holders, so it costs
        # no points; it is only noted.
        burned = _share(token.token_total_supply - info.supply, token.token_total_supply)
        findings.append(
            Finding("SUPPLY_BURNED", "low", f"{_percent(burned)} of the tokens have been burned.")
        )
    return findings


def _check_curve(
    curve: BondingCurveAccount, token: TokenFacts, trade_lamports: int
) -> list[Finding]:
    findings = []
    if curve.creator != token.creator:
        findings.append(
            Finding(
                "CREATOR_MISMATCH",
                "critical",
                "The on-chain creator differs from the observed creator.",
            )
        )
    if not curve.quote_is_sol:
        findings.append(
            Finding("NOT_SOL", "critical", "The quote asset is not SOL; cannot be assessed.")
        )
    if curve.state.complete:
        findings.append(
            Finding(
                "CURVE_COMPLETE",
                "critical",
                "The bonding curve is complete; it can no longer be traded.",
            )
        )
        return findings

    liquidity = curve.state.liquidity_lamports
    if liquidity < 1 * LAMPORTS_PER_SOL:
        findings.append(Finding("LOW_LIQUIDITY", "high", "Less than 1 SOL sits in the curve.", 20))
    elif liquidity < 3 * LAMPORTS_PER_SOL:
        findings.append(Finding("LOW_LIQUIDITY", "medium", "Less than 3 SOL sit in the curve.", 10))
    impact = curve.state.price_impact(trade_lamports)
    if impact is not None and impact > Decimal("0.02"):
        findings.append(
            Finding(
                "PRICE_IMPACT",
                "medium",
                f"A buy of the configured trade size lifts the price by {_percent(impact)}.",
                10,
            )
        )
    return findings


def _check_trading(token: TokenFacts, holders: HolderFacts, creator_tokens: int) -> list[Finding]:
    findings = []
    supply = token.token_total_supply

    if token.creator_sold:
        findings.append(Finding("CREATOR_SOLD", "critical", "The creator has already sold."))

    top1 = _share(holders.top1_tokens, supply)
    if top1 > Decimal("0.20"):
        findings.append(
            Finding("TOP_HOLDER", "high", f"One wallet holds {_percent(top1)} of all tokens.", 30)
        )
    elif top1 > Decimal("0.10"):
        findings.append(
            Finding("TOP_HOLDER", "medium", f"One wallet holds {_percent(top1)} of all tokens.", 15)
        )

    top10 = _share(holders.top10_tokens, supply)
    if top10 > Decimal("0.60"):
        findings.append(
            Finding("TOP10_HOLDERS", "high", f"Ten wallets hold {_percent(top10)}.", 25)
        )
    elif top10 > Decimal("0.40"):
        findings.append(
            Finding("TOP10_HOLDERS", "medium", f"Ten wallets hold {_percent(top10)}.", 10)
        )

    creator = _share(holders.creator_tokens, supply)
    if creator > Decimal("0.10"):
        findings.append(
            Finding("CREATOR_SHARE", "high", f"The creator holds {_percent(creator)}.", 25)
        )
    elif creator > Decimal("0.05"):
        findings.append(
            Finding("CREATOR_SHARE", "medium", f"The creator holds {_percent(creator)}.", 10)
        )

    if holders.holders < 10:
        findings.append(
            Finding("FEW_HOLDERS", "medium", f"Only {holders.holders} wallets hold the token.", 10)
        )

    buyer_share = _share(holders.top_buyer_lamports, token.buy_volume_lamports)
    if buyer_share > Decimal("0.40"):
        findings.append(
            Finding(
                "VOLUME_CONCENTRATION",
                "medium",
                f"One wallet accounts for {_percent(buyer_share)} of the buy volume.",
                15,
            )
        )

    pressure = _share(token.sell_volume_lamports, token.buy_volume_lamports)
    if pressure > Decimal("0.80"):
        findings.append(
            Finding(
                "SELL_PRESSURE",
                "medium",
                f"Sell volume amounts to {_percent(pressure)} of buy volume.",
                15,
            )
        )

    if holders.buyers_in_first_seconds >= 5:
        findings.append(
            Finding(
                "BUNDLED_LAUNCH",
                "medium",
                f"{holders.buyers_in_first_seconds} wallets bought within the first two seconds.",
                15,
            )
        )

    if holders.network_members >= 3:
        findings.append(
            Finding(
                "WALLET_NETWORK",
                "high",
                f"{holders.network_members} early buyers belong to a detected wallet network.",
                20,
            )
        )

    if creator_tokens >= 10:
        findings.append(
            Finding(
                "SERIAL_CREATOR",
                "high",
                f"The creator launched {creator_tokens} tokens within a short time.",
                30,
            )
        )
    elif creator_tokens >= 3:
        findings.append(
            Finding(
                "SERIAL_CREATOR",
                "medium",
                f"The creator launched {creator_tokens} tokens within a short time.",
                15,
            )
        )
    return findings


def assess(inputs: SecurityInputs) -> Assessment:
    """Assess a token from the given facts. See the module docstring for the caveats."""
    findings: list[Finding] = []
    missing: list[str] = []
    token = inputs.token

    if token is None:
        missing.append("The token was not observed since its creation.")
    else:
        if not token.quote_is_sol:
            findings.append(
                Finding("NOT_SOL", "critical", "The quote asset is not SOL; cannot be assessed.")
            )
        if token.is_mayhem_mode:
            findings.append(
                Finding(
                    "MAYHEM_MODE",
                    "critical",
                    "Mayhem mode: the curve behaves differently and cannot be assessed.",
                )
            )

    if inputs.mint_info is None:
        missing.append(inputs.mint_error or "The mint account could not be read.")
    else:
        findings.extend(_check_mint(inputs.mint_info, token))

    if inputs.curve is None:
        missing.append(inputs.curve_error or "The bonding curve could not be read.")
    elif token is not None:
        findings.extend(_check_curve(inputs.curve, token, inputs.trade_lamports))

    if token is not None:
        if inputs.holders is None:
            missing.append("No trading data about the holders is available.")
        else:
            findings.extend(_check_trading(token, inputs.holders, inputs.creator_token_count))
            if inputs.holders.distinct_sellers < MIN_DISTINCT_SELLERS:
                missing.append(
                    "Sellability not demonstrated: fewer than "
                    f"{MIN_DISTINCT_SELLERS} distinct wallets have sold successfully."
                )

    # List identical findings from two sources (such as NOT_SOL) only once.
    unique: dict[tuple[str, str], Finding] = {}
    for finding in findings:
        unique.setdefault((finding.code, finding.message), finding)
    findings = sorted(
        unique.values(),
        key=lambda f: (_SEVERITY_ORDER.index(f.severity), -f.penalty, f.code),
    )

    score = max(0, 100 - sum(f.penalty for f in findings))
    critical = any(f.severity == "critical" for f in findings)
    if critical or missing:
        verdict: Verdict = "blocked"
        if critical:
            score = 0
    else:
        verdict = "passed" if score >= PASS_THRESHOLD else "risky"
    return Assessment(inputs.mint, score, verdict, findings, missing)
