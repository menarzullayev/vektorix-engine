# Legacy-Trade — Domain Discovery Report

**Manba:** `/home/<USER>/Workspace/VektoriX/legacy-trade`
**Tahlil turi:** Domain discovery (kod review yoki refactoring EMAS) · read-only
**Sana:** 2026-06-20
**Metod:** 14-agentli verifikatsiya workflow — har bir risk da'vosi haqiqiy manba kodiga (fayl:satr) tekshirildi

> Bu hujjat VektoriX uchun **domen bilimi** ni ajratib oladi. Kod ko'chirish haqida emas — g'oya, dars va tamoyil haqida.

---

# 1. Executive Summary

**Nima edi?**
Legacy-trade — **to'liq avtomatlashtirilgan XAUUSD (oltin) scalping savdo boti**. ICT/SMC (Inner Circle Trader / Smart Money Concepts) qoidalariga asoslangan. Har M15 bar yopilishida 7-timeframe (W1→M1) bias kaskadini ishga tushiradi, Order Block / FVG / likvidlik sweep larni aniqlaydi, killzone (London/NY) tekshiradi, confluence ball to'playdi, risk gate dan o'tkazadi, lot hajmini hisoblaydi va MT5 ga **market order** yuboradi. Har signal/fill/close Telegram ga yoziladi.

**Kim uchun?**
Bitta individual trader — muallifning o'zi (copyright "menarzullayev"). README o'zbek tilida, qo'lda sozlash yo'riqnomasi bilan. Multi-tenant emas, multi-user emas: bitta account, bitta broker, bitta ochiq pozitsiya. Windows 11 + MT5 terminal + shaxsiy Telegram bot orqali boshqariladi.

**Bot, signal tizimi yoki framework?**
**Bot** — aniq, to'liq avtomatlashtirilgan execution boti. Justifikatsiya: signal/alert da to'xtamaydi — jonli brokerga ulanadi (`MT5Broker`), lot hajmlaydi va real market order yuboradi, pozitsiyani boshqaradi. Entry point: `python -m scalp connect`. Telegram — I/O va boshqaruv yuzasi (alert + `/halt` `/resume`), mahsulot emas. Ichki "engine" abstraksiyasi bor (pluggable detektorlar, `register_on_bar/tick`), lekin u **bitta** strategiyaga (ICT XAUUSD scalper) xizmat qiladi — umumiy framework emas.

**Maturity:** Phase 1-3 tugagan (foundation, ICT detektorlar, risk+execution+SQLite). Phase 4-6 rejada (backtest framework, ML — XGBoost/LightGBM/Conformal/Ollama, drift detection, VPS deploy). **V1 — rule-based, ML hali yo'q.** ~68 unit test bor. Backtest framework hali yo'q.

**Muhim kontekst:** `legacy-trade` nomi + eski Windows yo'llari (`D:\scalp`) bu loyiha **VektoriX ning o'tmishdoshi** ekanini ko'rsatadi — aynan shu boshlang'ich tajriba VektoriX ni tug'dirgan.

---

# 2. Trading Strategies Found

Loyihada **bitta** strategiya bor (magic id `ict_scalper=1`). "setup_type" satrlari (masalan `M15_OB_Bull_LondonOpen_Sweep_Refined`) — bir engine ning yorliqlari, alohida strategiya emas.

### ICT Scalper (XAUUSD AI-Augmented ICT High-Precision)

| Atribut | Qiymat |
|---------|--------|
| **Nomi** | ICT Scalper |
| **Tavsif** | Multi-TF, POI-reaksiya strategiyasi. M15/M5/M1 da Order Block, FVG, Inverse FVG, Breaker Block larni katalog qiladi (`POITracker`), narx tracked POI ga "tap" qilganda va HTF bias bilan moslashganda otadi. 8-qatlamli confluence scorer ball beradi → DIAMOND/GOLD/SILVER/BRONZE tier. BRONZE rad etiladi. |
| **Entry logikasi** | 1) Warmup (≥50 M15/M5, ≥20 M1 bar). 2) **Bias gate** — long faqat M15 yoki H4 bullish bo'lsa (BOS/CHOCH/MSS dan). 3) **Trigger** — narx POI zonasiga kirsa (cooldown 10 min). 4) **Killzone gate** (qattiq rad) — London/NY ichida bo'lishi shart, Asian non-tradable. 5) **Inducement filtri** (qattiq rad). 6) M1-standalone POI rad (agar stack overlap <2). 7) **Confluence scoring** (8 qatlam, max 28 ball). 8) **Tier gate** — ≥SILVER (11). Entry: **market price da tap bo'yicha** (limit emas). |
| **Exit logikasi** | **SL: qat'iy $5** (target=floor=ceiling=5.0 USD — fiksatsiya). **TP: struktura-aware** — eng yaqin M15 swing yoki HTF level (PDH/PDL), `[10]` fallback → nominal R:R ~1:2. Trade boshqaruv downstream: time exit (30 min max hold), adaptive exit (BE @0.5R, profit-lock ladder → +1.7R, ATR trail @2.5R), weekend flatten. |
| **Risk boshqaruv** | Yagona choke point `RiskPolicy.evaluate`. Hard gate: kill-switch, max_concurrent=1, exposure cap 20%, killzone, news blackout, margin ≥500%, SL $5 band, per-setup WR<60% veto. Adaptive risk: rolling-20 WR → risk% tier (pastda batafsil). |
| **Timeframe** | W1 macro / D1 daily / H4 HTF / H1 intermediate / M15 POI / M5 confirm / M1 entry. Real granularlik: **M1-M15**. |
| **Asset class** | FX/commodity — **faqat spot oltin XAUUSD** (Exness: XAUUSDm, XM: GOLD). Hardcoded round-number 2000-2500. Multi-asset out-of-scope. |
| **Uslub** | **Scalping** (qisqa hold, kichik USD target) |
| **Ishonch** | HIGH |

---

# 3. Core Assumptions

Strategiya bozor haqida quyidagi taxminlarni "yopib" turibdi (har biri kodda dalil bilan):

| Taxmin | Dalil (kod) |
|--------|-------------|
| **Trend following** | Bias majburiy: long faqat M15/H4 bullish (`evaluate_all_taps`). htf_bias eng katta confluence qatlami (4 ball). Tuzilma davomiyligi (BOS/MSS) bo'yicha savdo. |
| **Mean reversion** | Entry — narx unmitigated POI (OB/FVG) ga **qaytishi**ga reaksiya, momentum quvish emas. Premium/Discount + OTE (0.62-0.79) — narx discount ga retrace qiladi degan taxmin (buy-the-dip). |
| **Volatility capture** | OB/MSS displacement (energetik) candle talab qiladi (1.5× body/ATR). FVG min 0.3 ATR. Regime: vol_expansion tradable, choppy_low_vol non-tradable. GARCH config bor. |
| **Breakout** | Structure event = oldingi swing breakout (close beyond = BOS/MSS). Breaker block — failed-OB breakout. M1 MSS — micro-breakout trigger. |
| **Liquidity sweep / stop-hunt** | (ICT yadrosi) Narx equal high/low ni ataylab "run" qilib likvidlik yig'adi, keyin teskari buriladi. Sweep+reclaim — eng yuqori likvidlik bali (5). Long → sell-side sweep qidiradi. |
| **Time-of-day / session edge** | Faqat killzone (London/NY) da savdo. Asian non-tradable. Silver Bullet oynalari (03:00/10:00/14:00 NY) bonus. Judas swing, Power-of-Three kodlangan. |
| **Multi-factor confluence** | Bitta trigger savdo qilmaydi — 8 qatlam vaznli ball tier threshold dan o'tishi kerak. Mustaqil tasdiqlar to'planishi ehtimolni oshiradi degan taxmin. |

---

# 4. Risk Analysis

> ⚠️ **Bu bo'lim har bir da'voni haqiqiy manba kodiga tekshirib chiqdi (adversarial verification).** Bir nechta dastlabki yorliq tuzatildi.

| # | Pattern | Mavjudligi | Daraja | Verdikt |
|---|---------|-----------|--------|---------|
| 1 | **Martingale** (yutqazgandan keyin kattalashtirish) | YO'Q | 🟢 LOW | **MISLABELED** — aksincha de-risk qiladi |
| 2 | **Pro-cyclical win-streak over-betting** (yutgandan keyin kattalashtirish) | BOR | 🔴 **HIGH** | **CONFIRMED, live-wired** |
| 3 | **Over-leverage** (1 trade da 20% kapital riski) | BOR | 🔴 **HIGH** | **CONFIRMED** |
| 4 | Consecutive-loss limit yo'q | BOR | 🟢 LOW | CONFIRMED (MEDIUM→LOW tushdi) |
| 5 | Daily-loss limit yo'q | BOR | 🟡 MEDIUM | CONFIRMED |
| 6 | **Drawdown circuit breaker — config-only (o'lik kod)** | QISMAN | 🟡 MEDIUM | CONFIRMED — reklama qilingan, ulanmagan |
| 7 | ML confidence scaling — live path da o'lik | QISMAN | 🟢 LOW | CONFIRMED |
| 8 | Stop-loss yo'q / cheksiz SL | YO'Q | 🟢 LOW | **REFUTED** — SL har doim bor ($5) |
| 9 | Revenge / averaging-down / cheksiz pozitsiya | YO'Q | 🟢 LOW | CONFIRMED (xavfsiz) |

### Eng muhim topilma: bu martingale EMAS

Risk tizimi **rolling win-rate** ga bog'langan, P/L oqimiga emas. Yutqazganda `consecutive_losses++` va WR tushadi → keyingi risk tier **pastroq** tanlanadi. Ya'ni **yutqazish hajmni kichraytiradi** — martingale ning aksi. Test bilan tasdiqlangan: 20 yutqazish → 0.5% risk (`test_risk_layer.py`).

### Asosiy xavf: pro-cyclical 20% over-betting (HIGH)

Adaptive risk tier jadvali (`config/risk.yaml:11-16`):

```
Rolling-20 WR ≥ 80%  →  20% risk   ← cap, eng yuqori
        70-80%       →  15%
        60-70%       →  10%
        50-60%       →   5%
        40-50%       →   2%
        < 40%        →  0.5%        ← floor
```

**Xavf:** yutuq seriyasi WR ni 0.80+ ga ko'taradi → **bitta trade da 20% kapital riski**. Bu "risk-of-ruin" tuzog'i — tizim mean reversion oldidan eng katta tikadi.

**Eng og'irlashtiruvchi detal (kod tekshiruvidan):**
- `max_risk_cap = 0.20` == top tier `0.20` == `total_exposure_cap_pct = 0.20`. Uchalasi **bir xil** → normal va maksimal sizing orasida **xavfsizlik chegarasi yo'q**.
- Yagona kutilgan tormoz — **5% drawdown circuit breaker** — `risk.yaml` da yozilgan, lekin **`src/` da hech qachon o'qilmaydi** (o'lik config). `models.py` dan tashqari `drawdown_circuit` ga 0 ta murojaat.
- `ml_confidence_scaling` (risk ni kamaytirishi mumkin edi) ham live path da **o'lik** — `policy.py:143` uni argumentsiz chaqiradi.
- Bayesian prior (α=β=4, 20-trade window) escalatsiyani qiyinlashtiradi: top tier uchun ~19-20/20 yutuq kerak. Lekin **erishish mumkin va erishilganda cheksiz**.

### Live path da nima HAQIQATAN ishlaydi

✅ **Ulangan:** manual kill switch (faqat yangi entry bloklaydi), margin floor 500%, max_concurrent=1, exposure cap 20%, SL $5 band, per-setup WR<60% veto, avtomatik de-risking (WR tier).

❌ **Ulanmagan (o'lik config / Phase-later):** drawdown circuit breaker, black-swan halt, pattern-saturation pause, adversarial stress test, consecutive-loss limit, daily-loss limit, ML confidence down-scaling.

> `CLAUDE.md` buni ochiq tan oladi: *"Hech qanday daily/consecutive limit yo'q (faqat margin call + manual kill switch)"* — bu dizayn niyati, regressiya emas.

**Net xulosa:** Live risk path = **win-rate-driven pro-cyclical sizing, kapital-drawdown tormozisiz va loss-streak/daily tormozisiz.** Yutuq seriyasida 20%-risk top-tier tikishlar bilan bot va kapital orasida faqat manual kill switch + broker margin floor turadi.

---

# 5. What Can Be Reused In VektoriX

Faqat **domen bilimi** (kod emas):

### Trading konseptlari
- **ICT/SMC pattern kutubxonasi** — Order Block, FVG, IFVG, Breaker, liquidity sweep, MSS/BOS/CHOCH, OTE/Premium-Discount, Judas swing. Bular VektoriX Strategy domeni uchun boy signal lug'ati.
- **Multi-timeframe bias kaskadi** — HTF bias → POI → entry refinement. "Yuqori TF kontekst, past TF trigger" — universal konsept.
- **Confluence scoring → tier** — bir nechta mustaqil tasdiqni vaznli ball ga aylantirish va tier (DIAMOND/GOLD/SILVER/BRONZE) ga bo'lish. VektoriX Signal modeli uchun: signal **ishonch darajasi** g'oyasi.

### Risk konseptlari
- **Win-rate-responsive sizing** (to'g'ri tomoni) — yutqazganda avtomatik de-risk. Bu **DL-006 (Capital Preservation First)** ga mos g'oya — agar pro-cyclical yuqori uchi **qat'iy cheklansa**.
- **Per-setup-type WR tracking** — har setup turi alohida kuzatiladi, WR<60% bo'lsa o'chiriladi. VektoriX Strategy Instance performance tracking uchun yaxshi g'oya.
- **Tier-based position scaling** — signal sifatiga qarab hajm (BRONZE=0, DIAMOND=full). Risk Engine uchun foydali konsept.

### Lifecycle / signal / execution konseptlari
- **Yagona risk choke point** — har signal `RiskPolicy.evaluate` dan o'tadi, bypass yo'q. Bu aynan **PP-005 (Risk Before Execution)** ning amaliy isboti.
- **Server-side stops mandatory** — SL/TP brokerda yashaydi, "broker = source of truth". Reliability konsepti.
- **Adaptive exit grammar** — BE → profit-lock ladder → ATR trail. Pozitsiya boshqaruv lug'ati.
- **Killzone / session edge** — vaqt-asosli savdo cheklash. Strategiya darajasidagi filtr konsepti.
- **News blackout** — yuqori-impact event atrofida savdo to'xtatish. Risk filtri konsepti.
- **State reconciliation** — startup da broker ↔ local DB sinxronizatsiya. (VektoriX da Account/Position aggregatlar uchun muhim.)
- **Observability** — har signal (rad etilgani ham), trade, equity SQLite/JSONL ga yoziladi. Bu **PP-007 (Observability by Default)** bilan to'g'ridan-to'g'ri mos.

---

# 6. What Should NOT Be Reused

VektoriX tamoyillariga **zid** keladigan g'oyalar:

### ❌ DL-006 (Capital Preservation First) ga zid
- **20% per-trade risk tier va pro-cyclical escalatsiya.** Bu kapital saqlashning aksi — yutuq seriyasida eng katta tikish. VektoriX Risk Engine bunday tier jadvalini qabul qila olmaydi.
- **Drawdown circuit breaker ni "config-only" qoldirish.** Reklama qilingan, lekin ulanmagan xavfsizlik = soxta xavfsizlik hissi. VektoriX da har xavfsizlik mexanizmi **wired va test qilingan** bo'lishi shart.
- **max_risk_cap == exposure_cap == top_tier** (xavfsizlik chegarasi yo'q). Cap lar bir-birini cheklamasligi kerak.

### ❌ PP-005 (Risk Before Execution) — nuance
- Legacy da risk gate **bor** (yaxshi), lekin **anti_loss qatlami butunlay o'lik**. VektoriX da "risk check bor" yetarli emas — u **to'liq** bo'lishi kerak (drawdown, daily, consecutive — hammasi wired).

### ❌ PP-006 (Human Override) ga zid
- **"Flatten-now" / "kill-all" komandasi yo'q.** Kill switch faqat yangi entry ni bloklaydi, ochiq pozitsiyalarni yopmaydi. Favqulodda chiqish faqat brokerda qo'lda mumkin. Bu PP-006 ning zaif amalga oshirilishi — VektoriX da foydalanuvchi **istalgan vaqt pozitsiyani yopa olishi** shart (DL-011).
- **Halt qilinganda exit-management davom etadi** — qisman to'g'ri, lekin foydalanuvchi to'liq nazoratni talab qilsa, aniq "emergency stop" bo'lishi kerak.

### ❌ DL-008 / DL-014 (Paper mandatory, Lifecycle) ga zid
- **`--paper` flag "live mode forced" bilan override qilingan** — paper-mode order suppression to'liq emas. Bu DL-008 ni buzadi: paper va live bir xil bo'lib qoladi.
- **Backtest framework yo'q** — strategiya backtest→paper→live pipeline ini bosib o'tmaydi. VektoriX da bu majburiy state machine.
- **Backtest/paper/live alohida-alohida emas, lekin yagona Strategy Instance identiteti ham yo'q** — bot bitta monolit. DL-014 buni God Object deb rad etadi.

### ❌ DL-007 / DL-004 (Strategy/Execution separation, Provider-agnostic) ga zid
- **Bitta MT5 SDK ga mahkam bog'langan** — XAUUSDm/GOLD symbol, MT5 order type, USD-price-move stop lar core logikaga tarqalgan. Bu "MT5 bot" — VektoriX adapter pattern (DL-004) talab qiladi.
- **Single-asset, single-broker, single-position** dizayni — VektoriX multi-strategy, multi-provider, multi-account.

---

# 7. Scalping Analysis

| Xususiyat | Mavjud | Izoh |
|-----------|--------|------|
| Scalping strategiyalar | ✅ PRESENT | Bu — scalping bot |
| HFT logikasi | ❌ ABSENT | Bar-asosli, 50ms poll, lekin signal faqat bar close da |
| Small-capital growth | 🟡 PARTIAL | %-equity sizing, lekin micro-account logikasi yo'q |
| Rapid compounding | 🟡 PARTIAL | Implicit (%-equity), aniq compounding scheduler yo'q |

### Scalping (PRESENT)
- **Nazariya:** XAUUSD da qisqa hold (M1=15min, M5=45min, M15=120min), kichik USD target ($5-25), killzone ichida. ICT "precision entry" — POI tap da market entry.
- **Xavf:** Scalping spread/komissiya ga sezgir (Exness 25pt, XM 35pt spread + $7/lot). Qat'iy $5 SL — gold ning normal shovqinida tez-tez urilishi mumkin. Yuqori chastota → yuqori transaksiya xarajati.
- **VektoriX moslik:** ⚠️ **Neytral.** Scalping o'zi tamoyilga zid emas. Lekin scalping + 20% pro-cyclical risk = xavfli kombinatsiya. VektoriX da scalping strategiya bo'lishi mumkin, **agar** Risk Engine qattiq cheklasa va paper trading da isbotlasa (DL-008).

### HFT (ABSENT)
- **Nazariya:** Order-book, latency, co-location, sub-second turnover — bu yerda **yo'q**.
- **Xavf:** —
- **VektoriX moslik:** ✅ Mos emasligi yaxshi. HFT VektoriX scope idan tashqari (retail Trading OS).

### Small-capital growth (PARTIAL)
- **Nazariya:** %-equity sizing kichik accountdan o'sishga imkon beradi. min_lot ga round, past bo'lsa rad.
- **Xavf:** Kichik kapital + 20% per-trade risk = **tez yo'q bo'lish** xavfi. Founder ning MT5 demo $3000 konteksti bilan bog'liq.
- **VektoriX moslik:** ⚠️ **Ehtiyot.** "Kichik kapitalni tez o'stirish" g'oyasi **DL-006 ga zid** bo'lishi mumkin agar agressiv risk bilan birga kelsa. VektoriX birinchi vazifasi — saqlash, o'stirish emas.

### Rapid compounding (PARTIAL)
- **Nazariya:** Equity o'sgan sari %-risk avtomatik kattalashadi (implicit compounding). Profit-lock ladder yutuqlarni himoya qilib equity ratchet ga imkon beradi.
- **Xavf:** Compounding + pro-cyclical sizing = eksponensial escalatsiya. Drawdown da geometrik zarar.
- **VektoriX moslik:** ❌ **Zid (agressiv shaklda).** "Tez compounding" rejimi DL-006 va Capital Preservation bilan to'qnashadi. Compounding bo'lishi mumkin, lekin **sekin, cheklangan, drawdown-aware** bo'lishi shart.

---

# 8. Lessons Learned — Top 10

Agar VektoriX ni bugun boshlasak, bu legacy loyihadan 10 ta asosiy dars:

1. **Xavfsizlik mexanizmi "config da bor" ≠ "ishlaydi".** Legacy ning eng katta saboq: drawdown circuit breaker, black-swan halt, anti-loss qatlami — hammasi `risk.yaml` da yozilgan, lekin **hech qachon o'qilmaydi**. → VektoriX: har risk guard **wired + test + observability** bilan kelishi shart. Reklama qilingan xavfsizlik — soxta xavfsizlik.

2. **Pro-cyclical sizing — yashirin risk-of-ruin.** "Yutganda ko'proq tik" mantiqiy ko'rinadi, lekin mean reversion oldidan eng katta tikadi. → VektoriX Risk Engine: per-trade risk **qat'iy yuqori cheklov** bilan, win-streak escalatsiyasiz.

3. **Cap lar bir-birini cheklashi kerak.** `max_risk_cap == exposure_cap == top_tier` = xavfsizlik chegarasi yo'q. → VektoriX: cap lar **mustaqil qatlamlar** bo'lsin (per-trade < exposure < drawdown < daily).

4. **Human Override = "flatten-now" ham bo'lishi kerak.** Kill switch faqat entry bloklasa, foydalanuvchi favqulodda chiqa olmaydi. → VektoriX DL-011: foydalanuvchi **istalgan vaqt pozitsiyani yopa olishi** shart, faqat yangi entry to'xtatish emas.

5. **Paper ≠ live bo'lishi shart.** `--paper` flag "live forced" bilan override qilingani — DL-008 ning aniq buzilishi. → VektoriX: paper va live **arxitektura darajasida** ajratilgan (DL-014 state machine).

6. **Provider-coupling — texnik qarz.** MT5 symbol/order/stop core ga tarqalgani "MT5 bot" qiladi. → VektoriX DL-004: provider-specific kod **faqat adapter** ichida.

7. **Strategy/Execution ajratish boshidan.** Legacy da strategiya SL/TP price emit qiladi, lekin engine monolit. → VektoriX DL-007: Strategy faqat signal, Execution alohida — backtest/paper/live da bir xil ishlashi uchun.

8. **Observability legacy ning kuchli tomoni — saqlang.** Har signal (rad etilgani ham), trade, equity JSONL/SQLite ga yozilgan. Bu PP-007 ning yaxshi namunasi. → VektoriX: shu darajadagi audit trail, lekin "nega bu trade?" javobi **risk qarori sababi** bilan birga.

9. **Confluence → tier — qayta ishlatiladigan signal modeli.** Bir nechta tasdiqni vaznli ball + ishonch tier ga aylantirish — VektoriX Signal modeli uchun kuchli g'oya. (Glossary: Signal = trading intent + confidence.)

10. **Backtest framework — kechiktirilmasligi kerak.** Legacy Phase 3 gacha keldi, lekin backtest hali yo'q — ya'ni strategiya **hech qachon to'g'ri validatsiyadan o'tmagan**. → VektoriX R-006: founder backtest→paper→live ni bosib o'tishi birinchi milestone. Validatsiyasiz strategiya = nazariy strategiya.

---

## Ilova: VektoriX hujjatlariga ta'sir

Bu tahlil quyidagi VektoriX qarorlarini **mustahkamlaydi** (legacy = real-world dalil):

| VektoriX | Legacy dalili |
|----------|--------------|
| DL-006 (Capital Preservation) | 20% pro-cyclical + o'lik drawdown breaker = nima uchun kerak |
| PP-005 (Risk Before Execution) | Yagona choke point ishlaydi — lekin to'liq bo'lishi shart |
| PP-006 / DL-011 (Human Override) | Flatten-now yo'qligi = zaiflik |
| DL-007 (Strategy/Execution) | Monolit engine = nima uchun ajratish kerak |
| DL-008 (Paper mandatory) | `--paper` override + backtest yo'qligi = nima uchun majburiy |
| DL-004 (Provider-agnostic) | MT5-coupling = nima uchun adapter |
| R-006 (founder live ga yetmasligi) | Backtest yo'qligi = validatsiyasiz tizim |

> **Eng katta meta-dars:** Legacy-trade texnik jihatdan boy (ICT detektorlar, adaptive risk, Telegram, SQLite), lekin **xavfsizlik qatlami yarim ulangan va validatsiyasiz**. VektoriX ning butun "documentation-first, capital-preservation-first, paper-mandatory" falsafasi — aynan shu tajribaga javob.

---
*Manba: 14-agentli verifikatsiya workflow (wr3s5u1k9). Har risk da'vosi `legacy-trade/src/scalp/` manba kodiga fayl:satr darajasida tekshirildi. Read-only — hech qanday fayl o'zgartirilmadi.*
*Oxirgi yangilanish: 2026-06-20*
