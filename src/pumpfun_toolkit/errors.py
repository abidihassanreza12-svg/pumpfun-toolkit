"""Exception hierarchy.

Every exception raised on purpose by this package derives from
:class:`PumpfunToolkitError`, so callers can catch them all with one clause.
"""

from typing import Any


class PumpfunToolkitError(Exception):
    """Base class for all errors raised by ``pumpfun_toolkit``."""


class DecodeError(PumpfunToolkitError, ValueError):
    """The bytes do not match the expected layout."""


class MintDecodeError(PumpfunToolkitError, ValueError):
    """The data is not a readable SPL Token or Token-2022 mint account."""


class SolanaRpcError(PumpfunToolkitError):
    """The RPC node is unreachable or returned an error.

    ``details`` holds machine-readable context (method name, RPC error code,
    number of attempts). It never contains the endpoint URL, because that URL
    may embed an API key.
    """

    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class MethodNotAllowedError(PumpfunToolkitError):
    """The RPC method is not on the read-only allowlist."""


class InvalidRpcUrlError(PumpfunToolkitError, ValueError):
    """The RPC endpoint is not an absolute ``http://`` or ``https://`` URL.

    The message never repeats the URL, because it may embed an API key.
    """
