# STRATEGY_RESEARCH_part_A — "Takrorlanmas Robotlar" kanali: Pine skriptlar va post tavsiflaridan test qilinadigan strategiya spetsifikatsiyalari

**Agent:** 4a (strategy researcher) · **Sana:** 2026-11-15 · **Rejim:** faqat O'QISH (hech qanday yuklab olingan kod ishga tushirilmagan, hech qanday URL ochilmagan).
**Siyosat (D-001):** uchinchi tomon kodi o'qildi va tahlil qilindi, lekin nusxalanmadi; barcha pseudokodlar o'z so'zlarimizda yozilgan.
**Ishonch belgilari:** `FACT` = kod/matnda ko'rildi (fayl:satr yoki post #id keltirilgan). `INFERENCE` = FACT'dan chiqarilgan xulosa. `UNKNOWN` = manbada yo'q.

Yo'l qisqartmalari:
- `[DL]` = `<USER_HOME>\Downloads\Telegram Desktop\ChatExport_2026-11-14 (3)\files`
- `[EX]` = `<PROJECT_ROOT>\research\tg-takrorlanmas-robotlar\extracted`
- `[CH]` = `<PROJECT_ROOT>\research\tg-takrorlanmas-robotlar\chunks` (post matnlari, `chunkN.txt`)

---

## 0. Qamrov va usul (halol hisobot)

| Ko'rsatkich | Qiymat |
|---|---|
| Topilgan Pine fayllar (md5 bo'yicha noyob) | **119** (1 ta aniq dublikat: `Drone Arrows (1).txt`) |
| — `[DL]` dan | 50 (7 ta `.pine` + 43 ta Pine-in-`.txt`) |
| — `[EX]` dan | 69 (rekursiv qidiruv: `//@version` sarlavhasi bo'yicha) |
| `indicator()` / `study()` | **113** |
| `strategy()` | **6** (GainzAlgo V2, SAIYAN OCC R5.41, TXT.txt="SWIFT", super.txt="GG Shot - Decoded", AlgoX V22 SuperTrend, Flux Charts SFX Algo) |
| 7 ta `.pine` faylning (AMD, Aziz_Xalikov, Matematik_2_6, TR Golden Fibo, TR_Trend_Fibo, troika_strategy, yetim_sham) turi | **hammasi `indicator()`** — nomida "Strategiya/strategy" bo'lsa ham haqiqiy `strategy()` emas, ya'ni Pine Strategy Tester bilan to'g'ridan-to'g'ri backtest qilib bo'lmaydi (FACT: har birining `indicator(` satri). |

**Qanchasi to'liq o'qildi:** 7 ta `.pine` (to'liq), 6 ta `strategy()` (kirish/chiqish yadrosi to'liq, yordamchi/vizual qismlar skan), va yana ~14 ta indikator (smart nr2, Breakout Targets, Order Blocks Volume Delta 3D, Shoh Ake Bank, Alpha Hunter, DTC v1.35, Drone Arrows, Madrimov Ribbon, River Strategy, RSI Signals Entries, Turtle, Donchian, Bollinger-Nadaraya, ICT KillZone). Qolgan ~85 ta indikator faqat statik skan (regex: `lookahead_on`, `strategy.*`, `ta.supertrend`, ADX, TP/SL) bilan ko'rildi — ular uchun spetsifikatsiya yozilmadi (ko'pchiligi vizual/dashboard indikatorlar).

**Mavjud bo'lmagan fayllar (muhim):** post #5824 "double.rar" (Double Supertrend + ADX) va #5843 "indicator ATR.rar" (ATR + SL + 3TP dashboard) `[DL]` da **yo'q** va `[EX]` da ochilmagan. Ularning aniq kodi o'qilmadi; mos bo'limlarda faqat post matni + eng yaqin analog skriptlar ishlatildi (INFERENCE).

**Post #6205 haqida:** matnda investor-akkaunt kirish ma'lumotlari ochiq yozilgan; bu hisobotga ko'chirilmadi va ishlatilmadi.

Look-ahead/repaint talqini (bu hujjatda): **CONFIRMED** = kodda `request.security(..., lookahead=barmerge.lookahead_on)` HTF ifodasini `[1]` siljishisiz oladi va u signal/spath'ga ta'sir qiladi yoki ko'rsatiladi — ko'rsatilgan satr o'qib tasdiqlangan; tarixiy barda kelajak (HTF barning yakuniy qiymati) "sizib" kiradi. **POSSIBLE** = signal yopilmagan (realtime) barda hisoblanadi (`barstate.isconfirmed` yo'q), natijada tik davomida paydo bo'lib yo'qolishi mumkin; yoki pivot kechikib tasdiqlanadi va chizma orqaga qo'yiladi. **NONE** = bar-close signali + HTF'dan faqat `[1]`/lookahead_off.

---

## 1. Xulosa jadvali

Testability 1–5 (5 = qoidalar to'liq aniq). "Parametrlar" = strategiyaga tegishli kirishlar (vizual/dashboard'siz) + qattiq kodlangan muhim konstantalar (yuqori son = overfit xavfi).

| # | Strategiya | Manba | Testability | Parametrlar | Repaint / look-ahead | Status |
|---|---|---|---|---|---|---|
| F1 | Opening Range Breakout (ORB) | #5110 (faqat `.ex5` nomi); `[DL]\River Strategy with SuperScalper.txt:1052-1082` (faqat diapazon chizish) | 1 | UNKNOWN (kod yo'q) | NONE (ORB qismi) | INSUFFICIENT EVIDENCE |
| F2 | London Breakout | #5153 (faqat `.ex4` nomi) | 1 | UNKNOWN | UNKNOWN | INSUFFICIENT EVIDENCE |
| F3 | NR2/NR20 + Inside Bar (Smart NR) | #5742/#5743; `[EX]\0488_smart.rar_\smart\smart nr2.txt` | 3 | ~16 (+2 qattiq) | **CONFIRMED** (bir bar ichida o'z-o'ziga tetik, satr 259-291) | SPEC COMPLETE |
| F4 | Double Supertrend + ADX | #5824 (fayl yo'q); analoglar: AlgoX V22, Scalper Pro, GG Beluga | 2 | UNKNOWN (kompozit ~10) | POSSIBLE (analoglarda) | PARTIAL |
| F5a | Order Block (Flux, hajm-delta) + 6 qadamli qoida | #5570; `[EX]\...Order Blocks Volume Delta 3D Flux Charts...txt` | 3 | 2 + 2 qattiq (+ qoida parametrlari UNKNOWN) | POSSIBLE (pivot kechikishi, Wick-invalidatsiya) | PARTIAL |
| F5b | Likvidlik supurish + displacement ("Shoh Ake Bank") | #6403-#6404; `[DL]\Shoh_Ake_Bank_Strategy_v1_Pro.txt` | 4 | 12 | POSSIBLE | SPEC COMPLETE |
| F5c | ICT Kill Zone / Silver Bullet | #5169; `[DL]\Indicator ICT + Kill Zone + Sillver Bullet...txt` | 1 | — | NONE (kirish qoidasi yo'q) | INSUFFICIENT EVIDENCE |
| F6 | News Straddle ("buy sell stop v4") | #6322 (`.ex5`), #3268 News Blaster (preset nomlari) | 2 | ~8 (preset nomlari) | UNKNOWN | INSUFFICIENT EVIDENCE |
| F7 | ATR-asosli SL / 3 TP moduli | #5843 (fayl yo'q); 6 ta analog skript | 4 | 3–6 | modulga bog'liq | SPEC COMPLETE |
| F8a | DTC — 6-EMA lenta (trend siljishi) | `[DL]\DTC - v1.35.txt:82-125` | 4 | 6 EMA + SL%/TP×4 | NONE (chart TF) | SPEC COMPLETE |
| F8b | Alpha Hunter — EMA(high/low) kanal + ADX + hajm | `[EX]\0040_alpha.rar_\...Alpha Hunter...txt:47-89` | 4 | 11 | POSSIBLE | SPEC COMPLETE |
| F8c | Madrimov Ribbon Pullback v2 | #6104; `[EX]\0543_TradingView.rar_\TradingView.txt` | 4 | 9 + MA 75/90 | POSSIBLE (HTF `security`, satr 69-70) | SPEC COMPLETE |
| F8d | Turtle / Donchian kanal breakout (20/10) | `[EX]\...turtle tradingview indikator.txt:28-31`; `[DL]\DONCHIAN Kanali.txt` | 5 | 2 | POSSIBLE (high intrabar) | SPEC COMPLETE |
| F8e | Supertrend(7×ATR10) o'qlari — Drone Arrows / Scalper Pro | #5348; `[DL]\Drone Arrows.txt:41-99`, `Scalper Pro:60-90` | 4 | ~10 | POSSIBLE | SPEC COMPLETE |
| F8f | "River" (Bollinger 55/0.2σ) | #5124; `[DL]\River Strategy with SuperScalper.txt:3-7,12-60` | 2 | 2 + qattiq konstantalar | **CONFIRMED** (satr 883-884, faqat pivot/ko'rsatish) | PARTIAL |
| F8g | Breakout Targets (hajm-siqilish diapazoni) | #6114; `[EX]\0101_Breakout_Targets.rar_\Breakout Targets.txt` | 4 | 7 | POSSIBLE | SPEC COMPLETE |
| F9a | RSI Signals Entries (zonali o'rtachaga qaytish) | `[EX]\0308_...\Indicator RSI Signals Entries...txt:78-157` | 5 | 10 | NONE (default) | SPEC COMPLETE |
| F9b | Bollinger-Nadaraya (Flux) | `[DL]\BOLLINGER.txt` | 1 | — | POSSIBLE (smoothing) | INSUFFICIENT EVIDENCE |
| F10a | South East EA V3.0 (grid + martingale) | #2549/#2576; `[EX]\0002_...\SouthEastEA V3.0.mq5` | 2 | 50+ | n/a (MQL) | PARTIAL |
| F10b | RSI Recovery EA ("martingale") | #4219; `[EX]\0460_...\RSI RECOVERY SOURCE CODE.mq5` | 5 | 6 | n/a | SPEC COMPLETE |
| F10c | Quantum King / Grid Master / EA CLASICO / AW Recovery / Zone Recovery | #6133-#6134, #1004, #1056, #5845, #5013/#6148 | 1 | UNKNOWN | n/a | INSUFFICIENT EVIDENCE |
| P1 | GainzAlgo V2 [Alpha] (`strategy()`) | #5058; `[DL]\GainzAlgo V2.txt` | 5 | 3 + 5 qattiq | NONE | SPEC COMPLETE |
| P2 | SAIYAN OCC R5.41 (`strategy()`) | #5162; `[DL]\SAIYAN_OCC_Strategy_R5.41.txt` | 3 | 13 | **CONFIRMED** (satr 715) | SPEC COMPLETE |
| P3 | SWIFT / TXT.txt (`strategy()`, MPL-2.0) | #5424; `[DL]\TXT.txt` | 3 | ~17 | **CONFIRMED** (satr 673) | SPEC COMPLETE |
| P4 | GG Shot — Decoded / super.txt (`strategy()`) | #5539; `[DL]\super.txt` | 4 | ~12 | NONE (signal) / POSSIBLE | SPEC COMPLETE |
| P5 | AlgoX V22 SuperTrend (`strategy()`) | #5727-#5728; `[EX]\0286_...\...AlgoX V22...txt` | 3 | ~16 + 5 qattiq | **CONFIRMED** (satr 27-28, 78-84, default YOQIQ) | PARTIAL |
| P6 | Flux Charts SFX Algo v2.2.1 (`strategy()`) | #5912; `[EX]\0184_...\Flux Charts - SFX Algo_UPGRADE v6.txt` | 3 | ~20 | **CONFIRMED** (satr 1700-1701, faqat S/R) | PARTIAL |
| T1 | TR AMD (Accumulation–Manipulation–Distribution) | #6118-#6119; `[DL]\AMD.pine` | 4 | 13 | POSSIBLE | SPEC COMPLETE |
| T2 | Aziz Xalikov (parallel kanal + RSI) | #6093-#6094; `[DL]\Aziz_Xalikov_Strategiyasi.pine` | 3 | 12 | POSSIBLE | SPEC COMPLETE |
| T3 | Matematik 2.6 (diapazon ÷ 2.6) | #6422-#6425; `[DL]\Matematik_2_6_...pine` | 3 | 7 + 2 qattiq | POSSIBLE | SPEC COMPLETE |
| T4 | Troika (3 ketma-ket H1 sham) | #6390-#6391; `[DL]\troika_strategy.pine` | 5 | 12 | NONE | SPEC COMPLETE |
| T5 | Yetim Sham (5 shamli naqsh + limit) | #6372-#6373; `[DL]\yetim_sham.pine` | 4 | 7 | NONE | SPEC COMPLETE |
| T6 | TR Golden Fibo (swing + 0.5–0.618 zona) | `[DL]\TR Golden Fibo.pine` | 4 | 6 + ~8 qattiq | POSSIBLE | SPEC COMPLETE |
| T7 | TR Trend Fibo (trend chizig'i sinishi) | #5000 (1.618 g'oyasi); `[DL]\TR_Trend_Fibo.pine` | 4 | 4 + qattiq | POSSIBLE | SPEC COMPLETE |

**Status hisobi (34 ta yozuv):** SPEC COMPLETE = **22**, PARTIAL = **6**, INSUFFICIENT EVIDENCE = **6**.

---

## 2. Umumiy tavsiyalar (barcha strategiyalarga tegishli)

- **Bar ichidagi tartib noaniqligi:** deyarli barcha skriptlar bir barda ham SL, ham TP tegsa, qaysi biri birinchi bo'lganini bilmaydi (troika: TP tekshiruvi SL'dan oldin, satr 343 vs 357 — optimistik; yetim_sham: SL oldin, satr ~460 — pessimistik). Bizning backtestda: 1 daqiqalik (yoki tick) ma'lumot yoki har doim "SL birinchi" qoidasi.
- **Pine ≠ MT/Python backtest:** `strategy.entry` signal bar yopilgandan keyin keyingi bar ochilishida to'ldiriladi (`process_orders_on_close=true` bo'lsa bar yopilishida — TXT.txt:15). Spread/komissiya/slippage Pine'da default 0.
- **Kechikish:** post #5909 (kanalning o'zi) signal shamdan keyin chiqishi, TP1/TP2 allaqachon urilgani va spreadning 10 pipsni yeyishini aytadi — ya'ni bar-close signallari uchun real fill narxi chizma narxidan yomonroq. Test: `entry = keyingi bar ochilishi + spread`.
- **Yangilik/spread:** #6077 (TR_NewsFilter) va #6322 qarama-qarshi fikrlarni beradi (yangilikda to'xtatish vs yangilik oldidan yoqish) — ikkala rejimni ham alohida test qiling.
- **Risk qoidalari (kanal):** 1–2% risk, R:R ≥ 1:2, ketma-ket zarardan keyin pauza, SL majburiy (#6104, #6114, #6121). Bu qoidalar skriptlarning o'zida deyarli yo'q (faqat TR Golden Fibo `i_riskPct` — statistika uchun virtual).

---

## 3. Majburiy oilalar

### F1. Opening Range Breakout (ORB)

- **Manba dalili:** post #5110 faqat fayl nomi "The ORB Master.ex5" (binar, matn yo'q) — `[CH]\chunk3.txt:2002`. #3512 "Range Breakout Day Trader MT4 V2.2.rar" ham faqat nom (`chunk3.txt:34`). #6283 "NEWYORK BREAKOUT V4" — kanal o'zi "real bozorda yaxshi ishlamadi" deb yozgan (FACT). Kodda ORB faqat `[DL]\River Strategy with SuperScalper.txt:1052-1082` da: sessiya `0915-0945` ichidagi high/low'ni chizadi (kirish/chiqish qoidasi yo'q). Litsenziya: MPL-2.0 (`© Gilanns`, satr 1-2).
- **Entry / Exit / SL / TP / Sizing:** UNKNOWN (manbada yo'q). River ORB bloki hech qanday signal bermaydi (FACT: faqat `plot` va `orb_high/orb_low`).
- **Timeframe:** UNKNOWN; River kodida `hide = intraday va multiplier ≤ 10` (satr 1058) → M1–M10.
- **Instrument:** UNKNOWN. **Indikatorlar:** sessiya oynasi (input.session `0915-0945`).
- **Rejim:** UNKNOWN (post #6114 umumiy breakout uchun "flat/konsolidatsiyani kuting; M5 tez-riskli, M15 balansli, H1 ishonchli").
- **Pseudokod (INFERENCE — umumiy ORB, manbadan EMAS; faqat test uchun "mos yozuv"):**
  ```
  har kuni: OR = [min(low), max(high)] sessiyaning dastlabki N daqiqasida  (N = parametr; River: 30 daqiqa, 09:15-09:45 — qaysi vaqt zonasi? UNKNOWN)
  OR yopilgach (bar-close bilan): 
     agar close > OR.high  -> long, kirish = keyingi bar ochilishi
     agar close < OR.low   -> short
  SL = qarama-qarshi OR chegarasi (yoki OR o'rtasi); TP = k * OR kengligi; seans oxirida yopish
  kuniga 1 ta savdo
  ```
  Barda ma'lum bo'ladi: OR chegaralari OR oynasi yopilgach (bar-close); signal — breakout barining yopilishida.
- **Repaint/look-ahead:** River ORB qismi: NONE (faqat joriy bar qiymatlari; `high > orb_high and in_session` yangilanishi satr 1075-1080). Verdikt: **NONE** (lekin signal emas).
- **Muvaffaqiyatsizlik:** gap ochilish, yangilik ochilishi, spread kengayishi (ayniqsa OR chegarasidagi stop-order), soxta breakout (#6114 ham tan oladi), tor OR → katta lot/kichik SL.
- **Testability:** 1 (manba) — mos yozuv spetsifikatsiyasi uchun 4. **Parametrlar:** UNKNOWN (mos yozuv: N, k, SL turi = 3).
- **Status: INSUFFICIENT EVIDENCE.**

### F2. London Breakout

- **Manba dalili:** #5153 "London Breakout Indicator.ex4" — faqat fayl nomi (`chunk3.txt:2083`); matn yo'q. `[DL]` Pine'larida London sessiyasi faqat sessiya-bayrog'i sifatida (Shoh Ake Bank `is_london = 0700-1500 UTC`, satr ~75; ICT killzone `london = 0200-0500` New York vaqti bilan). Breakout qoidasi yo'q.
- Entry/Exit/SL/TP/Sizing/TF/Instrument: **UNKNOWN**. Rejim: UNKNOWN.
- **Pseudokod (INFERENCE, mos yozuv):** Osiyo oynasi (masalan 00:00–07:00 UTC) diapazoni → London ochilishidan keyin diapazondan chiqish bar-close'da → SL qarama-qarshi chegara, TP = 1–2× diapazon, 1 savdo/kun.
- **Repaint:** UNKNOWN. **Muvaffaqiyatsizlik:** yoz/qish vaqti (DST) siljishi, London ochilishidagi spread, ertalabki yangiliklar.
- **Testability:** 1 (manba) / 4 (mos yozuv). **Parametrlar:** UNKNOWN.
- **Status: INSUFFICIENT EVIDENCE.**

### F3. NR2 / NR20 + Inside Bar (Smart NR, Zeiierman)

- **Manba dalili:** post #5742 (tavsif: "NR2/NR20 eng tor diapazonli shamni aniqlaydi; Inside Bar — katta sham ichida kichik sham; breakout; M15/M30/H1"), #5743 `smart.rar`. Kod: `[EX]\0488_smart.rar_\smart\smart nr2.txt` (467 satr, Pine v6, `indicator`). **Litsenziya:** `© Zeiierman` sarlavhasi (satr 1); litsenziya matni — "none stated" (MPL ko'rsatilmagan).
- **Entry (FACT):** "NR(n)" = n-bar diapazoni (`highest(high,n) - lowest(low,n)`) oldingi `lb` ta shunday diapazonning eng kichigidan kichik (satr 164-173). n = 2…20 oralig'ida har biri tekshiriladi; "Smart" tanlash — eng "tor" (rank bo'yicha eng kichik `rankTightness`), tenglikda kichik n (satr 228-246). Inside Bar (`high<high[1] and low>low[1]`) default **O'CHIQ** (`useInsideBar=false`, satr 51) va faqat NR topilmasa ishlatiladi (satr 248-251). Yangi setup = oldingi barda setup yo'q edi (satr 255). Setup chegaralari = oxirgi `setupLen` bar high/low'i. Tetik: kutilayotgan setupdan keyin `high >= pendHi` (long) yoki `low <= pendLo` (short); trend filtri default YOQIQ: long uchun `close > EMA(200)` (trendMaLen=200, satr 55-61, 214-216). Ikkalasi bir barda tegsa — ochilish narxiga yaqin chegara (satr 288-291). Bir-birini kesib o'tuvchi (overlap) naqshlar o'tkazib yuboriladi (satr 324-336).
- **Exit (FACT, faqat belgi):** TP = `entry ± exitR × boxHeight` (exitR=2.0), SL = qarama-qarshi quti chegarasi **yopilish narxi bo'yicha** (`close <= stop`), ixtiyoriy vaqt chiqishi (default o'chiq, 50 bar) (satr 363-366, 383-420).
- **Stop-loss:** box (NR diapazoni) qarama-qarshi chegarasi. **Take-profit:** 2R (box balandligi = 1R). **Sizing:** not specified (indikator).
- **Timeframe:** post: M15/M30/H1. **Instrument:** UNKNOWN (post: umumiy). **Indikatorlar:** EMA(200) trend filtri; ixtiyoriy ADX-adaptiv lookback (ADX 14, past 10 / yuqori 35, LB 20–120; default "Static", satr 66-72); lookback=20 (qattiq, satr 52).
- **Rejim:** diapazon siqilishidan keyingi impuls (tor bar → kengayish). Trend filtri tufayli faqat trend yo'nalishida.
- **Pseudokod (bizning so'zlarimizda, bar-close):**
  ```
  har bar t yopilganda:
    for n in 2..20: agar rangeN(n, t) < min(rangeN(n, t-1..t-L)) -> n nomzod
    nomzodlardan eng "tor" n ni tanla; setup = [lowest(low,n), highest(high,n)] (t gacha, t ni qo'shib)
    agar setup t da yangi bo'lsa -> pending = setup
  keyingi barlarda (t+1, t+2, ...), tik/bar bo'yicha:
    long: high >= pending.high  VA close_t > EMA200  -> kirish pending.high da (stop-order)
    short: low <= pending.low   VA close_t < EMA200  -> kirish pending.low da
    SL = qarama-qarshi chegara (bar YOPILISHI bo'yicha), TP = entry ± 2*(high-low)
  ```
  **Muhim:** manba kodi tetik tekshiruvini setup paydo bo'lgan BARNING o'zida ham bajaradi (satr 274-285). Bizning testda tetikni **faqat t+1 dan boshlab** ruxsat bering (to'g'rilangan variant); asl xatti-harakatni ham alohida variant sifatida saqlang.
- **Repaint/look-ahead:** **CONFIRMED** (hindsight): `pendHi/pendLo = highest/lowest(...)` joriy barni ham o'z ichiga oladi (satr 259-260, 274-281), keyin shu barning `high >= pendHi` sharti (satr 284) tekshiriladi — ya'ni setup bari o'zining high'iga "breakout" qiladi va kirish narxi = shu barning high'i (faqat bar yopilgach ma'lum). NR aniqlash ham joriy (yopilmagan) bar diapazonidan foydalanadi (satr 164-173) → realtimeda yo'qolib-paydo bo'lishi mumkin. Skriptda `barstate.isconfirmed` yo'q, alert yo'q (`grep alert` = 0). Bu — INFERENCE emas, kod o'qishidan; kod ishga tushirilmagan.
- **Muvaffaqiyatsizlik:** gap → stop-order sirpanishi; yangilik spike'i NR dan keyin (aynan siqilishdan keyin) — soxta breakout; yon bozorda EMA200 filtri bilan ham ko'p whipsaw; pending muddati cheksiz (expiry yo'q) — eski setup haftalar keyin tetiklanishi mumkin.
- **Testability:** 3 (qoidalar aniq, lekin same-bar ambiguity va exit faqat belgi). **Parametrlar:** ~16 (lookback 20, trend MA 200 + turi, ADX-adaptiv 5, exitR, exitBars, 3 chiqish bayrog'i, useInsideBar, nrLen=2 (o'lik kirish, `nrLen` ishlatilmaydi)).
- **Status: SPEC COMPLETE** (asl kod tasvirlangan; to'g'rilangan variant tavsiya etiladi).

### F4. Double Supertrend + ADX (post #5824)

- **Manba dalili:** #5824 (post matni, `[CH]\chunk4.txt:1232`): "Ikki Supertrend + ADX filtri bilan Buy/Sell signal; ADX kuchli trendlarni filtrlaydi; ATR orqali TP va SL; trend bozorda ishlaydi" — FACT. Fayl `double.rar` korpusda **yo'q** → aniq parametrlar UNKNOWN.
- **Eng yaqin analoglar (FACT, skanerlangan):**
  - `[EX]\0286_...\AlgoX V22 SuperTrend...txt:285-286`: ikkita `custom_ST` — ST1 (HTF/ko'paytiruvchi vaqt oralig'i bilan) va ST2 (`'', false, 3` — joriy TF, ATR faktor 3). Signal: ST1 yo'nalishi o'zgarishi + RSI(14) EMA(21) ni kesishi + HA close EMA(21) kesishi (satr 297-324) — ADX yo'q (P5 ga qarang).
  - `[DL]\Indicator Scalper Pro  TradingView.txt:84-86,212-234`: Supertrend(close, 1×7, ATR10) kesishi + ADX < 15 "sideways" bayrog'i (MPL-2.0 sarlavhasi).
  - `[DL]\Indicator GG Beluga KHST for TradingView.txt:99-150`: Supertrend ATR 12 / faktor 1.7 + "ADX rising" yumshoq darvoza (DMI 14, slope 6 bar, threshold 0.30) + NO-TRADE filtr.
- **Kompozit spetsifikatsiya (INFERENCE — #5824 matni + analoglar):**
  ```
  ST_fast = supertrend(ATR_len_a, factor_a);  ST_slow = supertrend(ATR_len_b, factor_b)  (b > a)
  long  : ST_fast yo'nalishi yuqoriga aylandi (bar-close) VA ST_slow yo'nalishi yuqori VA ADX(14) >= T (yoki ADX o'syapti)
  short : teskari
  SL = entry -/+ k_sl*ATR(14);  TP = entry +/- k_tp*ATR(14)   (#5824: "ATR orqali TP va SL")
  chiqish: ST_fast qayta aylanganda yoki SL/TP
  ```
  Parametrlar #5824 da: UNKNOWN (ST uzunliklari/faktorlar, ADX chegarasi, k_sl, k_tp).
- **Repaint:** analoglarda POSSIBLE (Supertrend yopilmagan barda yo'nalishini o'zgartirishi mumkin; AlgoX da HTF + lookahead_on — P5). Aniq skript uchun UNKNOWN.
- **Muvaffaqiyatsizlik:** diapazon bozori (ADX filtri bor, lekin kechikadi); Supertrend kechikishi (kirish trend o'rtasida); yangilik spike'ida ATR kengayishi → SL katta.
- **Testability:** 2 (manba), kompozit 4. **Parametrlar:** UNKNOWN (kompozit ~9).
- **Status: PARTIAL** (nima yetishmaydi: #5824 ning haqiqiy kodi/parametrlari).

### F5. Order Block / SMC (+ ICT kill zone / silver bullet)

#### F5a. Order Block — Flux "Order Blocks Volume Delta 3D" (post #5570)

- **Manba dalili:** #5570 (`[CH]\chunk4.txt:470`) — 6 qadamli qoida (FACT): 1) H1/H4 da trendni top; 2) Order Block'ni ko'r; 3) narx shu zonaga qaytsin; 4) M5/M15 da entry signal kut; 5) Stop — OB orqasida; 6) Target — oldingi high/low yoki likvidlik. Kod: `[EX]\0*_Indicator_Order_Blocks_Volume_Delta_3D_Flux_Charts...\Indicator Order Blocks Volume Delta 3D  Flux Charts for TradingView.txt` (850 satr, Pine v6, `indicator`; litsenziya: none stated). Kod faqat **zonalarni aniqlaydi** va "retest" belgilaydi; 4-qadam "M5/M15 entry signal"ning aniq qoidasi hech qayerda yo'q (UNKNOWN).
- **OB aniqlash (FACT, satr 285-470):** pivot high/low (swingLen=5, chap=o'ng=5, satr 16, 302-303). BOS = joriy `close` oxirgi tasdiqlangan swing darajasidan o'tadi va oldingi bar ichkarida edi (satr 313-314), keyingi barda ishlov beriladi (`bosBear = bosBearNow[1]`, satr ~318). Swing→BOS oralig'ida narx 40 qutiga bo'linib "eng ko'p tegilgan" narx (POC) topiladi (satr 200-248); OB sham = POC'ga tegadigan va (bearish uchun) yuguruvchi maksimumga teng high'li sham (satr ~420-445). Gap bo'lsa (`hasGapBetween`) o'tkaziladi; faol zonaga ustma-ust tushsa — o'tkaziladi.
- **Invalidatsiya:** `Wick` (default): `low < ob.bottom` (bull) / `high > ob.top` (bear) — joriy bar, yoki `Close` — oldingi bar yopilishi (satr 472-505). **Retest:** oldingi barning ochilishi va yopilishi zona ustida (bull), low zonaga tegadi (satr 507-527); retestlar orasida min 4 bar.
- **Qoida bo'yicha kirish (INFERENCE, post #5570 + kod):**
  ```
  HTF(H1/H4) trendi = [UNKNOWN: qoida yo'q; taklif: EMA200 yoki HH/HL strukturasi]
  OB zonasi faol (invalidatsiya bo'lmagan), narx zonaga kirdi
  LTF(M5/M15) trigger = [UNKNOWN: taklif: zonada teskari yutuvchi sham yoki CHoCH]
  SL = OB far chegarasidan tashqarida (+ buffer);  TP = oldingi swing / likvidlik darajasi
  ```
- **Position sizing:** not specified (post: 1–2% risk umumiy #5556, #6104).
- **Timeframe:** HTF H1/H4 + LTF M5/M15 (post). **Instrument:** UNKNOWN. **Indikatorlar:** pivot(5,5), POC 40 quti, ixtiyoriy LTF hajm-delta (`request.security_lower_tf`, satr 174-176).
- **Repaint:** pivotlar 5 bar kechikib tasdiqlanadi; OB sham orqaga (5+ bar) chiziladi — chizma **retroaktiv** (voqea "yangi OB" BOS+1 barda paydo bo'ladi: bu halol), lekin tarixiy grafikda OB ko'proq "oldindan" ko'ringanga o'xshaydi. `Wick` invalidatsiyasi joriy barda → realtime POSSIBLE. Alert `once_per_bar` (satr 840-849). **Verdikt: POSSIBLE** (look-ahead YO'Q; pivot-kechikish + realtime Wick).
- **Muvaffaqiyatsizlik:** gap orqali OB'dan o'tish; likvidlik supurilishi (OB ichiga kirib qaytmasdan sinadi); yuqori TF'da kam zona, past TF'da juda ko'p ("ustma-ust" filtri bor); POC aniqlash subyektiv.
- **Testability:** 3 (zona aniqlash aniq; kirish triggeri UNKNOWN). **Parametrlar:** 2 asosiy (swingLen, invMethod) + 2 qattiq (40 quti, 4 bar) + trigger/trend UNKNOWN.
- **Status: PARTIAL** (yetishmaydi: HTF trend va LTF entry trigger qoidalari).

#### F5b. Likvidlik supurish + displacement — "Shoh Ake Bank Strategy v1 Pro"

- **Manba:** post #6403-#6404 (qoidalar PDF ichida — matnda yo'q, `[CH]\chunk5.txt`), kod `[DL]\Shoh_Ake_Bank_Strategy_v1_Pro.txt` (380 satr; `indicator`; "Muallif: Takrorlanmas Robotlar"; litsenziya: none stated). Yana `[EX]\0292_Indicator_Codes.rar_\Bank Strategy v1 pro.txt` (243 satr, oldingi versiya).
- **Entry (FACT):** `swing_high/low = pivot(7,7)` (satr ~105). `sweep_low` = `low < oxirgi swing low va close > shu daraja`; `sweep_high` mos (satr 111-112). Displacement (default YOQIQ): bull uchun `close>open` VA tana > SMA(tana,10) VA `close > high[1]` (satr 119). Buy = (joriy bar sweep_low YOKI oxirgi 3 bar ichida sweep_low bo'lgan) VA displacement VA (ixtiyoriy EMA200 trend) (satr 144); signallar orasida > 5 bar va navbatdagi signal teskari yo'nalishda bo'lishi kerak (satr ~150).
- **SL:** rejimga bog'liq: `ATR Based` (default: 1.5×ATR14), `Fixed Pips (Razgon)` (5 pips), `Swing Extremum`. **TP:** R:R 1:1, 1:2, 1:3 (3 ta daraja). **Entry narxi:** signal barining `close` (satr 154-155).
- **Sizing:** not specified. **TF:** UNKNOWN (pip-konstantalar XAU/forex/indeks uchun). **Seanslar:** `is_asia 0000-0800`, `is_london 0700-1500`, `is_ny 1200-2000` UTC — faqat dashboard/ko'rsatish, signalni filtrlamaydi (INFERENCE: sessiya o'zgaruvchilari signal shartida ishlatilmaydi).
- **Pseudokod (bar-close):**
  ```
  t bari yopilganda:
    agar low_t < lastSwingLow va close_t > lastSwingLow  -> sweepLow(t)=true
    sweepMemory = oxirgi 3 barda sweepLow bo'lganmi
    disp = (close_t>open_t) va (|close_t-open_t| > sma(|c-o|,10)) va (close_t > high_{t-1})
    agar (sweepLow(t) yoki sweepMemory) va disp (va EMA200 filtri) va cooldown(>5 bar) -> LONG
    kirish = close_t (amalda: t+1 ochilish); SL = ep - 1.5*ATR14 (yoki 5 pip / swing); TP_k = ep + k*SL_masofa, k=1,2,3
  ```
  Short — ko'zguli.
- **Repaint:** pivot 7 bar kechikib tasdiqlanadi (look-ahead yo'q); signal yopilmagan barda hisoblanadi (`barstate.isconfirmed` yo'q) → realtime POSSIBLE. **Verdikt: POSSIBLE.**
- **Muvaffaqiyatsizlik:** trend davomida "supurish" aslida davomi bo'lishi; yangilik spike'i (sweep+displacement noto'g'ri signal); Razgon 5-pip SL spreadga teng (ayniqsa oltinda).
- **Testability:** 4. **Parametrlar:** 12 (+3 qattiq: 5 bar cooldown, 3 bar xotira, SMA10). **Status: SPEC COMPLETE.**

#### F5c. ICT Kill Zone / Silver Bullet (post #5169)

- **Manba:** `[DL]\Indicator ICT + Kill Zone + Sillver Bullet for TradingView.txt` (1627 satr, `indicator`, **MPL-2.0**, "simpleforextools"). FACT: kod faqat **sessiya qutilari/pivotlar** chizadi — Asia `2000-0000`, London `0200-0500`, NY AM `0930-1100`, NY Lunch `1200-1300`, NY PM `1330-1600` (New York vaqti, satr 54-76), kun/hafta/oy ochilishlari, "Killzone Range" jadvali va "move & pullback" o'lchagich (satr 693+). "Silver Bullet" faqat sarlavhada; **kirish/chiqish qoidasi yo'q** (grep: `strategy.` yo'q; signal yo'q). Klassik Silver Bullet oynalari (ICT g'oyasiga ko'ra 10:00-11:00 NY va boshqalar) faylda ko'rsatilmagan → UNKNOWN (umumiy bilim — manbaga bog'lanmagan).
- Entry/Exit/SL/TP/Sizing: UNKNOWN. **Repaint:** NONE (faqat sessiya geometriyasi; alertlar `once_per_bar`). **Muvaffaqiyatsizlik:** DST siljishi; sessiya zonasi noto'g'ri tanlansa.
- **Test uchun foydali qismi:** sessiya diapazonlari F1/F2 (ORB/London) uchun oynalarni belgilash vositasi sifatida.
- **Testability:** 1. **Parametrlar:** n/a. **Status: INSUFFICIENT EVIDENCE.**

(Yana SMC/AMD yo'nalishida: T1 — "TR AMD", pastda.)

### F6. News Straddle ("buy sell stop v4", post #6322)

- **Manba dalili (FACT):** #6322 (`chunk5.txt:1247`): "XauUsd M1. Bu robot 24 soat ishlatiladigan robot emas! Asosan volatillik kuchli paytlarda; masalan Amerika sessiyasi ochilganda 15–20 daqiqa yoqib ishlatish tavsiya etiladi. Eng ideal — muhim yangiliklardan taxminan 5 daqiqa oldin yoqish." Fayl `.ex5` (binar, tahlil qilinmadi). Yana #6205/#6206 "Straddle EA MT5.ex5" (investor-natija da'vosi $50→$2500, verifikatsiyasiz — FACT: faqat da'vo). Yaqin analog: #3268 "News Blaster" (`[EX]\0385_News_Blaster.zip_`): `.set` preset nomlari — `Entry_Distance_Pips` (XAU: 90; US30: 4), `News_Blast_pips`=5, `Entry_seconds`=12, `Stop_Loss_Pips` (0 / 10), `Trailing_stop_pips` (1200) yoki `tsstart/tsstop`=20, `closeBefore`=15 / `startAfter`=30 daqiqa, valyutalar ro'yxati va yuqori/o'rta ta'sirli yangiliklar, kun/soat oynalari, equity protection (`lossCutType`, `dlType`) — FACT (preset kalitlari; license kaliti ko'chirilmadi). "Instruction": Pairs US30 & XAUUSD, TF 1H va 1M, min $1000.
- **Entry (INFERENCE — nom + preset kalitlaridan):** yangilikdan oldin (≈5 daq) joriy narxdan ±`Entry_Distance` masofada BUY STOP va SELL STOP (straddle) qo'yiladi; qaysi biri ishga tushsa, ikkinchisi bekor qilinadi (OCO) — UNKNOWN (kod ko'rilmadi).
- **Exit/SL/TP/Sizing/hold:** UNKNOWN; preset: SL 0–10 pips, trailing, `Lot_Size` qattiq.
- **TF:** M1. **Instrument:** XAUUSD (post), US30. **Rejim:** yuqori volatillik (yangilik, NY ochilishi 15–20 daq).
- **Pseudokod (INFERENCE, mos yozuv):**
  ```
  news_t = kalendardagi yuqori ta'sirli voqea vaqti
  t0 = news_t - 5 daqiqa:  P = mid narx;  place BUYSTOP(P + D), SELLSTOP(P - D);  expiry = news_t + 15..20 daq
  biri ishga tushsa -> ikkinchisini o'chir; SL = S pips yoki qarama-qarshi stop; TP/trailing = parametr
  vaqt tugasa: ochiq pozitsiyani yop
  ```
  Bu yerda har bir son UNKNOWN (D, S, trailing).
- **Repaint/look-ahead:** tarixiy backtestda kalendar vaqtlari ayni vaqtda ma'lum bo'lgan (oldindan e'lon qilinadi) — look-ahead yo'q, lekin **fill modeli** kritik: ikkala stop bir tikda/bir daqiqada ishga tushishi (whipsaw) va slippage.
- **Muvaffaqiyatsizlik (eng muhimi):** spread keskin kengayadi, stop-orderlar kutilgan narxdan ancha uzoqda to'ladi (slippage), ikkala tomon tegib ikki marta zarar (whipsaw), broker yangilik paytida stop-orderlarni rad etadi/qayta kotirovka. #6077 esa aksincha yangilikda savdoni to'xtatishni tavsiya qiladi.
- **Testability:** 2. **Parametrlar:** ~8 (D, S, trailing start/stop, oyna, lot, equity himoya). **Status: INSUFFICIENT EVIDENCE.**

### F7. ATR-asosli SL / 3 TP moduli (post #5843)

- **Manba dalili:** #5843 (`chunk4.txt:1291`) "ATR + % + SL & 3 Targets Dashboard (TradingView)": ATR asosida SL, 3 ta TP, R/R % avtomatik, Supertrend LONG/SHORT yo'nalishi, ATR multiplier sozlanadi (FACT, matn). Fayl `indicator ATR.rar` korpusda yo'q → aniq formula UNKNOWN. Quyida korpusdagi 6 ta amalda ishlayotgan analogdan umumlashtirilgan modul (FACT: parametrlar o'qilgan):

| Skript (fayl:satr) | SL | TP1 / TP2 / TP3 | Eslatma |
|---|---|---|---|
| GainzAlgo V2 `[DL]\GainzAlgo V2.txt:52-57` | `close ∓ ATR14×mult` | R:R tanlov: `1:1, 2:3, 1:2, 1:4` (default 1:2) — bitta TP | `ceil` yaxlitlash |
| Breakout Targets `...Breakout Targets.txt:140,188` | `low/high ∓ ATR14×5` | `0.5R / 1.0R / 1.5R` | SL juda keng (5 ATR), TP'lar kichik |
| Flux SFX `...SFX Algo...txt:169-209` | `entry ∓ ATR14×SL` | `entry ± ATR14×TP1..TP4` (4 ta) | `valuewhen(buy, ATR14)` — kirish paytidagi ATR |
| Drone Arrows `[DL]\Drone Arrows.txt:243-255` | `ATR14×3` | `1R..5R` | 5 ta daraja |
| Shoh Ake Bank (F5b) | `ATR14×1.5` | `1R / 2R / 3R` | |
| Madrimov (F8c) `TradingView.txt:201` | `close − 1.5×ATR14` | `+2×ATR / +4×ATR` | R = 1.5 ATR → TP = 1.33R / 2.67R |

- **Modul spetsifikatsiyasi (bizning so'zlarimizda):**
  ```
  signal barida (yopilgan) : A = ATR(n) (kirish paytida "muzlatiladi")
  entry = keyingi bar ochilishi (yoki signal close — qaysi biri test parametri)
  SL = entry - sgn * k_sl * A ;   R = |entry - SL|
  TP_i = entry + sgn * m_i * R,  i=1..3  (m = {0.5,1,1.5} yoki {1,2,3} ...)
  qisman yopish: q1,q2,q3 (TXT.txt: 50/30/20 %);  TP1 dan keyin SL -> breakeven (ixtiyoriy)
  ```
- **Eslatma (FACT):** ba'zi skriptlarda TP < SL (Breakout Targets: SL=5 ATR, TP1=0.5R) → yutuq nisbati juda yuqori bo'lishi kerak (break-even win-rate TP1 uchun ≈ 67%). RSI Signals Entries (F9a): SL 70 pip, TP 80 pip — TP/SL = 80/70 ≈ 1.14R (break-even win-rate ≈ 46.7%, komissiyasiz).
- **Repaint:** modulning o'zi NONE (agar signal bar-close bo'lsa); kirish ATR sini `valuewhen` bilan muzlatmasa — ATR keyin o'zgarib SL "siljiydi". **Muvaffaqiyatsizlik:** gap (SL sirpanishi), ATR spike (kirish paytidagi ATR yuqori → SL keng), spread (kichik ATR'li instrumentlarda).
- **Testability:** 4. **Parametrlar:** 3–6 (n, k_sl, m1..m3, q1..q3). **Status: SPEC COMPLETE** (modul sifatida; #5843 ning aniq kodi UNKNOWN).

### F8. Trend-following (boshqa) va breakout

#### F8a. DTC — 6-EMA lenta
- **Manba:** `[DL]\DTC - v1.35.txt` (326 satr; `indicator`; **MPL-2.0**, `© traderschatroom88`, `©udaysquest`); v1.36 ham bor (`Indicator DTC - v1.36...txt`).
- **Entry (FACT, satr 82-83, 124-125):** `bullish_trend` = EMA30 > EMA35 > EMA40 > EMA45 > EMA50 > EMA60 (close); signal = lenta endi tartiblanganda (oldingi barda emas edi) va `barstate.isconfirmed`. Short — teskari tartib.
- **SL (satr ~160-170):** `entry × (1 ∓ 0.25%)` (`stopLossVal`; `sl_lookback` → `sl_length` (3/5/8/12) hisoblanadi va `lowest_low/highest_high` ga yoziladi (satr 63-70, 130-131), lekin hech qayerda ishlatilmaydi — FACT (grep)). **TP:** `entry × (1 ± SL% × {1,2,3,4}/100)` — 4 daraja. **Chiqish:** UNKNOWN (belgi faqat). **Sizing:** not specified.
- **TF:** chart TF; MTF dashboard 15m/30m/1H/4H/D (EMA20/50, `lookahead_off`) faqat ko'rsatish. **Rejim:** kuchli trend boshlanishi.
- **Pseudokod:** `t yopilganda: agar stack(t) va not stack(t-1) -> long; SL=close*(1-0.25%); TP_k = close*(1+0.25%*k)`.
- **Repaint:** MTF `request.security(...,lookahead_off)` (satr ~101-110) — NONE signal uchun; dashboard realtime qiymati tarixdan farq qilishi mumkin. **Verdikt: NONE (signal).**
- **Muvaffaqiyatsizlik:** yon bozor (lenta tez-tez tartiblanib buziladi), 0.25% SL juda tor → spread/shovqin (ayniqsa M1–M5), gap.
- **Testability:** 4. **Parametrlar:** 6 EMA + SL% + 4 TP mult. **Status: SPEC COMPLETE.**

#### F8b. Alpha Hunter System [MTF + Risk Manager] (post #5571-#5572)
- **Manba:** `[EX]\0040_alpha.rar_\alpha\...Alpha Hunter...txt` (265 satr; `indicator`; litsenziya: none stated). Post: "faqat trend tomonga kirib, riskni avtomatik nazorat qiladigan tizim".
- **Entry (FACT, satr 47-71):** kanal = `EMA(high,20)+1.0×ATR14` va `EMA(low,20)−1.0×ATR14`; long = `close` yuqori chegarani kesib o'tadi VA ADX(14, qo'lda hisob) ≥ 20 (yon bozor emas) VA hajm > SMA(hajm,20); `trendState` o'zgarganda signal.
- **SL (FACT, satr 138):** qarama-qarshi EMA (long uchun `EMA(low,20)`); **TP:** R:R `1.0 / 1.5 / 2.0`; ixtiyoriy trailing `ATR14×2` (faqat ko'rsatiladi, satr 89-93). Qarama-qarshi signal bilan almashtiriladi. **Sizing:** not specified.
- **Repaint:** yopilmagan bar; `barstate.isconfirmed` yo'q → POSSIBLE (signal intrabar `close` kesishida paydo bo'lishi mumkin). TP-hit statistikasi `high>=TP` bilan hisoblanadi. **Verdikt: POSSIBLE.**
- **Muvaffaqiyatsizlik:** hajm filtri forex'da (tick-hajm) ma'nosiz; ADX kechikishi; SL (qarama-qarshi EMA) kengligi o'zgaruvchan → R:R beqaror.
- **Testability:** 4. **Parametrlar:** 11. **Status: SPEC COMPLETE.**

#### F8c. Madrimov Ribbon Pullback v2 (post #6104 — "TradingView.rar")
- **Manba:** `[EX]\0543_TradingView.rar_\TradingView.txt` (275 satr; sarlavha: "Madrid MA Ribbon + LuxAlgo SMC (Internal)"; `indicator`; litsenziya: none stated). Fayl nomi #6104 dagi "TradingView.rar" ga mos (FACT, nom); #6104 matni "BOS/CHOCH, TP/SL zonalari" deydi.
- **Entry (FACT, satr 61-185):** lenta MA75/MA90 (EMA); "toza" bull lenta = `MA75 > MA90` VA 5 bar qiyaligi > 0.05×ATR VA ajralish > 0.15×ATR; HTF (TF ga qarab 60m/240m/1D/1W) `EMA75 > EMA90`; ichki struktura (pivot 5 bar kechikish) bo'yicha BOS/CHoCH; **pullback** = narx lentaga tegib (`ribbonTouched[1]`), keyin bull BOS/CHoCH yopilishi → BUY (default `i_confirm = true` → `barstate.isconfirmed`).
- **SL:** `close − 1.5×ATR14`; **TP1:** `+2×ATR`, **TP2:** `+4×ATR` (satr 201-205). **Sizing:** not specified.
- **Repaint:** `htf_ma75/htf_ma90 = request.security(..., ema)` — `lookahead` parametri yo'q (default OFF), lekin `[1]` siljishi ham yo'q (satr 69-70) → tarixiy va realtime qiymat farq qilishi mumkin (HTF bar rivojlanayotganda). **Verdikt: POSSIBLE** (HTF filtr), signal bar-close.
- **Muvaffaqiyatsizlik:** HTF filtri realtimeda o'zgaradi; yon bozorda lenta "toza" shartlarini bajarmaydi (kam signal); BOS pivot kechikishi.
- **Testability:** 4. **Parametrlar:** 9 (+MA 75/90, HTF xaritasi). **Status: SPEC COMPLETE.**

#### F8d. Turtle / Donchian kanal breakout
- **Manba:** `[EX]\0180_...\turtle tradingview indikator.txt` (Pine v4 `study`; `@kivancozbilgic`; litsenziya: none stated); `[DL]\DONCHIAN Kanali.txt` (`Donchian Trend Signals`, **MPL-2.0**, `© OmegaTools`). Post: "Turtle Trade EA" (#...).
- **Entry (FACT, Turtle satr 28-31):** buy = `high == oldingi bar yuqori(20)` yoki `high` uni kesib o'tadi; sell = `low` quyi(20) kesadi; **exit:** buy-exit = `low` quyi(10) bilan; sell-exit = `high` yuqori(10) bilan. Qisqa/uzun: ikki tomonlama. **SL/TP:** exit kanal o'zi (10-bar qarama-qarshi ekstremum); alohida TP yo'q. **Sizing:** not specified (klassik Turtle: ATR-asosli N — kodda yo'q).
- **Donchian (DTS) farqi (FACT, satr 7-20):** `h = highest(high[1], 21)`, `l = lowest(low[1], 21)`; trend = `m = (h+l)/2` yo'nalishi; qo'shimcha "grab" (`high > h va close < h va hajm > SMA9`) va breakout (`close > h[1]`) — ammo yakuniy kirish qoidasi (filtr/`barcolor`) to'liq tahlil qilinmadi.
- **Pseudokod (Turtle, intrabar breakout → bar-close variant):**
  ```
  entry long : t barida high_t >= max(high[t-20..t-1])  (stop-order, kirish = o'sha daraja)
  exit long  : low_t <= min(low[t-10..t-1])
  qisqa — ko'zguli; bir vaqtda faqat bitta yo'nalish
  ```
- **Repaint:** kirish `high` (intrabar) bo'yicha; bar-close bo'lmasa tik davomida belgi paydo bo'lib yo'qolishi mumkin (POSSIBLE); `upper[1]` oldingi bar kanali ishlatilgani uchun look-ahead YO'Q.
- **Muvaffaqiyatsizlik:** yon bozor (ko'p soxta breakout), gap'da stop sirpanishi, klassik Turtle'da kam yutuq-ko'p foyda profili (uzoq drawdown).
- **Testability:** 5. **Parametrlar:** 2 (20/10). **Status: SPEC COMPLETE.** *Test uchun benchmark sifatida tavsiya etiladi.*

#### F8e. Supertrend(7×ATR10) o'qlari — Drone Arrows / Scalper Pro / "Drone S&D"
- **Manba:** `[DL]\Drone Arrows.txt` (391 satr, `Author: MEOW PURR`, litsenziya yo'q); `[DL]\Indicator Scalper Pro  TradingView.txt` (**MPL-2.0**, `simpleforextools`). Post #5348.
- **Entry (FACT):** `supertrend(close, sensitivity×7, ATR10)` ga `close` kesishi (raw) + trend filtri (MA20) + (ixtiyoriy) hajm filtri + momentum (`|c−c[1]| > 0.1×ATR14`) + cooldown + takror signal bloklash (satr 41-99). Scalper Pro: shu Supertrend + ADX(15) < 15 "sideways" belgilash (ADX filtri faqat rang, signalni bloklamaydi — INFERENCE, satr 231-246).
- **SL/TP:** `ATR14×3` va `1R..5R` (Drone satr 243-255), `percentStop` 1%. **Sizing:** not specified.
- **Repaint:** `[request.security(ema50)]` dashboard (satr 112-113) `[1]`siz → POSSIBLE; Supertrend yopilmagan barda o'zgaradi (barstate.isconfirmed yo'q) → **POSSIBLE**.
- **Muvaffaqiyatsizlik:** faktor 7 — juda keng Supertrend: kirish kech, SL katta; diapazonda kam signal, lekin chiqqanda trend o'rtasida.
- **Testability:** 4. **Parametrlar:** ~10. **Status: SPEC COMPLETE.**

#### F8f. "River" (Bollinger 55 / 0.2σ) — Gilanns
- **Manba:** `[DL]\River Strategy with SuperScalper.txt` (1661 satr; **MPL-2.0**, `© Gilanns`; `indicator`). Sarlavha izohi (satr 3-7) — kanal "River" qoidasi (FACT): "daryo" = juda tor Bollinger lentasi; BUY — daryo ustida to'liq "quruq" (past > yuqori chiziq) birinchi barning eng baland narxida; SELL — daryo ostidagi birinchi to'liq quruq barning eng past narxida; SL — daryo chegaralarida; TP — 1:1 va 1:2.
- **Entry (FACT, satr 12-40):** `BB(close, 55, 0.2σ)`; `isOverBBTop = low > upper`; `isUnderBBBottom = high < lower`; `buy_limit_entry = high_range + 0.001` (qattiq konstanta); `stop_loss_buy = lowerBB (yaxlitlangan)`; `TP = entry + (entry − bblow)`, `TP2 = entry + 2×(entry − bblow)`.
- **Muammolar (FACT/INFERENCE):** `0.001` va `0.00005` konstantalar faqat 5-xonali forex uchun; `ta.change(boolean)` ham true→false o'tishda ham ishlaydi, shuning uchun `high_range` ba'zan noto'g'ri barga bog'lanadi (satr 22-28) — kod talqini, ishga tushirilmagan.
- **Repaint:** HTF pivot bloki `request.security(..., [open,high,low,close], lookahead_on)` **[1]siz** (satr 883-884, ishlatilishi 916-972) — **CONFIRMED** (ko'rsatish/pivot, River signaliga ta'sir qilmaydi); `[1]` bilan xavfsiz variantlar: satr 1090-1092, 1097, 1201-1204 (NONE).
- **Testability:** 2 (qattiq konstantalar, noaniq `valuewhen` mantiqi). **Parametrlar:** 2 + ≥3 qattiq. **Status: PARTIAL** (yetishmaydi: instrument-agnostik narx qadami, "quruq" bar ta'rifining aniq bar-bar mantig'i).

#### F8g. Breakout Targets (AlgoAlpha) — post #6114 "Breakout Targets.rar"
- **Manba:** `[EX]\0101_Breakout_Targets.rar_\Breakout Targets.txt` (293 satr, Pine v6, **MPL-2.0**, `© AlgoAlpha`). Post #6114: "flat/konsolidatsiyani kuting; breakout chiqqanda signal; fake breakoutlar ham bo'ladi; risk 1–2%; M5 tez, M15 balansli, H1 ishonchli".
- **Entry (FACT):** `len=99`; `len_ = 49`; pivot(49,49) (satr 22-23). **Diapazon (quti) hosil bo'lishi:** `WMA(|c−o|,99)` `EMA(|c−o|,99)` dan pastga kesib o'tganda (tana-volatilligi siqilishi, satr 75); quti chegaralari: oxirgi pivot (high yoki low) → hozirgacha bo'lgan qarama-qarshi ekstremum; faqat `close` quti ichida bo'lsa va oldingi qutilar bilan ustma-ust tushmasa. **Breakout:** `close > quti.top` (long) yoki `close < quti.bottom` (short) (satr 128 ff.).
- **SL:** `low − ATR14×5` (long) / `high + ATR14×5` (short) (satr 140, 188). **TP1/2/3:** `entry ± |entry−SL| × {0.5, 1.0, 1.5}`. **Sizing:** not specified.
- **Pseudokod (bar-close):**
  ```
  t yopilganda: agar WMA99(|c-o|) pastga kesdi EMA99(|c-o|) -> yangi quti = [swing->t ekstremumlari], close_t ichida bo'lsa saqla
  har quti uchun: agar close_t > top -> LONG: entry=close_t, SL = low_t - 5*ATR14, TP_i = entry + m_i*(entry-SL)
                  agar close_t < bottom -> SHORT (ko'zguli)
  quti o'chiriladi
  ```
- **Repaint/look-ahead:** pivot 49 bar kechikib tasdiqlanadi (look-ahead YO'Q); signal yopilmagan barda baholanadi (`barstate.isconfirmed` yo'q) → realtime intrabar belgilar paydo bo'lib yo'qolishi mumkin. **Verdikt: POSSIBLE.**
- **Muvaffaqiyatsizlik:** soxta breakout (kanal ham tan oladi), gap (SL 5 ATR — tor emas, lekin TP1 = 0.5R: break-even yutuq ≈ 67%), tor diapazonda katta lot.
- **Testability:** 4. **Parametrlar:** 7 (+ pivot = len/2). **Status: SPEC COMPLETE.**

### F9. Mean reversion

#### F9a. RSI Signals Entries
- **Manba:** `[EX]\0308_Indicator_RSI_Signals_Entries_for_TradingView.rar_\...txt` (243 satr, v6; litsenziya: none stated).
- **Entry (FACT, satr 78-157):** RSI(14, close) darajalari: Over Buy 79.90, Resistance 67.90, Support 34.90, Over Sold 19.90. Signal turlari: (1) RSI ≥ OverBuy → SELL (zonaga kirishda bir marta); (2) Resistance zonasida (67.9–79.9) VA kuchli ayiq sham (tana ≥ 1.2× SMA(tana,20)) → SELL; (3) RSI ≤ OverSold → BUY; (4) Support zonasida (19.9–34.9) VA kuchli buqa sham → BUY. Takror signal bloki: zonadan chiqquncha qayta chiqmaydi. `confirmOnClose = true` → `barstate.isconfirmed`.
- **SL / TP (FACT, satr 213-225):** qattiq **70 pip SL / 80 pip TP** (`pipSize` kiritiladi, default 0.0001). **Sizing:** not specified. **TF:** tavsiya M1/M5 (tooltip). **Rejim:** diapazon/haddan tashqari tebranishdan qaytish.
- **Pseudokod:** `bar yopilganda: agar RSI zonada va (extreme yoki kuchli qarama-qarshi sham) va zonadan yangi kirgan bo'lsa -> kirish close da; SL=±70 pip; TP=∓80 pip`.
- **Repaint:** default **NONE** (bar-close). `confirmOnClose=false` bo'lsa realtime POSSIBLE.
- **Muvaffaqiyatsizlik:** kuchli trendda RSI uzoq vaqt ekstremumda qoladi (mean-reversion trend'ga qarshi) — SL 70 pip; oltin/indekslarda "pip" ta'rifi boshqa; TP/SL = 80/70 ≈ 1.14R — win-rate ≥ ~47% kerak (komissiyasiz).
- **Testability:** 5. **Parametrlar:** 10. **Status: SPEC COMPLETE.**

#### F9b. Bollinger Bands (Nadaraya smoothed) — Flux
- **Manba:** `[DL]\BOLLINGER.txt` (183 satr): uch band (20/3σ, 75/4σ, 100/4.25σ), Nadaraya-Watson silliqlash `h=6`, `repaint` kirishi (default `false`). Faqat band-buzilish belgilari/bildirishnoma; kirish/chiqish/SL/TP qoidasi yo'q (FACT).
- **Verdikt/Status:** Repaint: Nadaraya-Watson silliqlashi o'zi repaint qilishi mumkin (kirish `repaint=false` — kod to'liq o'qilmadi, UNKNOWN). **Testability 1. Status: INSUFFICIENT EVIDENCE.**

### F10. Grid & Martingale — **YUQORI XAVFLI KATEGORIYA** (alohida)

> Barcha grid/martingale tizimlari: kichik foyda ko'p, kam uchraydigan katta yo'qotish (quyruq riski); backtest foydasi ko'pincha **equity drawdown yashirilishi**ga asoslangan. Faqat Monte Carlo + stress-stsenariy (gap, spread, yetishmovchi margin) bilan; hisobga hech qachon qo'yilmasin.

#### F10a. South East EA V3.0 MT5 (SOURCE CODE) — posts #2549, #2576
- **Manba:** `[EX]\0002_1318._South_East_EA_V3.0_MT5__SOURCE_CODE_.rar_\South East EA MT5\SouthEastEA V3.0.mq5` (6091 satr; **UTF-16** kodlangan; `#property copyright "MyFxLab 2024"`). O'qildi: faqat kirish parametrlari (satr 1-140) va enum'lar; savdo mantig'i (≈6000 satr) o'qilmadi. Litsenziya: none stated (proprietar muallif belgisi).
- **FACT (kirishlar):** `TypeLot=4` (martingale-chiziqli: 0.01/0.01/0.01/0.02…), `Multiplier=1.6`, `StartLot=0.01`, `MaximalLots=0.1`, `Maxtrade=12`, grid `Step=30` pips, `PipStepExponent=1.5` (qadam kengayishi), `UseSLTP=false` (virtual SL/TP **default o'chiq**), `StopLoss=30`, `TakeProfit=200` (o'chiq), `StartTrail=25/Trailing=5`, "Drawdown Reduction" qisman yopish (yoqilgan), news filter default `stopbynews=false`, `MaxSpread=5`, `Magic=8055`. Martingale lot enum'lari: `Marty` (0.01/0.02/0.04/0.08/0.16…), `fixlot2`, `fixlot3`, `Linier` (satr 15-18, `scan` natijasi bilan mos).
- **Entry/exit mantig'i, boshlang'ich signal:** UNKNOWN (kod o'qilmadi; enum `StartWithSnR3` → "support/resistance bilan boshlash" nomi bor). **Sizing:** martingale/grid (yuqoridagi parametrlar). **TF/Instrument:** UNKNOWN. 
- **Muvaffaqiyatsizlik:** trend bo'ylab grid kengayishi, 12 pozitsiyagacha lot oshishi, SL yo'q → margin call; gap va yangilik; broker `MaxSpread`.
- **Testability:** 2. **Parametrlar:** 50+. **Status: PARTIAL** (savdo mantig'i yetishmaydi).

#### F10b. RSI Recovery EA (MT5) — post #4219
- **Manba:** `[EX]\0460_RSI_RECOVERY_MT5__TECHWIZTRADERS.rar_\RSI RECOVERY MT5\RSI RECOVERY SOURCE CODE.mq5` (178 satr; `Copyright 2024, Simple Forex Tools`; `#property description "RSI Recovery - Martingale Strategy"`; litsenziya: none stated). Post #4219: "Bu EA RSI asosida savdo qiladi, keyin unga kichik Marti qo'shadi; $100 depozit — $1363 foyda, M1; XAUUSD M1–M15".
- **Entry (FACT, satr 57-110):** yangi bar (RSI TF) da, RSI(14, close; default TF M1) 35 ni pastga kesib o'tsa (`buyzone=35`) → BUY 0.01 lot; `sellzone = 100` — RSI hech qachon 100 dan yuqori bo'lmagani uchun SELL tarmog'i amalda **ishlamaydi** (INFERENCE, kodning mantiqiy tahlili). Eslatma: `CopyBuffer(...,1,2,...)` massiv indekslari (MQL5 default: indeks 0 = eng eski) ishlatilgani uchun shart "RSI[shift1] < 35 va RSI[shift2] > 35" = **pastga** kesib o'tish — ya'ni "oversold'ga kirishda sotib olish" (INFERENCE; ishga tushirilmagan, MQL5 semantikasi bo'yicha).
- **Exit (FACT, satr 113-115):** barcha pozitsiyalar yig'indisi foyda ≥ `CloseWhenInProfit` ($20) bo'lganda hammasi yopiladi. **SL: yo'q.** **TP: yo'q** (faqat $-yig'indi). **"Martingale":** lot ko'paytirilmaydi — har yangi signalda yana 0.01 lot qo'shiladi (usrednenie/averaging); `zoneRange/zoneTarget` (2000/4000 point) chiziladi, lekin savdoga ta'sir qilmaydi (FACT: faqat `drawZoneLevel`).
- **Sizing:** qat'iy 0.01 lot. **TF:** M1 (default). **Instrument:** post: XAUUSD.
- **Pseudokod:**
  ```
  har yangi bar (RSI TF): r1=RSI[bar1], r2=RSI[bar2]
    agar r2 > 35 va r1 < 35 -> BUY 0.01
  har tikda: agar sum(floating P/L, shu magic) >= 20$ -> hammasini yop
  ```
- **Muvaffaqiyatsizlik:** SL yo'qligi → trend pastga ketsa pozitsiyalar to'planib, floating zarar cheksiz; $1363/100$ kabi natijalar yashirin drawdown bilan; M1 spread.
- **Testability:** 5. **Parametrlar:** 6. **Status: SPEC COMPLETE.**

#### F10c. Faqat tavsif (kod yo'q): Quantum King, Grid Master PRO, EA CLASICO, AW Recovery, Zone Recovery
- **FACT (post matni):** Quantum King EA #6133-#6134 — "Grid + Martingale hybrid; adaptive risk control; AUDCAD M5; Hedge rejimi; min $300"; Grid Master PRO #1004 — "buy/sell darajalar to'ri; min $1000; NZDCAD/AUDCAD/EURJPY; M1/M15"; EA CLASICO #1056 — "Strategiya turi: Martingale; EUR/USD, GBP/USD; M5/M15; min $500"; AW Recovery #5845 — "zararli pozitsiyani lock qilib, kichik qismlarga bo'lib yopadi"; Zone Recovery #5013 + "TR Zone Recovery" qo'llanma PDF #6148 (matni o'qilmadi).
- Entry/Exit/SL/TP/Sizing/rejim: UNKNOWN. **Muvaffaqiyatsizlik:** yuqoridagi umumiy quyruq riski.
- **Testability:** 1. **Status: INSUFFICIENT EVIDENCE.**

---

## 4. Pine `strategy()` skriptlari (6 ta)

### P1. GainzAlgo V2 [Alpha] (post #5058, #5686)
- **Manba:** `[DL]\GainzAlgo V2.txt` (93 satr, `strategy`); indikator versiyasi `GainzAlgo V2 [Alpha].txt`. `// © GainzAlgo` — litsenziya: none stated.
- **Entry (FACT, satr 26-46):** BUY = oldingi sham qizil, joriy yashil va `close > open[1]` (bullish engulfing), **tana/TR > 0.7** ("barqaror sham"), RSI(14) < 80, `close < close[10]` (oxirgi 10 bardan past), `barstate.isconfirmed`; takror BUY bloklanadi (oxirgi signal 'buy' bo'lmasa). SELL — ko'zguli (RSI > 20, `close > close[10]`).
- **SL/TP (satr 52-57):** `dist = ATR14 × mult(1)`; SL = `close ∓ dist` (`ceil` yaxlitlash); TP = `close ± dist×RRR` (RRR default 1:2; variantlar 1:1, 2:3, 1:4). `strategy.exit("TP/SL", stop=sl, limit=tp)` har barda chaqiriladi (satr 90). **Sizing:** default `strategy` (1 kontrakt/`default_qty` ko'rsatilmagan → Pine default 1) — UNKNOWN real lot.
- **TF/Instrument:** UNKNOWN. **Rejim:** teskari (oxirgi 10 bar harakatiga qarshi engulfing) — qisqa muddatli qaytish.
- **Pseudokod (bar-close):**
  ```
  t yopilganda: body=|c-o|; stable = body/TR > 0.7
    long : c[t-1]<o[t-1] va c>o va c>o[t-1] va stable va RSI14<80 va c < c[t-10] va oxirgi signal != buy
           -> entry = keyingi bar ochilishi (Pine fill); SL = c - ATR14; TP = c + 2*ATR14
  ```
- **Repaint:** **NONE** (barcha shartlar `barstate.isconfirmed` ostida, HTF yo'q).
- **Muvaffaqiyatsizlik:** kuchli trendda "teskari" engulfing kuchli tushishni davom ettirishi; gap — Pine `stop/limit` bir bar ichida; spread kichik ATR'da.
- **Testability:** 5. **Parametrlar:** 3 kirish + 5 qattiq (0.7, RSI 80/20, 10, ATR14, RSI14). **Status: SPEC COMPLETE.**

### P2. SAIYAN OCC Strategy R5.41 (post #5162)
- **Manba:** `[DL]\SAIYAN_OCC_Strategy_R5.41.txt` (768 satr, `strategy`, `pyramiding=0`, `default_qty_type=percent_of_equity`, qty 10, `calc_on_every_tick=false`); litsenziya: none stated. Supply/Demand va S/R bloklari faqat chizma.
- **Entry (FACT, satr 715-735):** `closeSeriesAlt/openSeriesAlt` = tanlangan MA (default **ALMA**, uzunlik 2, offset 0.85, sigma 5) ning **close** va **open** qatorlari, yuqori TF (`chart TF × 8`, `intRes=8`) dan `request.security(..., lookahead_on)` bilan olingan; **BUY = closeSeriesAlt openSeriesAlt ni yuqoriga kesadi**, SELL = pastga (OCC = Open-Close Cross). Teskari signal pozitsiyani aylantiradi (`pyramiding=0`).
- **SL/TP:** `slPoints=0`, `tpPoints=0` (default o'chiq, `strategy.exit` chaqirilmaydi — FACT: faqat `TP`/`SL` o'zgaruvchilari e'lon qilingan, satr 750-756, ishlatilmaydi). **Sizing:** 10% equity.
- **Repaint:** **CONFIRMED** — `reso()` yordamchisi `request.security(syminfo.tickerid, res, exp, gaps_off, lookahead_on)` (satr 715) ifodani **HTF kontekstida** `[1]`siz hisoblaydi; tarixiy barda HTF barning yakuniy (kelajak) qiymati ichki barga ko'rinadi → backtest sun'iy yaxshi. Sarlavhadagi "NON REPAINT" (satr 5) va `delayOffset` ("Forces Non-Repainting", default 0) shu xavfni tan oladi, lekin default o'chiq. `securityNoRep` (satr 474) ham `lookahead_on`.
- **Muvaffaqiyatsizlik:** whipsaw (MA(2) juda tez), SL yo'q → cheksiz zarar bitimi.
- **Testability:** 3 (qoida oddiy, lekin look-ahead tufayli Pine natijasi ishonchsiz). **Parametrlar:** 13. **Status: SPEC COMPLETE.**
  **Tavsiya:** o'z implementatsiyamizda HTF qiymati faqat yopilgan HTF bardan (`[1]` ekvivalenti).

### P3. SWIFT ALGO — `TXT.txt` (post #5424)
- **Manba:** `[DL]\TXT.txt` (1069 satr, `strategy('SWIFT')`, `pyramiding=0`, qty 10% equity, `process_orders_on_close=true`). **Litsenziya: MPL-2.0** (satr 1), `© traderschatroom88`, kanal "simpleforextools".
- **Entry (FACT, satr 673-690, 750-830):** P2 bilan bir xil OCC signal: `leTrigger = crossover(closeSeriesAlt, openSeriesAlt)`; HTF = chart TF × 8 (`stratRes`, satr 214-218); kirish faqat `strategy.position_size <= 0` va `barstate.isconfirmed` (satr 829). `tradeType` (LONG/SHORT/BOTH).
- **SL (satr 783-787):** `entry ∓ 0.5%` (`i_lxLvlSL=0.5`). **TP:** 3 daraja `+1.0% / +1.5% / +2.0%` (satr 715-723) qisman yopish `50% / 30% / 20%` (`i_lxQtyTP1/2/3`, satr 717-725, `qty_percent`). Qarama-qarshi signalda yopish (`longX` faqat `lxTrigger`; `lxTrigger = false` o'zgarmas, satr 687-688 → faqat SL/TP orqali chiqish — FACT).
- **Pseudokod:** P2 signal + `entry=close (bar yopilishida, process_orders_on_close)`; SL = −0.5%; TP1 +1%, TP2 +1.5%, TP3 +2% (qisman 50/30/20).
- **Repaint:** **CONFIRMED** — `reso()` satr 673 `lookahead_on` (signalga ta'sir qiladi: satr 683-690); `securityNoRep` satr 426, 621 ham `lookahead_on` (S/R va boshqa). `rp_security` (satr 410-412) `[barstate.isrealtime ? 1 : 0]` ni ishlatadi — realtime/tarix farqi (POSSIBLE).
- **Muvaffaqiyatsizlik:** SL 0.5% juda tor (M1–M15 da spread/shovqin); bir vaqtda TP/SL bir barda — TP-oldin ustunligi; MA(2) kesishishi tez-tez.
- **Testability:** 3. **Parametrlar:** ~17. **Status: SPEC COMPLETE.**

### P4. GG Shot — Decoded (`super.txt`, post #5539)
- **Manba:** `[DL]\super.txt` (536 satr, `strategy('GG Shot - Decoded')`; litsenziya: none stated; **eslatma:** `[EX]\0504_super.rar_\super.txt` — boshqa fayl ("SuperTrend + Liquidity" indikatori, post #6121 `super.rar`; "Adaptive Trend Expansion Bands" posti bilan nom mosligi UNKNOWN).
- **Entry (FACT, satr 40-87):** Supertrend turi: `atr = mult × ATR(length)` (**length=3, mult=35** default!); `longStop = hl2 − atr`, `shortStop = hl2 + atr`, trailing; `dir` o'zgarsa signal; `longCond = crossover(close[1], shortStopPrev)` (**oldingi bar yopilishi** shortStop'dan o'tadi — signal 1 bar kechikadi), short ko'zguli. Uch bir xil shart (cond 1/2/3) pyramiding hisoblagichlari bilan (pyr=1).
- **Exit (satr 233-290):** TP1 2%, TP2 4.5%, TP3 7% (`crossover(high, (1+tp%)×last_open)`); SL % (default **o'chiq**, 3%). **Muhim:** `strategy.entry/exit` chaqiruvi **yo'q** (grep: faqat `strategy(` deklaratsiyasi va `plotchar`/`alertcondition`) → bu skript aslida signal indikatori; Strategy Tester'da savdo bermaydi (FACT: `grep strategy.` faqat satr 3).
- **Sizing:** UNKNOWN. **Repaint:** HTF yo'q; `close[1]` kesishi → signal bar yopilgach barqaror, lekin yopilmagan barda `close[1]` o'zgarmaydi (NONE); TP/SL belgilari `high/low` bilan intrabar (POSSIBLE). **Verdikt: NONE (signal)/POSSIBLE (TP/SL belgilar).**
- **Muvaffaqiyatsizlik:** `mult=35` va `length=3` ATR dan keng stop → kamdan-kam signal; qizil bayroq: "Decoded" nomi — asl strategiya aniq emas.
- **Testability:** 4. **Parametrlar:** ~12. **Status: SPEC COMPLETE.**

### P5. AlgoX V22 SuperTrend (post #5727-#5728)
- **Manba:** `[EX]\0286_Indicator_AlgoX_V22_SuperTrend.rar_\...AlgoX V22 SuperTrend for TradingView.txt` (1531 satr; `strategy('ALGOX')`; qty 50% equity, boshlang'ich kapital 5000, komissiya 0.02%; litsenziya: none stated; sarlavha izohi `// 2024.4.16`). Post: tavsiya TF M30/H1.
- **Entry (FACT, satr 285-324, 378-381):** `ST1 = custom_ST(res1, _lookahead, ATRFactor)` (HTF/ko'paytirilgan TF), `ST2 = custom_ST('', false, 3)`. `buySignal = ST1 yuqoriga aylandi VA RSI(14, HA close) RSI-EMA(21) ni yuqoriga kesadi VA HA close EMA(21) ni yuqoriga kesadi` (hamma bir barda — juda qat'iy). Chiqish: teskari signal yoki RSI-ekstremum chiqishi (`long2/long3`, RSI 20/15 va 80/85 chegaralari, satr 357-377). `TPSType` 'Trailing' (default) yoki 'ATR'.
- **SL/TP:** trailing Supertrend chizig'i (ATR faktor 3 yoki `_lookahead` rejimida 0.1!, satr 182). **Sizing:** 50% equity.
- **Repaint:** **CONFIRMED** — `allow_tfm` (sarlavha: "Use Timeframe Multiplier for Early Signals (**Repaint Signals**)") **default YOQIQ** (satr 27) → `_lookahead = allow_tfm` (satr 28) → `request.security(..., lookahead = barmerge.lookahead_on)` (satr 78-84, 221-246); `tfmult = 18` (satr 35); `ATRFactor = _lookahead ? 0.1 : 3` (satr 182). Ya'ni default konfiguratsiya "erta (repaint) signal" rejimi; `[barstate.isconfirmed ? 0 : 1]` siljishi faqat realtime uchun, tarixiy barda look-ahead saqlanadi.
- **Muvaffaqiyatsizlik:** uchala shartning bir barda mos kelishi — juda kam savdo; HTF repaint → backtest sun'iy.
- **Testability:** 3. **Parametrlar:** ~16 + 5 qattiq (tfmult 18, RSI 14/21, EMA 21, ATR 3). **Status: PARTIAL** (`custom_ST` ichki hisob va "Buy More" tarmog'i to'liq o'qilmadi).

### P6. Flux Charts — SFX Algo [2.2.1] (post #5912)
- **Manba:** `[EX]\0184_Flux_Charts_-_SFX_Algo_UPGRADE_v6.rar_\...SFX Algo_UPGRADE v6.txt` (2131 satr, Pine v6, `strategy`; `// © RADELAVEGA76, 2026`; litsenziya: none stated; 10000 USD kapital, `strategy.cash`).
- **Entry (FACT, satr 105-163):** Supertrend (`hl2 ± mult×ATR(period)`; kirishlar `period`, `mult`), `buysignal1 = crossover(close, st)`, `sellsignal1 = crossunder(close, st)`; `buy = buysignal1 and longside and dateRange`; shu bilan qo'shimcha "sideways" filtr (ATR ≥ ATR-MA va/yoki RSI chetki, 7 variant `typefilter`, satr 129-152) va `backtest` bayrog'i. Kirish: `strategy.entry('Buy')` (satr 1201-1206).
- **SL/TP (satr 164-209, 1210-1227):** `entry ± ATR14(kirish paytida)×TP1..TP4` (qisman `qtytp1..4`), SL = `entry ∓ ATR14×SL` yoki foiz rejimi (`et == ex1`); SL yopilishi = teskari signal yoki `low < slbt` (bar bo'yicha `strategy.close`).
- **Repaint:** `[1700-1701] tf1/tf2 = request.security(..., sr_tf, calcXup()/calcXdown(), lookahead_on)` — **CONFIRMED** (S/R chiziqlari, signalga to'g'ridan-to'g'ri ta'siri o'qilmadi); `atr = request.security(syminfo.tickerid, '', ta.atr(period))` (satr 111) — o'sha TF, xavfsiz. Signal yopilmagan barda `crossover(close, st)` — POSSIBLE.
- **Qizil bayroq (FACT, satr 1203, 1207):** alert matnida "laverage 10-20x" va "Accuracy of this strategy : winrate %" — marketing; "Zignaly" (copy-trading) integratsiya bayroqlari (satr ~214-220).
- **Testability:** 3. **Parametrlar:** ~20. **Status: PARTIAL** (ZigZag-asosli alternativ TP/`exitzig*` va `typefilter` tafsilotlari to'liq o'qilmadi).

---

## 5. 7 ta `.pine` skript (indicator(), "strategiya" nomli)

> Hammasi `// Muallif: Takrorlanmas Robotlar` (muallif belgisi), litsenziya: **none stated**. Hammasi `indicator()` — backtest uchun bizning o'z implementatsiyamiz kerak.

### T1. TR AMD (Accumulation–Manipulation–Distribution) — #6118-#6119
- **Manba:** `[DL]\AMD.pine` (354 satr) + qo'llanma PDF #6118 (o'qilmadi).
- **Entry (FACT, satr 98-215):** **Adaptiv rejim (default):** `isConsolidated = highest(high,10) − lowest(low,10) ≤ 1.5×ATR14` → akkumulyatsiya qutisi [accLow, accHigh]; konsolidatsiya tugagach (≤ 30 bar = 3×10 ichida) **manipulyatsiya**: bull supurish = `low < accLow` VA (`close > accLow` — ichkarida yopilish, default YOQIQ) VA pastki soya ≥ 30% sham balandligi VA hajm > SMA(hajm,20) → BUY; bear mos. Har akkumulyatsiya uchun har tomonda bitta supurish. **Sessiya rejimi:** akkumulyatsiya 00:00–08:00 UTC, manipulyatsiya 08:00–10:00, tarqatish 10:00–16:00.
- **SL/TP (satr 240-290):** `entry = close`; SL = `ATR14 × 1.5`; TP = SL × `rrRatio` (2.0). **FVG:** supurishdan keyin ≤ 15 bar ichida bull/bear FVG (`low > high[2]` va `close[1] > open[1]`) — faqat chizma. **Sizing:** not specified.
- **Pseudokod (bar-close):**
  ```
  t yopilganda: agar oxirgi 10 bar diapazoni <= 1.5*ATR14 -> akkum. qutisi = [min low, max high] (10 bar)
  konsolidatsiya tugaganidan keyin <= 30 bar ichida:
    long : low_t < accLow va close_t > accLow va pastSoya_t >= 30% va volume_t > SMA20(volume)
    entry = close_t; SL = entry - 1.5*ATR14; TP = entry + 2*(entry-SL)
  ```
- **Repaint:** signal `barstate.isconfirmed`siz; `close/volume/soya` yopilmagan barda o'zgaradi → **POSSIBLE** (look-ahead yo'q). Sessiya rejimida `time(timeframe.period, sess, "UTC")` — NONE.
- **Muvaffaqiyatsizlik:** forex'da `volume` = tick hajmi (ma'nosiz filtr); soya foizi shovqinli; ATR<diapazon sharti kam signal beradi; sessiya rejimida DST ta'siri yo'q (UTC), lekin real "London ochilishi" siljiydi.
- **Testability:** 4. **Parametrlar:** 13. **Status: SPEC COMPLETE.**

### T2. Aziz Xalikov strategiyasi — #6093-#6094
- **Manba:** `[DL]\Aziz_Xalikov_Strategiyasi.pine` (609 satr). Qoidalar PDF'da (matnda yo'q).
- **Entry (FACT, satr 126-232, 237-330):** fractal pivotlar `pivot(5,5)`; ikki ketma-ket pivot high orasidagi masofa ≤ 30 bar bo'lsa, ularni tutashtirgan chiziq "pastga yo'nalgan kanal" tepasi (qiyalik < 0 majburiy, `|qiyalik|/ATR ≤ 0.15`); kanal tubi = shu ikki pivot orasidagi minimum low orqali parallel; RSI sharti: minimumdagi RSI ≤ 35 YOKI bullish divergensiya (ikki ketma-ket pivot low: narx past, RSI baland). **BUY** = `close[1]` kanal yuqori chizig'idan yuqoriga chiqdi (`close[2]` ostida edi) — signal `close[1]` ga tayanadi (bir bar kechikish). SELL — ko'zguli (ko'tariluvchi kanal tubidan pastga chiqish).
- **Entry narxi:** `close[1]` (FACT satr: `display_entry := close[1]`) — joriy bar ochilmagan/o'tib ketgan narx → **optimistik**. **SL:** 3 usul: `Kanal` (kanal ichidagi min/max), `Lookback` (default: oxirgi 20 bar min/max, `low[1..20]`), `ATR` (1.5×ATR14). **TP1 = 1R, TP2 = 2R** (R = entry − SL). **Sizing:** not specified (statistika `total_pnl` +1R/+2R/−1R).
- **Pseudokod:**
  ```
  pivot high H1,H2 (<=30 bar, qiyalik<0, |qiyalik|<=0.15 ATR/bar); kanal top = H1-H2 chizig'i
  t yopilganda: agar close[t-1] > top(t-1) va close[t-2] <= top(t-2) va (RSI@minLow <= 35 yoki bull-div):
      entry = close[t-1]; SL = min(low[t-1..t-20]); TP1 = entry+R; TP2 = entry+2R
  (hisob: SL oldin tekshiriladi, keyin TP1/TP2, high >= TP2 bo'lsa +2R)
  ```
- **Repaint:** pivotlar 5 bar kechikib tasdiqlanadi va kanal chiziqlari orqaga chiziladi (`hp2_x = bar_index − 5`) — **chizma retroaktiv**, lekin signal faqat tasdiqlangan pivotlardan keyin (look-ahead yo'q); entry `close[1]`. Yopilmagan barda baholash → **POSSIBLE**.
- **Muvaffaqiyatsizlik:** `close[1]` narxida to'ldirish mumkin emas (signal bir bar keyin ma'lum); kanal faqat so'nggi ikki pivotga asoslangan (ko'p soxta kanal); "lookback" SL kengligi o'zgaruvchan.
- **Testability:** 3. **Parametrlar:** 12. **Status: SPEC COMPLETE.**

### T3. Matematik Algoritm 2.6 — #6422-#6425
- **Manba:** `[DL]\Matematik_2_6_Indikator_Takrorlanmas_robotlar.pine` (300 satr). Sarlavha izohi: "tarixiy shovqin va repainting'dan xoli, faqat JORIY momentdagi to'lqin va zona" (FACT satr 8-10) — ya'ni **tarix saqlanmaydi** (faqat `barstate.islast` da chiziladi, satr 143).
- **Entry (FACT, satr 53-104):** `pivot(5 chap, 3 o'ng)`; oxirgi tasdiqlangan swing high (`H`) va low (`L`); to'lqin = `|H − L|` (`≥ minRange=1.0`); `offset = to'lqin / 2.6`. **BUY zonasi:** `L − offset` (swing low'dan `diapazon/2.6` pastda). Faol = `low ≤ L` va `low` zona ichida (`[zona − 2.5×span, zona + span]`, span = offset×15%) (rejim "Zonaga tekkanda") yoki `low ≤ zona va close > zona` (rejim "Sham yopilganda"). SELL: `H + offset`, ko'zguli.
- **Entry narxi:** zona darajasi (limit-tipli). **SL:** zona `∓ offset×35%`. **TP1:** `L` (breakout darajasi, ya'ni zonadan +offset), **TP2:** `L + 0.5×to'lqin`. **Sizing:** not specified.
- **Pseudokod:**
  ```
  H,L = oxirgi tasdiqlangan swing (pivot 5/3);  R = |H-L|;  off = R/2.6
  buyZone = L - off;  span = 0.15*off
  agar low_t <= L va low_t kirdi [buyZone - 2.5*span, buyZone + span] -> BUY limit @ buyZone;  SL = buyZone - 0.35*off;  TP1 = L;  TP2 = L + 0.5R
  sell — ko'zguli
  ```
  Bu — oldingi swing low'dan **kengayish (extension) pastga** zonasida teskari qaytishni ("sweep+reversion") kutish.
- **Repaint:** pivot 3 bar kechikadi; hamma holat yopilmagan barda (tik bo'yicha) baholanadi; `alertcondition(isBuyActive)` — intrabar alert; chizma faqat so'nggi bar → **tarixiy backtest uchun ma'lumot yo'q** (kodni o'zimiz qayta yozishimiz kerak). **Verdikt: POSSIBLE** (intrabar), sarlavhadagi "repaintingdan to'liq xoli" da'vosi pivot kechikishi va intrabar holat bilan to'liq mos emas.
- **Muvaffaqiyatsizlik:** trend davomida narx zonadan o'tib ketadi (SL tor: 0.35×off); to'lqin diapazoni qattiq; "2.6" koeffitsiyent yo'nalishli asoslanmagan (video: UNKNOWN).
- **Testability:** 3. **Parametrlar:** 7 + 2 qattiq (0.5, 2.5). **Status: SPEC COMPLETE.**

### T4. The Troika Strategy — #6390-#6391
- **Manba:** `[DL]\troika_strategy.pine` (743 satr; `indicator`, "takrorlanmas_robotlar"). Qoidalar PDF'da (matnda yo'q).
- **Entry (FACT, satr 140-190, 452-470):** strategiya TF (default **H1**; chart TF boshqa bo'lsa `request.security` bilan `[close[1..4], open[1..4], high/low[1..3]]`, `lookahead_off`). **BUY** = oxirgi **3 ta** yopilgan H1 sham ketma-ket yashil (`close>open`) VA (default) 4-sham yashil emas ("1-uchlik" — takrorlanmasin); SELL — 3 ta qizil. Kirish = **yangi H1 barning ochilishi** (`entryPrice := open`, `isNewBar`). Bitta signal rejimi: faol bitim yopilmaguncha yangi signal e'tiborga olinmaydi; teskari signal bilan almashtirish default o'chiq.
- **Kunlik tezlik (satr 114-132):** `ADR = SMA(D high[1]−low[1], 8)` (yoki H1 diapazon×24); `step = ADR/3`, `TP1 = ADR`, `TP2 = 2×ADR`, `TP3 = 3×ADR` (default chiqish — **TP3**).
- **SL (satr 254-266):** `3 Shamcha Min/Maks` (default): oxirgi 3 sham low/high ∓ 2 pip buffer; yoki `step`/`ADR` masofa. **Breakeven:** narx `step1` ga yetsa SL = entry (default YOQIQ). **Sizing:** not specified.
- **TF/Instrument:** H1; pip: forex 0.0001/JPY 0.01/oltin 0.10 (avto).
- **Pseudokod (bar-bar):**
  ```
  yangi H1 bar t ochilganda (t-1,t-2,t-3 yopilgan):
    agar hammasi yashil va t-4 yashil emas va faol bitim yo'q -> BUY @ open_t
    ADR = SMA8(kunlik range, oldingi kunlardan);  step=ADR/3
    SL = min(low[t-1..t-3]) - 2pip ;  TP3 = open_t + 3*ADR ;  step1 = open_t + step
    bar ichida: agar high >= step1 -> SL = entry (BE);  agar high >= TP3 -> yopish; agar low <= SL -> yopish
  ```
- **Repaint/look-ahead:** **NONE** — HTF ma'lumot faqat `[1..4]` (yopilgan), `lookahead_off`; ADR ham `[1]`dan (satr 114,120). Kirish bar ochilishida — signal bar boshlanishida ma'lum. (Bar ichida: TP tekshiruvi SL'dan **oldin** — satr 343 vs 357 — bir barda ikkalasi tegsa TP birinchi hisoblanadi: optimistik tartib.)
- **Muvaffaqiyatsizlik:** 3 shamlik impuls tugagach teskari harakat (mean-reversion) — qoida "davom etish"ga tayanadi; TP3 = 3×ADR juda uzoq (kun ichida erishilmaydi); gap ochilishlari; SL = 3 sham ekstremumi juda keng bo'lishi mumkin.
- **Testability:** 5. **Parametrlar:** 12. **Status: SPEC COMPLETE.**

### T5. Yetim Sham Pro — #6372-#6373
- **Manba:** `[DL]\yetim_sham.pine` (621 satr; Pine v5 UDT/massivlar).
- **Naqsh (FACT, satr 127-158):** 5 ta ketma-ket sham: bull — S1,S2,S3 yashil, **S4 qizil ("yetim")**, S5 yashil; (impuls filtri: `close` o'sib boradi va `high[2] > high[4]`, `close[0] > close[1]`); barcha 5 tanasi ≥ 1 tick (doji filtri). Bear — ko'zguli.
- **Hisob (satr 160-195):** `patternLow/High` (default usul "1-sham va 5-sham": bull uchun `min(low[4], low[1])`, `max(high[0], high[2])`); `height = high − low`; validatsiya maqsadi = `patternHigh + height` (bull); **entry = yetim shamning high'i** (bull: BUY LIMIT), **SL = yetim low − yetim diapazoni**; `TP = entry + risk × RR` (default 1:1).
- **Holat mashinasi (satr 271-470), faqat `barstate.isconfirmed`:** `PENDING` → (agar `require_val` yoqilgan bo'lsa) narx validatsiya maqsadiga yetsa `VALID_LIMIT`; agar avval narx `patternLow` ga tushsa → `INVALID`. `VALID_LIMIT`: yetim shamdan 50 bar ichida (`zone_lifespan`) `low ≤ entry` (bull) bo'lsa → `IN_TRADE`; aks holda `EXPIRED`. `IN_TRADE`: `low ≤ SL` → SL, `high ≥ TP` → TP (SL oldin tekshiriladi — pessimistik; to'ldirilgan barning o'zida SL/TP tekshirilmaydi).
- **Sizing:** not specified. **TF:** UNKNOWN.
- **Pseudokod (bar-close):**
  ```
  t yopilganda (S1=t-4..S5=t): agar yashil,yashil,yashil,qizil,yashil (+impuls,+doji filtr):
      pending = {entry=high[t-1], SL=low[t-1]-(high[t-1]-low[t-1]), validTarget=max(high[t],high[t-2]) + height}
  keyingi barlar: INVALID agar low<=patternLow; VALID agar high>=validTarget; keyin 50 bar ichida low<=entry -> kirish @entry; SL, TP=entry+RR*risk
  ```
- **Repaint:** **NONE** (hamma narsa `barstate.isconfirmed`); realtime ham tarixdagidek.
- **Muvaffaqiyatsizlik:** kirish limit — to'ldirilmasligi; validatsiya sharti ("narx 1:1 ga yetsin") bilan **keyinchalik** qaytish kutiladi (kech kirish, gap); SL = 2×yetim diapazon — doji/tor yetimda juda tor, spreadga yutqazadi; bir vaqtda ko'p pending naqsh.
- **Testability:** 4. **Parametrlar:** 7. **Status: SPEC COMPLETE.**

### T6. TR Golden Fibo
- **Manba:** `[DL]\TR Golden Fibo.pine` (591 satr).
- **Entry (FACT, satr 92-105, 174-215, 329-365):** `EMA(close,50)` trend; pivot(20,20) (≥ 20 bar kechikib tasdiqlanadi); swing diapazoni ≥ **5×ATR14** bo'lsa Fibonachchi setup: bull setup (swing low → swing high): darajalar `0.236/0.382/0.5/0.618/0.786` yuqoridan pastga; "Golden zone" = 0.5–0.618; SL = 100% darajasidan 2% tashqarida (`i_slBuf`), TP1 = `swH + 0.272×range`, TP2 = `swH + 0.618×range`. **Signal:** narx golden zone'ga tegadi (`low ≤ gzTop` va `high ≥ gzBot`) VA bullish pattern (yutuvchi / "morning star" / pastki soya ≥ 55% va yuqori soya ≤ 20%) VA `close > EMA50`; setup 100% dan pastda yopilsa bekor (`isValid=false`).
- **Sizing (FACT):** virtual balans $10000, `risk 1%` — `size = risk / |entry − SL|`; TP target tanlovi TP1/TP2 (statistikada).
- **Pseudokod:**
  ```
  swing tasdiqlanganda (pivot 20 bar kechikish): agar |swH-swL| >= 5*ATR14 -> setup (dir, levels)
  t yopilganda: agar setup yaroqli va zona tegdi va bullPattern(t) va close>EMA50 -> BUY @ close; SL=swL-2%range; TP=tp1/tp2
  ```
- **Repaint:** pivotlar 20 bar kechikadi, setup chizmasi orqaga qo'yiladi; signal yopilmagan barda → **POSSIBLE**; look-ahead YO'Q.
- **Muvaffaqiyatsizlik:** 20-bar pivot kechikishi — zona allaqachon sinab o'tilgan bo'lishi; 5×ATR sharti kam setup; naqsh shartlari ko'p (overfit); TP1 = `−27.2%` kengaytma kichik (R:R past bo'lishi mumkin).
- **Testability:** 4. **Parametrlar:** 6 + ~8 qattiq (fib darajalari, 0.55/0.20/0.3 naqsh chegaralari). **Status: SPEC COMPLETE.**

### T7. TR Trend Fibo (post #5000 — "1.618")
- **Manba:** `[DL]\TR_Trend_Fibo.pine` (276 satr).
- **Entry (FACT, satr 28-117):** pivot(7,7); oxirgi ikki pivot high `h2 > h1` (pasayuvchi maksimumlar) → **tushuvchi trend chizig'i**; `close` shu chiziqdan yuqoriga chiqsa (oldingi bar yopilishi chiziq ostida/ustida) → **BUY** (signal bir martalik: chiziq "o'ldiriladi"). SELL — ko'tariluvchi chiziq sinishi.
- **SL/TP (satr 152-181):** `entry = close`; SL = `lowest(low, L)` (L = bar masofasi h2 dan, 5–60 oralig'i; agar entry dan past bo'lmasa — `entry − 1.5×ATR14`); `range = entry − SL`; `TP1 = SL + 1.618×range` (= entry + 0.618R), `TP2 = SL + 2.618×range` (= entry + 1.618R), `TP3 = SL + 4.236×range` (= entry + 3.236R). **Sizing:** not specified.
- **Repaint:** pivot 7 bar kechikadi (look-ahead yo'q); signal yopilmagan barda baholanadi (`alert.freq_once_per_bar_close` faqat alertda, belgi emas) → **POSSIBLE**.
- **Muvaffaqiyatsizlik:** faqat oxirgi ikki pivotdan chiziq (soxta); SL = lookback ekstremum — R juda katta/kichik; TP1 = 0.618R <1R (yutuq nisbati yuqori bo'lishi kerak).
- **Testability:** 4. **Parametrlar:** 4 + qattiq (1.5 ATR, 5–60 lookback).
- **Status: SPEC COMPLETE.**

---

## 6. Repaint / look-ahead reestri

### 6.1 CONFIRMED (15 ta skript; `lookahead_on` HTF ifodasiga `[1]`siz qo'llangan, o'qib tasdiqlangan)

| # | Fayl (qisqa yo'l) : satr | Qanday ishlatiladi | Ta'sir |
|---|---|---|---|
| 1 | `[DL]\TXT.txt:673` (+426, 621) | `reso()` OCC MA'sini HTF'dan `lookahead_on` bilan oladi → `leTrigger` (689) | **SIGNAL** (P3) |
| 2 | `[DL]\SAIYAN_OCC_Strategy_R5.41.txt:715` (+474, 664) | xuddi shu `reso()` → buy/sell (734-735) | **SIGNAL** (P2) |
| 3 | `[DL]\PRO V6.txt:992` | `reso()` — SAIYAN/SWIFT nusxasi | **SIGNAL** |
| 4 | `[EX]\0286_...AlgoX V22...txt:27-28, 78-84` | `allow_tfm` default `true` ("Repaint Signals") → `_lookahead` → HTF supertrend/HA | **SIGNAL** (P5) |
| 5 | `[DL]\Indicator Algo &  Blackflag FTS...txt:60, 155` | `securityNoRep()` nomi bilan lookahead_on | SIGNAL/trend (nom aldamchi) |
| 6 | `[EX]\...Combo + TrendFilter...txt:752, 809` | `securityNoRep` / `bull_` HTF qiymat | trend filtri |
| 7 | `[DL]\Pro V3 SMRT Algo.txt:395` | `bull3` HTF `lookahead_on` | trend |
| 8 | `[DL]\Indicator Smart Money Algo Pro E5...txt:2184-2203` (+ `CHADBULL` nusxasi) | kunlik high/low/open `lookahead_on`, `[1]`siz | daraja/ko'rsatish |
| 9 | `[EX]\...ASR EzAlgo Fomo...txt:438-441, 554` | `request.security("", high/low/close/open, lookahead_on)` va multi-TF pivotlar | signal/ko'rsatish |
| 10 | `[DL]\River Strategy with SuperScalper.txt:883-884` | `[open,high,low,close]` HTF `lookahead_on` (916-972 da ishlatiladi) | pivot ko'rsatish |
| 11 | `[EX]\...Flux Charts - SFX Algo...txt:1700-1701` | S/R `calcXup/Xdown` `lookahead_on` | ko'rsatish (P6) |
| 12 | `[EX]\...Unmitigated MTF High Low Pro...txt:193-198` | `TF_High_curr/TF_Low_curr` `lookahead_on` | daraja |
| 13 | `[DL]\1 INDIKATOR.txt:424-427` | `hl() => [high, low]` `lookahead_on`, "oldingi" kun/hafta/oy/yil, `[1]`siz | ko'rsatish |
| 14 | `[EX]\...simplealgo v4.txt:1252,1256,1260` va `[DL]\Indicator Scalper Pro  TradingView.txt:1275,1279,1283` | xuddi shu `hl()` kunlik/haftalik/oylik | ko'rsatish |
| 15 | `[EX]\0504_super.rar_\super.txt:898` | `getDailyStDev()` HTF `lookahead_on` (Fib faktori) | hisob |

(`1 INDIKATOR`, `simplealgo v4`, `Scalper Pro` — bir xil LuxAlgo-tipidagi `hl()`; 13 va 14 sanash qulayligi uchun alohida qator.) **Aniq signalga ta'sir qiladiganlar: #1, #2, #3, #4 (+ #5–#7, #9 ehtimol).**

### 6.2 Xavfsiz naqsh (`lookahead_on` + `[1]` siljish) — NONE
- `[DL]\Trend Shooter 1.0.txt:85,87,89` (`high[1]`, `low[1]`, `close[1]`, kunlik); `[DL]\River Strategy...txt:1090-1092, 1097, 1201-1204`; `[DL]\Indicator Market Gravity...txt:505-514` (`[high[1], low[1]]`); `[DL]\Indicator McGinley Dynamic Fusion...txt:56-57` (`[1]`); `[EX]\...AMD Po3 with Live Edge Stats...txt:280` (sharhi: "classic non-repainting idiom [1] + lookahead_on"); `[DL]\Indicator Order&Breaker Blocks...:879-883` va `smc.txt:1190-1194` (`close[1]`, `high[2]`...). `[DL]\troika_strategy.pine:114,120,143-146` (lookahead_off + `[1..]`).

### 6.3 Boshqa repaint mexanizmlari
| Fayl:satr | Mexanizm | Verdikt |
|---|---|---|
| `[DL]\smart nr2.txt:259-285` | setup bari o'z diapazoniga "breakout" | **CONFIRMED** (hindsight) — F3 |
| `[DL]\AMD.pine:117-215`, `Shoh Ake Bank:144`, `Alpha Hunter:67-71`, `TR Golden Fibo:353-365`, `TR_Trend_Fibo:103-112`, `Breakout Targets:128`, `Aziz:279-301` | signal yopilmagan barda baholanadi (`barstate.isconfirmed` yo'q) | POSSIBLE |
| `[DL]\Matematik_2_6...pine:93-114, 299-300` | holat har tikda; chizma faqat `barstate.islast`; alert intrabar | POSSIBLE (+ tarix yo'q) |
| `Aziz_Xalikov...pine:135,153,189-205` | pivotlar 5 bar kechikadi, kanal orqaga chiziladi; entry `close[1]` | POSSIBLE (retroaktiv chizma) |
| `[DL]\yetim_sham.pine:160,271` | hamma `barstate.isconfirmed` | NONE |
| `[DL]\GainzAlgo V2.txt:38,45` | `barstate.isconfirmed` | NONE |
| `[DL]\DTC - v1.35.txt:124-125` | `barstate.isconfirmed`; MTF dashboard `lookahead_off` | NONE |
| `[EX]\...Madrimov (TradingView.txt):69-70,185` | HTF `ta.ema` `[1]`siz (lookahead default off) | POSSIBLE (HTF) |
| `[EX]\...Order Blocks Volume Delta 3D...:472-505` | `Wick` invalidatsiya joriy barda; pivot 5 bar kechikish | POSSIBLE |
| `[DL]\TXT.txt:410-412` | `rp_security` `[barstate.isrealtime ? 1 : 0]` — realtime ≠ tarix | POSSIBLE |

`calc_on_every_tick=true`: korpusda **topilmadi** (grep). `process_orders_on_close=true`: faqat `TXT.txt:15`.

---

## 7. Tavsiya etilgan test navbati

**0. Kontrol (benchmark, kirish sifatida):** Turtle/Donchian 20/10 (F8d) — 2 parametr; boshqa "murakkab" strategiyalar shundan yaxshiroq bo'lishi kerak.

| # | Strategiya | Sababi |
|---|---|---|
| 1 | **T4 Troika** (3 ketma-ket H1 sham, ADR-asosli TP/SL) | testability 5, look-ahead NONE, HTF faqat yopilgan barlar, 12 param; g'oya ("3 sham davom etadi") aniq gipoteza; qisqa vaqtda yoqish/rad etish mumkin |
| 2 | **F8g Breakout Targets + F7 ATR-moduli** (#6114) | testability 4, 7 param, MPL-2.0 ruxsatli; ATR-SL/TP ladderini ham sinaydi; **bar-close** variantda test qiling (intrabar'siz) |
| 3 | **F3 NR2/NR20 + Inside Bar** (#5742) | kanal aniq targ'ib qilgan; to'g'rilangan (t+1 dan tetik) va asl (same-bar) variantlarni solishtirish — same-bar hindsight ta'sirini o'lchaydi |
| 4 | **F5b Likvidlik supurish + displacement** | SMC yo'nalishining eng aniq (testability 4) vakili; 12 param |
| 5 | **F8a DTC 6-EMA lenta** | bar-close NONE; oddiy; SL 0.25% — spread/shovqin stress testi |
| 6 | **T5 Yetim Sham** | bar-close NONE, holat mashinasi aniq; limit-fill modeli kerak |
| 7 | **T6 TR Golden Fibo** | pivot kechikishi (20 bar) bilan halol; naqsh shartlari ko'p (overfit xavfi) |
| 8 | **F8b Alpha Hunter / F8c Madrimov Ribbon / T1 AMD** | o'rta: HTF yoki intrabar muammolari tuzatilgach |
| 9 | **P1 GainzAlgo** | testability 5, lekin kichik edge ehtimoli (teskari engulfing + RSI); tez sinov |
| 10 | **T2 Aziz Xalikov / T3 Matematik 2.6 / T7 TR Trend Fibo** | entry narxi optimistik (Aziz), tarix yo'q (Matematik), faqat 2 pivotli chiziq |
| — | **F9a RSI Signals Entries** | oddiy mean-reversion; TP/SL = 80/70 ≈ 1.14R — win-rate ≥ ~47% kerak |
| **Keyinga / alohida** | P2 SAIYAN, P3 SWIFT, PRO V6, P5 AlgoX (look-ahead CONFIRMED) | avval HTF qiymatni `[1]` ga o'tkazib qayta yozish, aks holda Pine natijasi ishonchsiz |
| **Faqat risk-simulyatsiya** | F10b RSI Recovery (cheksiz SL-siz), F10a South East (grid+martingale) | Monte Carlo, margin/stop-out, gap stress; real hisobga yo'q |
| **Ma'lumot kutiladi** | F1 ORB, F2 London, F6 News Straddle, F4 Double ST | manba kodi yo'q — kanaldan haqiqiy `.mq4/.mq5/Pine` yoki PDF kerak; yoki "mos yozuv" spetsifikatsiyasini alohida gipoteza sifatida sinash |

**Backtest metodologiyasi (barcha uchun):** 1-daqiqalik/tick ma'lumot; spread + slippage + komissiya; SL-birinchi qoidasi; signal → keyingi bar ochilishida fill; out-of-sample (vaqt bo'yicha) + walk-forward; parametr barqarorligi (±20% o'zgarishda); kamida 3 instrument (EURUSD, XAUUSD, indeks); yangilik oynalarida alohida statistika.

---

## 8. Faktlar vs taxminlar

**FACT (kodda/matnda ko'rilgan, ishga tushirilmagan):**
- Fayl soni/turlari (119 noyob; 113 indikator, 6 strategy); 7 `.pine` — hammasi `indicator()`.
- Har bir bo'limdagi kirish/chiqish qoidalari, parametr defaultlari va fayl:satr ko'rsatkichlari (o'qilgan qismlar).
- 15 ta skriptda `lookahead_on` (`[1]`siz) satrlari; `AlgoX` da default "Repaint Signals" yoqilgani; `TXT.txt`/`SAIYAN` signal manbasi.
- Post matnlari: #5570 (6 qadam), #5742 (NR2/NR20+IB), #5824, #5843, #6114, #6322, #6205/#6206, #5909, #6104, #6121, #6283, #1004, #1056, #4219, #5845, #6133-#6134.
- `RSI Recovery` kodida SL yo'qligi, $20 jami-foyda chiqishi, `sellzone=100`.
- Litsenziya satrlari: MPL-2.0 — `TXT.txt`, `DTC`, `Scalper Pro`, `Breakout Targets`, `ICT KillZone`, `River Strategy`, `DONCHIAN Kanali`; `© Zeiierman` (smart nr2), `© GainzAlgo`, `© RADELAVEGA76 2026` (Flux SFX) — litsenziya matni ko'rsatilmagan (none stated); qolganlari: none stated.

**INFERENCE (kod o'qishidan chiqarilgan, ishga tushirmasdan tasdiqlanmagan):**
- smart nr2 da same-bar self-trigger (F3), River `ta.change(bool)` noto'g'ri bog'lanishi, RSI Recovery da `CopyBuffer` indekslash semantikasi, SELL tarmog'ining ishlamasligi, "TP < SL" nisbatlari, Super.txt (GG Shot) da `strategy.entry` yo'qligi (grep asosida), DTC `sl_lookback` ishlatilmasligi, Shoh Ake Bank sessiya o'zgaruvchilarining signalga ta'sir qilmasligi, F4/F7/F1/F2/F6 "mos yozuv" va kompozit spetsifikatsiyalar.

**UNKNOWN (manbada yo'q):**
- #5824 `double.rar` va #5843 `indicator ATR.rar` kodlari; ORB Master / London Breakout / buy sell stop v4 / Straddle EA mantig'i (`.ex4/.ex5` binar); qo'llanma PDFlar (Troika, Aziz, 2.6, Shoh Aka Bank, AMD, Zone Recovery) matni; South East EA ning ≈6000 satrlik savdo mantig'i; ATR-/RSI- kirishlarning kanal tomonidan "ishlaydi" deb aytilgan natijalari (backtest/live yo'q); fayl-post moslik (masalan #6121 nomi va fayl sarlavhasi).
- Har qanday foyda/yutuq da'vosi (#4219 "$100→$1363", #6205 "$50→$2500") — tekshirilmagan, dalilsiz.

**Cheklov:** ~85 ta indikator faqat regex bilan skan qilindi; ularda bu hujjatda ko'rsatilmagan look-ahead naqshlari bo'lishi mumkin (statik skan natijalari `scan/src_findings.csv` va `scan_loose/src_findings.csv` bilan mos).
