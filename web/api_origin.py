"""Validate the configured API address before sending a session."""

import re
from urllib.parse import urlsplit


def api_origin(url):
    """Accept a configured HTTP(S) origin without credentials or a path."""
    if not isinstance(url, str) or re.search(r"[\x00-\x20\x7f\\?#]", url):
        return None
    try:
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.path not in ("", "/")
            or parts.port == 0
        ):
            return None
    except ValueError:
        return None
    return url.rstrip("/")
