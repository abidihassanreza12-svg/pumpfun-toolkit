"""Decode Pump.fun program events from transaction logs.

The program emits events as ``Program data: <base64>`` log lines. The first eight
bytes are the Anchor event discriminator (``sha256("event:<Name>")[:8]``); the
fields follow in Borsh encoding.

Two safeguards:

- Any program may write ``Program data:`` lines. :func:`extract_program_data`
  therefore tracks the invocation stack and only accepts lines written by the
  Pump.fun program itself. Otherwise another program in the same transaction
  could forge events.
- Pump.fun appends new fields at the end of its events. The decoder reads the
  fields it needs and tolerates unknown trailing bytes.
"""

import base64
import hashlib
from dataclasses import dataclass

from pumpfun_toolkit.borsh import BorshReader
from pumpfun_toolkit.constants import PUMP_PROGRAM_ID, SOL_QUOTE_MINTS
from pumpfun_toolkit.errors import DecodeError

# Upper bound for the ``shareholders`` vector in a trade event. Real events carry a
# handful of entries; a larger count means corrupt data.
MAX_SHAREHOLDERS = 64


def event_discriminator(name: str) -> bytes:
    """Anchor discriminator of an event: ``sha256("event:<name>")[:8]``."""
    return hashlib.sha256(f"event:{name}".encode()).digest()[:8]


CREATE_EVENT = event_discriminator("CreateEvent")
TRADE_EVENT = event_discriminator("TradeEvent")
COMPLETE_EVENT = event_discriminator("CompleteEvent")


@dataclass(frozen=True)
class CreateEvent:
    """A new coin was created on its bonding curve."""

    name: str
    symbol: str
    uri: str
    mint: str
    bonding_curve: str
    user: str
    creator: str
    timestamp: int
    virtual_token_reserves: int
    virtual_sol_reserves: int
    real_token_reserves: int
    token_total_supply: int
    token_program: str
    is_mayhem_mode: bool
    is_cashback_enabled: bool
    quote_mint: str
    virtual_quote_reserves: int

    @property
    def quote_is_sol(self) -> bool:
        return self.quote_mint in SOL_QUOTE_MINTS


@dataclass(frozen=True)
class TradeEvent:
    """A buy or sell on a bonding curve. Amounts are in base units (lamports, raw tokens)."""

    mint: str
    sol_amount: int
    token_amount: int
    is_buy: bool
    user: str
    timestamp: int
    virtual_sol_reserves: int
    virtual_token_reserves: int
    real_sol_reserves: int
    real_token_reserves: int
    creator: str
    # Only present in newer events; ``None`` means SOL.
    quote_mint: str | None = None

    @property
    def quote_is_sol(self) -> bool:
        return self.quote_mint is None or self.quote_mint in SOL_QUOTE_MINTS


@dataclass(frozen=True)
class CompleteEvent:
    """A bonding curve sold out and the coin migrates away from it."""

    user: str
    mint: str
    bonding_curve: str
    timestamp: int


PumpEvent = CreateEvent | TradeEvent | CompleteEvent


def _decode_create(reader: BorshReader) -> CreateEvent:
    return CreateEvent(
        name=reader.string(),
        symbol=reader.string(),
        uri=reader.string(),
        mint=reader.pubkey(),
        bonding_curve=reader.pubkey(),
        user=reader.pubkey(),
        creator=reader.pubkey(),
        timestamp=reader.i64(),
        virtual_token_reserves=reader.u64(),
        virtual_sol_reserves=reader.u64(),
        real_token_reserves=reader.u64(),
        token_total_supply=reader.u64(),
        token_program=reader.pubkey(),
        is_mayhem_mode=reader.bool(),
        is_cashback_enabled=reader.bool(),
        quote_mint=reader.pubkey(),
        virtual_quote_reserves=reader.u64(),
    )


def _decode_trade(reader: BorshReader) -> TradeEvent:
    mint = reader.pubkey()
    sol_amount = reader.u64()
    token_amount = reader.u64()
    is_buy = reader.bool()
    user = reader.pubkey()
    timestamp = reader.i64()
    virtual_sol = reader.u64()
    virtual_token = reader.u64()
    real_sol = reader.u64()
    real_token = reader.u64()
    reader.pubkey()  # fee_recipient
    reader.u64()  # fee_basis_points
    reader.u64()  # fee
    creator = reader.pubkey()
    quote_mint = _trade_quote_mint(reader)
    return TradeEvent(
        mint=mint,
        sol_amount=sol_amount,
        token_amount=token_amount,
        is_buy=is_buy,
        user=user,
        timestamp=timestamp,
        virtual_sol_reserves=virtual_sol,
        virtual_token_reserves=virtual_token,
        real_sol_reserves=real_sol,
        real_token_reserves=real_token,
        creator=creator,
        quote_mint=quote_mint,
    )


def _trade_quote_mint(reader: BorshReader) -> str | None:
    """Read the quote mint from the tail of a trade event.

    Older events end earlier; in that case the quote asset is SOL.
    """
    try:
        reader.u64()  # creator_fee_basis_points
        reader.u64()  # creator_fee
        reader.bool()  # track_volume
        reader.u64()  # total_unclaimed_tokens
        reader.u64()  # total_claimed_tokens
        reader.u64()  # current_sol_volume
        reader.i64()  # last_update_timestamp
        reader.string()  # ix_name
        reader.bool()  # mayhem_mode
        for _ in range(4):  # cashback and buyback: basis points and amount each
            reader.u64()
        shareholders = reader.u32()
        if shareholders > MAX_SHAREHOLDERS:
            raise DecodeError("implausible number of shareholders")
        for _ in range(shareholders):
            reader.pubkey()  # address
            reader.u16()  # share_bps
        return reader.pubkey()
    except DecodeError:
        return None


def _decode_complete(reader: BorshReader) -> CompleteEvent:
    return CompleteEvent(
        user=reader.pubkey(),
        mint=reader.pubkey(),
        bonding_curve=reader.pubkey(),
        timestamp=reader.i64(),
    )


_DECODERS = {
    CREATE_EVENT: _decode_create,
    TRADE_EVENT: _decode_trade,
    COMPLETE_EVENT: _decode_complete,
}


def decode_event(data: bytes) -> PumpEvent | None:
    """Decode one event payload. Unknown event types return ``None``.

    Raises :class:`~pumpfun_toolkit.errors.DecodeError` if a known event is
    truncated or malformed.
    """
    decoder = _DECODERS.get(data[:8])
    return decoder(BorshReader(data, 8)) if decoder else None


def extract_program_data(logs: list[str], program_id: str = PUMP_PROGRAM_ID) -> list[bytes]:
    """Return the ``Program data`` payloads written by ``program_id`` itself.

    The runtime logs ``Program <id> invoke [depth]`` on entry and
    ``Program <id> success`` or ``Program <id> failed: ...`` on exit. Tracking
    these lines tells which program is running when a data line appears.
    Lines that are not valid base64 are skipped.
    """
    stack: list[str] = []
    found: list[bytes] = []
    for line in logs:
        if line.startswith("Program data: "):
            if stack and stack[-1] == program_id:
                try:
                    found.append(base64.b64decode(line[14:], validate=True))
                except ValueError:
                    continue
            continue
        if not line.startswith("Program "):
            continue
        parts = line.split(" ")
        if len(parts) >= 4 and parts[2] == "invoke" and parts[3].startswith("["):
            stack.append(parts[1])
        elif (
            len(parts) >= 3
            and parts[2] in ("success", "failed:")
            and stack
            and stack[-1] == parts[1]
        ):
            stack.pop()
    return found


def decode_logs(logs: list[str]) -> tuple[list[PumpEvent], int]:
    """Decode all Pump.fun events in a transaction log.

    Returns the events and the number of Pump.fun payloads that could not be
    decoded.
    """
    events: list[PumpEvent] = []
    failures = 0
    for data in extract_program_data(logs):
        try:
            event = decode_event(data)
        except DecodeError:
            failures += 1
            continue
        if event is not None:
            events.append(event)
    return events, failures
