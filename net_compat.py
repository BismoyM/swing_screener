# ─────────────────────────────────────────────────────────────
# net_compat.py — network-layer compatibility shims (stdlib only, no repo imports)
# ─────────────────────────────────────────────────────────────
"""Make outbound HTTP behave the same way curl does.

WHY THIS EXISTS
---------------
DNS for several data providers — notably Angel One's AWS ap-south-1 endpoints —
returns AAAA (IPv6) records ahead of A records, but IPv6 egress from this host
does not actually reach them. curl survives because it implements Happy Eyeballs
(RFC 8305): it races both address families and uses whichever answers. Python's
socket layer does not race — it takes the first address `getaddrinfo` returns and
blocks until the timeout expires.

The observable symptom is the misleading "curl works but Python hangs":

    curl   https://margincalculator.angelbroking.com/.../OpenAPIScripMaster.json
           → 35.7 MB in 0.96 s
    urllib same URL
           → _ssl.c:1130 handshake operation timed out, after 30 s, every call

This produced 526 consecutive failed scrip-master downloads (0 successes), each
burning a 30 s timeout, which in turn starved the intraday scan loop.

A host-level fix works:

    /etc/gai.conf:  precedence ::ffff:0:0/96  100

but it is NOT version-controlled — it is lost on a host rebuild, absent inside a
container, and missing on any other machine this repo is cloned to. Keeping the
preference in the application makes it travel with the code.

WHAT THIS DOES NOT DO
---------------------
It does not disable IPv6. IPv6 addresses are still returned and are still used as
a fallback for hosts that are only reachable over v6 (IPv6 to google.com and
cloudflare.com works fine from here — the breakage is specific to the provider).
Only the *ordering* changes, so IPv4 is attempted first.

Escape hatch: set SWING_PREFER_IPV4=0 to leave resolution untouched.
"""

import os
import socket

_FLAG = "_swing_ipv4_preferred"


def ipv4_preferred() -> bool:
    """True if the getaddrinfo ordering shim is currently installed."""
    return bool(getattr(socket.getaddrinfo, _FLAG, False))


def prefer_ipv4() -> bool:
    """Reorder getaddrinfo results so IPv4 is tried before IPv6.

    Idempotent — calling it repeatedly installs the shim at most once. Returns
    True if this call installed it, False if it was already active or disabled
    via SWING_PREFER_IPV4=0.
    """
    if os.environ.get("SWING_PREFER_IPV4", "1").strip().lower() in ("0", "false", "no"):
        return False
    if ipv4_preferred():
        return False

    _original = socket.getaddrinfo

    def _getaddrinfo_ipv4_first(*args, **kwargs):
        results = _original(*args, **kwargs)
        # sorted() is stable, so ordering *within* each family is preserved and
        # IPv6 entries simply move after the IPv4 ones rather than being dropped.
        return sorted(results, key=lambda r: 0 if r[0] == socket.AF_INET else 1)

    setattr(_getaddrinfo_ipv4_first, _FLAG, True)
    setattr(_getaddrinfo_ipv4_first, "_original", _original)
    socket.getaddrinfo = _getaddrinfo_ipv4_first
    return True


def restore() -> bool:
    """Uninstall the shim (used by tests). Returns True if something was removed."""
    original = getattr(socket.getaddrinfo, "_original", None)
    if original is None:
        return False
    socket.getaddrinfo = original
    return True
