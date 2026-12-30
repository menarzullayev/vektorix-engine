"""
latency_lab.py
--------------
Binance (BTC spot) va Polymarket (BTC up/down YES tokeni) feed'larini bir vaqtda
o'qiydi, ikkalasini yonma-yon CSV'ga yozadi, va ikki feed orasidagi REPRICING
KECHIKISHINI (latency) o'lchaydi.

Maqsad — REAL PUL TIKMASDAN, o'z ko'zingiz bilan ko'rish:
  1) Binance narxi siljiganda, Polymarket order book qancha vaqtdan keyin yangilanadi?
  2) Shu "eskirgan kotirovka" (stale quote) oynasida nazariy savdo qilinsa,
     komissiya + spread'dan keyin foyda bo'larmidi yoki yo'q?

Bu DIAGNOSTIKA vositasi, foydali strategiya emas. Paper-trade hisobi ataylab
sodda va konservativ qilingan — buni "edge bormi yo'qmi" degan birinchi tekshiruv
deb qarang.

Ishga tushirish:
    pip install -r requirements.txt
    python latency_lab.py --interval 5m --threshold-bps 3 --fee-bps 100
"""

import argparse
import asyncio
import csv
import json
import signal
import sys
import time
from collections import deque
from dataclasses import dataclass, field

import websockets

from market_finder import find_current_market

BINANCE_WS = "wss://stream.binance.com:9443/ws/btcusdt@bookTicker"
# Geo-bloklansa muqobil (faqat market-data): wss://data-stream.binance.vision/ws/btcusdt@bookTicker
POLYMARKET_WS = "wss://ws-subscriptions-clob.polymarket.com/ws/market"


def now_ms() -> float:
    """Monotonik bo'lmagan, lekin ikkala feed uchun bitta soat (lokal qabul vaqti)."""
    return time.time() * 1000.0


# --------------------------------------------------------------------------- #
#  Umumiy holat (ikkala feed yozadi, logger o'qiydi)
# --------------------------------------------------------------------------- #
@dataclass
class SharedState:
    # Binance
    binance_mid: float = 0.0
    binance_ts: float = 0.0
    # Polymarket YES tokeni (0..1 oralig'idagi narx = ehtimollik)
    pm_yes_bid: float = 0.0
    pm_yes_ask: float = 0.0
    pm_ts: float = 0.0

    # Oyna ochilish narxi (BTC up/down shu narxdan oshadimi degan garov)
    window_open_price: float = 0.0
    window_open_ts: float = 0.0
    market_slug: str = ""

    # So'nggi Binance mid'lar tarixi (impuls aniqlash uchun): (ts_ms, mid)
    binance_hist: deque = field(default_factory=lambda: deque(maxlen=2000))

    # O'lchangan kechikishlar (ms) va paper-trade natijalari
    lags_ms: list[float] = field(default_factory=list)
    paper_trades: list[dict] = field(default_factory=list)

    @property
    def pm_yes_mid(self) -> float:
        if self.pm_yes_bid and self.pm_yes_ask:
            return (self.pm_yes_bid + self.pm_yes_ask) / 2.0
        return self.pm_yes_bid or self.pm_yes_ask

    def binance_mid_ago(self, ms_ago: float) -> float | None:
        """`ms_ago` millisekund oldingi Binance mid qiymatini topadi."""
        target = now_ms() - ms_ago
        prev = None
        for ts, mid in self.binance_hist:
            if ts >= target:
                return prev if prev is not None else mid
            prev = mid
        return prev


# --------------------------------------------------------------------------- #
#  Binance feed
# --------------------------------------------------------------------------- #
async def binance_feed(state: SharedState, on_tick=None):
    backoff = 1.0
    while True:
        try:
            async with websockets.connect(BINANCE_WS, ping_interval=15) as ws:
                backoff = 1.0
                print("[binance] ulandi")
                async for raw in ws:
                    msg = json.loads(raw)
                    bid = float(msg["b"])
                    ask = float(msg["a"])
                    state.binance_mid = (bid + ask) / 2.0
                    state.binance_ts = now_ms()
                    state.binance_hist.append((state.binance_ts, state.binance_mid))
                    if state.window_open_price == 0.0:
                        state.window_open_price = state.binance_mid
                        state.window_open_ts = state.binance_ts
                    # Impulsni HAR tick'da tekshiramiz (5Hz sample emas) — lag aniqroq
                    if on_tick is not None:
                        on_tick()
        except Exception as e:
            print(f"[binance] uzildi: {e!r} — {backoff:.0f}s dan keyin qayta ulanish")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)


# --------------------------------------------------------------------------- #
#  Polymarket feed
# --------------------------------------------------------------------------- #
def _best_bid_ask(levels_bids, levels_asks):
    best_bid = max((float(x["price"]) for x in levels_bids), default=0.0)
    best_ask = min((float(x["price"]) for x in levels_asks), default=0.0)
    return best_bid, best_ask


async def _keepalive(ws):
    """Polymarket app-level 'PING' kutadi (10s ichida javob bermasak — uzadi)."""
    while True:
        await asyncio.sleep(10)
        try:
            await ws.send("PING")
        except Exception:
            return


async def polymarket_feed(state: SharedState, interval: str, on_reprice):
    """
    Hozirgi BTC up/down bozorini o'zi topadi, ulanadi, va bozor tugashiga yaqin
    AVTOMATIK yangi oynaga o'tadi (rollover). 5m bozorlar tez tugagani uchun shart.
    """
    backoff = 1.0
    while True:
        market = await find_current_market(interval=interval)
        if market is None:
            print(f"[polymarket] ochiq {interval} bozor topilmadi — 10s kutaman")
            await asyncio.sleep(10)
            continue

        yes_id = market.yes_token_id
        sub = {"assets_ids": [yes_id], "type": "market", "custom_feature_enabled": True}
        # Yangi oyna: order book va ochilish narxini tozalaymiz
        state.pm_yes_bid = 0.0
        state.pm_yes_ask = 0.0
        state.window_open_price = 0.0  # binance_feed birinchi tick'da to'ldiradi
        state.market_slug = market.slug

        try:
            async with websockets.connect(POLYMARKET_WS, ping_interval=None) as ws:
                backoff = 1.0
                await ws.send(json.dumps(sub))
                print(f"\n[polymarket] {market.slug}  ({market.seconds_left:.0f}s qoldi)")
                ka = asyncio.create_task(_keepalive(ws))
                try:
                    while True:
                        # Bozor tugashiga yaqin — chiqib, yangisini topamiz
                        if market.end_ts and market.seconds_left < 5:
                            print(f"\n[polymarket] {market.slug} tugadi — rollover")
                            break
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=2.0)
                        except asyncio.TimeoutError:
                            continue  # expiry'ni qayta tekshirish uchun
                        if raw == "PONG":
                            continue
                        try:
                            data = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                        events = data if isinstance(data, list) else [data]
                        for ev in events:
                            _handle_pm_event(state, ev, yes_id, on_reprice)
                finally:
                    ka.cancel()
        except Exception as e:
            print(f"\n[polymarket] uzildi: {e!r} — {backoff:.0f}s dan keyin qayta ulanish")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)


def _handle_pm_event(state: SharedState, ev: dict, yes_id: str, on_reprice):
    et = ev.get("event_type")
    changed = False
    if et == "book":
        if ev.get("asset_id") != yes_id:
            return
        bid, ask = _best_bid_ask(ev.get("bids", []), ev.get("asks", []))
        if bid:
            state.pm_yes_bid = bid
        if ask:
            state.pm_yes_ask = ask
        changed = True
    elif et == "price_change":
        for pc in ev.get("price_changes", []):
            if pc.get("asset_id") != yes_id:
                continue
            bb, ba = pc.get("best_bid"), pc.get("best_ask")
            if bb is not None:
                state.pm_yes_bid = float(bb)
            if ba is not None:
                state.pm_yes_ask = float(ba)
            changed = True
    if changed:
        state.pm_ts = now_ms()
        on_reprice(state.pm_ts)


# --------------------------------------------------------------------------- #
#  Kechikish detektori + sodda paper-trade
# --------------------------------------------------------------------------- #
class Detector:
    """
    Binance'da sezilarli impuls (narx sakrashi) bo'lganda belgilaydi.
    Keyingi Polymarket reprice'gacha o'tgan vaqtni kechikish deb yozadi.
    """

    def __init__(
        self,
        state: SharedState,
        threshold_bps: float,
        fee_bps: float,
        lag_sink=None,
        trade_sink=None,
    ):
        self.state = state
        self.threshold_bps = threshold_bps
        self.fee_bps = fee_bps  # borib-kelish komissiya (taxminiy), bps
        self.pending_impulse: dict | None = None
        # (csv.writer, file) juftliklari — har bir hodisa darhol diskka yoziladi
        self.lag_sink = lag_sink
        self.trade_sink = trade_sink

    @staticmethod
    def _emit(sink, row):
        if sink is not None:
            writer, fh = sink
            writer.writerow(row)
            fh.flush()

    def on_binance_tick(self):
        s = self.state
        ref = s.binance_mid_ago(500)  # 500ms oldingi narx
        if not ref or not s.binance_mid:
            return
        move_bps = (s.binance_mid - ref) / ref * 1e4
        if abs(move_bps) >= self.threshold_bps and self.pending_impulse is None:
            self.pending_impulse = {
                "ts": s.binance_ts,
                "move_bps": move_bps,
                "pm_yes_mid_before": s.pm_yes_mid,
                "pm_yes_ask_before": s.pm_yes_ask,
                "pm_yes_bid_before": s.pm_yes_bid,
            }

    def on_pm_reprice(self, pm_ts: float):
        s = self.state
        imp = self.pending_impulse
        if imp is None:
            return
        lag = pm_ts - imp["ts"]
        if lag < 0 or lag > 5000:  # 5s dan katta — bog'liq emas, bekor
            self.pending_impulse = None
            return

        s.lags_ms.append(lag)
        self._emit(
            self.lag_sink,
            [f"{pm_ts:.0f}", s.market_slug, round(lag, 1), round(imp["move_bps"], 2)],
        )

        # --- Sodda paper-trade ---
        # Mantiq: Binance YUQORIGA siljidi (move>0) -> YES qimmatlashishi kerak.
        # Agar reprice'gacha eski (arzon) ASK'dan YES sotib olganimizda,
        # reprice'dan keyingi YES mid bilan solishtirib nazariy foyda hisoblaymiz.
        direction = 1 if imp["move_bps"] > 0 else -1
        if direction > 0:
            entry = imp["pm_yes_ask_before"]  # eski ask'dan sotib olardik
        else:
            entry = imp["pm_yes_bid_before"]  # eski bid'ga sotardik
        after = s.pm_yes_mid
        if entry and after:
            gross = (after - entry) * direction  # 0..1 birlikda (=ehtimollik)
            fee = entry * (self.fee_bps / 1e4)
            net = gross - fee
            trade = {
                "ts": pm_ts,
                "lag_ms": round(lag, 1),
                "move_bps": round(imp["move_bps"], 2),
                "entry": round(entry, 4),
                "after": round(after, 4),
                "gross": round(gross, 4),
                "net_after_fee": round(net, 4),
            }
            s.paper_trades.append(trade)
            self._emit(
                self.trade_sink,
                [
                    f"{pm_ts:.0f}",
                    s.market_slug,
                    trade["lag_ms"],
                    trade["move_bps"],
                    trade["entry"],
                    trade["after"],
                    trade["gross"],
                    trade["net_after_fee"],
                ],
            )
        self.pending_impulse = None


# --------------------------------------------------------------------------- #
#  CSV logger + jonli status
# --------------------------------------------------------------------------- #
async def logger(state: SharedState, csv_path: str, hz: float, heartbeat: float):
    period = 1.0 / hz
    is_tty = sys.stdout.isatty()
    start = now_ms()
    last_beat = 0.0
    f = open(csv_path, "w", newline="")
    writer = csv.writer(f)
    writer.writerow(
        [
            "epoch_ms",
            "binance_mid",
            "binance_age_ms",
            "pm_yes_bid",
            "pm_yes_ask",
            "pm_yes_mid",
            "btc_move_since_open_bps",
            "n_lags",
            "median_lag_ms",
            "n_trades",
            "paper_pnl",
        ]
    )
    try:
        while True:
            await asyncio.sleep(period)
            t = now_ms()
            move_open_bps = 0.0
            if state.window_open_price and state.binance_mid:
                move_open_bps = (
                    (state.binance_mid - state.window_open_price)
                    / state.window_open_price
                    * 1e4
                )
            lags = state.lags_ms
            median_lag = sorted(lags)[len(lags) // 2] if lags else 0.0
            pnl = sum(t_["net_after_fee"] for t_ in state.paper_trades)

            writer.writerow(
                [
                    f"{t:.0f}",
                    f"{state.binance_mid:.2f}",
                    f"{t - state.binance_ts:.0f}" if state.binance_ts else "",
                    f"{state.pm_yes_bid:.4f}",
                    f"{state.pm_yes_ask:.4f}",
                    f"{state.pm_yes_mid:.4f}",
                    f"{move_open_bps:.2f}",
                    len(lags),
                    f"{median_lag:.0f}",
                    len(state.paper_trades),
                    f"{pnl:.4f}",
                ]
            )
            f.flush()

            elapsed_s = (t - start) / 1000.0
            status = (
                f"BTC={state.binance_mid:,.0f}  "
                f"YES={state.pm_yes_mid:.3f}  "
                f"oynaΔ={move_open_bps:+.1f}bps  "
                f"kechikish(median)={median_lag:.0f}ms (n={len(lags)})  "
                f"paper: {len(state.paper_trades)} savdo, PnL={pnl:+.3f}"
            )
            if is_tty:
                # Interaktiv: bitta qatorni yangilab turamiz
                print(f"\r{status}    ", end="", flush=True)
            elif elapsed_s - last_beat >= heartbeat:
                # Fayrlga yo'naltirilgan (nohup): vaqt belgili toza qatorlar
                last_beat = elapsed_s
                hh = int(elapsed_s // 3600)
                mm = int((elapsed_s % 3600) // 60)
                stamp = time.strftime("%H:%M:%S", time.localtime(t / 1000.0))
                print(
                    f"[{stamp} | +{hh:02d}:{mm:02d}] {state.market_slug}  {status}",
                    flush=True,
                )
    finally:
        f.close()


# --------------------------------------------------------------------------- #
#  Market rollover (5m bozorlar tez tugaydi — yangisiga o'tamiz)
# --------------------------------------------------------------------------- #
async def main(args):
    state = SharedState()

    # Har bir hodisani alohida faylga (append emas, yangi run = yangi fayl).
    # Jarayon kutilmaganda o'lsa ham bu fayllar diskda to'liq qoladi.
    lag_f = open(args.lags, "w", newline="")
    lag_w = csv.writer(lag_f)
    lag_w.writerow(["epoch_ms", "market", "lag_ms", "move_bps"])
    lag_f.flush()

    trade_f = open(args.trades, "w", newline="")
    trade_w = csv.writer(trade_f)
    trade_w.writerow(
        ["epoch_ms", "market", "lag_ms", "move_bps", "entry", "after", "gross", "net_after_fee"]
    )
    trade_f.flush()

    detector = Detector(
        state,
        args.threshold_bps,
        args.fee_bps,
        lag_sink=(lag_w, lag_f),
        trade_sink=(trade_w, trade_f),
    )

    print(
        f"Feed'lar ishga tushyapti ({args.interval} bozor). "
        f"Ctrl+C — to'xtatib, natijani ko'rsatadi.\n"
        f"Fayllar: {args.csv} (yonma-yon), {args.lags} (kechikishlar), "
        f"{args.trades} (savdolar)\n"
    )

    tasks = [
        asyncio.create_task(binance_feed(state, detector.on_binance_tick)),
        asyncio.create_task(
            polymarket_feed(state, args.interval, detector.on_pm_reprice)
        ),
        asyncio.create_task(logger(state, args.csv, args.hz, args.heartbeat)),
    ]

    # Tugatishda jamlangan natijani chiqaramiz
    stop = asyncio.Event()

    def _on_signal():
        stop.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _on_signal)
        except NotImplementedError:
            pass

    await stop.wait()
    for t in tasks:
        t.cancel()
    lag_f.close()
    trade_f.close()
    _print_summary(state, args)


def _print_summary(state: SharedState, args):
    lines = []
    out = lines.append
    out("==================== YAKUNIY NATIJA ====================")
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    out(f"Tugatildi: {stamp}   |   bozor turi: {args.interval}")
    lags = sorted(state.lags_ms)
    if lags:
        p = lambda q: lags[min(len(lags) - 1, int(q * len(lags)))]
        out(f"O'lchangan kechikish hodisalari: {len(lags)}")
        out(f"  median = {p(0.5):.0f}ms   p25 = {p(0.25):.0f}ms   p75 = {p(0.75):.0f}ms")
        out(f"  min = {lags[0]:.0f}ms   max = {lags[-1]:.0f}ms")
    else:
        out("Kechikish hodisasi qayd etilmadi (threshold-bps ni pasaytiring).")

    trades = state.paper_trades
    if trades:
        pnl = sum(t["net_after_fee"] for t in trades)
        wins = sum(1 for t in trades if t["net_after_fee"] > 0)
        out(f"\nPaper-trade: {len(trades)} ta nazariy savdo")
        out(f"  yutuq darajasi = {wins / len(trades) * 100:.1f}%")
        out(f"  jami PnL (komissiyadan keyin, YES birligida) = {pnl:+.3f}")
        out(f"  o'rtacha/savdo = {pnl / len(trades):+.4f}")
        out(
            "\n  Eslatma: PnL musbat bo'lsa ham — bu spread, slippage va REAL\n"
            "  execution kechikishini HISOBGA OLMAGAN ideal stsenariy. Haqiqiy\n"
            f"  natija har doim yomonroq. fee-bps={args.fee_bps} bilan sinaldi."
        )
    else:
        out("\nPaper-trade: nazariy savdo bo'lmadi.")
    out(f"\nFayllar: {args.csv} | {args.lags} | {args.trades}")
    out("=======================================================")

    text = "\n".join(lines)
    print("\n\n" + text)
    try:
        with open(args.summary, "w") as sf:
            sf.write(text + "\n")
    except OSError:
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Binance↔Polymarket kechikish o'lchagich")
    ap.add_argument("--interval", default="5m", choices=["5m", "15m", "1h"])
    ap.add_argument(
        "--threshold-bps",
        type=float,
        default=3.0,
        help="Binance impuls chegarasi (bps). Kichikroq = ko'proq hodisa.",
    )
    ap.add_argument(
        "--fee-bps",
        type=float,
        default=100.0,
        help="Paper-trade borib-kelish komissiyasi (bps). Polymarket dinamik fee ~3%% gacha.",
    )
    ap.add_argument("--csv", default="feed_log.csv", help="Yonma-yon log fayli")
    ap.add_argument("--lags", default="lags.csv", help="Har bir kechikish hodisasi")
    ap.add_argument("--trades", default="trades.csv", help="Har bir paper-savdo")
    ap.add_argument("--summary", default="summary.txt", help="Yakuniy natija fayli")
    ap.add_argument("--hz", type=float, default=5.0, help="Logga yozish chastotasi (Hz)")
    ap.add_argument(
        "--heartbeat",
        type=float,
        default=30.0,
        help="Fayrlga yozilganda holat qatori chastotasi (sekund)",
    )
    args = ap.parse_args()

    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
