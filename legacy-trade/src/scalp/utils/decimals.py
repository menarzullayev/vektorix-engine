from __future__ import annotations

import math


def round_to_step(value: float, step: float) -> float:
    if step <= 0:
        return value
    return round(value / step) * step


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def safe_div(numerator: float, denominator: float, default: float = 0.0) -> float:
    if denominator == 0 or math.isnan(denominator) or math.isinf(denominator):
        return default
    return numerator / denominator


def usd_to_points(usd: float, point_size: float = 0.01) -> int:
    return int(round(usd / point_size))


def points_to_usd(points: int, point_size: float = 0.01) -> float:
    return points * point_size
