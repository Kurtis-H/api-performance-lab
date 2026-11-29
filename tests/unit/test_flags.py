"""Rollout buckets: sticky, roughly the right share, and only ever adding buyers."""

from __future__ import annotations

from app.flags import Flag, bucket, is_on

BUYERS = range(1, 2001)


def on(flag: Flag) -> set[int]:
    return {b for b in BUYERS if is_on(flag, b)}


def test_a_buyers_bucket_never_changes() -> None:
    assert [bucket("shop", 42) for _ in range(5)] == [bucket("shop", 42)] * 5


def test_a_rollout_reaches_about_its_share() -> None:
    for percent in (1, 10, 30, 50, 90):
        share = len(on(Flag("shop", True, percent))) / len(BUYERS)
        assert abs(share - percent / 100) < 0.04, (percent, share)


def test_raising_the_rollout_only_adds_buyers() -> None:
    steps = [on(Flag("shop", True, p)) for p in (0, 5, 20, 50, 80, 100)]
    for smaller, larger in zip(steps, steps[1:], strict=False):
        assert smaller <= larger
    assert steps[0] == set() and steps[-1] == set(BUYERS)


def test_each_flag_picks_its_own_buyers() -> None:
    shop = on(Flag("shop", True, 10))
    promo = on(Flag("promo_codes", True, 10))
    assert len(shop & promo) < len(shop) / 2


def test_off_is_off_for_everyone_and_visitors_need_100() -> None:
    assert on(Flag("shop", False, 100)) == set()
    assert is_on(Flag("shop", True, 100), None)
    assert not is_on(Flag("shop", True, 99), None)
