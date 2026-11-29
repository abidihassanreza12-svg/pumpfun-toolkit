"""Event decoder, also against real mainnet log captures."""

from decimal import Decimal

import pytest

from pumpfun_toolkit.borsh import BorshReader
from pumpfun_toolkit.constants import DEFAULT_PUBKEY, PUMP_PROGRAM_ID, WRAPPED_SOL_MINT
from pumpfun_toolkit.curve import CurveState, bonding_curve_address
from pumpfun_toolkit.errors import DecodeError
from pumpfun_toolkit.events import (
    COMPLETE_EVENT,
    CREATE_EVENT,
    TRADE_EVENT,
    CompleteEvent,
    CreateEvent,
    TradeEvent,
    decode_event,
    decode_logs,
    extract_program_data,
)
from tests.helpers import (
    INITIAL_REAL_TOKENS,
    INITIAL_VIRTUAL_SOL,
    INITIAL_VIRTUAL_TOKENS,
    REAL_LOGS,
    TOKEN_2022,
    TOTAL_SUPPLY,
    complete_event,
    create_event,
    data_line,
    new_address,
    pump_logs,
    trade_event,
)

MINT = "C7mhfGk3EeCc1vGvVB6dzh4cv8Eep8exyvk1yzzDpump"
INITIAL = CurveState(
    INITIAL_VIRTUAL_TOKENS, INITIAL_VIRTUAL_SOL, INITIAL_REAL_TOKENS, 0, TOTAL_SUPPLY
)

# ---------- Discriminators according to the IDL ----------


def test_discriminators_match_the_official_idl() -> None:
    assert list(CREATE_EVENT) == [27, 114, 169, 77, 222, 235, 99, 118]
    assert list(TRADE_EVENT) == [189, 219, 127, 211, 78, 230, 97, 238]
    assert list(COMPLETE_EVENT) == [95, 114, 97, 156, 212, 46, 152, 8]
    assert PUMP_PROGRAM_ID == "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"


# ---------- Real captures ----------


def test_real_create_with_first_buy() -> None:
    events, failures = decode_logs(REAL_LOGS["create_with_first_buy"]["logs"])
    assert failures == 0
    create, trade = events
    assert isinstance(create, CreateEvent) and isinstance(trade, TradeEvent)

    assert (create.name, create.symbol) == ("cow Snoopy", "snoopy")
    assert create.mint == MINT
    assert create.uri.startswith("https://ipfs.io/ipfs/")
    assert create.bonding_curve == bonding_curve_address(MINT)  # PDA matches the chain
    assert create.creator == create.user == trade.user
    assert create.token_program == TOKEN_2022
    assert create.quote_mint == DEFAULT_PUBKEY and create.quote_is_sol
    assert create.is_mayhem_mode is True
    assert create.virtual_token_reserves == INITIAL_VIRTUAL_TOKENS
    assert create.virtual_sol_reserves == INITIAL_VIRTUAL_SOL
    assert create.real_token_reserves == INITIAL_REAL_TOKENS
    assert create.token_total_supply == TOTAL_SUPPLY

    assert trade.mint == MINT and trade.is_buy and trade.quote_is_sol
    assert trade.sol_amount == 234_695_646
    assert trade.token_amount == 8_329_120_658_402
    assert trade.real_sol_reserves == trade.sol_amount
    assert trade.virtual_sol_reserves == INITIAL_VIRTUAL_SOL + trade.sol_amount


def test_curve_math_reproduces_the_real_trade() -> None:
    """The curve formula must reproduce the real first buy.

    The buyer specifies the token amount and the program rounds the SOL price up.
    In that direction the arithmetic matches to one lamport; the other direction
    leaves a rounding difference below one in a billion.
    """
    _, trade = decode_logs(REAL_LOGS["create_with_first_buy"]["logs"])[0]
    assert INITIAL_VIRTUAL_TOKENS - trade.token_amount == trade.virtual_token_reserves

    cost = INITIAL_VIRTUAL_SOL * trade.token_amount // (INITIAL_VIRTUAL_TOKENS - trade.token_amount)
    assert 0 <= trade.sol_amount - cost <= 1

    estimated = INITIAL.tokens_out_for_sol(trade.sol_amount)
    assert abs(estimated - trade.token_amount) / trade.token_amount < Decimal("1e-9")


def test_real_create_only() -> None:
    (create,), failures = decode_logs(REAL_LOGS["create_only"]["logs"])
    assert failures == 0
    assert isinstance(create, CreateEvent)
    assert (create.name, create.symbol, create.is_mayhem_mode) == ("Dogecoin", "DOGE", False)


def test_real_trade_with_other_quote_is_recognised() -> None:
    (trade,), failures = decode_logs(REAL_LOGS["trade_non_sol_quote"]["logs"])
    assert failures == 0
    assert isinstance(trade, TradeEvent)
    assert trade.sol_amount == 0 and trade.virtual_sol_reserves == 0
    assert trade.quote_mint not in (None, DEFAULT_PUBKEY, WRAPPED_SOL_MINT)
    assert not trade.quote_is_sol


# ---------- Built events ----------


def test_roundtrip_of_built_events() -> None:
    mint, creator, buyer = new_address(), new_address(), new_address()
    events, failures = decode_logs(
        pump_logs(
            create_event(mint, creator, name="Ümlaut 🚀", timestamp=77),
            trade_event(mint, buyer, lamports=5, is_buy=False, creator=creator),
            complete_event(mint),
        )
    )
    assert failures == 0
    create, trade, complete = events
    assert create.name == "Ümlaut 🚀" and create.timestamp == 77 and create.creator == creator
    assert trade.user == buyer and not trade.is_buy and trade.creator == creator
    assert isinstance(complete, CompleteEvent) and complete.mint == mint


def test_old_trade_layout_counts_as_sol() -> None:
    event = decode_event(trade_event(new_address(), new_address(), lamports=9, quote_mint=None))
    assert isinstance(event, TradeEvent)
    assert event.quote_mint is None and event.quote_is_sol and event.sol_amount == 9


def test_trailing_fields_from_newer_idl_versions_are_tolerated() -> None:
    """Pump.fun appends fields (e.g. ``quote_transfer_fee``, ``block0_fee``)."""
    quote = new_address()
    event = decode_event(
        trade_event(new_address(), new_address(), lamports=9, quote_mint=quote) + bytes(16)
    )
    assert isinstance(event, TradeEvent) and event.quote_mint == quote


def test_wrapped_sol_counts_as_sol() -> None:
    event = decode_event(create_event(new_address(), new_address(), quote_mint=WRAPPED_SOL_MINT))
    assert isinstance(event, CreateEvent) and event.quote_is_sol


def test_unknown_event_is_ignored_and_truncated_event_is_counted() -> None:
    unknown = bytes(8) + b"anything"
    truncated = create_event(new_address(), new_address())[:60]
    events, failures = decode_logs(pump_logs(unknown, truncated))
    assert events == [] and failures == 1
    assert decode_event(unknown) is None
    with pytest.raises(DecodeError):
        decode_event(truncated)


def test_reader_rejects_implausible_input() -> None:
    with pytest.raises(DecodeError, match="implausibly long"):
        BorshReader((5000).to_bytes(4, "little") + b"x" * 5000).string()
    with pytest.raises(DecodeError, match="UTF-8"):
        BorshReader((2).to_bytes(4, "little") + b"\xff\xfe").string()
    with pytest.raises(DecodeError, match="boolean"):
        BorshReader(b"\x07").bool()
    with pytest.raises(DecodeError, match="prematurely"):
        BorshReader(b"\x01\x02").u64()


def test_decode_error_is_a_value_error() -> None:
    """Callers that caught ``ValueError`` keep working."""
    assert issubclass(DecodeError, ValueError)


# ---------- Protection against forged events ----------


def test_events_from_other_programs_are_ignored() -> None:
    """Any program may write 'Program data'. Only Pump.fun itself counts."""
    fake = data_line(create_event(new_address(), new_address(), name="Forgery"))
    other = new_address()
    logs = [
        f"Program {other} invoke [1]",
        fake,  # third-party program at the top level
        f"Program {other} success",
        fake,  # outside any program
    ]
    assert extract_program_data(logs) == []
    assert decode_logs(logs) == ([], 0)


def test_events_are_attributed_through_nested_calls() -> None:
    genuine = create_event(new_address(), new_address(), name="Genuine")
    forged = create_event(new_address(), new_address(), name="Forgery")
    inner = new_address()
    logs = [
        f"Program {PUMP_PROGRAM_ID} invoke [1]",
        f"Program {inner} invoke [2]",
        data_line(forged),  # written by the invoked program, not by Pump.fun
        f"Program {inner} consumed 10 of 100 compute units",
        f"Program {inner} success",
        data_line(genuine),  # Pump.fun again
        f"Program {PUMP_PROGRAM_ID} success",
        f"Program {inner} invoke [1]",
        f"Program {PUMP_PROGRAM_ID} invoke [2]",
        f"Program {PUMP_PROGRAM_ID} failed: custom program error: 0x1",
        data_line(forged),  # after the failure the third-party program runs again
        f"Program {inner} success",
    ]
    events, _ = decode_logs(logs)
    assert [e.name for e in events] == ["Genuine"]


def test_invalid_base64_is_skipped() -> None:
    logs = pump_logs(create_event(new_address(), new_address()))
    logs.insert(2, "Program data: this is not base64 !!!")
    events, failures = decode_logs(logs)
    assert len(events) == 1 and failures == 0


def test_implausible_shareholder_count_falls_back_to_unknown_quote() -> None:
    event = trade_event(new_address(), new_address(), lamports=9)
    # The shareholder count sits right before the single shareholder entry (32 + 2 bytes),
    # the quote mint (32 bytes) and six trailing u64 values (48 bytes).
    position = len(event) - 48 - 32 - 34 - 4
    forged = event[:position] + (65).to_bytes(4, "little") + event[position + 4 :]
    decoded = decode_event(forged)
    assert isinstance(decoded, TradeEvent) and decoded.quote_mint is None


def test_unrelated_log_lines_do_not_disturb_attribution() -> None:
    logs = pump_logs(create_event(new_address(), new_address()))
    logs.insert(1, "Log truncated")
    events, failures = decode_logs(logs)
    assert len(events) == 1 and failures == 0


def test_other_program_id_can_be_selected() -> None:
    other = new_address()
    payload = b"\x01\x02\x03"
    logs = [f"Program {other} invoke [1]", data_line(payload), f"Program {other} success"]
    assert extract_program_data(logs, program_id=other) == [payload]
