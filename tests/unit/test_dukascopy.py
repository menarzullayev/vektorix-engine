"""Unit tests for the Dukascopy bi5 decoder (offline, synthetic payloads)."""

from __future__ import annotations

import lzma
from datetime import UTC, datetime, timedelta

import pytest

from vektorix.adapters.market_data.dukascopy import (
    INSTRUMENTS,
    RECORD,
    Tick,
    decode_bi5,
    hour_url,
    hours_in_range,
    sanity_check,
)

H = datetime(2024, 3, 5, 14, tzinfo=UTC)


def _payload(*records: tuple[int, int, int, float, float]) -> bytes:
    return lzma.compress(b"".join(RECORD.pack(*r) for r in records), format=lzma.FORMAT_ALONE)


def test_url_uses_zero_based_month_and_padding() -> None:
    assert hour_url("EURUSD", datetime(2024, 1, 2, 3, tzinfo=UTC)).endswith("/EURUSD/2024/00/02/03h_ticks.bi5")
    assert hour_url("XAUUSD", datetime(2015, 12, 31, 23, tzinfo=UTC)).endswith("/XAUUSD/2015/11/31/23h_ticks.bi5")


@pytest.mark.parametrize("bad", [datetime(2024, 1, 1, 0), datetime(2024, 1, 1, 0, 30, tzinfo=UTC)])
def test_url_rejects_naive_or_unaligned(bad: datetime) -> None:
    with pytest.raises(ValueError):
        hour_url("EURUSD", bad)


def test_decode_scales_prices_and_offsets_time() -> None:
    ticks = decode_bi5(_payload((1500, 108_712, 108_705, 1.25, 2.5)), H, INSTRUMENTS["EURUSD"].point_scale)
    assert ticks == [Tick(int(H.timestamp() * 1000) + 1500, 1.08705, 1.08712, 2.5, 1.25)]


def test_decode_gold_scale() -> None:
    (t,) = decode_bi5(_payload((0, 2_150_550, 2_150_250, 0.1, 0.1)), H, INSTRUMENTS["XAUUSD"].point_scale)
    assert (t.bid, t.ask) == (2150.25, 2150.55)


def test_empty_payload_means_no_ticks() -> None:
    assert decode_bi5(b"", H, 1e5) == []


def test_corrupt_length_and_out_of_hour_offset_are_rejected() -> None:
    with pytest.raises(ValueError, match="multiple"):
        decode_bi5(lzma.compress(b"\x00" * 21, format=lzma.FORMAT_ALONE), H, 1e5)
    with pytest.raises(ValueError, match="outside the hour"):
        decode_bi5(_payload((3_600_000, 1, 1, 0.0, 0.0)), H, 1e5)


def test_sanity_check_flags_wrong_scale_crossed_and_unordered() -> None:
    inst = INSTRUMENTS["EURUSD"]
    good = [Tick(1, 1.1, 1.1001, 1, 1), Tick(2, 1.1, 1.1002, 1, 1)]
    assert sanity_check(good, inst) == []
    wrong_scale = [Tick(1, 110.0, 110.01, 1, 1)]
    assert any("point_scale" in p for p in sanity_check(wrong_scale, inst))
    crossed = [Tick(1, 1.2, 1.1, 1, 1)]
    assert any("bid > ask" in p for p in sanity_check(crossed, inst))
    unordered = [Tick(5, 1.1, 1.1001, 1, 1), Tick(4, 1.1, 1.1001, 1, 1)]
    assert any("monotonic" in p for p in sanity_check(unordered, inst))


def test_hours_in_range_is_half_open() -> None:
    hours = hours_in_range(H, H + timedelta(hours=3))
    assert hours == [H, H + timedelta(hours=1), H + timedelta(hours=2)]
