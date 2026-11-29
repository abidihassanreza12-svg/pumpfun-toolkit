"""Helpers for untrusted text from the chain."""


def clean_text(value: str, max_length: int) -> str:
    """Remove non-printable characters from untrusted text and truncate it.

    Token names, symbols and URIs are chosen by whoever creates the token. Strip
    control characters (including terminal escape sequences' ESC byte) before
    logging or displaying them.
    """
    cleaned = "".join(ch for ch in value if ch.isprintable()).strip()
    return cleaned[:max_length]
