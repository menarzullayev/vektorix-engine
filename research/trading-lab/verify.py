"""
verify.py — [3] lead-lag topilmasini adversarial tekshirish.
  A) 100ms panjarada peak saqlanadimi? (200ms artefakti emasligini tekshirish)
  B) Shuffle-control: YES'ni aralashtirsak korrelyatsiya yo'qoladimi? (signal haqiqiymi)
  C) BTC autocorrelation — peak sof autocorr artefakti emasligini tekshirish
  D) Xarajat-breakeven: 400ms YES o'zgarishi spread+fee'ni qoplaydimi?
"""
import numpy as np
import pandas as pd

fl = pd.read_csv("feed_log.csv")
fl = fl[fl.binance_mid > 0].copy()
fl["t"] = pd.to_datetime(fl.epoch_ms, unit="ms")

def xcorr(grid_ms, shuffle=False, seed=0):
    g = fl.set_index("t").resample(f"{grid_ms}ms").last().ffill()
    br = np.log(g.binance_mid).diff()
    yc = g.pm_yes_mid.diff()
    m = yc.abs() < 0.25
    br, yc = br.where(m), yc.where(m)
    d = pd.DataFrame({"br": br, "yc": yc}).dropna()
    if shuffle:
        rng = np.random.default_rng(seed)
        d = d.assign(yc=rng.permutation(d.yc.values))
    n = int(round(2000/grid_ms))  # ±2s
    out = []
    for k in range(-n, n+1):
        out.append((k*grid_ms, d.br.corr(d.yc.shift(-k))))
    return out

print("="*60)
print("LEAD-LAG TASDIQLASH")
print("="*60)

for gms in (100, 200):
    c = xcorr(gms)
    arr = np.array([x[1] for x in c]); ms = np.array([x[0] for x in c])
    pk = int(np.nanargmax(arr))
    print(f"\n[A] {gms}ms panjara: peak lag = {ms[pk]:+d}ms (r={arr[pk]:.3f}); "
          f"lag=0 r={dict(c)[0]:.3f}")

# B) shuffle control (3 marta)
print("\n[B] SHUFFLE-CONTROL (YES aralashtirilgan — signal yo'q bo'lishi kerak):")
for s in range(3):
    c = xcorr(200, shuffle=True, seed=s)
    arr = np.array([x[1] for x in c])
    print(f"    seed {s}: maksimal |r| = {np.nanmax(np.abs(arr)):.3f}")

# C) BTC autocorrelation
g = fl.set_index("t").resample("200ms").last().ffill()
br = np.log(g.binance_mid).diff().dropna()
print("\n[C] BTC return autocorrelation (200ms qadam):")
for k in (1,2,3):
    print(f"    lag {k*200}ms: {br.autocorr(k):.3f}")

# D) breakeven: 400ms YES catch-up magnitude vs costs
g2 = fl.set_index("t").resample("200ms").last().ffill()
yc = g2.pm_yes_mid.diff()
# 2bps+ BTC harakatlardan keyin 400ms ichida YES o'rtacha o'zgarishi (yo'nalishli)
br2 = np.log(g2.binance_mid).diff()*1e4
big = br2.abs() >= 2.0
fwd = (g2.pm_yes_mid.shift(-2) - g2.pm_yes_mid)        # +400ms
dir_move = np.sign(br2)
captured = (fwd * dir_move)[big].dropna()
print("\n[D] XARAJAT-BREAKEVEN tahlili:")
print(f"    >=2bps BTC harakatdan keyin 400ms ichida YES yo'nalishli o'zgarishi:")
print(f"      o'rtacha = {captured.mean():.4f}  (median {captured.median():.4f}), n={len(captured)}")
print(f"    Polymarket dinamik taker fee (~50/50 da, borib-kelish) ≈ 0.03 (3%)")
print(f"    Spread (odatda) ≈ 0.01–0.02")
edge = captured.mean()
print(f"    → Tutib olinadigan o'rtacha harakat ({edge:.4f}) << xarajat (~0.04+)")
print(f"      {'FOYDALI' if edge>0.04 else 'ZARAR — xarajat edge dan KATTA'}")
