"""The client IP used for lockouts (django-axes) and the audit log.

Rule: `TRUSTED_PROXY_COUNT` (env `DJANGO_PROXY_COUNT`) is the number of reverse proxies in
front of Gunicorn, each of which appends one entry to X-Forwarded-For.

- 0: use REMOTE_ADDR and ignore X-Forwarded-For entirely (a client could write anything there).
- N: the client is the N-th entry from the right. Entries further left were written by the
  client or by proxies we don't control, so they are never trusted.

If the header has fewer than N entries, the request didn't come through all of our proxies,
and the result is None rather than a guess.
"""

import ipaddress

from django.conf import settings
from django.http import HttpRequest


def _valid_ip(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def client_ip(request: HttpRequest) -> str | None:
    proxy_count = settings.TRUSTED_PROXY_COUNT
    if proxy_count <= 0:
        return _valid_ip(request.META.get("REMOTE_ADDR"))
    forwarded = [
        entry.strip()
        for entry in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
        if entry.strip()
    ]
    if len(forwarded) < proxy_count:
        return None
    return _valid_ip(forwarded[-proxy_count])
