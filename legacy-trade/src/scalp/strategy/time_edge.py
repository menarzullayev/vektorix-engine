from __future__ import annotations

from dataclasses import dataclass

from scalp.state.repository import Repository


@dataclass(frozen=True, slots=True)
class TimeEdgeStats:
    samples: int
    smoothed_wr: float
    raw_wr: float


class TimeOfDayEdge:
    def __init__(
        self,
        repo: Repository,
        prior_alpha: float = 4.0,
        prior_beta: float = 4.0,
        min_samples_for_filter: int = 20,
        min_wr_threshold: float = 0.50,
    ) -> None:
        self._repo = repo
        self._alpha = prior_alpha
        self._beta = prior_beta
        self._min_samples = min_samples_for_filter
        self._min_wr = min_wr_threshold

    def stats_for_hour(self, hour_utc: int, day_of_week: int) -> TimeEdgeStats:
        with self._repo._connect() as conn:
            rows = list(
                conn.execute(
                    """SELECT t.won FROM trade_records t
                       WHERE CAST(strftime('%H', t.time_open) AS INTEGER) = ?
                         AND CAST(strftime('%w', t.time_open) AS INTEGER) = ?
                       ORDER BY t.time_close DESC
                       LIMIT 200""",
                    (hour_utc, day_of_week),
                )
            )
        samples = len(rows)
        wins = sum(1 for r in rows if r["won"] == 1)
        losses = samples - wins
        raw_wr = wins / samples if samples > 0 else 0.5
        smoothed = (self._alpha + wins) / (self._alpha + self._beta + wins + losses)
        return TimeEdgeStats(samples=samples, smoothed_wr=smoothed, raw_wr=raw_wr)

    def is_dead_slot(self, hour_utc: int, day_of_week: int) -> tuple[bool, str]:
        stats = self.stats_for_hour(hour_utc, day_of_week)
        if stats.samples < self._min_samples:
            return False, ""
        if stats.smoothed_wr < self._min_wr:
            return True, (
                f"Dead time slot UTC {hour_utc:02d}:00 day={day_of_week} "
                f"(WR {stats.smoothed_wr:.0%}, n={stats.samples})"
            )
        return False, ""
