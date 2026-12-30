"""
analyze.py — Tungi datani to'liq tahlil qiladi.
  1) Qamrov va volatillik
  2) Mustaqil impuls kechikishi (ms-ko'lam, lags.csv)
  3) LEAD-LAG cross-correlation (feed_log) — amaliy jihatdan eng muhim test:
     BTC harakati YES'ni qancha OLDIN boshqaradi? (retail ~>100ms'da harakatlana oladi)
  4) Paper-trade dekompozitsiyasi — nega zarar?
  5) Grafiklar (PNG)
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

GRID_MS = 200  # feed_log ~5Hz
def pctl(a, q): return float(np.percentile(a, q)) if len(a) else float("nan")
report = []
def say(s=""):
    print(s); report.append(s)

# ----------------------------------------------------------------------- #
say("="*64)
say("TUNGI LATENCY DATA — TO'LIQ TAHLIL")
say("="*64)

# ---- feed_log ----
fl = pd.read_csv("feed_log.csv")
fl = fl[fl.binance_mid > 0].copy()
fl["t"] = pd.to_datetime(fl.epoch_ms, unit="ms")
dur_h = (fl.epoch_ms.iloc[-1]-fl.epoch_ms.iloc[0])/3.6e6
btc = fl.binance_mid
say(f"\n[1] QAMROV")
say(f"  Davomiylik: {dur_h:.1f} soat | feed namunalar: {len(fl):,}")
say(f"  BTC: ${btc.min():,.0f} – ${btc.max():,.0f}  (diapazon {(btc.max()-btc.min())/btc.mean()*100:.2f}%)")
# realized volatility (200ms grid)
g = fl.set_index("t").resample(f"{GRID_MS}ms").last().ffill()
ret = np.log(g.binance_mid).diff()
rv_bps_per_step = ret.std()*1e4
say(f"  BTC 200ms |return| std: {rv_bps_per_step:.2f} bps  (tinch tun ko'rsatkichi)")

# ---- lags.csv: mustaqil impuls kechikishi ----
lg = pd.read_csv("lags.csv").sort_values("epoch_ms")
gap = lg.epoch_ms.diff().fillna(1e9)
lg["fresh"] = gap > 1000          # >1s tanaffus = yangi mustaqil impuls
fresh = lg[lg.fresh]
say(f"\n[2] MUSTAQIL IMPULS KECHIKISHI (PM 'keyingi reprice'gacha)")
say(f"  Jami hodisa: {len(lg):,} | mustaqil: {len(fresh):,}")
fl_lag = fresh.lag_ms.values
say(f"  Kechikish: median={pctl(fl_lag,50):.0f}ms  p75={pctl(fl_lag,75):.0f}  "
    f"p90={pctl(fl_lag,90):.0f}  p95={pctl(fl_lag,95):.0f}  p99={pctl(fl_lag,99):.0f}")
strong = fresh[fresh.move_bps.abs() >= 2.0].lag_ms.values
say(f"  Kuchli (>=2bps, n={len(strong)}): median={pctl(strong,50):.0f}ms  p90={pctl(strong,90):.0f}")
say(f"  → Eslatma: bu 'keyingi har qanday reprice'ni o'lchaydi; PM doim churn")
say(f"    qilgani uchun past chiqadi. Asl test — pastdagi cross-correlation.")

# ---- [3] LEAD-LAG cross-correlation (eng muhim) ----
say(f"\n[3] LEAD-LAG CROSS-CORRELATION  (amaliy jihatdan HAL QILUVCHI)")
say(f"    Savol: BTC harakati YES'ni necha ms OLDIN bashorat qiladi?")
y = g.pm_yes_mid.copy()
btc_ret = np.log(g.binance_mid).diff()
yes_chg = y.diff()
# rollover sakrashlarini olib tashlash (YES reset ~0.5 ga)
mask = yes_chg.abs() < 0.25
br = btc_ret.where(mask); yc = yes_chg.where(mask)
df = pd.DataFrame({"br": br, "yc": yc}).dropna()
lags_steps = range(-10, 11)  # ±2s, 200ms qadam
corrs = []
for k in lags_steps:
    # k>0: BTC yetakchi (br[t] ~ yc[t+k])
    c = df.br.corr(df.yc.shift(-k))
    corrs.append((k, c))
corr_arr = np.array([c for _, c in corrs])
ks = np.array([k for k, _ in corrs])
peak_i = int(np.nanargmax(corr_arr))
peak_k = ks[peak_i]; peak_r = corr_arr[peak_i]
contemp_r = dict(corrs)[0]
say(f"  Eng yuqori korrelyatsiya: lag={peak_k*GRID_MS:+d}ms  (r={peak_r:.3f})")
say(f"  Bir vaqtdagi (lag=0) korrelyatsiya: r={contemp_r:.3f}")
# BTC-leads tomonni baholash
lead = [(k*GRID_MS, c) for k, c in corrs if k > 0]
say(f"  BTC-yetakchi tomonda (lag>0): " + ", ".join(f"{ms}ms:{c:.2f}" for ms, c in lead[:5]))
if peak_k <= 0:
    say(f"  ✗ Peak lag<=0 → YES BTC bilan BIR VAQTDA (yoki oldin) harakatlanadi.")
    say(f"    Retail uchun ekspluatatsiya qilinadigan oldindanlik oynasi YO'Q.")
else:
    say(f"  ⚠ BTC {peak_k*GRID_MS}ms oldinda — nazariy oyna bor, lekin r={peak_r:.2f}.")

# ---- [4] Paper-trade dekompozitsiyasi ----
say(f"\n[4] PAPER-TRADE: NEGA ZARAR?")
tr = pd.read_csv("trades.csv")
spread_proxy = (tr.entry - tr.after).abs()  # qo'pol
say(f"  Savdolar: {len(tr):,} | yutuq: {(tr.net_after_fee>0).mean()*100:.1f}%")
say(f"  O'rtacha gross (komissiyasiz): {tr.gross.mean():+.4f}")
say(f"  O'rtacha net (komissiyadan keyin): {tr.net_after_fee.mean():+.4f}")
say(f"  O'rtacha entry narx: {tr.entry.mean():.3f}  →  fee@100bps ≈ {tr.entry.mean()*0.01:.4f}/savdo")
say(f"  → Gross edge ({tr.gross.mean():+.4f}) ~0 atrofida; spread+fee uni yutadi.")
say(f"    Taker (likvidlik oluvchi) sifatida bu bozorda matematik yutqaziq.")

# ----------------------------------------------------------------------- #
# GRAFIKLAR
# ----------------------------------------------------------------------- #
fig, ax = plt.subplots(2, 2, figsize=(14, 9))

ax[0,0].hist(np.clip(fl_lag, 0, 200), bins=40, color="#3b7", edgecolor="k", alpha=.8)
ax[0,0].axvline(np.median(fl_lag), color="r", ls="--", label=f"median {np.median(fl_lag):.0f}ms")
ax[0,0].set(title="[1] Mustaqil impuls kechikishi (PM reprice)", xlabel="lag (ms)", ylabel="hodisa")
ax[0,0].legend()

ax[0,1].plot(ks*GRID_MS, corr_arr, "o-", color="#36c")
ax[0,1].axvline(0, color="k", lw=.8); ax[0,1].axhline(0, color="k", lw=.8)
ax[0,1].axvline(peak_k*GRID_MS, color="r", ls="--", label=f"peak {peak_k*GRID_MS:+d}ms")
ax[0,1].set(title="[3] Lead-lag: corr(BTC_ret, YES_chg)\n(lag>0 = BTC yetakchi)",
           xlabel="lag (ms)", ylabel="korrelyatsiya")
ax[0,1].legend()

# namuna: 4 daqiqalik BTC vs YES
seg = g.iloc[2000:3200]
a2 = ax[1,0]; a2b = a2.twinx()
a2.plot(seg.index, seg.binance_mid, color="#e67", lw=1, label="BTC")
a2b.plot(seg.index, seg.pm_yes_mid, color="#36c", lw=1, label="YES")
a2.set(title="[namuna] BTC (qizil) vs YES (ko'k)", xlabel="vaqt"); a2.tick_params(axis="x", rotation=30)

cum = tr.net_after_fee.cumsum()
ax[1,1].plot(cum.values, color="#c33")
ax[1,1].set(title=f"[4] Paper-trade kumulyativ PnL (naive taker)\nyakuniy={cum.iloc[-1]:.1f} (YES birligi)",
           xlabel="savdo #", ylabel="kumulyativ PnL")
ax[1,1].axhline(0, color="k", lw=.8)

plt.tight_layout()
plt.savefig("analysis.png", dpi=110)
say(f"\nGrafiklar saqlandi: analysis.png")

with open("analysis_report.txt", "w") as f:
    f.write("\n".join(report)+"\n")
say("Hisobot: analysis_report.txt")
