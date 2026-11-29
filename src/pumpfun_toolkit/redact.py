"""Masking of RPC endpoint URLs.

RPC providers put API keys into the URL: into the query (``?api-key=...``), into
the path (``/v2/<key>``) or into the user info (``https://user:token@host``).
This module turns such a URL into a form that is safe to show and keeps its
secret parts out of the log lines written by ``httpx``.

:func:`redact_url` is public. The log filter is internal: ``SolanaRpcClient``
installs it on the ``httpx`` logger only when you pass in your own
``httpx.AsyncClient`` (see the README section "API keys and logging").
"""

import logging
import threading

import httpx

REDACTED = "***"
INVALID_URL = "<invalid URL>"

# Path segments and query values shorter than this are not treated as secrets
# ("v2", "rpc", "mainnet"); real API keys are much longer.
MIN_SECRET_LENGTH = 8

_HTTPX_LOGGER = "httpx"


def _has_secret_parts(url: httpx.URL) -> bool:
    return bool(url.query or url.userinfo or url.fragment or url.path not in ("", "/"))


def redact_url(url: "str | httpx.URL") -> str:
    """Return ``url`` with everything except scheme, host and port masked.

    ``https://mainnet.helius-rpc.com/?api-key=abc`` becomes
    ``https://mainnet.helius-rpc.com/***``. A URL without user info, path or
    query is returned unchanged. Anything that is not an absolute URL becomes
    ``"<invalid URL>"``, so the input is never echoed.
    """
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, TypeError):
        return INVALID_URL
    if not parsed.scheme or not parsed.host:
        return INVALID_URL
    if not _has_secret_parts(parsed):
        return str(parsed)
    return f"{parsed.scheme}://{parsed.netloc.decode('ascii')}/{REDACTED}"


def secret_replacements(url: "str | httpx.URL") -> tuple[tuple[str, str], ...]:
    """Pairs of (secret text, replacement) for one endpoint URL, longest first.

    The complete URL (as given and as ``httpx`` prints it) is replaced by its
    redacted form; user name, password, path segments and query values of at
    least :data:`MIN_SECRET_LENGTH` characters are replaced by ``***``, in both
    decoded and percent-encoded spelling.
    """
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, TypeError):
        return ()
    if not _has_secret_parts(parsed):
        return ()
    display = redact_url(parsed)
    pairs: dict[str, str] = {str(url): display, str(parsed): display}

    tokens = {parsed.username, parsed.password, parsed.userinfo.decode("ascii")}
    tokens.update(parsed.path.split("/"))
    tokens.update(parsed.raw_path.decode("ascii").split("?")[0].split("/"))
    query = parsed.query.decode("ascii")
    tokens.add(query)
    for part in query.split("&"):
        tokens.update(part.split("=", 1))
    for _, value in parsed.params.multi_items():
        tokens.add(value)
    for token in tokens:
        if len(token) >= MIN_SECRET_LENGTH and token not in pairs:
            pairs[token] = REDACTED
    return tuple(sorted(pairs.items(), key=lambda pair: len(pair[0]), reverse=True))


def mask(text: str, replacements: tuple[tuple[str, str], ...]) -> str:
    """Replace every secret of ``replacements`` in ``text``."""
    for secret, replacement in replacements:
        text = text.replace(secret, replacement)
    return text


class SecretLogFilter(logging.Filter):
    """Rewrites log records that contain a registered endpoint secret.

    Records without such a secret pass through untouched, including their
    ``msg`` and ``args``. The filter never drops a record.
    """

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._replacements: tuple[tuple[str, str], ...] = ()

    def register(self, replacements: tuple[tuple[str, str], ...]) -> None:
        with self._lock:
            merged = dict(self._replacements)
            merged.update(replacements)
            self._replacements = tuple(
                sorted(merged.items(), key=lambda pair: len(pair[0]), reverse=True)
            )

    def filter(self, record: logging.LogRecord) -> bool:
        replacements = self._replacements
        if not replacements:
            return True
        try:
            message = record.getMessage()
        except Exception:  # a broken record: leave it to logging's own error handling
            return True
        masked = mask(message, replacements)
        if masked != message:
            record.msg, record.args = masked, ()
        return True


_LOG_FILTER = SecretLogFilter()


def protect_httpx_log(replacements: tuple[tuple[str, str], ...]) -> None:
    """Register secrets and make sure the filter sits on the ``httpx`` logger.

    The filter is added once. It changes neither levels nor handlers, and it
    only rewrites records that contain one of the registered secrets.
    """
    if not replacements:
        return
    _LOG_FILTER.register(replacements)
    logger = logging.getLogger(_HTTPX_LOGGER)
    if _LOG_FILTER not in logger.filters:
        logger.addFilter(_LOG_FILTER)
