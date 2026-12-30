# Strategiyalar tadqiqoti (STRATEGY_RESEARCH)

**Sana:** 2026-11-15 · **Siyosat:** D-001 (kod o'qiladi va o'rganiladi; bizning repolarga ko'chirilmaydi — spetsifikatsiyalar o'z so'zimiz/psevdokodimizda).
**Batafsil qismlar (to'liq spetsifikatsiyalar, psevdokod, fayl:qator dalillari):**
- `STRATEGY_RESEARCH_part_A.md` — Pine (119 skript: 113 indicator, 6 strategy) + kanal post tavsiflari → **34 spetsifikatsiya** (22 SPEC COMPLETE, 6 PARTIAL, 6 INSUFFICIENT EVIDENCE).
- `STRATEGY_RESEARCH_part_B.md` — MQL4/MQL5 manbalar (94 fayl) → 15 EA mantig'i, risk sinflari, eng yomon ekspozitsiya hisoblari.

> Hech bir strategiya hali **backtest qilinmagan**. Quyidagi barcha baholar — kod/tavsif o'qishga asoslangan (INFERENCE), statistik dalil emas.
> Backtest holati ustuni `VALIDATION_PLAN.md` fazalari bo'yicha yangilanadi.

## 1. Asosiy topilmalar (FACT, dalillar qismlarda)

1. **Look-ahead CONFIRMED — 15 Pine skript deb belgilangan; REVIEW RV-11: ulardan ba'zilari qisman oshirilgan (`TXT.txt:426` — `[1]` bilan xavfsiz, `:621` — chaqiruv izohda; `Blackflag…:60` xavfsiz, haqiqiy look-ahead `:155`) → aniq son F2 da qayta sanaladi:** `request.security(..., lookahead=barmerge.lookahead_on)` HTF qiymatiga `[1]` siljishisiz qo'llangan; signalga ta'sir qiladiganlar: `TXT.txt:673`, `SAIYAN_OCC_Strategy_R5.41.txt:715`, `PRO V6.txt:992`, AlgoX V22 (27–28, 78–84; "Repaint Signals" default yoqiq). Bu skriptlarning grafikdagi/strategy tester natijalari **ishonchsiz**.
2. **Risk sinflari (MQL, part B):** A (SL bor, bitta pozitsiya) — Pirate, TopBottomEA, AK-47, Sodda Robot; B — e-Regr, Black Rock oilasi; **C (grid/martingale/recovery, SL yo'q yoki chegarasiz)** — SouthEast, gold_rush, ZoneHedge, SPFX Recovery Zone, Hedging Martingale, RSI Recovery, Arbitrage.
3. **Kod sifati xatolari:** ZoneHedge `Stoploss=5000` kiritiladi, lekin ishlatilmaydi; Black Rock SL hisobida birlik xatosi; TopBottom tester va jonli rejimda turli vaqt oynalari; AK-47 doim faqat SELL-STOP.
4. **Kanalda faqat nomi bor, kodi yo'q:** ORB, London Breakout, News Straddle, Double Supertrend+ADX (#5824), ATR dashboard (#5843) — ular uchun spetsifikatsiya "mos yozuv" (adabiyot) sifatida yoziladi va **alohida gipoteza** sifatida sinaladi.

## 2. Umumiy reyting (part A + part B birlashtirilgan, test navbati taklifi)

| # | Strategiya | Turi | Manba | Testability | Parametrlar | Look-ahead | Risk sinfi | Nega |
|---|---|---|---|---|---|---|---|---|
| 0 | **Turtle / Donchian 20/10** | trend (benchmark) | adabiyot | 5 | 2 | NONE | A | **kontrol**: murakkabroq strategiya shundan yaxshi bo'lishi shart |
| 1 | **Troika** (3 ketma-ket H1 sham, ADR asosida TP/SL) | momentum | `troika_strategy.pine` + PDF (#6390) | 5 | 12 | NONE | A | aniq gipoteza, tez rad/qabul |
| 2 | **Breakout Targets + ATR SL/3TP moduli** | breakout + risk moduli | Pine (MPL-2.0) + #6114 | 4 | 7 | bar-close variantda NONE | A | ruxsatli litsenziya; ATR moduli boshqa strategiyalarga ham kerak |
| 3 | **NR2/NR20 + Inside Bar** | volatillik siqilishi → breakout | #5742 + smart nr2 | 4 | ~4 | asl variantda bir bar o'z-o'ziga tetik → **to'g'rilangan** (t+1) variant sinaladi | A | kanal targ'ib qilgan; hindsight ta'sirini o'lchash imkoni |
| 4 | **Pirate** (RSI + SMA chetlanish, tungi oyna) | mean reversion skalper | `Pirate.mq4` | 4 | ~8 | — | A (SL 35 / TP 20 pip) | MQL ichida eng aniq qoidalar; TP<SL — win-rate talabi yuqori |
| 5 | **TopBottomEA** (Bollinger kengligi + Williams %R, M1) | mean reversion | `TopBottomEA.mq4` | 4 | ~7 | — | A | SL:TP = 2.7:1 — spread ostida sezgir; tester/jonli oyna farqi tuzatiladi |
| 6 | **Likvidlik supurish + displacement (SMC)** | SMC | Pine (part A F5b) | 4 | 12 | NONE | A | Order Block yo'nalishining eng formallashgan vakili |
| 7 | **e-Regr** (regressiya kanali) | mean reversion | `e-Regr.mq4` + `i-Regr` | 4 | ~5 | — | B (SL default 0 → majburiy SL qo'shiladi) | kichik tajriba |
| 8 | DTC 6-EMA lenta, Yetim Sham, TR Golden Fibo, GainzAlgo, RSI Signals | turli | Pine | 3–5 | 6–15 | NONE (yetim sham — limit-fill modeli kerak) | A | ikkinchi to'lqin |
| — | SAIYAN, SWIFT, PRO V6, AlgoX | turli | Pine | — | — | **CONFIRMED** | — | avval `[1]` bilan qayta yozish; aks holda chetlatiladi |
| — | ORB, London, News Straddle, Double ST+ADX | breakout / news / trend | adabiyot + post | 3–4 | 4–8 | — | A | kanal kodi yo'q — mustaqil gipoteza sifatida |
| **HR** | SouthEast, gold_rush, ZoneHedge, SPFX, Hedging Martingale, RSI Recovery, Arbitrage | grid / martingale / recovery | MQL | — | — | — | **C** | **faqat risk-simulyatsiya** (MC, margin/stop-out, gap stress); real hisobga yo'q |

## 3. Har bir strategiya uchun majburiy spetsifikatsiya maydonlari

Entry · Exit · Stop-loss · Take-profit · Position sizing · Timeframe · Indikatorlar (parametrlari bilan) · Bozor rejimi · Failure scenarios · Repaint/look-ahead · Testability · Status — **part A/B'da har biri uchun to'ldirilgan**.
Barcha implementatsiyalar uchun umumiy qoidalar (VALIDATION_PLAN §3–4): signal faqat **yopilgan** barda; fill — keyingi bar ochilishi yoki tick; SL-birinchi (bar rejimida); xarajatlar majburiy; spetsifikatsiya testdan oldin git'ga muzlatiladi.

## 4. VektoriX/Nautilus integratsiyasi (D-003)

- Har bir strategiya **bir marta** VektoriX `Strategy` sifatida yoziladi → Nautilus adapteri orqali backtest, keyin paper/live.
- Umumiy qayta ishlatiladigan modullar (bir joyda, testlangan): ATR SL/TP + R-ladder (#2), sessiya/DST taqvimi (ORB/London/Troika), yangilik filtri (kalendar), HTF-yopilgan-bar yordamchisi (look-ahead'dan himoya), pozitsiya hajmi (% risk, contract size bilan — audit F-10).
- VektoriX'dagi mavjud `strategies.py`/`atr_ema`/`adx_di`/`ema_momentum` — tadqiqot prototipi (audit: FIX); `ict_adapter.py` — karantin (F-01).

## 5. Backtest holati

| Strategiya | Spetsifikatsiya | Kod | IS | WFA/MC | OOS | MT5 kross | Demo |
|---|---|---|---|---|---|---|---|
| hammasi | part A/B | — | — | — | — | — | — |

(Ochiq qaror **D-007**: test navbati va qabul mezonlari.)
