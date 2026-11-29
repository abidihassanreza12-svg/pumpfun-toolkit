"""A minimal, bounds-checked Borsh reader."""

import struct

from solders.pubkey import Pubkey

from pumpfun_toolkit.errors import DecodeError

# Upper bound for a single Borsh string. Token names, symbols and URIs are far
# shorter; anything longer is treated as corrupt input instead of being allocated.
MAX_STRING_BYTES = 2048


class BorshReader:
    """Reads Borsh-encoded fields one after another.

    Every read checks the remaining length first and raises :class:`DecodeError`
    instead of returning partial data.
    """

    def __init__(self, data: bytes, offset: int = 0) -> None:
        self._data = data
        self._offset = offset

    @property
    def remaining(self) -> int:
        return len(self._data) - self._offset

    def take(self, size: int) -> bytes:
        """Return the next ``size`` raw bytes."""
        if size < 0 or self.remaining < size:
            raise DecodeError("data ends prematurely")
        chunk = self._data[self._offset : self._offset + size]
        self._offset += size
        return chunk

    def u8(self) -> int:
        return self.take(1)[0]

    def bool(self) -> bool:
        value = self.u8()
        if value > 1:
            raise DecodeError("invalid boolean value")
        return value == 1

    def u16(self) -> int:
        return struct.unpack("<H", self.take(2))[0]

    def u32(self) -> int:
        return struct.unpack("<I", self.take(4))[0]

    def u64(self) -> int:
        return struct.unpack("<Q", self.take(8))[0]

    def i64(self) -> int:
        return struct.unpack("<q", self.take(8))[0]

    def pubkey(self) -> str:
        return str(Pubkey.from_bytes(self.take(32)))

    def string(self) -> str:
        length = self.u32()
        if length > MAX_STRING_BYTES:
            raise DecodeError("string is implausibly long")
        try:
            return self.take(length).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DecodeError("string is not valid UTF-8") from exc
