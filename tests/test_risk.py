"""Heuristic risk rules."""

import pytest

from pumpfun_toolkit.constants import LAMPORTS_PER_SOL, TOKEN_2022_PROGRAM_ID
from pumpfun_toolkit.curve import decode_bonding_curve
from pumpfun_toolkit.mint import MintInfo
from pumpfun_toolkit.risk import Finding, HolderFacts, SecurityInputs, TokenFacts, assess
from tests.helpers import TOTAL_SUPPLY, bonding_curve_account, new_address

SOL = LAMPORTS_PER_SOL
CREATOR = new_address()
MINT = new_address()
GOOD_TOKEN = TokenFacts(
    mint=MINT,
    creator=CREATOR,
    quote_is_sol=True,
    is_mayhem_mode=False,
    creator_sold=False,
    token_total_supply=TOTAL_SUPPLY,
    buy_volume_lamports=10 * SOL,
    sell_volume_lamports=2 * SOL,
)
GOOD_MINT = MintInfo(TOKEN_2022_PROGRAM_ID, None, None, TOTAL_SUPPLY, 6, [18, 19])
GOOD_HOLDERS = HolderFacts(
    holders=40,
    top1_tokens=TOTAL_SUPPLY // 50,  # 2 %
    top10_tokens=TOTAL_SUPPLY // 5,  # 20 %
    creator_tokens=TOTAL_SUPPLY // 100,  # 1 %
    distinct_sellers=4,
    top_buyer_lamports=1 * SOL,
    buyers_in_first_seconds=1,
    network_members=0,
)


def curve(**changes: object):
    return decode_bonding_curve(
        bonding_curve_account(**{"real_sol": 5 * SOL, "creator": CREATOR, **changes})
    )


def inputs(**changes: object) -> SecurityInputs:
    base = {
        "mint": MINT,
        "token": GOOD_TOKEN,
        "mint_info": GOOD_MINT,
        "curve": curve(),
        "holders": GOOD_HOLDERS,
        "creator_token_count": 1,
    }
    return SecurityInputs(**{**base, **changes})


def token(**changes: object) -> TokenFacts:
    return TokenFacts(**{**GOOD_TOKEN.__dict__, **changes})


def holders(**changes: object) -> HolderFacts:
    return HolderFacts(**{**GOOD_HOLDERS.__dict__, **changes})


def mint_info(**changes: object) -> MintInfo:
    return MintInfo(**{**GOOD_MINT.__dict__, **changes})


def codes(result) -> list[str]:
    return [f.code for f in result.findings]


def test_clean_token_passes_with_full_score() -> None:
    result = assess(inputs())
    assert (result.verdict, result.score, result.findings, result.missing) == (
        "passed",
        100,
        [],
        [],
    )
    assert not result.blocked


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"mint_info": mint_info(mint_authority=CREATOR)}, "MINT_AUTHORITY"),
        ({"mint_info": mint_info(freeze_authority=CREATOR)}, "FREEZE_AUTHORITY"),
        ({"mint_info": mint_info(extensions=[18, 19, 14])}, "TOKEN_EXTENSION"),  # TransferHook
        ({"mint_info": mint_info(extensions=[12])}, "TOKEN_EXTENSION"),  # PermanentDelegate
        ({"mint_info": mint_info(extensions=[26])}, "TOKEN_EXTENSION"),  # Pausable
        ({"mint_info": mint_info(extensions=[4242])}, "TOKEN_EXTENSION"),  # unknown
        ({"mint_info": mint_info(supply=TOTAL_SUPPLY + 1)}, "SUPPLY_INFLATED"),
        ({"curve": curve(creator=new_address())}, "CREATOR_MISMATCH"),
        ({"curve": curve(quote_mint=new_address())}, "NOT_SOL"),
        ({"curve": curve(complete=True)}, "CURVE_COMPLETE"),
        ({"token": token(creator_sold=True)}, "CREATOR_SOLD"),
        ({"token": token(is_mayhem_mode=True)}, "MAYHEM_MODE"),
        ({"token": token(quote_is_sol=False)}, "NOT_SOL"),
    ],
)
def test_critical_findings_block_regardless_of_score(changes: dict, code: str) -> None:
    result = assess(inputs(**changes))
    assert result.verdict == "blocked" and result.score == 0
    critical = [f for f in result.findings if f.severity == "critical"]
    assert [f.code for f in critical] == [code]
    assert all(f.penalty == 0 for f in critical)


def test_burned_supply_is_noted_but_costs_nothing() -> None:
    """Observed on mainnet: burned tokens push the mint supply below the curve's supply."""
    result = assess(inputs(mint_info=mint_info(supply=TOTAL_SUPPLY * 836 // 1000)))
    assert (result.verdict, result.score) == ("passed", 100)
    (finding,) = result.findings
    assert (finding.code, finding.severity, finding.penalty) == ("SUPPLY_BURNED", "low", 0)
    assert finding.message == "16.4% of the tokens have been burned."


def test_extension_messages_name_the_risk() -> None:
    result = assess(inputs(mint_info=mint_info(extensions=[18, 14, 4242])))
    messages = [f.message for f in result.findings]
    assert messages == [
        "Token extension TransferHook: Every transfer calls a third-party program "
        "that can reject it.",
        "Token extension number 4242: Unknown extension; its effect cannot be assessed.",
    ]


@pytest.mark.parametrize(
    ("changes", "text"),
    [
        ({"token": None}, "not observed since its creation"),
        ({"mint_info": None}, "mint account could not be read"),
        ({"mint_info": None, "mint_error": "Mint account unreadable: RPC down"}, "RPC down"),
        ({"curve": None}, "bonding curve could not be read"),
        ({"holders": None}, "No trading data"),
        ({"holders": holders(distinct_sellers=1)}, "Sellability not demonstrated"),
    ],
)
def test_missing_information_blocks(changes: dict, text: str) -> None:
    result = assess(inputs(**changes))
    assert result.verdict == "blocked"
    assert any(text in item for item in result.missing)
    # Missing data blocks without zeroing the score: the score shows what is known.
    assert result.score > 0


@pytest.mark.parametrize(
    ("changes", "code", "penalty"),
    [
        ({"holders": holders(top1_tokens=TOTAL_SUPPLY * 11 // 100)}, "TOP_HOLDER", 15),
        ({"holders": holders(top1_tokens=TOTAL_SUPPLY * 21 // 100)}, "TOP_HOLDER", 30),
        ({"holders": holders(top10_tokens=TOTAL_SUPPLY * 41 // 100)}, "TOP10_HOLDERS", 10),
        ({"holders": holders(top10_tokens=TOTAL_SUPPLY * 61 // 100)}, "TOP10_HOLDERS", 25),
        ({"holders": holders(creator_tokens=TOTAL_SUPPLY * 6 // 100)}, "CREATOR_SHARE", 10),
        ({"holders": holders(creator_tokens=TOTAL_SUPPLY * 11 // 100)}, "CREATOR_SHARE", 25),
        ({"holders": holders(holders=9)}, "FEW_HOLDERS", 10),
        ({"holders": holders(top_buyer_lamports=5 * SOL)}, "VOLUME_CONCENTRATION", 15),
        ({"token": token(sell_volume_lamports=9 * SOL)}, "SELL_PRESSURE", 15),
        ({"holders": holders(buyers_in_first_seconds=5)}, "BUNDLED_LAUNCH", 15),
        ({"holders": holders(network_members=3)}, "WALLET_NETWORK", 20),
        ({"creator_token_count": 3}, "SERIAL_CREATOR", 15),
        ({"creator_token_count": 10}, "SERIAL_CREATOR", 30),
        ({"curve": curve(real_sol=2 * SOL)}, "LOW_LIQUIDITY", 10),
        ({"curve": curve(real_sol=SOL // 2)}, "LOW_LIQUIDITY", 20),
        ({"trade_lamports": 2 * SOL}, "PRICE_IMPACT", 10),
    ],
)
def test_each_penalty(changes: dict, code: str, penalty: int) -> None:
    result = assess(inputs(**changes))
    assert [(f.code, f.penalty) for f in result.findings] == [(code, penalty)]
    assert result.score == 100 - penalty
    assert result.verdict == "passed"


def test_penalties_add_up_to_risky_and_never_go_below_zero() -> None:
    worrying = assess(
        inputs(
            holders=holders(top1_tokens=TOTAL_SUPPLY * 21 // 100, network_members=3),
            creator_token_count=3,
        )
    )
    assert worrying.score == 35 and worrying.verdict == "risky"
    assert codes(worrying) == ["TOP_HOLDER", "WALLET_NETWORK", "SERIAL_CREATOR"]  # worst first

    terrible = assess(
        inputs(
            holders=holders(
                top1_tokens=TOTAL_SUPPLY // 2,
                top10_tokens=TOTAL_SUPPLY * 9 // 10,
                creator_tokens=TOTAL_SUPPLY // 2,
                network_members=9,
                buyers_in_first_seconds=9,
            ),
            creator_token_count=50,
        )
    )
    assert terrible.score == 0 and terrible.verdict == "risky"


def test_same_finding_from_two_sources_appears_once() -> None:
    result = assess(inputs(token=token(quote_is_sol=False), curve=curve(quote_mint=new_address())))
    assert codes(result) == ["NOT_SOL"]


def test_threshold_boundary() -> None:
    at = assess(inputs(holders=holders(top1_tokens=TOTAL_SUPPLY * 21 // 100, holders=9)))
    assert at.score == 60 and at.verdict == "passed"
    below = assess(
        inputs(
            holders=holders(top1_tokens=TOTAL_SUPPLY * 21 // 100, holders=9), creator_token_count=3
        )
    )
    assert below.score == 45 and below.verdict == "risky"


def test_findings_are_plain_data() -> None:
    assert Finding("X", "low", "Text").penalty == 0
