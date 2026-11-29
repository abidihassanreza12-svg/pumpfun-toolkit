"""pumpfun-toolkit: read-only Python tools for the Pump.fun program on Solana.

Decode program events from transaction logs, decode bonding curve accounts and
compute curve prices, inspect SPL Token / Token-2022 mints for dangerous
authorities and extensions, and run a heuristic token risk check.

The package never signs or sends transactions.
"""

from pumpfun_toolkit.constants import (
    IDL_COMMIT,
    LAMPORTS_PER_SOL,
    PUMP_PROGRAM_ID,
    TOKEN_2022_PROGRAM_ID,
    TOKEN_PROGRAM_ID,
)
from pumpfun_toolkit.curve import (
    BondingCurveAccount,
    CurveState,
    bonding_curve_address,
    decode_bonding_curve,
)
from pumpfun_toolkit.errors import (
    DecodeError,
    InvalidRpcUrlError,
    MethodNotAllowedError,
    MintDecodeError,
    PumpfunToolkitError,
    SolanaRpcError,
)
from pumpfun_toolkit.events import (
    CompleteEvent,
    CreateEvent,
    PumpEvent,
    TradeEvent,
    decode_event,
    decode_logs,
    extract_program_data,
)
from pumpfun_toolkit.mint import MintInfo, parse_mint
from pumpfun_toolkit.redact import redact_url
from pumpfun_toolkit.risk import Assessment, Finding, SecurityInputs, assess
from pumpfun_toolkit.rpc import SolanaRpcClient

__version__ = "0.1.0"

__all__ = [
    "IDL_COMMIT",
    "LAMPORTS_PER_SOL",
    "PUMP_PROGRAM_ID",
    "TOKEN_2022_PROGRAM_ID",
    "TOKEN_PROGRAM_ID",
    "Assessment",
    "BondingCurveAccount",
    "CompleteEvent",
    "CreateEvent",
    "CurveState",
    "DecodeError",
    "Finding",
    "InvalidRpcUrlError",
    "MethodNotAllowedError",
    "MintDecodeError",
    "MintInfo",
    "PumpEvent",
    "PumpfunToolkitError",
    "SecurityInputs",
    "SolanaRpcClient",
    "SolanaRpcError",
    "TradeEvent",
    "__version__",
    "assess",
    "bonding_curve_address",
    "decode_bonding_curve",
    "decode_event",
    "decode_logs",
    "extract_program_data",
    "parse_mint",
    "redact_url",
]
