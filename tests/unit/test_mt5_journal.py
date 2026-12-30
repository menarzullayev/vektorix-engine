from datetime import datetime

from vektorix.backtest.mt5_journal import check_journal_text

GOOD = "\n".join(
    [
        "RL\t0\t14:42:47.938\tCore 01\tEX_EURUSD_2017_10 : real ticks begin from 2017.10.01 00:00:00",
        "RQ\t0\t14:42:47.938\tCore 01\tEX_EURUSD_2017_10,M1 (MetaQuotes-Demo): generating based on real ticks",
        "RS\t0\t14:42:47.938\tCore 01\tEX_EURUSD_2017_10,M1: 1163181 ticks, 31847 bars generated. Environment synchronized in 0:00:00.133.",
        "RL\t0\t15:07:26.017\tCore 01\tEX_EURUSD_2017_10_NY : real ticks begin from 2017.10.02 00:00:00",
        "RS\t0\t15:07:26.017\tCore 01\tEX_EURUSD_2017_10_NY,M1: 5 ticks, 1 bars generated.",
    ]
)


def test_clean_run_passes() -> None:
    res = check_journal_text(GOOD, "EX_EURUSD_2017_10", datetime(2017, 10, 1), 1163181)
    assert res.ok, res.problems
    assert res.ticks_delivered == 1163181 and res.bars_generated == 31847
    assert res.real_ticks_begin == datetime(2017, 10, 1)


def test_longer_symbol_name_is_not_mixed_in() -> None:
    # the _NY symbol's 5-tick line must not overwrite the figures of the shorter name
    assert check_journal_text(GOOD, "EX_EURUSD_2017_10").ticks_delivered == 1163181


def test_discarded_minutes_fail() -> None:
    bad = GOOD + "\nXX\t0\t14:42:48.000\tCore 01\tEX_EURUSD_2017_10 : 2017.10.03 23:59 - real ticks discarded for 1197 minutes out of 1230 total minute bars within a day"
    res = check_journal_text(bad, "EX_EURUSD_2017_10")
    assert not res.ok and len(res.bad_lines) == 1


def test_absent_minutes_and_generation_fail() -> None:
    bad = GOOD + "\nXX\t0\t14:42:48.000\tCore 01\tEX_EURUSD_2017_10 : 2017.10.01 00:00 - 2017.11.01 00:00 real ticks absent for 62 minutes of 46252 total minute bars, every tick generation used"
    assert not check_journal_text(bad, "EX_EURUSD_2017_10").ok


def test_tick_price_mismatch_fails() -> None:
    bad = GOOD + "\nXX\t0\t14:42:48.000\tCore 01\tEX_EURUSD_2017_10 : 2017.10.03 23:59 - 182597 tick prices mismatch for 1197 minute bars"
    assert not check_journal_text(bad, "EX_EURUSD_2017_10").ok


def test_wrong_tick_count_fails() -> None:
    res = check_journal_text(GOOD, "EX_EURUSD_2017_10", expected_ticks=1163180)
    assert not res.ok and "expected 1163180" in res.problems[0]


def test_real_ticks_starting_late_fail() -> None:
    res = check_journal_text(GOOD, "EX_EURUSD_2017_10", test_start=datetime(2017, 9, 1))
    assert not res.ok and "after the test start" in res.problems[0]


def test_missing_real_tick_mode_fails() -> None:
    text = "\n".join(line for line in GOOD.splitlines() if "generating based on real ticks" not in line)
    assert not check_journal_text(text, "EX_EURUSD_2017_10").ok


def test_unknown_symbol_fails() -> None:
    res = check_journal_text(GOOD, "EX_GBPUSD_2019_11")
    assert not res.ok and res.lines_seen == 0
