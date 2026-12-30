"""Print the markdown tables of BROKER_TICK_PROVENANCE.md from data/reports/broker_ticks/*_breakdown.json (read-only)."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    files = sorted(Path(sys.argv[1]).glob("*_breakdown.json"), key=lambda p: (p.name.split("_")[0], p.name.split("_")[1]))
    rows = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    rows = [r for r in rows if r["curated_stream"]["ticks"] > 100000 or r["symbol"] != "EURUSD" or True]
    print("| Instrument | Davr (UTC) | Dataset ticklari | Broker ticklari | A: bid/ask aynan bir xil | B: narx bir xil, vaqt farqli | C: faqat bid yoki ask | DT: shu lahzada boshqa narx | D: juftsiz (dataset / broker) |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        c = r["categories"]
        n = r["curated_stream"]["ticks"]
        print(f"| {r['symbol']} | {r['period_utc'][0][:10]} … {r['period_utc'][1][:10]} | {n} | {r['broker_stream']['ticks']} | {c['A']['share_of_curated']:.2%} | {c['B']['share_of_curated']:.2%} | "
              f"{(c['C1']['curated'] + c['C2']['curated']) / n:.3%} | {c['DT']['share_of_curated']:.2%} | {c['D']['share_of_curated']:.2%} / {c['D']['share_of_broker']:.2%} |")
    print()
    print("| Instrument | Davr | Vaqt farqi A (dataset − broker), ms: p1 / p50 / p99 | Spread (point) dataset: median / p90 / p95 / p99 | Spread broker: median / p90 / p95 / p99 | Takroriy kotirovka ulushi dataset / broker |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        dt = r["categories"]["A"]["dt_ms_curated_minus_broker"]
        a, b = r["curated_stream"], r["broker_stream"]
        sp = lambda s: f"{s['spread_points']['p50']:g} / {s['spread_points']['p90']:g} / {s['spread_points']['p95']:g} / {s['spread_points']['p99']:g}"
        print(f"| {r['symbol']} | {r['period_utc'][0][:10]} | {dt['p1']:g} / {dt['p50']:g} / {dt['p99']:g} | {sp(a)} | {sp(b)} | {a['repeat_of_previous_quote_share']:.2%} / {b['repeat_of_previous_quote_share']:.2%} |")
    print()
    print("| Instrument | Davr | DT juftlari | |bid farqi| point: p50 / p90 / p99 | spread birligida: p50 / p90 / p99 | o'rtacha ishorali farq, point | spread teng | eng ko'p uchraydigan farqlar |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        s = r["same_moment_other_price"]
        a, u = s["abs_bid_diff_points"], s["abs_bid_diff_in_median_spreads"]
        top = ", ".join(f"{k}: {v}" for k, v in list(s["most_common_signed_diffs"].items())[:4])
        print(f"| {r['symbol']} | {r['period_utc'][0][:10]} | {s['pairs']} | {a['p50']:g} / {a['p90']:g} / {a['p99']:g} | {u['p50']:.2f} / {u['p90']:.2f} / {u['p99']:.2f} | {s['signed_bid_diff_points_curated_minus_broker']['mean']} | {s['share_with_equal_spread']:.2%} | {top} |")
    print()
    print("| Instrument | Davr | M1 close bir xil | M1 high / low bir xil | H1 close bir xil | H1 high / low bir xil | H1 close |farq| p90 / p99 / max, point | H1 high |farq| p99 / max |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        m, h = r["m1_bid_bars"], r["h1_bid_bars"]
        print(f"| {r['symbol']} | {r['period_utc'][0][:10]} | {m['close']['identical_share']:.1%} | {m['high']['identical_share']:.1%} / {m['low']['identical_share']:.1%} | {h['close']['identical_share']:.1%} | "
              f"{h['high']['identical_share']:.1%} / {h['low']['identical_share']:.1%} | {h['close']['abs_diff_points']['p90']:.0f} / {h['close']['abs_diff_points']['p99']:.0f} / {h['close']['max_abs_diff_points']} | {h['high']['abs_diff_points']['p99']:.0f} / {h['high']['max_abs_diff_points']} |")


if __name__ == "__main__":
    main()
