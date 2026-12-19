"""Client IP resolution for lockouts and the audit log (apps/core/client_ip.py)."""

import pytest
from django.test import RequestFactory, override_settings

from apps.core.client_ip import client_ip

rf = RequestFactory()


@pytest.mark.parametrize(
    ("proxies", "xff", "remote", "expected"),
    [
        # No proxy: X-Forwarded-For is ignored, whatever the client writes in it.
        (0, "", "192.0.2.1", "192.0.2.1"),
        (0, "6.6.6.6", "192.0.2.1", "192.0.2.1"),
        # One proxy (Caddy/Nginx) appends the real client.
        (1, "203.0.113.5", "10.0.0.2", "203.0.113.5"),
        (1, "6.6.6.6, 203.0.113.5", "10.0.0.2", "203.0.113.5"),  # spoof attempt ignored
        (1, " 203.0.113.5 ", "10.0.0.2", "203.0.113.5"),
        # Two proxies (e.g. a load balancer, then Caddy).
        (2, "203.0.113.5, 198.51.100.7", "10.0.0.2", "203.0.113.5"),
        (2, "6.6.6.6, 203.0.113.5, 198.51.100.7", "10.0.0.2", "203.0.113.5"),
        # Not through all our proxies, or junk: no guess.
        (1, "", "10.0.0.2", None),
        (2, "203.0.113.5", "10.0.0.2", None),
        (1, "not-an-ip", "10.0.0.2", None),
        (0, "", "", None),
        # IPv6
        (1, "2001:db8::1", "10.0.0.2", "2001:db8::1"),
    ],
)
def test_client_ip(proxies: int, xff: str, remote: str, expected: str | None) -> None:
    meta = {"REMOTE_ADDR": remote}
    if xff:
        meta["HTTP_X_FORWARDED_FOR"] = xff
    with override_settings(TRUSTED_PROXY_COUNT=proxies):
        assert client_ip(rf.get("/", **meta)) == expected
