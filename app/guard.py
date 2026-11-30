"""Private-address guard for screenshot targets.

Before Chromium navigates to a URL we must make sure the target is a
public, ordinary web destination and not something the host machine can
reach internally (localhost, RFC 1918 networks, the cloud metadata
service, and so on). This module exposes a single pure function,
:func:`check_url`, that refuses such targets.

The function never talks to the network itself: host-name resolution is
handed to an injected ``resolver`` so callers (and tests) fully control
what a name resolves to. The resolver call is wrapped in a bounded
timeout, so a resolver that hangs refuses the URL just like a hostile
address does.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
from typing import Awaitable, Callable, Iterable, Optional, Union
from urllib.parse import urlparse

#: Environment variable that disables the guard. Set to ``1`` to allow
#: self-hosters to capture their own intranet. Read at call time so the
#: switch can be flipped without restarting the process.
ALLOW_PRIVATE_ENV = "CHROMIUM_SCREENSHOTS_ALLOW_PRIVATE"

#: Stable refusal code carried by every :class:`TargetNotAllowedError`.
TARGET_NOT_ALLOWED = "target_not_allowed"

#: Default bound (in seconds) on a single resolver call.
DEFAULT_RESOLVE_TIMEOUT = 5.0

IPvAnyAddress = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]
AddressValue = Union[str, bytes, IPvAnyAddress]

#: A resolver maps a host name to one address or an iterable of addresses.
#: It must be awaitable so ``check_url`` can bound its running time.
Resolver = Callable[
    [str],
    Awaitable[Union[AddressValue, Iterable[AddressValue]]],
]


class TargetNotAllowedError(Exception):
    """Raised when a URL must not be captured.

    The message deliberately never contains the resolved address (or the
    URL's query string), so a refusal cannot be used as an oracle that
    leaks which internal address a name pointed at.
    """

    #: Stable machine-readable refusal code.
    code = TARGET_NOT_ALLOWED

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(f"{TARGET_NOT_ALLOWED}: {detail}")


def _guard_enabled() -> bool:
    """Whether the private-address guard is active (default on)."""
    value = os.environ.get(ALLOW_PRIVATE_ENV, "").strip().lower()
    return value not in {"1", "true", "yes", "on"}


def _parse_ipv4_part(part: str) -> Optional[int]:
    """Parse one octet (or larger chunk) of an IPv4 literal.

    Understands the same spellings ``inet_aton`` accepts: decimal, octal
    (leading ``0``) and hexadecimal (``0x``) notation.
    """
    part = part.strip()
    if not part:
        return None
    lower = part.lower()
    try:
        if lower.startswith("0x"):
            return int(lower, 16)
        if lower.startswith("0o"):
            return int(lower, 8)
        if len(part) > 1 and part[0] == "0" and part.isdigit():
            # Leading zero marks octal, matching inet_aton semantics.
            return int(part, 8)
        if part.isdigit():
            return int(part, 10)
    except ValueError:
        return None
    return None


def _ipv4_from_int(value: int) -> Optional[ipaddress.IPv4Address]:
    if not 0 <= value <= 0xFFFFFFFF:
        return None
    return ipaddress.IPv4Address(value)


def _parse_legacy_ipv4(host: str) -> Optional[ipaddress.IPv4Address]:
    """Parse a dotted, decimal, octal or hex IPv4 literal.

    Returns ``None`` when ``host`` is not an IPv4 literal in any of
    these spellings (e.g. an ordinary host name). This is what refuses
    the ``2130706433`` / ``017700000001`` / ``0x7f000001`` /
    ``0x7f.0.0.1`` / ``127.1`` families of SSRF bypass.
    """
    text = host.strip()
    if not text or ":" in text:
        return None

    if "." in text:
        parts = text.split(".")
        if len(parts) > 4:
            return None
        values: list[int] = []
        for part in parts:
            parsed = _parse_ipv4_part(part)
            if parsed is None:
                return None
            values.append(parsed)

        if len(values) == 1:
            return _ipv4_from_int(values[0])
        if len(values) == 2:
            if not (0 <= values[0] <= 255 and 0 <= values[1] <= 0xFFFFFF):
                return None
            return ipaddress.IPv4Address((values[0] << 24) | values[1])
        if len(values) == 3:
            if not (0 <= values[0] <= 255 and 0 <= values[1] <= 255 and 0 <= values[2] <= 0xFFFF):
                return None
            return ipaddress.IPv4Address((values[0] << 24) | (values[1] << 16) | values[2])
        if not all(0 <= value <= 255 for value in values):
            return None
        return ipaddress.IPv4Address(bytes(values))

    parsed = _parse_ipv4_part(text)
    if parsed is None:
        return None
    return _ipv4_from_int(parsed)


def _parse_ip_address(host: str) -> Optional[IPvAnyAddress]:
    """Parse ``host`` as an IPv4 or IPv6 address in any spelling."""
    try:
        return ipaddress.ip_address(host.strip())
    except ValueError:
        return _parse_legacy_ipv4(host)


def _normalize_address(value: AddressValue) -> Optional[IPvAnyAddress]:
    """Turn a resolver result into an ``ipaddress`` object."""
    if isinstance(value, (ipaddress.IPv4Address, ipaddress.IPv6Address)):
        return value
    if isinstance(value, bytes):
        value = value.decode("ascii", "ignore")
    return _parse_ip_address(str(value).strip())


def _is_blocked(address: IPvAnyAddress) -> bool:
    """Whether an address is loopback, private, link-local or reserved."""
    # IPv4-mapped IPv6 (``::ffff:127.0.0.1``) must be judged by its
    # embedded IPv4 address, so unwrap it first.
    if isinstance(address, ipaddress.IPv6Address):
        mapped = address.ipv4_mapped
        if mapped is not None:
            address = mapped

    if address.is_multicast:
        return True
    if address.is_reserved:
        return True
    # ``is_global`` is False for loopback, RFC 1918, link-local,
    # carrier-grade NAT, unique-local, unspecified and reserved space.
    return not address.is_global


async def check_url(
    url: str,
    resolver: Resolver,
    *,
    resolve_timeout: Optional[float] = None,
) -> None:
    """Refuse a URL whose target is not a public, ordinary web address.

    Raises :class:`TargetNotAllowedError` when the URL must not be
    captured; returns ``None`` when it is safe. Only ``http`` and
    ``https`` schemes are accepted, and a host that is (or resolves to)
    any non-public address — loopback, RFC 1918, link-local (including
    the ``169.254.169.254`` metadata address), carrier-grade NAT,
    unique-local, multicast, unspecified or reserved — is refused, in
    IPv4, IPv6 and IPv4-mapped IPv6 form. Resolution goes through the
    injected ``resolver`` and is bounded by ``resolve_timeout``: a host
    that cannot be verified in time is refused.

    Set ``CHROMIUM_SCREENSHOTS_ALLOW_PRIVATE=1`` to disable the guard.
    """
    if not _guard_enabled():
        return

    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise TargetNotAllowedError("scheme must be http or https")

    host = parsed.hostname
    if not host:
        raise TargetNotAllowedError("URL has no host")

    literal = _parse_ip_address(host)
    if literal is not None:
        if _is_blocked(literal):
            raise TargetNotAllowedError("host is a non-public address")
        return

    timeout = DEFAULT_RESOLVE_TIMEOUT if resolve_timeout is None else resolve_timeout

    try:
        resolved = await asyncio.wait_for(resolver(host), timeout=timeout)
    except (asyncio.TimeoutError, TimeoutError):
        raise TargetNotAllowedError("host resolution timed out")
    except Exception:
        raise TargetNotAllowedError("host resolution failed")

    if isinstance(resolved, (str, bytes, ipaddress.IPv4Address, ipaddress.IPv6Address)):
        addresses = [resolved]
    else:
        try:
            addresses = list(resolved)
        except Exception:
            raise TargetNotAllowedError("host resolution failed") from None

    if not addresses:
        raise TargetNotAllowedError("host did not resolve to any address")

    for value in addresses:
        address = _normalize_address(value)
        if address is None:
            raise TargetNotAllowedError("host resolution failed")
        if _is_blocked(address):
            raise TargetNotAllowedError("host resolves to a non-public address")
