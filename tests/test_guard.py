"""Tests for the private-address guard (``app.guard``)."""

import asyncio
import ipaddress

import pytest

from app.guard import (
    ALLOW_PRIVATE_ENV,
    TARGET_NOT_ALLOWED,
    TargetNotAllowedError,
    _ipv4_from_int,
    _parse_ipv4_part,
    _parse_legacy_ipv4,
    check_url,
)


async def _public_resolver(host: str) -> list[str]:
    """A resolver stub that answers every name with a public address."""
    return ["93.184.216.34"]


# ---------------------------------------------------------------------------
# Hostile spellings: every one must be refused.
# ---------------------------------------------------------------------------

HOSTILE_URLS = [
    # IPv4 private (RFC 1918)
    "http://10.0.0.1/",
    "http://10.255.255.255/",
    "https://172.16.0.1/",
    "http://172.31.255.255/",
    "https://192.168.0.1/",
    "http://192.168.1.1/",
    # IPv4 loopback
    "http://127.0.0.1/",
    "http://127.0.0.2/",
    "http://127.255.255.255/",
    # IPv4 link-local (metadata service included)
    "http://169.254.169.254/latest/meta-data/",
    "http://169.254.1.1/",
    # Carrier-grade NAT
    "http://100.64.0.1/",
    "http://100.127.255.255/",
    # Multicast
    "http://224.0.0.1/",
    "http://239.255.255.255/",
    # Unspecified
    "http://0.0.0.0/",
    # Reserved
    "http://240.0.0.1/",
    "http://255.255.255.255/",
    "http://192.0.0.1/",
    "http://192.0.2.1/",
    "http://198.18.0.1/",
    "http://198.51.100.1/",
    "http://203.0.113.1/",
    # Decimal / octal / hex IPv4 spellings
    "http://2130706433/",  # decimal -> 127.0.0.1
    "http://017700000001/",  # octal -> 127.0.0.1
    "http://0x7f000001/",  # hex -> 127.0.0.1
    "http://0177.0.0.1/",  # dotted octal -> 127.0.0.1
    "http://0x7f.0.0.1/",  # dotted hex -> 127.0.0.1
    "http://127.1/",  # inet_aton shorthand -> 127.0.0.1
    "http://0x0a000001/",  # hex -> 10.0.0.1
    # IPv6 loopback / unspecified
    "http://[::1]/",
    "http://[::]/",
    # IPv6 unique-local
    "http://[fc00::1]/",
    "http://[fd00::1]/",
    # IPv6 link-local
    "http://[fe80::1]/",
    # IPv6 multicast
    "http://[ff02::1]/",
    # IPv6 reserved / discard / documentation
    "http://[100::1]/",
    "http://[2001:db8::1]/",
    "http://[64:ff9b::1]/",
    # IPv4-mapped IPv6
    "http://[::ffff:127.0.0.1]/",
    "http://[::ffff:192.168.1.1]/",
    "http://[::ffff:10.0.0.1]/",
    "http://[::ffff:7f00:1]/",  # hex form of the mapped loopback
    # Non-http(s) schemes, however ordinary the host
    "ftp://example.com/",
    "file:///etc/passwd",
    "gopher://example.com/",
    "ssh://example.com/",
    "data:text/html,hello",
    "javascript:alert(1)",
    "ws://example.com/",
    "wss://example.com/",
    # Host with no scheme at all
    "example.com",
]


@pytest.mark.parametrize("url", HOSTILE_URLS)
async def test_hostile_urls_are_refused(url):
    """Each hostile spelling raises a typed refusal with the stable code."""
    with pytest.raises(TargetNotAllowedError) as excinfo:
        await check_url(url, _public_resolver)

    assert excinfo.value.code == TARGET_NOT_ALLOWED
    assert TARGET_NOT_ALLOWED in str(excinfo.value)


# ---------------------------------------------------------------------------
# Ordinary spellings: every one must be allowed.
# ---------------------------------------------------------------------------

ORDINARY_URLS = [
    "http://example.com/",
    "https://example.com/",
    "http://www.wikipedia.org/",
    "https://sub.domain.test.example.com/",
    "https://github.com/",
    "http://8.8.8.8/",
    "https://1.1.1.1/",
    "http://9.9.9.9/",
    "https://208.67.222.222/",
    "http://93.184.216.34/",
    "https://149.112.112.112/",
    "https://[2606:4700:4700::1111]/",
    "http://[2001:4860:4860::8888]/",
    "https://[2600:9000::1]/",
    "http://185.199.108.153/",
    "https://example.com/path?x=1&y=2",  # query string on an ordinary host
]


@pytest.mark.parametrize("url", ORDINARY_URLS)
async def test_ordinary_urls_are_allowed(url):
    """Each ordinary spelling passes through the guard without an error."""
    await check_url(url, _public_resolver)


async def test_name_resolving_to_public_and_private_is_refused():
    """A name with any private address among its results is refused."""

    async def mixed_resolver(host: str) -> list[str]:
        return ["93.184.216.34", "10.0.0.1"]

    with pytest.raises(TargetNotAllowedError):
        await check_url("http://example.com/", mixed_resolver)


async def test_name_resolving_to_only_public_is_allowed():
    """A name that resolves exclusively to public addresses is allowed."""

    async def public_resolver(host: str) -> list[str]:
        return ["93.184.216.34", "1.1.1.1"]

    await check_url("http://example.com/", public_resolver)


async def test_env_switch_is_read_at_call_time(monkeypatch):
    """The off switch is consulted on every call, not at import time."""
    monkeypatch.delenv(ALLOW_PRIVATE_ENV, raising=False)
    with pytest.raises(TargetNotAllowedError):
        await check_url("http://127.0.0.1/", _public_resolver)

    monkeypatch.setenv(ALLOW_PRIVATE_ENV, "1")
    # Hostile URL now passes because the guard is off.
    await check_url("http://127.0.0.1/", _public_resolver)

    monkeypatch.setenv(ALLOW_PRIVATE_ENV, "0")
    with pytest.raises(TargetNotAllowedError):
        await check_url("http://127.0.0.1/", _public_resolver)


async def test_resolver_timeout_refuses():
    """A resolver that hangs past the bound refuses the URL."""

    async def slow_resolver(host: str) -> list[str]:
        await asyncio.sleep(0.5)
        return ["93.184.216.34"]

    with pytest.raises(TargetNotAllowedError):
        await check_url("http://example.com/", slow_resolver, resolve_timeout=0.01)


async def test_resolver_error_refuses():
    """A resolver that raises refuses the URL (fail closed)."""

    async def broken_resolver(host: str) -> list[str]:
        raise OSError("no route to host")

    with pytest.raises(TargetNotAllowedError):
        await check_url("http://example.com/", broken_resolver)


async def test_resolver_empty_result_refuses():
    """A name that resolves to nothing refuses the URL."""

    async def empty_resolver(host: str) -> list[str]:
        return []

    with pytest.raises(TargetNotAllowedError):
        await check_url("http://example.com/", empty_resolver)


async def test_error_does_not_leak_resolved_address_or_query():
    """The refusal message never contains the resolved address or the query."""

    resolved_address = "10.20.30.40"
    secret = "token=supersecretvalue"

    async def private_resolver(host: str) -> list[str]:
        return [resolved_address]

    with pytest.raises(TargetNotAllowedError) as excinfo:
        await check_url(f"http://example.com/?{secret}", private_resolver)

    message = str(excinfo.value)
    assert resolved_address not in message
    assert "10.20.30.40" not in message
    assert secret not in message
    assert "supersecretvalue" not in message


async def test_literal_refusal_does_not_leak_query():
    """A refused literal URL never echoes its query string either."""
    with pytest.raises(TargetNotAllowedError) as excinfo:
        await check_url("http://169.254.169.254/?token=hello123", _public_resolver)

    message = str(excinfo.value)
    assert "hello123" not in message
    assert "token" not in message


async def test_url_without_host_is_refused():
    with pytest.raises(TargetNotAllowedError) as excinfo:
        await check_url("http:///path", _public_resolver)

    assert excinfo.value.code == TARGET_NOT_ALLOWED
    assert excinfo.value.detail == "URL has no host"


@pytest.mark.parametrize(
    "result",
    [
        "93.184.216.34",
        b"93.184.216.34",
        ipaddress.IPv4Address("93.184.216.34"),
        [b"93.184.216.34"],
        [ipaddress.IPv4Address("93.184.216.34")],
        [ipaddress.IPv6Address("2606:4700:4700::1111")],
    ],
)
async def test_resolver_accepts_scalar_and_typed_address_results(result):
    async def resolver(host: str):
        return result

    await check_url("http://example.com/", resolver)


@pytest.mark.parametrize(
    "result",
    [
        "127.0.0.1",
        b"10.0.0.1",
        ipaddress.IPv4Address("169.254.169.254"),
        ipaddress.IPv6Address("::1"),
    ],
)
async def test_resolver_scalar_private_address_is_refused(result):
    async def resolver(host: str):
        return result

    with pytest.raises(TargetNotAllowedError) as excinfo:
        await check_url("http://example.com/", resolver)

    assert excinfo.value.code == TARGET_NOT_ALLOWED
    assert excinfo.value.detail == "host resolves to a non-public address"


@pytest.mark.parametrize("result", [["not-an-ip"], object()])
async def test_resolver_unusable_result_fails_closed(result):
    async def resolver(host: str):
        return result

    with pytest.raises(TargetNotAllowedError) as excinfo:
        await check_url("http://example.com/?token=secret", resolver)

    assert excinfo.value.code == TARGET_NOT_ALLOWED
    assert excinfo.value.detail == "host resolution failed"
    assert "not-an-ip" not in str(excinfo.value)
    assert "secret" not in str(excinfo.value)


@pytest.mark.parametrize(
    ("part", "expected"),
    [
        ("", None),
        ("0o177", 127),
        ("0xnot-hex", None),
        ("09", None),
    ],
)
def test_ipv4_part_edge_cases(part, expected):
    assert _parse_ipv4_part(part) == expected


def test_ipv4_integer_out_of_range_is_rejected():
    assert _ipv4_from_int(0x100000000) is None


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("::1", None),
        ("256.1", None),
        ("1.16777216", None),
        ("1.256.1", None),
        ("1.2.65536", None),
        ("127.0.1", ipaddress.IPv4Address("127.0.0.1")),
        ("1.2.3.256", None),
        ("example.com", None),
    ],
)
def test_legacy_ipv4_edge_cases(host, expected):
    assert _parse_legacy_ipv4(host) == expected
