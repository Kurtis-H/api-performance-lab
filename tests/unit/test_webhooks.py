"""Signing and checking webhooks, and refusing URLs that point inside (SSRF)."""

from __future__ import annotations

import socket

import pytest

from app import webhooks

SECRET = webhooks.new_secret()
BODY = b'{"type":"order.placed","data":{"order_id":1}}'


def signed(body: bytes = BODY, ts: int = 1_700_000_000, msg_id: str = "msg_1") -> dict[str, str]:
    return {
        "webhook-id": msg_id,
        "webhook-timestamp": str(ts),
        "webhook-signature": webhooks.sign(SECRET, msg_id, ts, body),
    }


def test_a_signed_delivery_verifies() -> None:
    assert webhooks.verify(SECRET, signed(), BODY, now=1_700_000_010) == "msg_1"


def test_header_names_are_case_insensitive() -> None:
    headers = {k.title(): v for k, v in signed().items()}
    assert webhooks.verify(SECRET, headers, BODY, now=1_700_000_000) == "msg_1"


@pytest.mark.parametrize(
    ("headers", "body", "now"),
    [
        pytest.param(signed(), BODY + b" ", 1_700_000_000, id="body changed"),
        pytest.param(
            signed(msg_id="msg_2") | {"webhook-id": "msg_1"}, BODY, 1_700_000_000, id="id swapped"
        ),
        pytest.param(
            signed() | {"webhook-timestamp": "1700000001"}, BODY, 1_700_000_000, id="time changed"
        ),
        pytest.param(signed(), BODY, 1_700_000_301, id="replayed after 5 minutes"),
        pytest.param(signed(), BODY, 1_699_999_699, id="from 5 minutes in the future"),
        pytest.param({"webhook-id": "msg_1"}, BODY, 1_700_000_000, id="headers missing"),
        pytest.param(
            signed() | {"webhook-timestamp": "soon"},
            BODY,
            1_700_000_000,
            id="timestamp not a number",
        ),
    ],
)
def test_a_changed_or_stale_delivery_is_refused(headers, body: bytes, now: int) -> None:
    with pytest.raises(webhooks.InvalidSignature):
        webhooks.verify(SECRET, headers, body, now=now)


def test_another_secret_doesnt_verify() -> None:
    with pytest.raises(webhooks.InvalidSignature):
        webhooks.verify(webhooks.new_secret(), signed(), BODY, now=1_700_000_000)


def test_any_one_of_several_signatures_will_do() -> None:
    """While a secret is rotated, both signatures are sent."""
    headers = signed()
    old = webhooks.sign(webhooks.new_secret(), "msg_1", 1_700_000_000, BODY)
    headers["webhook-signature"] = f"{old} {headers['webhook-signature']}"
    assert webhooks.verify(SECRET, headers, BODY, now=1_700_000_000) == "msg_1"


def test_each_secret_is_new() -> None:
    assert len({webhooks.new_secret() for _ in range(50)}) == 50


@pytest.mark.parametrize(
    "url",
    [
        "http://partner.example/hook",
        "ftp://partner.example/hook",
        "https:///nohost",
        "https://user:pass@partner.example/hook",
        "http://[",  # found by the contract fuzzer: crashed the URL parser
        "https://partner.example:99999/hook",
    ],
)
def test_unsafe_urls_are_refused(url: str) -> None:
    with pytest.raises(webhooks.UnsafeUrl):
        webhooks.check_url(url)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",  # this server
        "10.1.2.3",  # the private network
        "192.168.1.1",
        "172.16.0.1",
        "169.254.169.254",  # cloud metadata, where credentials live
        "100.64.0.1",  # carrier-grade NAT
        "0.0.0.0",  # noqa: S104 - an address to refuse, not one to bind
        "::1",
        "fd00::1",
        "fe80::1%eth0",
        "::ffff:127.0.0.1",  # IPv4 written as IPv6
    ],
)
def test_names_that_resolve_inside_are_refused(monkeypatch, address: str) -> None:
    """Checked when sending, against every address the name has, so DNS can't sneak one in."""
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **k: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (family, socket.SOCK_STREAM, 6, "", (address, 443)),
        ],
    )
    with pytest.raises(webhooks.UnsafeUrl, match="private"):
        webhooks.resolve_public("partner.example", 443)


def test_a_public_name_resolves_to_its_address(monkeypatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    assert webhooks.resolve_public("partner.example", 443) == "93.184.216.34"
