# STRATEGY_SPECIFICATIONS — D-007 birinchi to'lqin: aniq algoritmik spetsifikatsiyalar

**Versiya:** 1.2 (SS-06 ikki darajaga ajratildi — §7.4, D-045; boshqa qoidalar o'zgarmagan) · **Sana:** 2026-11-15 · **Holat:** QARORLAR QABUL QILINGAN (D-028); §7 jadvali §0–§5 dagi "taklif"lardan ustun turadi · **Backtest o'tkazilmagan** (bu hujjatda hech qanday natija, foyda yoki yutuq da'vosi yo'q).
**Qamrov:** to'rt strategiya (D-007): 0 Turtle/Donchian 20/10 (kontrol) · 1 Troika · 2 Breakout Targets + ATR SL/3 TP moduli · 3 NR2/NR20 + Inside Bar (to'g'rilangan t+1 variant).
**Maqsad:** ikki mustaqil dvigatel (NautilusTrader/Python va MT5 EA/MQL5) bir xil tick'larda bir xil savdolarni berishi uchun qoidalarni bir ma'noli yozish. Hujjat kod emas; uchinchi tomon kodi ko'chirilmagan (D-001), formulalar o'z so'zimizda.
**Muzlatish:** §0–§5 matni §7 (D-028) bilan moslashtirildi (v1.1 matn moslashuvi, ma'no o'zgarmagan); dastlabki takliflar tarixi §5 da, hali ochiq bandlar §7.3 da.

## Belgilar va manba qisqartmalari

- `FACT` — manbada ko'rildi (fayl:satr yoki post id). Agar asl fayl ochilmagan bo'lsa, `FACT (ikkilamchi: …)` — tadqiqot hujjati aytgan, men tekshirmaganman. `FACT (TRO:<satrlar>)` — asl Troika Pine faylida ko'rilgan (§7.1).
- `INFERENCE` — FACT'dan chiqarilgan (nimadan — yoniga yozilgan).
- `QAROR SS-nn (D-028)` — manba jim yoki ikki ma'noli bo'lgan band, foydalanuvchi qarori bilan hal qilingan (yakuniy jadval §7; `(D-029)` — NR favqulodda SL qismi).
- `DECISION-NEEDED SS-nn` — tarixiy belgi: dastlabki qoralamada ochiq band; faqat §5 tarix jadvalida qoladi, hammasi §7 da hal qilingan.

| Qisq. | Fayl |
|---|---|
| TUR | `research/tg-takrorlanmas-robotlar/extracted/0180_…Turtle_Trade_EA.rar_/…/turtle tradingview indikator.txt` (Pine v4; fayl ichida skript ikki marta, 1–59 va 60–118) |
| TQ | shu papkadagi `Turtle_EA_Qollanma.txt` (kompilyatsiya qilingan EA'ning foydalanuvchi qo'llanmasi; EA o'zi ishga tushirilmagan, D-018) |
| BT | `extracted/0101_Breakout_Targets.rar_/Breakout Targets.txt` (Pine v6) |
| NR | `extracted/0488_smart.rar_/smart/smart nr2.txt` (Pine v6) |
| PA / PB / SR | `STRATEGY_RESEARCH_part_A.md` / `_part_B.md` / `STRATEGY_RESEARCH.md` |
| VP / DAP / DEC | `VALIDATION_PLAN.md` / `data-sources/DATA_ACCEPTANCE_POLICY.md` / `docs/decisions.md` |
| CH4 / CH5 | `tg-takrorlanmas-robotlar/chunks/chunk4.txt` / `chunk5.txt` (post matnlari) |
| SCAN | `tg-takrorlanmas-robotlar/scan_loose_v2/src_findings.csv` (Troika satrlarining statik skan parchalari) |
| TRO | `<USER_HOME>\Downloads\Telegram Desktop\ChatExport_2026-11-14 (3)\files\troika_strategy.pine` (asl Troika fayli, 743 satr, `indicator()`, Pine v5; §7.1) |

**Manba holati (halol):** TUR, TQ, BT, NR — o'qildi, satrlar tekshirildi. **Troika Pine fayli (`troika_strategy.pine`, TRO) topildi va §7.1 jadvalidagi qoidalar bo'yicha solishtirildi; PDF qo'llanma o'qilmadi.** §7.1 qamramagan Troika qoidalari PA:492-508 ga tayanadi — ikkilamchi (`FACT (ikkilamchi: …)` belgisi saqlangan). `TXT.txt` (50/30/20 bo'linish manbai) topilmadi.

---

## 0. Umumiy konvensiyalar (to'rt strategiya uchun bir marta)

Belgilash: `t` — oxirgi **yopilgan** bar; `t+1` — keyingi bar; `H,L,O,C` — bar OHLC. Tick tartibi — `(ts, seq)` o'sish bo'yicha.

### 0.1 Ma'lumot, bar qurish, vaqt
- `FACT` Ma'lumot — Exness bid/ask tick; backtest faqat butun-son `bid_i`/`ask_i` dan foydalanadi (DAP:35); tick tartibi `seq` bo'yicha (VP:160). Daraja A (2017-04…2026-10) — qaror davri; daraja B (2016-01…2017-03) — alohida stress-jadval (DAP:16-22).
- `FACT` Bar faqat tick'dan, faqat yopilgan bar ishlatiladi (VP:42). Tadqiqot hujjatlari barni qaysi narxdan (bid/ask/mid) qurishni aytmaydi (PA, SR, VP — qidirildi, topilmadi).
- `QAROR SS-01 (D-028)` Bar narxi: **Bid** (MT5 konvensiyasi: grafik barlari Bid'dan quriladi); ko'rib chiqilgan variantlar: Ask, Mid. Natija: `O`=birinchi bid, `H`=max bid, `L`=min bid, `C`=oxirgi bid (tartib `(ts,seq)`).
- `INFERENCE` (VP:159 "forward-fill yo'q") Tick'siz davr uchun bar yaratilmaydi; sintetik/bo'sh bar yo'q.
- `FACT` Vaqt UTC; Exness soati haqiqiy UTC (DEC D-025). Sessiya filtri kerak bo'lsa DST hisobga olinadi (VP:39) — bu to'rt strategiyaning hech birida sessiya filtri yo'q (quyida har birida).
- `QAROR SS-02 (D-028)` Bar chegaralari: H4 va undan kichik barlar (H4, H1, M15) — UTC chegarasi (`INFERENCE`: UTC konvensiyasidan). **D1 chegarasi (Turtle D1, Troika ADR) — New York 17:00 (AQSh DST bilan)**; ko'rib chiqilgan variantlar: UTC 00:00, broker "server kuni". Bar vaqt tamg'asi = **ochilish** vaqti; bar `t` birinchi `ts >= chegara(t+1)` tick kelganda yopiladi.

### 0.2 Signal, order, fill
- `FACT` Signal faqat yopilgan barda; fill — keyingi bar ochilishi yoki tick (SR:38); signal→order kechikishi kamida 1 tick yoki keyingi bar ochilishi, sezgirlik 0/100 ms/1 s (VP:56).
- `INFERENCE` (SR:38 + VP:56) Qoida: `on_bar_close(t)` bar `t+1` ning birinchi tick'ida ishlaydi; order **shu tick** narxida (bazaviy kechikish 0) to'ladi. Sezgirlik testlarida kechikish qo'shiladi.
- `INFERENCE` (long yopish = sotish, short yopish = sotib olish) Long **ask** da ochiladi, **bid** da yopiladi; short **bid** da ochiladi, **ask** da yopiladi. Long SL/TP **bid** bilan, short SL/TP **ask** bilan trigger qilinadi. Long buy-stop `ask >= daraja`, short sell-stop `bid <= daraja`.
- `FACT` Gap'da SL/stop-order **gap narxida** (shu tick narxida) to'lanadi, daraja narxida emas (VP:52; DAP:43).
- `QAROR SS-03 (D-028)` Eskirgan signal: `t` yopilishi bilan `t+1` birinchi tick'i orasida teshik bo'lsa — (b): rejali yopilish (WEEKEND/DAILY_BREAK/HOLIDAY_CLOSURE) bo'lsa signal bajariladi, SOURCE_GAP/INSTRUMENT_GAP/HOLIDAY_CANDIDATE ustidan o'tsa signal bekor qilinadi (DAP:43-48 jadvaliga mos; sonli chegara o'ylab topilmaydi). Ko'rib chiqilgan variantlar: (a) har doim bajar · (c) vaqt chegarasi bilan.

### 0.3 Bar ichidagi tartib, teshiklar, filtrlar
- `FACT` Tick ma'lumotida SL/TP tartibi aniq (VP:54); soniya aniqligidagi daraja B da (soniya ichida vaqt noma'lum) faqat konservativ "SL birinchi" (DAP:19; VP:160).
- `INFERENCE` Manbalardagi bar-darajasidagi tie qoidalari (Troika: TP oldin, PA:506; NR: ochilishga yaqini, NR:405-413) tick-darajali tartib bilan **almashtiriladi**.
- `FACT` SOURCE_GAP/INSTRUMENT_GAP ichida order ham, fill ham yo'q; pozitsiya saqlanadi; teshikdan keyingi birinchi tick — yangi bozor holati (VP:159; DAP:46-47). >24 soatlik teshiklar: 7 `DEGRADED` instrument-oy, metrikalar ular bilan va ularsiz (DAP:48-54).
- `FACT` Filtr siyosatlari P0–P3 har bir strategiya × instrument uchun bir xil parametrda sinaladi (VP:163-174): P1 — `jump_outlier`/`holiday_window` tick'larida yangi order yo'q; P2 — `spread_outlier` (>8× sessiya mediani) tick'ida fill rad; P3 — dublikatsiz ko'rinish + SOURCE_GAP atrofida 1 soat buferda order yo'q. Strategiya mantig'i filtrga bog'liq emas; filtr — backtest konfiguratsiyasi.
- `QAROR SS-09 (D-028)` Flag'langan tick'lar (`jump_outlier`, `holiday_window`, `spread_outlier`) bar `H/L` ga kiradimi (Donchian, ATR, NR diapazoni, ADR shu `H/L` dan hisoblanadi). Siyosat faqat order/fill'ni cheklaydi, bar qurishni aytmaydi. Qaror: P0–P2 da kiradi (xom ma'lumot o'zgarmaydi), P3 da faqat dublikatlar chiqariladi; flag'langan tick o'rnatgan ekstremum bilan signal chiqqan savdolar hisobotda alohida ko'rsatiladi. Ko'rib chiqilgan variant: kirmaydi.

### 0.4 Pozitsiya hajmi va xarajat
- `FACT` Risk: Max Equity DD ≤ 20% **"1% risk/savdo"** da (VP:120; DEC D-008). Hajm formulasi (umumiy):
  `lots = floor_to_lot_step( risk_frac × equity / ( |fill − SL| × price_unit_value_per_lot ) )`, `price_unit_value_per_lot = contract_size × (kotirovka→hisob valyutasi kursi)`. Uch instrument (EURUSD, GBPUSD, XAUUSD) kotirovkasi USD (kurs = 1, `INFERENCE`: simvol nomlaridan).
- `QAROR SS-04 (D-028)` `risk_frac` = 1% (VP:120); formuladagi `equity` bazasi — ochilish paytidagi **realizatsiya qilingan balans** (aralash pozitsiya yo'qligi uchun mark-to-market equity bilan farqi minimal; ko'rib chiqilgan variant: equity). **Boshlang'ich kapital: 10 000 USD (qabul qarori shu bo'yicha) va 1 000 USD (alohida "kichik hisob" jadvali).**
- `QAROR SS-05 (D-028)` Instrument spetsifikatsiyasi (`contract_size`, `tick_size`, `lot_min/lot_step/lot_max` — manbalarda yo'q, SR:43 faqat "contract size bilan" deydi, audit F-10): bitta versiyalangan spetsifikatsiya fayli ikkala dvigatel uchun; `lots < lot_min` bo'lsa savdo **o'tkazib yuboriladi** (yuqoriga yaxlitlanmaydi); `lots > lot_max` bo'lsa `lot_max`. `OCHIQ` (§7.3): fayl tarkibi (kontrakt hajmi, lot qadami, min lot, swap) — Exness shartlari tasdiqlanmagan.
- `FACT` Xarajat: spread — tick'dagi haqiqiy bid/ask; komissiya lot boshiga; slippage; swap; bazaviy va "pessimistik" (spread×1.5, slippage×3, komissiya×1) hisobot (VP:47-58).
- `QAROR SS-06 (D-028)` Ikki xarajat ssenariysi (yuqoridagi VP dagi "pessimistik" ta'rif o'rniga shu ikki ssenariy amal qiladi): **asosiy (base)** = haqiqiy spread + 0 komissiya + 0 slippage; **stress** = spread ×1.5 + 7 USD/lot (round-turn) + 1 pip slippage. Strategiya stress ssenariyda ham musbat bo'lishi shart. "spread×1.5" mexanikasi: spread kengayishi mid atrofida simmetrik (`ask' = mid + 1.5·(ask−bid)/2`). Swap qiymatlari §7 da berilmagan — broker spetsifikatsiyasidan (`OCHIQ`, §7.3, SS-05).
- `INFERENCE` (SR:22, SR:38 "bir pozitsiya") Bitta (strategiya, instrument) uchun bir vaqtda **bitta** pozitsiya, manba boshqacha demasa; pozitsiya ochiq paytida kelgan yangi signal e'tiborsiz qoladi (manba istisnolari strategiya bo'limlarida).
- `QAROR SS-10 (D-028)` SL/TP darajalari tick_size'ga yaxlitlanadi va butun-son (`*_i`) arifmetikada hisoblanadi: eng yaqin tick, ikkala dvigatelda bir xil funksiya. Ko'rib chiqilgan variant: SL entry'dan uzoqqa/TP yaqinga (pessimistik).

### 0.5 Indikator ta'riflari (bir marta)
- **TR**: `TR_t = max(H_t−L_t, |H_t−C_{t−1}|, |L_t−C_{t−1}|)`, `t ≥ 2` (NR:136-141 da shu formula, boshqa skriptda — `FACT`).
- **ATR(n)**: `INFERENCE` (BT:38 `ta.atr(14)` — Pine ichki funksiyasi; ta'rifi ish maydonida yo'q) — Wilder RMA: `ATR_{n+1} = mean(TR_2..TR_{n+1})`, `ATR_t = (ATR_{t−1}·(n−1) + TR_t)/n`. Turtle (TQ:43 "ATR davri 20") qo'llanma silliqlashni aytmaydi.
- `QAROR SS-08 (D-028)` ATR silliqlash: ikkala dvigatelda aniq o'zimiz yozgan **Wilder RMA** (ichki indikatorlar default'iga tayanilmaydi — pariteti tekshirilmagan, 6-bo'limga qarang); ko'rib chiqilgan variant: oddiy SMA(TR).
- **Donchian**: `DH_t(n) = max(H_{t−n..t−1})`, `DL_t(n) = min(L_{t−n..t−1})` — **joriy bar kirmaydi** (`FACT`: TUR:12,28 `upper[1]`, TUR:19,30 `sdown[1]`).
- **EMA(n)**: `α = 2/(n+1)`, `EMA_t = α·x_t + (1−α)·EMA_{t−1}`, `EMA_1 = x_1` (`FACT` NR:121-127, `ma_dyn`). BT ichki `ta.ema` ning urug'lash usuli ish maydonida yo'q — `INFERENCE`: SMA bilan urug'lanadi.
- **WMA(n)** (BT:26): `Σ_{i=0..n−1} (n−i)·x_{t−i} / (n(n+1)/2)` (`INFERENCE`: Pine ichki ta'rifi).
- **ADR (Troika)**: `ADR = SMA(D1 diapazoni, 8)`, D1 diapazoni = `H−L` (tugallangan kunlar; D1 chegarasi — SS-02) (`FACT (TRO:114)`); muqobil H1 usuli va aniq ta'rif Troika bo'limida (SS-15).
- **Warm-up** `QAROR SS-07 (D-028)`: indikator va tarix oynalari to'lguncha savdo yo'q; rekursiv indikatorlar (EMA/RMA) uchun urug' ta'siri `(1−α)^k` — `k=5·n` da ≈ `e^{-10}` (`INFERENCE`: arifmetika). Qaror: `warm_up = max(oyna uzunliklari, 5 × eng uzun rekursiv davr)`, hisoblash **daraja A ichida** (2017-04 dan boshlab savdosiz isitish; daraja B ma'lumoti isitishga ham aralashtirilmaydi — DAP:21 qoidasiga mos). Strategiyalar bo'yicha: Turtle ≥100 bar (ATR20), Troika ≥8 tugallangan D1 + 4 H1, BT ≥~500 bar (EMA99), NR ≥~1000 bar (EMA200).

### 0.6 Bir tick ichidagi hodisa tartibi (ikkala dvigatel uchun majburiy)
- `QAROR SS-11 (D-028)` Tick `k` kelganda: (1) bar chegarasi o'tgan bo'lsa bar `t` yopiladi va `on_bar_close(t)` hisoblanadi (order so'rovlari shakllanadi) → (2) ochiq pozitsiyalarning himoya darajalari (SL/TP/BE) shu tick bilan tekshiriladi → (3) strategiya chiqishlari, so'ng kirishlar shu tick narxida bajariladi → (4) virtual stop-orderlar (NR) tekshiriladi. Bir tickda chiqish va qarama-qarshi kirish bo'lsa avval chiqish. Qaror: shu tartib (manbalarda yo'q; ko'rib chiqilgan variant: boshqa tartib).

---

## 1. Strategiya 0 — Turtle / Donchian 20/10 (kontrol)

### 1.1 Manba
- `FACT` Signal mantig'i: TUR:12, 16-19, 28-31 (kirish `upper[1]`/`lower[1]`, chiqish `sdown[1]`/`sup[1]`); skript `study()` — indikator, order/fill yo'q (TUR:4). PA:290-302 (F8d) shu skriptni tavsiflaydi.
- `FACT` Qo'shimcha qoidalar faqat **EA qo'llanmasida**: System 1 = 20/10, skip rule, ATR bilan SL 2×ATR, risk 1–2% (TQ:20-32); EA kirishlari: risk 2.0%, ATR davri 20, pyramiding 0.5×ATR, martingale (TQ:42-51). Qo'llanma kompilyatsiya qilingan `.ex5` ni tasvirlaydi; uning haqiqiy xatti-harakati tekshirilmagan (ishga tushirilmagan, D-018).
- `FACT` D-007: Turtle/Donchian 20/10 — kontrol (DEC:51-53); SR:22: risk sinfi A, parametrlar 2.
- `FACT` Litsenziya sarlavhasi: TUR — `@kivancozbilgic`, litsenziya matni ko'rsatilmagan (PA:291); TQ — "Takrorlanmas Robotlar" jamoasi.

### 1.2 Instrument va timeframe
- `INFERENCE` (D-012, VP:36) Instrumentlar: XAUUSD, EURUSD, GBPUSD (dataset shu uch instrumentni qamraydi).
- `FACT` Asl Turtle kunlik (D1), H1/H4 da ham ishlashi mumkin (TQ:64). `QAROR SS-14 (D-028)` Timeframe: **D1 va H4 — ikki alohida trial** (ko'rib chiqilgan: D1 · H4 · H1; H1 tanlanmagan). Eslatma: D1 da savdolar soni D-014 minimumiga (IS ≥200, OOS ≥100) yetmasligi mumkin — baholanmagan; shunda natija `INSUFFICIENT SAMPLE`.

### 1.3 Parametrlar
| Nomi | Default | Tag |
|---|---|---|
| `entry_len` | 20 | FACT TUR:5; TQ:21 |
| `exit_len` | 10 | FACT TUR:6; TQ:22 |
| `signal_form` | V1: `close`-asosli | QAROR SS-12 (manba `high/low` ishlatadi, TUR:28-31) |
| `tf` | D1 va H4 (ikki trial) | QAROR SS-14 |
| `atr_len` | 20 | FACT TQ:43 (qattiq SL — QAROR SS-13) |
| `sl_atr_mult` | 2 | FACT TQ:31; QAROR SS-13 |
| `skip_rule` | o'chiq | QAROR SS-13 (TQ:23) |
| `pyramiding` | o'chiq | QAROR SS-13 (TQ:46) |
| `martingale` | **chiqarilgan** | INFERENCE: martingale — C sinf (SR:33), Turtle esa A sinf (SR:22) |
| `risk_frac` | 1% | FACT VP:120 (TQ default 2% — ishlatilmaydi) |

### 1.4 Indikatorlar
- `DH_t(20)`, `DL_t(20)` (kirish), `DH_t(10)`, `DL_t(10)` (chiqish) — 0.5 dagi Donchian ta'rifi, **joriy bar kirmaydi** (`FACT` TUR:28-31). `ATR_t(20)` (0.5, SS-08).
- `INFERENCE` TUR:12 `highest(length)` manba argumentisiz — Pine v4 da standart `high`; skriptdagi `up=highest(high,length)` (TUR:16) bilan mos.

### 1.5 Entry
`QAROR SS-12 (D-028)`: amalda **V1**; V2 va V3 — ko'rib chiqilgan variantlar (tanlanmagan). Hammasi `t` yopilganda baholanadi, order `t+1` birinchi tick'ida, aks holda ko'rsatilmagan:
- **V1 (amalda, SS-12):** `long_sig = C_t > DH_t(20)`; `short_sig = C_t < DL_t(20)` (qat'iy tengsizlik). `INFERENCE`: bar-yopilish ijrosi uchun moslashtirish; manbada `high`-asosli.
- **V2 (ko'rib chiqilgan, tanlanmagan):** `long_sig = H_t >= DH_t(20)`, `short_sig = L_t <= DL_t(20)` (manbaga yaqin, lekin keyingi bar ochilishida kirish — daraja narxida emas).
- **V3 (manbaga eng yaqin; ko'rib chiqilgan, tanlanmagan):** `t+1` davomida virtual buy-stop `ask >= DH_t(20)`, sell-stop `bid <= DL_t(20)` (tick darajasida, SS-32 dagi kabi); gap'da fill — shu tick narxida (0.2).
- `FACT` TUR:43,46: indikator yangi long signalini faqat oxirgi long chiqishdan keyin ko'rsatadi (`barssince` himoyasi). `INFERENCE`: bitta-pozitsiya qoidasi buni o'z ichiga oladi; qo'shimcha qoida kerak emas.

### 1.6 Exit
- `FACT` Long chiqish: `low <= sdown[1]` (10 barlik minimum); short chiqish: `high >= sup[1]` (TUR:30-31, TQ:22). Alohida TP yo'q (PA:292).
- Chiqish kirish bilan bir xil variantda — amalda **V1** (SS-12): `C_t < DL_t(10)` (long), `C_t > DH_t(10)` (short). Ko'rib chiqilgan (tanlanmagan) variantlar: **V2** `L_t <= DL_t(10)` / `H_t >= DH_t(10)`; **V3** virtual stop `bid <= DL_t(10)` / `ask >= DH_t(10)` (har yangi yopilgan barda daraja yangilanadi). Chiqish `t+1` birinchi tick'ida: long — bid, short — ask.
- `INFERENCE` `DL(10) ≥ DL(20)` bo'lgani uchun qarama-qarshi kirish signali chiqish signalini ham beradi — bir tickda avval chiqish, so'ng teskari kirish (0.6, SS-11).

### 1.7 SL
- `FACT` TQ:30-31: SL = kirish narxidan 2×ATR. `QAROR SS-13 (D-028)` Kontrolda qattiq SL bor: (a) `SL = fill ∓ 2·ATR_t(20)`, `ATR` signal paytida muzlatiladi (`INFERENCE`: PA:259 bilan mos) — risk-asosli hajm formulasi masofa talab qiladi; qolgan qo'llanma elementlari (skip rule, pyramiding, martingale) birinchi to'lqinda **o'chiq**. Ko'rib chiqilgan variantlar: (b) qattiq SL yo'q, hajm uchun masofa `|fill − DL(10)|` (chiqish kanali) · (c) ikkalasi alohida. Manba Pine'ida SL yo'q (TUR).

### 1.8 TP
- `FACT` Alohida TP yo'q; chiqish — 10 barlik qarama-qarshi kanal (PA:292, TUR:30-31).

### 1.9 Position sizing
- 0.4 formulasi; SS-13 (a) da `|fill − SL| = 2·ATR_t(20)` (+ spread, chunki fill ask/bid'da, SL dan hisoblanadi). `FACT` TQ:44: asl EA ham avto-lotni risk% va ATR masofasidan hisoblaydi.

### 1.10 No-trade conditions
- `FACT` Manbada sessiya, spread yoki yangilik filtri yo'q (TUR; TQ:53-55 vaqt filtri ixtiyoriy, default ko'rsatilmagan). Birinchi to'lqinda qo'shilmaydi.
- `FACT` Umumiy: 0.3 (teshiklar, P0–P3, DEGRADED oylar), 0.5 (warm-up). `FACT` Daraja B — faqat stress-jadval; soniya ichida SL/TP tartibi — SL-birinchi (DAP:19). Turtle D1 da soniya-ichi sezgirlik minimal (`INFERENCE`).
- `INFERENCE` Hafta oxiri/bayram yopilishidan keyingi ochilish gap'i qoida bo'yicha qabul qilinadi (DAP:43); D1 da bu muhim (SL gap narxida).

### 1.11 Pseudocode (V1, event-driven)
```
state: pos = FLAT ; req = NONE
on_bar_close(t):                           # first tick of bar t+1 triggers this
  if warm_up_incomplete(t): return
  DHe=max(H[t-20..t-1]); DLe=min(L[t-20..t-1])
  DHx=max(H[t-10..t-1]); DLx=min(L[t-10..t-1]); A=ATR20(t)
  req = NONE
  if pos==LONG  and C[t] < DLx: req.close = TRUE
  if pos==SHORT and C[t] > DHx: req.close = TRUE
  if C[t] > DHe: req.open = (LONG , A)
  if C[t] < DLe: req.open = (SHORT, A)      # mutually exclusive with the line above
on_tick(k):                                  # order: see 0.6
  protective: if pos==LONG  and k.bid <= SL: exit_at(k.bid)
              if pos==SHORT and k.ask >= SL: exit_at(k.ask)
  if new_bar_started(k): on_bar_close(prev_bar)
  if req.close: exit_at(k.bid if LONG else k.ask)
  if req.open and pos==FLAT and not in_gap(k) and policy_allows(k):
      side,A = req.open
      fill = k.ask if side==LONG else k.bid
      SL   = fill - 2*A if side==LONG else fill + 2*A      # SS-13(a)
      lots = size(risk_frac, equity, |fill-SL|)
      if lots >= lot_min: open(side, lots, fill, SL)
  req = NONE
```

### 1.12 Look-ahead xavfi
- `FACT` Kanal joriy barni o'z ichiga olmaydi (TUR:28-31 `[1]`). Xavf: implementatsiyada `max(H[t-19..t])` (joriy bar bilan) yozilsa — signal bar ichidagi narx bilan o'zini tasdiqlaydi.
- `INFERENCE` V2/V3 da `H_t/L_t` yopilgan barda ma'lum; V3 da faqat `t+1` tick'lari ishlatiladi.

### 1.13 Repaint ehtimoli
- `FACT` Asl indikator `high/low` ni yopilmagan barda baholaydi, `barstate.isconfirmed` yo'q → bar davomida belgi paydo bo'lib yo'qolishi mumkin (PA:300, "POSSIBLE"). Bu spetsifikatsiya: V1/V2 — faqat yopilgan bar; V3 — tick-darajali, lekin daraja `t` yopilgandan keyin qat'iy (qayta hisoblanmaydi).

### 1.14 Noaniq qoidalar
Hammasi hal qilingan — §7 (SS-02, SS-04, SS-05, SS-08, SS-12, SS-13, SS-14). `OCHIQ` (§7.3): instrument spetsifikatsiyasi fayli tarkibi (SS-05).

### 1.15 Engine-parity nuqtalari
- D1 bar chegarasi (qaror: New York 17:00, AQSh DST bilan, SS-02; H4 UTC'da; broker kuni bilan farq xavfi) va bar vaqt tamg'asi: MT5 — ochilish vaqti; Nautilus bar tamg'asi odatda yopilish vaqti bo'lishi mumkin (`UNVERIFIED`, v1.231 sozlamasi tekshirilishi kerak).
- ATR: MT5 ichki `iATR` — `INFERENCE`/tekshirilmagan: oddiy o'rtacha; Nautilus ATR'ning default silliqlashi ham tekshirilmagan → ikkala tomonda o'zimiz yozgan Wilder RMA (SS-08).
- Bar yopilish hodisasi va keyingi barning birinchi tick'i tartibi: Nautilus vaqt-asosli aggregator bar'ni taymer bilan yopishi mumkin (`UNVERIFIED`); MT5 — yangi bar birinchi tick'ida. 0.6 tartibi qat'iy bajarilishi va golden test bilan tekshirilishi kerak.
- Teskari pozitsiya (bir tickda chiqish + kirish): netting va hedging hisoblarda turlicha ko'rinadi — bitta hisob turi tanlanadi (`UNVERIFIED`).
- Hafta oxiri gap'ida SL: MT5 server SL'i gap narxida to'laydi; Nautilus fill modeli tick narxidan to'lashi kerak (VP:52) — golden test.

---

## 2. Strategiya 1 — Troika (3 ketma-ket H1 sham, ADR asosida TP/SL)

### 2.1 Manba
- `FACT (TRO)` Asl `troika_strategy.pine` (743 satr, `indicator()`, Pine v5) **topildi va §7.1 jadvali bo'yicha solishtirildi** (yo'li — yuqoridagi TRO qisqartmasi); PDF qo'llanma (#6390-#6391) **o'qilmadi** (`OCHIQ`, §7.3; PDF matni PA:634 da UNKNOWN). §7.1 jadvali qamramagan qoidalar `FACT (ikkilamchi: PA:492-508)` belgisini saqlaydi. `FACT` SCAN:415-421 faqat satr parchalari: D1 ADR (114), H1 o'rtacha (120), `strategyTf` dan `[close/open/high/low][1..4]` (143-146, `lookahead_off`), `sl = 0.0` boshlang'ich (255).
- `FACT` SR:23: testability 5, parametrlar 12, look-ahead NONE, risk sinfi A.
- `QAROR SS-20 (D-028)` — yopildi: Troika qoidalari asl fayl bilan solishtirildi (§7.1; solishtirish backtestdan oldin bajarildi). PDF qo'llanma o'qilmagan — `OCHIQ` (§7.3).

### 2.2 Instrument va timeframe
- `FACT (ikkilamchi: PA:494,497)` Strategiya TF — **H1** (default); pip: forex 0.0001, JPY 0.01 (avto). `FACT (TRO:88)` Oltin pip = 0.10. `INFERENCE` Instrumentlar: EURUSD, GBPUSD, XAUUSD (JPY dataset'da yo'q).

### 2.3 Parametrlar
Manbadan tiklanganlar (PA:494-496); qolganlari nomi/qiymati UNKNOWN (12 ta deyilgan, PA:71 — to'liq ro'yxat ko'rilmagan).
| Nomi | Default | Tag |
|---|---|---|
| `strategy_tf` | H1 | FACT (ikkilamchi: PA:494) |
| `n_candles` | 3 | FACT (TRO:184-186) |
| `require_4th_not_same` | true | FACT (TRO:184-186, `onlyFirstTroika`, "1-uchlik") |
| `adr_lookback_days` | 8 | FACT (TRO:114) |
| `adr_source` | ikkala usul trial sifatida: (a) D1 `SMA(H−L, 8)` (D−1…D−8, NY 17:00 chegarasi); (b) oxirgi 192 H1 sham o'rtacha diapazoni × 24 | FACT (TRO:114; TRO:120-122); QAROR SS-15 |
| `step` | `ADR/3` | FACT (TRO:129-132) |
| `TP1/TP2/TP3` | `ADR / 2·ADR / 3·ADR` | FACT (TRO:129-132) |
| `exit_tp` | TP1 (1×ADR) va TP3 (3×ADR) — ikki alohida trial | FACT (TRO:30, asl default TP3, tanlov TP1/TP2/TP3); QAROR SS-19 |
| `sl_mode` | oxirgi 3 sham extremumi ∓ 2 pip (FX 0.0002, XAUUSD 0.20) | FACT (TRO:254-265); muqobillar `step`/`ADR` masofa; QAROR SS-16 |
| `breakeven` | yoqiq: `step1` (ADR/3) ga yetsa `SL = fill narxi` | FACT (TRO:311-315, 377-378); QAROR SS-19 |
| `single_signal` | yoqiq; teskari signal bilan almashtirish — o'chiq | FACT (TRO:29, 31, 436-437) |
| `risk_frac` | 1% | FACT VP:120 |

### 2.4 Indikatorlar
- `QAROR SS-15 (D-028)` ADR uchun **ikkala usul alohida trial**: (a) `ADR_{t+1}` = `mean(H−L)` oxirgi **8 tugallangan** D1 bar, `D−1…D−8` (bar `t+1` kunidan oldingi kunlar; D1 chegarasi New York 17:00, SS-02), bid-asosli; (b) oxirgi 192 tugallangan H1 shamning o'rtacha `H−L` diapazoni × 24. `FACT (TRO:114; TRO:120-122)`: manbada D1 `sma(high[1]−low[1], 8)`, `lookahead_off`; muqobil H1 `sma(high[1]−low[1], 192)` × 24. Pine tarixiy/realtime farqi (D1 `[1]` siljishi + `lookahead_off` tarixda bir kun qo'shimcha kechikish berishi mumkin — `INFERENCE`, tekshirilmagan).
- Sham rangi: `green(k) = C_k > O_k`; `red(k) = C_k < O_k`; `C=O` (doji) ikkalasi emas (`INFERENCE`: PA:494 "close>open").

### 2.5 Entry
- `FACT (TRO:184-186)` BUY: oxirgi 3 yopilgan H1 sham yashil va (default) 4-sham yashil emas; SELL — 3 qizil. `FACT (TRO:457, 521)` Kirish — yangi H1 bar ochilishida (biz fill'dan o'lchaymiz, SS-16). `FACT (TRO:29, 31, 436-437)` Faol bitim bo'lsa yangi signal e'tiborsiz.
- Bu hujjatda (indekslash `t` = oxirgi yopilgan bar; PA dagi `t` = bizning `t+1`):
  `BUY_sig(t) = green(t) ∧ green(t−1) ∧ green(t−2) ∧ ¬green(t−3) ∧ no_position`;
  `SELL_sig(t) = red(t) ∧ red(t−1) ∧ red(t−2) ∧ ¬red(t−3) ∧ no_position`.
- `QAROR SS-18 (D-028)` — yopildi: SELL uchun 4-sham qoidasi (`¬red(t−3)`) simmetrik — endi `FACT (TRO:186)`, qaror emas; doji na yashil, na qizil (`c > o` / `c < o`; §7 SS-18: asl fayl satr 171-179).
- `QAROR SS-17 (D-028)` Uzluksizlik: manba barlarni indeks bo'yicha sanaydi (hafta oxiri/kunlik tanaffus ustidan o'tishi mumkin). Qaror (c): rejali yopilish ustidan uchlik ruxsat; SOURCE_GAP/INSTRUMENT_GAP kesib o'tsa — signal yo'q. Ko'rib chiqilgan variantlar: (a) indeks bo'yicha (manba) · (b) `t−3…t+1` barlari vaqt bo'yicha uzluksiz.
- Fill: `t+1` birinchi tick'ida long — ask, short — bid (0.2).

### 2.6 Exit
- `FACT (ikkilamchi: PA:504)` Asl chiqish: TP3 yoki SL (asl default TP3: `FACT (TRO:30)`). Bar-ichi: `high >= step1` → SL=entry; `high >= TP3` → yopish; `low <= SL` → yopish. `QAROR SS-19 (D-028)`: chiqish **TP1 (1×ADR) va TP3 (3×ADR) — ikki alohida trial**; qisman yopish yo'q.
- `INFERENCE` Tick darajasi (long): `bid >= TP_chiqish` (TP1 yoki TP3, trialga qarab) → bid da yopish; `bid <= SL` → bid da yopish; short — ask bilan. Bir tickda ikkalasi bo'lishi mumkin emas (gap bundan mustasno: gap tick'i qaysi darajani kesib o'tsa, shu).
- `INFERENCE` Qisman yopish yo'q (TP2 faqat daraja; chiqish — trialga qarab TP1 yoki TP3).

### 2.7 SL
- `FACT (TRO:254-265)` Long: `SL = min(L_{t−2..t}) − 2·pip`; short: `SL = max(H_{t−2..t}) + 2·pip` (muqobillar: `Step` / `ADR` masofa). `FACT (TRO:311-315, 377-378)` Breakeven: bid (long)/ask (short) `entry_ref + step` ga yetsa `SL = entry`.
- `QAROR SS-16 (D-028)` Daraja asosi `entry_ref` = **haqiqiy fill** (ask/bid; masofalar fill'dan aniq, spread'ni TP/BE tomoniga qo'shmaydi); SL buferi 2 pip. Ko'rib chiqilgan variant: bar `t+1` ochilish narxi (Bid, manbaga mos). `INFERENCE`: `2 pip` = 0.0002 (EURUSD, GBPUSD) va 0.20 (XAUUSD, pip=0.10; `FACT (TRO:88)`).
- `QAROR SS-19 (D-028)` Breakeven: `SL = entry_fill` — fill narxi (long bid'da yopilganda spread kadar zarar); 1-qadam = ADR/3 ga yetganda. Ko'rib chiqilgan variant: `entry_fill ± spread`.

### 2.8 TP
- `FACT (TRO:129-132)` `TP1/TP2/TP3 = entry_ref ± 1/2/3·ADR` (`entry_ref` = haqiqiy fill, SS-16). `QAROR SS-19`: TP1 va TP3 — chiqish darajalari (ikki alohida trial); TP2 — faqat ma'lumot darajasi; qisman yopish yo'q, hajmga ta'sir qilmaydi.

### 2.9 Position sizing
- 0.4 formulasi, `|fill − SL|` — 3 sham extremumi + 2 pip (keng bo'lishi mumkin, PA:507). Manbada hajm yo'q (PA:497 "not specified").

### 2.10 No-trade conditions
- `FACT (ikkilamchi)` PA'da Troika uchun sessiya/spread filtri yo'q. `INFERENCE` Birinchi to'lqinda qo'shilmaydi.
- Umumiy 0.3/0.5; daraja B stress-jadvalda; SS-03 (eskirgan signal), SS-17 (uzluksizlik). Hafta oxiri ochilishi (Dushanba) — gap bilan bajariladi (DAP:43). ADR uchun kamida 8 tugallangan D1 bar (usul (b) da 192 H1 sham) bo'lmaguncha signal yo'q.

### 2.11 Pseudocode
```
state: pos=FLAT
on_bar_close(t):                          # H1 bar t closed; runs at first tick of t+1
  if pos != FLAT or warm_up_incomplete: return
  buy  = green(t) and green(t-1) and green(t-2) and not green(t-3)
  sell = red(t)   and red(t-1)   and red(t-2)   and not red(t-3)
  if not contiguity_ok(t-3..t+1): return          # SS-17
  adr  = mean( range(D1 bars d-8..d-1) ), d = NY-17:00 day of bar t+1   # SS-02, SS-15(a)
         # SS-15(b) trial: adr = mean( range(last 192 H1 bars) ) * 24
  if buy : req = (LONG , sl = min(L[t-2..t]) - 2*pip, adr)
  if sell: req = (SHORT, sl = max(H[t-2..t]) + 2*pip, adr)
on_tick(k):
  if pos==LONG:                                   # SHORT mirrored with ask
     if not be_done and k.bid >= ref + adr/3: SL = fill ; be_done = TRUE
     if k.bid <= SL:        exit_at(k.bid)
     elif k.bid >= ref+exit_mult*adr: exit_at(k.bid)    # exit_mult in {1,3}: two trials, SS-19
  if new_bar_started(k): on_bar_close(prev_bar)
  if req and pos==FLAT and not in_gap(k) and policy_allows(k):
     fill = k.ask (LONG) | k.bid (SHORT); ref = fill                 # SS-16
     lots = size(risk_frac, equity, |fill - req.sl|); if lots>=lot_min: open(...)
  req = NONE
```
(Himoya darajalari tekshiruvi 0.6 tartibida bar-yopilishidan oldin.)

### 2.12 Look-ahead xavfi
- `FACT (ikkilamchi: PA:506)` Asl: HTF faqat `[1..4]`, `lookahead_off`, ADR `[1]` dan → NONE. Xavf: ADR ga joriy (tugallanmagan) kun diapazoni aralashishi; `green/red` ni `t+1` barining ochilgan qismidan baholash; `min(L)` oynasiga `t+1` ni qo'shish.

### 2.13 Repaint ehtimoli
- `FACT (ikkilamchi: PA:23,506)` Fayl `indicator()`, kirish bar ochilishida; repaint — NONE. `INFERENCE` Pine'da `request.security` D1 ADR qiymati tarixda va realtimeda bir kunga farq qilishi mumkin; bu spetsifikatsiya D1 ni faqat tugallangan kunlardan hisoblaydi (SS-15).
- `FACT (TRO:304-357)` Asl bar-ichi tartibi BE → TP → SL; TP va SL bir barda bo'lsa TP birinchi ko'riladi (optimistik); bu spetsifikatsiya tick tartibini ishlatadi.

### 2.14 Noaniq qoidalar
Hammasi hal qilingan — §7 (SS-02, SS-03, SS-04, SS-05, SS-15, SS-16, SS-17, SS-18, SS-19, SS-20). `OCHIQ` (§7.3): instrument spetsifikatsiyasi fayli tarkibi (SS-05); Troika PDF qo'llanmasi o'qilmagan.

### 2.15 Engine-parity nuqtalari
- D1 ADR: MT5'da `iHigh/iLow(PERIOD_D1)` broker "server kuni" bilan, Nautilus'da UTC D1 bar agregatsiyasi — chegara farqi ADR'ni siljitadi. Qaror (SS-02): D1 chegarasi New York 17:00 (AQSh DST bilan) — ikkalasida D1 ni H1/tick'dan shu qoida bilan o'zimiz quramiz.
- Bar `t+1` birinchi tick'ida hisoblanish: MT5 yangi bar aniqlash (`iTime` o'zgarishi) va Nautilus bar hodisasi tartibi (0.6).
- Pip/buffer: 2 pip = tick_size ga yaxlitlash (SS-10); XAUUSD'da pip=0.10 (PA:497) va broker nuqta o'lchami farqi.
- BE: MT5'da SL o'zgartirish buyrug'i (`PositionModify`) kechikishi/`stops_level` minimal masofasi; Nautilus'da virtual — ikkalasi ham virtual (EA ichida kuzatuv) qilinishi kerak.
- Gap ustidan o'tgan 3 sham: SS-17 rejali yopilish ro'yxati ikkala dvigatelda bir xil kalendardan.

---

## 3. Strategiya 2 — Breakout Targets + ATR SL / 3 TP moduli

### 3.1 Manba
- `FACT` BT (293 satr, Pine v6, `indicator()`, MPL-2.0, `© AlgoAlpha`: BT:1-5) — signal va SL/TP formulalari; PA:319-332 (F8g); post #6114 (CH5:286-301): "konsolidatsiyani kuting, breakout'da signal, fake breakout bor, risk 1–2%, M5 tez / M15 balansli / H1 ishonchli".
- `FACT` BT'da pozitsiya boshqaruvi **yo'q**: `tp3_hit` faqat chizma (BT:231-248), TP/SL "hit" — alert (BT:270-293). Qisman yopish va breakeven BT'da yo'q. PA:256 dagi 50/30/20 `TXT.txt` dan (boshqa skript, topilmadi) — bu hujjatda `QAROR SS-23 (D-028)`: qisman yopish ishlatilmaydi.
- `FACT` "ATR SL/3TP moduli" (#5843, CH4:1291-1303) kodi korpusda yo'q (PA:27); modul — 6 analogdan umumlashma (PA:241-260, `INFERENCE`). Bu hujjatda modul = BT ning o'z SL/TP formulalari (BT:140-143, 188-191), generik modul emas.

### 3.2 Instrument va timeframe
- `INFERENCE` Instrumentlar: XAUUSD, EURUSD, GBPUSD. `FACT` Post: M5/M15/H1 (CH5:295-298). `QAROR SS-21 (D-028)` Timeframe: **H1 va M15 — ikki alohida trial** (har biri alohida ro'yxatdan o'tgan sinov); M5 birinchi to'lqinda yo'q (ko'rib chiqilgan: M5 · M15 · H1).

### 3.3 Parametrlar
| Nomi | Default | Tag |
|---|---|---|
| `len` (diapazon aniqlash davri) | 99 | FACT BT:7 |
| `len_` (pivot, ikki tomon) | `int(len/2)` = 49 | FACT BT:22-24 |
| `prevent_overlap` | true (`overlap=false`) | FACT BT:8 |
| `show_targets` | true | FACT BT:11 |
| `atr_period` | 14 | FACT BT:12 |
| `sl_mult` | 5 | FACT BT:13 |
| `tp_mult` (TP1/TP2/TP3) | 0.5 / 1.0 / 1.5 | FACT BT:14-16 |
| `tf` | H1 va M15 (ikki trial) | QAROR SS-21 |
| `exit_mode` | `TP1-only`, `TP2-only`, `TP3-only` (uch alohida variant) | QAROR SS-23 |
| `entry_ref`, SL ankori | fill (`R` = fill va SL orasidagi masofa); `SL = L_t/H_t ∓ 5·ATR` | QAROR SS-22 |
| `risk_frac` | 1% | FACT VP:120 |

### 3.4 Indikatorlar
- `body_t = |C_t − O_t|`; `v1_t = WMA(body, 99)`, `v2_t = EMA(body, 99)` (BT:26-27); `crossunder_t = v1_t < v2_t ∧ v1_{t−1} ≥ v2_{t−1}` (`INFERENCE`: Pine `ta.crossunder` ta'rifi).
- Pivot high bar `p`: `H_p` — `[p−49, p+49]` oynasida eng baland; bar `t = p+49` da tasdiqlanadi (BT:23-24, `INFERENCE` — Pine `pivothigh(49,49)` ta'rifi; look-ahead yo'q). Pivot low — simmetrik. Oxirgi tasdiqlangan pivotlar: `(piv_hi_idx, piv_hi_lvl)`, `(piv_lo_idx, piv_lo_lvl)` (BT:60-64).
- `ATR_t(14)` — 0.5, SS-08 (BT:38). `QAROR SS-24 (D-028)` Pivotda teng narxlar (tie) qoidasi — Pine ichki funksiyasi, ish maydonida yo'q: qat'iy `>` ikkala tomonda, aniq yozilgan.

### 3.5 Entry (quti qurish va breakout)
1. `FACT` Quti faqat `crossunder_t` bo'lganda va ikkala pivot mavjud bo'lganda qurilishi mumkin (BT:75). `INFERENCE`: `piv_*_idx` `na` bo'lsa `if pivh_index_0 > pivl_index_0` shartlari yolg'on bo'lib, quti hosil bo'lmaydi (BT:81).
2. `FACT` Yaqinroq pivot (indeksi kattaroq) quti boshini belgilaydi (BT:81-103):
   - high yaqin: `top = piv_hi_lvl`, `start = piv_hi_idx`, `bot = min(L_{start+1..t})` (`INFERENCE`: BT:87-92 sikli `min_val` ni joriy `H` dan boshlab `L[0..dist−1]` bilan kamaytiradi);
   - low yaqin: `bot = piv_lo_lvl`, `start = piv_lo_idx`, `top = max(H_{start+1..t})`.
3. `FACT` Quti yaratiladi, agar `bot ≤ C_t ≤ top` va (`overlap` yoki `start > wede`) (BT:106). Default `overlap=false` → `start > wede` shart.
4. `INFERENCE` (BT:68-71,226) `wede` — `var`; har barda quti bo'lsa, eng yangi qutining o'ng chegarasi (= `t−1`, chunki oldingi barda uzaytirilgan); quti yo'q bo'lsa avvalgi qiymati saqlanadi. Natija: bitta quti ochiq turganda yangi quti **qurilmaydi** (`start ≤ t−1 = wede`); quti breakout bilan yo'qolgach, `wede` = o'sha barning oldingi indeksi, ya'ni yangi quti boshi (`start`) breakout barida yoki undan keyin bo'lgan pivotdan bo'lishi kerak. Kod ishga tushirilmagan (`QAROR SS-24`: shu semantika kod o'qilishi bo'yicha aynan takrorlanadi, sintetik barlarda golden test bilan qotiriladi; ko'rib chiqilgan variant: soddalashtirish).
5. `FACT` Har yopilgan barda mavjud qutilar eskisidan yangisiga qarab tekshiriladi (BT:123): `C_t > top` → LONG signal, qutini o'chirish; `C_t < bot` → SHORT signal, qutini o'chirish; aks holda quti uzayadi (BT:128-229). Yangi quti shu barning o'zida yaratilgan bo'lsa, `C_t` uning ichida → shu barda breakout bo'lmaydi.
6. `INFERENCE` Default `overlap=false` da bir vaqtda ≤ 1 quti → bir barda ikki qarama-qarshi signal bo'lmaydi; `overlap=true` varianti birinchi to'lqinda **sinalmaydi**.
7. Order: signal `t` yopilganda; bajarilish `t+1` birinchi tick'ida (long ask, short bid). BT'da entry = `C_t` (BT:141, 156) — bu bajarib bo'lmaydi; `QAROR SS-22 (D-028)`: ankor — haqiqiy fill (3.7, 3.8).
8. Pozitsiya ochiq bo'lsa yangi breakout signali e'tiborsiz (quti baribir o'chadi) — `INFERENCE` (BT'da pozitsiya tushunchasi yo'q; 0.4 bitta-pozitsiya qoidasi).

### 3.6 Exit
- `FACT` BT'da chiqish qoidasi yo'q (3.1). `QAROR SS-23 (D-028)` Chiqish — (a): to'liq hajm bilan **uch alohida variant** — `TP1-only`, `TP2-only`, `TP3-only`; qisman yopish ham, BE ham yo'q (lot qadam yaxlitlashi va dvigatellar farqidan qochish); har variant global trial registry'da alohida sinov va DSR'ga hisoblanadi (VP:76). Ko'rib chiqilgan variantlar: (b) 3 bo'lakka bo'lingan hajm (`q1,q2,q3` noma'lum; PA:256 dagi 50/30/20 tasdiqlanmagan manbadan), TP1 dan keyin SL→BE ixtiyoriy · (c) hajm bo'laklari teng xavf.
- Chiqish triggerlari: long — `bid >= TP_i` yoki `bid <= SL`; short — `ask <= TP_i` yoki `ask >= SL` (0.2).

### 3.7 SL
- `FACT` Long: `SL = L_t − 5·ATR_t(14)`; short: `SL = H_t + 5·ATR_t(14)` (BT:140, 188; `L_t/H_t` — signal bari, entry emas). `FACT` PA:331: SL keng, TP1 = 0.5R → TP1-only uchun break-even yutuq ulushi ≈ 67% (`INFERENCE`: `1/(1+0.5)`, xarajatsiz).
- `QAROR SS-22 (D-028)` SL ankori: (a) BT aynan: `L_t/H_t ∓ 5·ATR` (asl). Ko'rib chiqilgan variant: (b) generik modul `fill ∓ k·ATR` (PA:254, `INFERENCE`). ATR signal paytida muzlatiladi (`INFERENCE`, PA:259).

### 3.8 TP
- `FACT` `TP_i = ref ± |ref − SL|·m_i` (BT:141-143, 189-191), `ref = C_t` manbada. `QAROR SS-22 (D-028)`: `ref` = haqiqiy fill (ko'rib chiqilgan variant `C_t` — bajarilmaydi); TP masofasi fill'dan, `R = |fill − SL|`.

### 3.9 Position sizing
- 0.4 formulasi, masofa `R = |fill − SL|` (5·ATR dan katta, `INFERENCE`: `SL` signal barining ekstremumidan ATR bo'yicha). BT'da hajm yo'q.

### 3.10 No-trade conditions
- `FACT` Manbada sessiya/spread/yangilik filtri yo'q (BT). Post "flat/konsolidatsiyani kuting" — qo'lda tavsiya, kod emas (CH5:292).
- Umumiy 0.3/0.5/SS-03; daraja B — stress; `INFERENCE`: pivot tasdig'i 49 bar, shuning uchun SOURCE_GAP atrofida quti oynasi teshikni kesib o'tishi mumkin — shu barlar bar ketma-ketligida bo'ladi (sintetik bar yo'q), quti `start` indeksi **bar indeksi**, vaqt emas; qaror kerak bo'lsa SS-17 ga o'xshash teshik qoidasi (birinchi to'lqinda: teshik kesib o'tgan quti bekor emas, faqat teshik hodisalari hisobotda).

### 3.11 Pseudocode
```
state: piv_hi=(idx,lvl) , piv_lo=(idx,lvl) , boxes=[] (newest first) , wede=0 , pos=FLAT
on_bar_close(t):
  update ATR14, v1=WMA(body,99), v2=EMA(body,99)
  if H[t-49] is pivot_high over [t-98..t]: piv_hi = (t-49, H[t-49])      # tie rule: SS-24
  if L[t-49] is pivot_low  over [t-98..t]: piv_lo = (t-49, L[t-49])
  if boxes nonempty: wede = boxes[0].right                              # value from previous bar
  if crossunder(v1,v2) and piv_hi and piv_lo:
     if piv_hi.idx > piv_lo.idx: top=piv_hi.lvl; start=piv_hi.idx; bot=min(L[start+1..t])
     else:                       bot=piv_lo.lvl; start=piv_lo.idx; top=max(H[start+1..t])
     if bot <= C[t] <= top and start > wede: boxes.push_front(Box(start,top,bot,right=t))
  sig = NONE
  for b in boxes from oldest to newest:
     if   C[t] > b.top: remove(b); sig=LONG
     elif C[t] < b.bot: remove(b); sig=SHORT
     else: b.right = t
  if sig and pos==FLAT and not warm_up_incomplete:
     req = (sig, sl = L[t]-5*ATR14 if LONG else H[t]+5*ATR14)           # SS-22
on_tick(k):  protective SL/TP_i per 3.6; if new_bar_started: on_bar_close(prev)
  if req and pos==FLAT and not in_gap(k) and policy_allows(k):
     fill = ask|bid ; R=|fill-req.sl| ; tp = fill ± m_i*R ; lots=size(..., R) ; open(...)
  req = NONE
```

### 3.12 Look-ahead xavfi
- `FACT` Pivot 49 bar kechikib tasdiqlanadi (PA:330, BT:23-24): pivotni `p` barida "ma'lum" deb ishlatish — look-ahead. `start` indeksi pivot bari (`t−49` va oldin), lekin u `t` dan oldin ishlatilmaydi. `top/bot` hisobiga `t` bari kiradi (yopilgan, ma'lum). `FACT` BT'da `request.security` yo'q.
- Xavf: quti `bot/top` ni `start..t` o'rniga `start..t+1` dan hisoblash; ATR ga `t+1` TR sini aralashtirish.

### 3.13 Repaint ehtimoli
- `FACT` BT'da `barstate.isconfirmed` yo'q; signal yopilmagan barda har tikda baholanadi (PA:330, "POSSIBLE") — realtime'da belgi paydo bo'lib yo'qolishi mumkin. Tarixiy barlarda bar yopilishida baholanadi. Bu spetsifikatsiya faqat yopilgan bar (`FACT`: VP:42) — qutilarning realtime holati modellanmaydi.
- `FACT` Pine'da entry = `C_t` (BT:156) — grafikdagi "kirish" bajarib bo'lmaydi; bu spetsifikatsiya `t+1` birinchi tick'ini ishlatadi.

### 3.14 Noaniq qoidalar
Hammasi hal qilingan — §7 (SS-02, SS-03, SS-04, SS-05, SS-07, SS-08, SS-21, SS-22, SS-23, SS-24). `OCHIQ` (§7.3): instrument spetsifikatsiyasi fayli tarkibi (SS-05).

### 3.15 Engine-parity nuqtalari
- Pivot/quti holat mashinasi — murakkab; ikkalasi ham bir xil `bar index` bilan (bo'sh bar yo'q), `wede` semantikasi golden test bilan.
- WMA/EMA/ATR — ikkalasida o'zimiz yozgan; ichki indikatorlarning urug'lanishi farq qiladi (SS-07/08).
- Bir signalda 3 TP: qisman yopish MT5'da (hedging) bir nechta pozitsiya yoki `PositionClosePartial` + lot qadami yaxlitlashi, Nautilus'da (netting) bitta pozitsiyaning qisqarishi; SS-23(a) bu farqdan qochadi.
- TP/SL lot yaxlitlash: `lots` tick_size/lot_step; `stops_level` — MT5 SL juda yaqin bo'lsa rad etadi (5·ATR da kam).
- Bar tamg'asi va birinchi tick (0.6).

---

## 4. Strategiya 3 — NR2/NR20 + Inside Bar (Smart NR), to'g'rilangan t+1 variant

### 4.1 Manba
- `FACT` NR (467 satr, Pine v6, `indicator()`, sarlavha `© Zeiierman`, litsenziya matni ko'rsatilmagan: NR:1-3; PA:125); PA:123-146 (F3); post #5742/#5743 (CH4:982-996): "NR2/NR20 — eng tor diapazonli sham; Inside Bar; M15/M30/H1".
- `FACT` NR — indikator: "Exits" faqat belgi (NR:17,26 tooltip; NR:384-465).
- `FACT` D-007: **to'g'rilangan t+1 variant** sinaladi (DEC:51-53); asl (setup barida tetik) variant tahlil uchun alohida saqlanadi (PA:142).

### 4.2 Instrument va timeframe
- `FACT` Post: M15/M30/H1 (CH4:988). `INFERENCE` Instrumentlar: XAUUSD, EURUSD, GBPUSD. `QAROR SS-31 (D-028)` TF: **H1 va M15 — ikki alohida trial** (ko'rib chiqilgan: M15 · M30 · H1; M30 tanlanmagan).

### 4.3 Parametrlar
| Nomi | Default | Tag |
|---|---|---|
| `lookBack` (`L`) | 20 (qattiq kodlangan) | FACT NR:52 |
| `n` oralig'i | 2…20 | FACT NR:228 |
| `useInsideBar` | false | FACT NR:51; QAROR SS-28 |
| `useTrendFilter` | true | FACT NR:55 |
| `trendMaType`/`trendMaLen` | EMA / 200 (Static) | FACT NR:58-61 |
| `lbMode` | Static (ADX-adaptiv o'chiq) | FACT NR:67; ADX parametrlari (14, 10, 35, LB 20–120) birinchi to'lqinda ishlatilmaydi (NR:68-72) |
| `nrLen` | 2 — ishlatilmaydi | FACT NR:50 |
| `exitR` | 2.0 | FACT NR:80 |
| `useSL` / `useCondTP` / `useTimeExit` (`exitBars`) | true / true / false (50) | FACT NR:75-81 |
| `extendFwd` | 50 (chizma parametri, lekin overlap qoidasiga ta'sir qiladi; `overlap_block_bars` = 50) | FACT NR:88,343; QAROR SS-30 |
| `pending_expiry` | 20 bar va cheksiz (ikki trial); manbada cheksiz | FACT PA:144; QAROR SS-27 |
| `risk_frac` | 1% | FACT VP:120 |

### 4.4 Indikatorlar
- `r_{n,t} = max(H_{t−n+1..t}) − min(L_{t−n+1..t})` (joriy bar **kiradi**, NR:165-166).
- `NR(n,t) = r_{n,t} < min(r_{n,t−1..t−L})` (qat'iy; NR:169-173).
- `rk(n,t) = (1/L)·Σ_{k=t−L+1..t} 1[ r_{n,k−1} ≤ r_{n,k} ]` — kodning aynan o'qilishi (NR:176-180; Pine'da yig'indi ichidagi ifoda har barda o'z qiymati bilan baholanadi) — `INFERENCE`; funksiya faqat `NR(n)` rost bo'lganda chaqirilgani uchun Pine ichki tarix semantikasi farq qilishi mumkin (ishga tushirilmagan). `QAROR SS-25` (§7).
- `IB_t = H_t < H_{t−1} ∧ L_t > L_{t−1}` (NR:183).
- `EMA200_t`: `FACT` NR:121-127 (birinchi qiymat bilan urug'langan); filtr: `allowLong = C > EMA`, `allowShort = C < EMA` (NR:214-216).

### 4.5 Entry
1. **Setup tanlash (bar `t` yopilganda).** `C_t = { n ∈ [2,20] : NR(n,t) }`. Agar bo'sh emas: `n* = argmin_n rk(n,t)`, teng bo'lsa kichik `n` (NR:228-246). Bo'sh bo'lsa va `useInsideBar` bo'lsa va `IB_t`: `n*=1` (NR:248-251). `QAROR SS-25 (D-028)`: tanlash qoidasi — kod o'qilishi: `rk`, so'ng kichik `n`. Ko'rib chiqilgan variantlar: (b) faqat `min C_t` (kichik n) · (c) eng katta `n`. Eslatma: PA:126 tavsifi "rank eng kichigi" — aynan `rk` ma'nosi (joriy diapazonni o'tmish bilan solishtirish emas, kengayish tezligi) PA'da keltirilmagan.
2. `setupNow_t = (C_t ≠ ∅) ∨ (useInsideBar ∧ IB_t)`; `newSetup_t = setupNow_t ∧ ¬setupNow_{t−1}` (NR:255).
3. **Quti:** `Hi = max(H_{t−n*+1..t})`, `Lo = min(L_{t−n*+1..t})` (`n*=1` da `H_t,L_t`; NR:259-260). `pend = (Hi, Lo, left = t−n*+1)`. Yangi setup mavjud pending'ni **almashtiradi** (`FACT` NR:274-280). Setup ketma-ket barlarda davom etsa pending yangilanmaydi (`FACT` NR:255).
4. **Tetik (to'g'rilangan):** faqat `t+1` va undan keyingi barlarda (asl kod setup barining o'zida tekshiradi — NR:284). Long: `ask >= Hi` (virtual buy-stop), short: `bid <= Lo` (virtual sell-stop); fill — **birinchi shu shartni qanoatlantirgan tick** narxida (gap'da ask/bid; VP:52). Yo'nalish — birinchi tegilgan tomon (tick tartibi; asl bar-darajali qoida "ochilishga yaqin", NR:288-291, tick bilan almashtiriladi).
5. **Trend filtri:** `FACT` asl kod `allowLong/Short` ni tetik barining **yopilish** narxi bilan baholaydi (NR:215-216, 284) — stop-order uchun bu noma'lum. `QAROR SS-26 (D-028)`: filtr setup bari `t` yopilishida muzlatiladi: `allowLong = C_t > EMA_t` (PA:138 pseudokodiga mos); ko'rib chiqilgan variant: tetikdan oldingi oxirgi yopilgan bar bo'yicha. Filtr ruxsat bermagan tomon tetiklanmaydi; pending saqlanadi (`FACT` NR:284: `trigNow` yolg'on → `pend` tozalanmaydi).
6. `FACT` Tetikdan keyin pending tozalanadi (NR:375-380).
7. `QAROR SS-27 (D-028)` Pending muddati: manbada yo'q (PA:144). **Ikki variant — ikki alohida trial: 20 bar va cheksiz** (cheksiz — manba; 20 bar = `lookBack`, `INFERENCE`: manbadagi yagona kirish-gorizonti, o'ylab topilgan raqam emas; 50 — faqat o'chiq vaqt-chiqish). Ikkala variant ham sinov sifatida ro'yxatga olinadi.
8. `FACT` Overlap: yangi naqshning chap chegarasi oxirgi yozilgan naqshning `endBar` idan katta bo'lmasa (`newLeft <= last.endBar`) — naqsh yozilmaydi (savdo yo'q), pending baribir tozalanadi (NR:324-336, 375). `endBar` = tetik bari + `extendFwd` (NR:343, 368) — ya'ni chizma parametri (50) savdo tanlashga ta'sir qiladi (`INFERENCE`). `QAROR SS-30 (D-028)`: bitta pozitsiya qoidasi + manba overlap qoidasi `extendFwd=50` bilan (kamroq savdo — konservativ); parametri alohida nomlanadi (`overlap_block_bars = 50`). Ko'rib chiqilgan variant: faqat bitta pozitsiya qoidasi.

### 4.6 Exit
- `FACT` Asl: TP = `high >= tgt` (long, intrabar); SL = `close <= stop` (yopilish bo'yicha); ikkalasi bir barda — ochilishga yaqinrog'i (NR:395-413); vaqt chiqishi default o'chiq (NR:421-425); tekshiruv tetik barining o'zidan boshlanadi (NR:389).
- To'g'rilangan: chiqish faqat fill tick'idan **keyin**. Long TP: `bid >= tgt`; short TP: `ask <= tgt`. Tick tartibi qaror qiladi (0.3).
- `QAROR SS-29 (D-028)` SL turi — **ikki alohida trial**: (a) qattiq intrabar SL: long `bid <= stop`, short `ask >= stop` (hajm formulasi `|fill−SL|` ga tayanadi) · (b) manba kabi yopilish asosida: `C_t <= stop` (short: `C_t >= stop`), chiqish `t+1` birinchi tick'ida (zarar masofadan oshishi mumkin). **(b) variantda favqulodda (emergency) qattiq SL** (`QAROR SS-29 (D-029)`): qutining qarama-qarshi chegarasidan yana 1 quti balandligi narida, ya'ni kirish chegarasidan 2× quti (long: `Hi − 2·rng`, short: `Lo + 2·rng`; `rng` — 4.8), tick darajasida qattiq (long `bid <=`, short `ask >=`); pozitsiya hajmi shu masofadan hisoblanadi (4.9).

### 4.7 SL
- `FACT` `stop` = qarama-qarshi quti chegarasi: long — `Lo`, short — `Hi` (NR:365). Gap/slippage: fill narxi `Hi`/`Lo` dan yomonroq bo'lsa ham SL daraja qat'iy.

### 4.8 TP
- `FACT` `rng = max(Hi − Lo, mintick)`; long `entry = Hi`, `tgt = Hi + 2.0·rng`; short `entry = Lo`, `tgt = Lo − 2.0·rng` (NR:363-366). `INFERENCE` To'g'rilangan variantda `tgt` **daraja** `Hi/Lo` dan, haqiqiy fill dan emas (gap'da fill `Hi` dan yomon bo'lsa R kichrayadi). `QAROR SS-29 (D-028)`: TP quti darajasidan (`tgt` manbadagidek daraja asosida, ikkala SL variantida); `tgt` ni fill'dan hisoblash varianti ko'rib chiqilgan, tanlanmagan.

### 4.9 Position sizing
- 0.4 formulasi; masofa `|fill − Lo|` (long) / `|Hi − fill|` (short) — quti balandligi + fill'dagi sirpanish (SS-29(a), qattiq intrabar SL). SS-29(b) (yopilish asosidagi SL) variantida masofa — fill'dan favqulodda SL gacha: `|fill − (Hi − 2·rng)|` (long) / `|(Lo + 2·rng) − fill|` (short). Manbada hajm yo'q (PA:128).

### 4.10 No-trade conditions
- `FACT` Manbada sessiya/spread filtri yo'q (NR; PA:129). Birinchi to'lqinda qo'shilmaydi.
- Umumiy 0.3 (SOURCE_GAP ichida order/fill yo'q — pending virtual stop teshik ichida tetiklanmaydi; teshikdan keyingi birinchi tick gap bilan tetiklashi mumkin), P1–P3 (stop-order uchun `holiday_window` tick'larida yangi order yo'q: P1), 0.5 warm-up (EMA200 + `L+20`).
- `FACT` Daraja B: stop-order bar ichidagi SL/TP tartibi sezgir; soniya aniqligida faqat SL-birinchi (DAP:19) — B natijalari alohida jadvalda, qaror uchun emas.

### 4.11 Pseudocode (to'g'rilangan)
```
state: pend=None ; pos=FLAT ; last_trig_bar=-inf
on_bar_close(t):
  if warm_up_incomplete(t): return
  C = [n for n in 2..20 if r(n,t) < min(r(n,t-1..t-20))]
  setup = bool(C)  or (useIB and H[t]<H[t-1] and L[t]>L[t-1])
  if C:  n = argmin_n rk(n,t) (tie: smaller n)                      # SS-25
  elif setup: n = 1
  new = setup and not setup_prev ; setup_prev = setup
  if new:
     pend = Box(Hi=max(H[t-n+1..t]), Lo=min(L[t-n+1..t]), left=t-n+1, born=t)
     pend.allow_long  = (not useTrend) or C[t] > EMA200[t]          # SS-26
     pend.allow_short = (not useTrend) or C[t] < EMA200[t]
  if pend and bars_since(pend.born) > expiry: pend = None           # SS-27
on_tick(k):                           # order per 0.6
  protective: long: bid<=Lo -> exit ; bid>=tgt -> exit ; short mirrored with ask   # SS-29(a)
  # SS-29(b) trial: long exits at first tick of t+1 if C[t]<=Lo (short: C[t]>=Hi); emergency hard SL long bid<=Hi-2*rng / short ask>=Lo+2*rng
  if new_bar_started(k): on_bar_close(prev_bar)
  if pend and pos==FLAT and k.bar_index > pend.born and not in_gap(k) and policy_allows(k):
     long_hit  = pend.allow_long  and k.ask >= pend.Hi
     short_hit = pend.allow_short and k.bid <= pend.Lo
     if long_hit or short_hit:                                      # first tick decides
        if blocked_by_overlap(pend.left, last_trig_bar + 50): pend=None; return   # SS-30
        side = LONG if long_hit else SHORT ; fill = k.ask|k.bid
        rng = max(pend.Hi-pend.Lo, tick) ; sl = pend.Lo|pend.Hi
        tgt = pend.Hi+2*rng | pend.Lo-2*rng
        lots = size(risk_frac, equity, |fill-sl|) ; if lots>=lot_min:   # (b): distance to emergency SL, SS-29 open(...) ; last_trig_bar=k.bar_index
        pend = None
```

### 4.12 Look-ahead xavfi
- `FACT` Asl kodda: `pendHi/pendLo` joriy barni o'z ichiga oladi va shu barning `high >= pendHi` sharti tekshiriladi (NR:259-260, 284) — setup bari o'z `high`'iga "breakout" qiladi, kirish narxi = shu barning high'i (bar yopilgach ma'lum); `allowLong` — tetik barining yopilishi bilan (NR:215). Exit tekshiruvi tetik barining o'zidan (NR:389).
- Bu spetsifikatsiya: tetik `t+1` dan, filtr `t` yopilishida muzlatiladi (SS-26), chiqish fill'dan keyin. Xavf: ADX-adaptiv rejim o'chiq, shuning uchun adaptiv `lb` mavjud emas.

### 4.13 Repaint ehtimoli
- `FACT` Asl: NR aniqlash joriy (yopilmagan) bar diapazonidan foydalanadi → realtime'da setup paydo bo'lib yo'qolishi mumkin; `barstate.isconfirmed` yo'q (PA:143, NR grep). **CONFIRMED** hindsight (PA:143).
- Bu spetsifikatsiya: setup faqat yopilgan barda; tetik tick'da lekin daraja qat'iy (`Hi/Lo` `t` yopilishida fiksirlanadi); qayta hisoblash yo'q.

### 4.14 Noaniq qoidalar
Hammasi hal qilingan — §7 (SS-07, SS-25…SS-32). `QAROR SS-28 (D-028)`: Inside Bar o'chiq (manba default'i, NR:51); strategiya nomidagi "Inside Bar" qismi birinchi to'lqinda sinalmaydi. `OCHIQ` (§7.3): instrument spetsifikatsiyasi fayli tarkibi (SS-05).

### 4.15 Engine-parity nuqtalari
- Stop-order: MT5'da broker pending (BuyStop) — ask tomonidan trigger, `stops_level`/freeze, OCO yo'q, ikki tomonlama pending'dan biri ishlaganda ikkinchisini EA bekor qilishi kerak; Nautilus stop-market quote bilan. `QAROR SS-32 (D-028)`: ikkalasida ham **virtual** stop — EA ichida tick bilan kuzatuv (broker pending emas); fill = tetiklagan tick narxida market order.
- Bar tamg'asi, `t+1` birinchi tick tartibi (0.6); `k.bar_index > pend.born` sharti.
- `rk` va `NR` hisobi uchun 20 gacha oynali oynalar — float tengliklari (`≤`, `<`): butun-son (`*_i`) arifmetika bilan (SS-10).
- EMA200 urug'i (birinchi qiymat) va isitish (SS-07): Pine `ta.ema`/MT5 `iMA`/Nautilus EMA farqli urug'laydi — o'zimiz yozgan recurrens.
- Overlap qoidasi `extendFwd` ga bog'liq — bu chizma parametri emas, savdo parametri deb nomlanadi (`overlap_block_bars`).

---

## 5. Qarorlar tarixi (dastlabki takliflar; yakuniy qarorlar §7 da)

Quyidagi jadval — qoralamadagi ochiq bandlar (`DECISION-NEEDED`, tarixiy belgi) va ularning dastlabki takliflari; yakuniy qarorlar §7 jadvalida.

| ID | Strategiya | Savol | Variantlar | Taklif (konservativ) | Qaror |
|---|---|---|---|---|---|
| SS-01 | Umumiy | Barlar qaysi narxdan quriladi | Bid · Ask · Mid | Bid (MT5 konvensiyasi) | §7 |
| SS-02 | Umumiy | Bar/D1 chegarasi, bar tamg'asi | UTC 00:00 · NY 17:00 · broker kuni | UTC 00:00; tamg'a = ochilish | §7 |
| SS-03 | Umumiy | `t` yopilishi va `t+1` birinchi tick'i orasida teshik bo'lsa signal | har doim · faqat rejali yopilishda · chegara bilan | rejali yopilishda bajar, SOURCE_GAP/INSTRUMENT_GAP/HOLIDAY_CANDIDATE da bekor | §7 |
| SS-04 | Umumiy | Risk ulushi, equity bazasi, boshlang'ich kapital | balans · equity | 1% (VP:120), realized balans, kapital foydalanuvchidan | §7 |
| SS-05 | Umumiy | Instrument spetsifikatsiyasi, `lots<lot_min` | yuqoriga yaxlitla · o'tkazib yubor | yagona spetsifikatsiya fayli; `lot_min` dan kam bo'lsa savdo yo'q | §7 |
| SS-06 | Umumiy | Komissiya, slippage, swap qiymatlari; spread×1.5 mexanikasi | mid atrofida · faqat ask | mid atrofida simmetrik; qiymatlar spetsifikatsiyadan | §7 |
| SS-07 | Umumiy | Warm-up uzunligi, EMA/RMA urug'i, B davri isitishda | 5×davr · urug' SMA yoki birinchi qiymat | `max(oyna, 5×eng uzun rekursiv davr)`, daraja A ichida, birinchi qiymat urug'i | §7 |
| SS-08 | Umumiy | ATR silliqlash | Wilder RMA · SMA(TR) | o'zimiz yozgan Wilder RMA | §7 |
| SS-09 | Umumiy | Flag'langan tick'lar bar `H/L` ga kiradimi | kiradi · kirmaydi | P0–P2 kiradi, P3 faqat dublikatsiz; alohida hisobot | §7 |
| SS-10 | Umumiy | SL/TP yaxlitlash va arifmetika | eng yaqin tick · pessimistik | eng yaqin tick, butun-son `*_i`, bitta funksiya | §7 |
| SS-11 | Umumiy | Bir tick ichidagi hodisa tartibi | 0.6 tartibi · boshqa | 0.6 tartibi (himoya → chiqish → kirish → virtual stop) | §7 |
| SS-12 | Turtle | Signal shakli | V1 `C`-asosli · V2 `H/L`-asosli, keyingi bar · V3 intrabar stop | V1 | §7 |
| SS-13 | Turtle | Qattiq SL va qo'llanma qoidalari | 2×ATR20 SL · kanal-masofa · skip/pyramiding/martingale | 2×ATR20 SL; skip, pyramiding, martingale o'chiq | §7 |
| SS-14 | Turtle | Timeframe | D1 · H4 · H1 | D1 | §7 |
| SS-15 | Troika | ADR oynasi/manbasi | D1 SMA8 `D−1…D−8` · H1×24 | D1, 8 tugallangan kun, bid | §7 |
| SS-16 | Troika | Daraja asosi, pip/buffer | bar ochilishi (Bid) · haqiqiy fill | haqiqiy fill; 2 pip = 0.0002 / XAUUSD 0.20 | §7 |
| SS-17 | Troika | Ketma-ket shamlar uzluksizligi | indeks bo'yicha · vaqt bo'yicha · teshik qoidasi | rejali yopilish ruxsat, SOURCE_GAP/INSTRUMENT_GAP kesib o'tsa signal yo'q | §7 |
| SS-18 | Troika | SELL 4-sham qoidasi, doji | simmetrik · yo'q | simmetrik; doji "yashil/qizil emas" | §7 |
| SS-19 | Troika | BE narxi, TP1/TP2 roli | `entry` · `entry±spread`; TP1/TP2 faqat ma'lumot | `entry_fill`; TP1/TP2 ma'lumot | §7 |
| SS-20 | Troika | Asl Pine/PDF bilan solishtirilmagan | fayl bilan solishtirish · ikkilamchida qolish | backtestdan oldin asl fayl bilan solishtirish | §7 |
| SS-21 | Breakout Targets | Timeframe | M5 · M15 · H1 | H1 | §7 |
| SS-22 | Breakout Targets | Entry ankori, SL ankori | `C_t` · fill; `L_t∓5ATR` · `fill∓kATR` | fill; BT aynan `L_t/H_t ∓ 5·ATR` | §7 |
| SS-23 | Breakout Targets | Chiqish boshqaruvi | `TP_i`-only · qisman 50/30/20 · teng xavf bo'laklar; BE | `TP1/2/3-only` alohida variantlar, BE yo'q | §7 |
| SS-24 | Breakout Targets | Pivot tie qoidasi; `wede` semantikasi | Pine aniq · qat'iy `>`; aynan · soddalashtirish | qat'iy `>`; `wede` aynan, golden test | §7 |
| SS-25 | NR | Setup tanlash (rank) | `rk` kod o'qilishi · min `n` · max `n` | `rk` (kod o'qilishi), teng bo'lsa kichik `n` | §7 |
| SS-26 | NR | Trend filtri vaqti | `t` yopilishida muzlatish · tetikdan oldingi bar | `t` yopilishida muzlatish | §7 |
| SS-27 | NR | Pending muddati | cheksiz · 20 bar · boshqa | 20 bar (manbadagi `lookBack`), cheksiz ham trial | §7 |
| SS-28 | NR | Inside Bar | o'chiq · yoqiq · ikkalasi | o'chiq (manba default) | §7 |
| SS-29 | NR | SL turi, `tgt` asosi | intrabar qattiq SL · yopilish asosida; daraja · fill | intrabar qattiq SL; `tgt` daraja asosida | §7 |
| SS-30 | NR | Overlap qoidasi | bitta pozitsiya + `extendFwd=50` · faqat bitta pozitsiya | birinchisi (`overlap_block_bars=50`) | §7 |
| SS-31 | NR | Timeframe | M15 · M30 · H1 | H1 | §7 |
| SS-32 | NR | Stop-order amalga oshirish | virtual · broker pending | ikkalasida virtual (EA ichida tick kuzatuvi) | §7 |

---

## 6. Tekshirilmagan narsalar

1. Troika: `troika_strategy.pine` va PDF ish maydonida yo'q — barcha Troika qoidalari ikkilamchi (PA); 12 parametrning to'liq ro'yxati, SELL qoidasi, ADR oynasi, BE tafsiloti asl fayl bilan solishtirilmagan (SS-20). `TXT.txt` (50/30/20) topilmadi.
2. #5843 ("indicator ATR") kodi korpusda yo'q (PA:27); "modul" — analoglardan umumlashma.
3. Pine ichki funksiyalari ta'rifi (`ta.atr`=Wilder, `ta.ema` urug'i, `pivothigh` tie, `crossunder`, `wma`, `request.security` vaqt xatti-harakati, `highest(length)` default manbasi) — Pine hujjatidan, ish maydonida va ishga tushirilgan holda tekshirilmagan.
4. NR `rankTightness` ning Pine'dagi haqiqiy xatti-harakati (shartli chaqiruvda ichki tarix) va BT `wede` semantikasi — kod o'qilishidan; ishga tushirilmagan.
5. TQ — kompilyatsiya qilingan Turtle EA tavsifi; EA o'zi ishga tushirilmagan, qo'llanma xatti-harakatga mosligi noma'lum; ATR silliqlashi qo'llanmada yo'q.
6. MT5 `iATR` silliqlashi, Nautilus ATR/EMA default'lari, Nautilus bar tamg'asi va taymer/tick tartibi, v1.231 aniq sozlamalari, netting/hedging farqlari — tekshirilmagan (engine-parity bandlarida `UNVERIFIED`).
7. Exness instrument spetsifikatsiyasi (contract size, tick_size, lot qadami, komissiya, swap), XAUUSD kunlik tanaffus vaqtlari, D1 chegarasi — ish maydonida yo'q.
8. Dataset'dan faqat DAP/VP orqali olingan faktlar ishlatildi; `data/` papkasiga tegilmadi; ustun nomlari (`bid_i`, `ask_i`, `seq`) DAP/VP dan.
9. Hech bir qoida backtestda sinalmagan; savdolar soni (D-014 minimumi) baholanmagan.

---

## 7. Qabul qilingan qarorlar (D-028, 2026-11-15, foydalanuvchi)

Quyidagi jadval yakuniy. §0–§5 matnidagi "taklif" bilan farq qilsa, **shu jadval amal qiladi** (asosiy matn keyingi versiyada moslashtiriladi).

| ID | Qaror | Taklifdan farqi |
|---|---|---|
| SS-01 | Barlar Bid'dan quriladi | — |
| SS-02 | **D1 chegarasi Nyu-York 17:00** (AQSh DST bilan); H4 va undan kichik barlar UTC'da | ha (taklif UTC 00:00 edi) |
| SS-03 | Rejali yopilishdan keyin signal bajariladi; SOURCE_GAP / INSTRUMENT_GAP / HOLIDAY_CANDIDATE ustidan o'tsa bekor | — |
| SS-04 | Risk 1%, realizatsiya qilingan balansdan. **Kapital: 10 000 USD (qabul qarori shu bo'yicha) va 1 000 USD (alohida "kichik hisob" jadvali)** | aniqlashtirildi |
| SS-05 | Yagona instrument spetsifikatsiyasi fayli; hajm `lot_min` dan kichik bo'lsa savdo yo'q | — |
| SS-06 | **Ikki xarajat ssenariysi:** asosiy = haqiqiy spread + 0 komissiya + 0 slippage; stress = spread ×1.5 + 7 USD/lot (round-turn) + 1 pip slippage. Strategiya stress ssenariyda ham musbat bo'lishi shart. **Yangilandi: stress SS-06A va SS-06B ga ajratildi (§7.4, D-045)** | aniqlashtirildi |
| SS-07 | Warm-up `max(oyna, 5 × eng uzun rekursiv davr)`, daraja A ichida | — |
| SS-08 | ATR = o'zimiz yozgan Wilder RMA | — |
| SS-09 | P0–P2 da flag'li tick'lar bar H/L ga kiradi; P3 dublikatsiz | — |
| SS-10 | Eng yaqin tick'ka yaxlitlash, butun sonli arifmetika | — |
| SS-11 | Tick ichidagi tartib: himoya → chiqish → kirish → virtual stop (§0.6) | — |
| SS-12 | Turtle: **V1** — yopilish asosida, order keyingi barning birinchi tick'ida | — |
| SS-13 | Turtle: qattiq SL 2×ATR(20); skip rule, pyramiding, martingale **o'chiq** | — |
| SS-14 | Turtle: **D1 va H4** (ikki trial); D1 da namuna yetmasa `INSUFFICIENT SAMPLE` | ha (taklif faqat D1 edi) |
| SS-15 | Troika ADR: **ikkala usul trial** — (a) oxirgi 8 tugallangan D1 kun (D−1…D−8, NY 17:00 chegarasi); (b) oxirgi 192 H1 sham o'rtacha diapazoni × 24 | ha |
| SS-16 | Troika: darajalar haqiqiy fill narxidan; SL buferi 2 pip (FX 0.0002, XAUUSD 0.20) | — |
| SS-17 | Troika: rejali yopilish ustidan uchlik ruxsat; SOURCE_GAP / INSTRUMENT_GAP kesib o'tsa signal yo'q | — |
| SS-18 | Troika: SELL uchun 4-sham qoidasi simmetrik — **FACT** (asl fayl `troika_strategy.pine:184-186`), qaror emas; doji na bull, na bear (`c > o` / `c < o`, satr 171-179) | yopildi |
| SS-19 | Troika: BE = fill narxi (1-qadam = ADR/3 ga yetganda). **Chiqish: TP1 (1×ADR) va TP3 (3×ADR) ikki alohida trial**; qisman yopish yo'q | ha |
| SS-20 | Troika asl fayli topildi va solishtirildi (quyida §7.1) | yopildi |
| SS-21 | Breakout Targets: **H1 va M15** (ikki trial); M5 birinchi to'lqinda yo'q | ha |
| SS-22 | Breakout Targets: SL = signal bari `L/H ∓ 5×ATR(14)` (asl); TP masofasi fill'dan, `R = |fill − SL|` | — |
| SS-23 | Breakout Targets: TP1-only, TP2-only, TP3-only — uch alohida variant; qisman yopish va BE yo'q | — |
| SS-24 | Breakout Targets: pivot uchun qat'iy `>`; `wede` kod o'qilishi bo'yicha; ikkalasi sintetik barlarda golden test bilan qotiriladi | — |
| SS-25 | NR: setup tanlash `rk` (kod o'qilishi), teng bo'lsa kichik `n` | — |
| SS-26 | NR: trend filtri (EMA200) setup bari yopilishida muzlatiladi | — |
| SS-27 | NR pending muddati: **20 bar va cheksiz — ikki trial** | ha |
| SS-28 | NR: Inside Bar o'chiq (manba default'i). Strategiya nomidagi "Inside Bar" qismi birinchi to'lqinda sinalmaydi | — |
| SS-29 | NR SL: **bar ichidagi qattiq SL va yopilish asosidagi SL — ikki trial**; TP quti darajasidan. Yopilish asosidagi variantda **favqulodda SL = qutining qarama-qarshi chegarasidan yana 1 quti balandligi narida** (kirish chegarasidan 2× quti; tick darajasida qattiq); pozitsiya hajmi shu masofadan hisoblanadi (D-029) | ha |
| SS-30 | NR: bitta pozitsiya + `overlap_block_bars = 50` | — |
| SS-31 | NR: **H1 va M15** (ikki trial) | ha |
| SS-32 | NR: stop-order ikkala dvigatelda virtual (tick kuzatuvi) | — |

### 7.1 Troika asl fayli bilan solishtirish (SS-20)
Manba: `<USER_HOME>\Downloads\Telegram Desktop\ChatExport_2026-11-14 (3)\files\troika_strategy.pine` (743 satr, `indicator()`, Pine v5). O'qildi: 19-60, 86-124, 136-192, 254-265, 296-362, 430-463, 521-527. PDF qo'llanma o'qilmadi.

| Qoida | Asl fayl | Spetsifikatsiya | Holat |
|---|---|---|---|
| 3 ketma-ket sham, faqat 1-uchlik | satr 184-186 (`onlyFirstTroika`, default true) | §2.5 | mos (FACT) |
| SELL 4-sham simmetrik | satr 186 | §2.5 (INFERENCE edi) | mos — endi FACT |
| ADR = D1 `sma(high[1]-low[1], 8)`, `lookahead_off` | satr 114 | §2.4 | mos (FACT) |
| Muqobil: H1 `sma(high[1]-low[1], 192)` × 24 | satr 120-122 | §2.3 | mos (FACT) |
| Step = ADR/3; TP1/TP2/TP3 = 1/2/3 × ADR | satr 129-132 | §2.3 | mos (FACT) |
| Kirish = yangi bar ochilishi | satr 457, 521 | §2.5 | mos; biz fill'dan o'lchaymiz (SS-16) |
| SL = 3 sham ekstremumi ∓ bufer (2 pip default); muqobillar Step / ADR masofa | satr 254-265 | §2.7 | mos (FACT) |
| BE: Step 1 ga yetganda `slPrice := entryPrice` | satr 311-315, 377-378 | §2.7 | mos (FACT) |
| Chiqish maqsadi default TP3, tanlov TP1/TP2/TP3 | `singleModeExitTP` (satr 30) | §2.3 | mos (FACT) |
| Bitta signal rejimi default yoqiq, revers default o'chiq | satr 29, 31, 436-437 | §2.3 | mos (FACT) |
| Oltin pip = 0.10 | satr 88 | §2.2 | mos (FACT) |

**Asl skriptning biz takrorlamaydigan xususiyatlari (FACT):**
1. Kirish barining o'zida SL/TP tekshirilmaydi (`bar_index > signalBarIdx`, satr 304). Bizda fill'dan keyingi har tick tekshiriladi.
2. Bir bar ichida tartib: BE → TP → SL (satr 304-357); TP va SL bir barda bo'lsa TP birinchi ko'riladi (optimistik). Bizda tick tartibi hal qiladi.
3. BE shu barning o'zida surilib, shu barning `low` qiymati bilan SL sifatida tekshirilishi mumkin (bar ichidagi tartib noma'lum).

### 7.2 Sinovlar soni (ko'p-sinov tuzatishi uchun)
| Strategiya | Variantlar | Soni |
|---|---|---|
| Turtle | TF {D1, H4} | 2 |
| Troika | ADR {D1, H1×24} × chiqish {TP1, TP3} | 4 |
| Breakout Targets | TF {H1, M15} × chiqish {TP1, TP2, TP3} | 6 |
| NR | TF {H1, M15} × muddat {20, cheksiz} × SL {qattiq, yopilish} | 8 |
| **Jami** | | **20 variant × 3 instrument = 60 trial** |

Xarajat ssenariysi (2) va kapital (2) — tanlov trial'i emas, hisobot ko'rinishi. DSR/PBO hisobida trial soni kamida 60 deb olinadi; har bir qo'shimcha parametr o'zgarishi ro'yxatga qo'shiladi.

### 7.3 Hali ochiq
- ~~NR yopilish asosidagi SL uchun favqulodda SL~~ — hal qilindi (D-029): 2× quti.
- Instrument spetsifikatsiyasi fayli (kontrakt hajmi, lot qadami, min lot, swap) — Exness shartlari tasdiqlanmagan (SS-05).
- ~~`VALIDATION_PLAN.md` ni yangilash~~ — bajarildi (v2, D-029): IS 2017-04 … 2021-12, OOS 2022-01 … 2024-12, hold-out 2025-01 … 2026-10.
- Trial ro'yxati: `TRIAL_REGISTRY.json` (60 trial, append-only).
- Troika PDF qo'llanmasi o'qilmagan.
- §6 ning 1-bandi (Troika fayli ish maydonida topilmagani) eskirgan: fayl topildi va solishtirildi (§7.1). PDF hali o'qilmagan.

### 7.4 SS-06 ning ikki darajaga ajratilishi (D-045, 2026-11-15 — birorta backtestdan oldin)

Sabab: modellashtiriladigan hisob turi — Exness **Pro** (komissiya yo'q). "7 USD/lot" Pro hisobining haqiqiy xarajati emas. SS-06 bekor qilinmaydi, ikki darajaga ajratiladi.

| Ssenariy | Spread | Komissiya | Slippage | Vazifasi |
|---|---|---|---|---|
| Asosiy (base) | tick'dagi haqiqiy | 0 | 0 | ma'lumot uchun; qabul qarori unga tayanmaydi |
| **SS-06A — Pro-realistik stress** | tarixiy spread ×1.5 (mid atrofida simmetrik) | 0 | 1 pip | **asosiy qabul mezoni** |
| **SS-06B — qattiq sintetik stress** | tarixiy spread ×1.5 | 7 USD/lot round-turn | 1 pip | qo'shimcha chidamlilik mezoni |

Qabul mezonlari (oldindan belgilangan; natijalar ko'rilgandan keyin o'zgartirilmaydi):
1. **SS-06A:** strategiya `VALIDATION_PLAN.md` §7 dagi barcha talablardan (PF, Max DD, DSR, PBO, musbat Net Expectancy va boshqalar) shu ssenariyda o'tishi shart.
2. **SS-06B:** Net Expectancy musbat qolishi shart. Boshqa talablar bu ssenariyda qo'yilmaydi.
3. 7 USD hech qachon Pro hisobining komissiyasi sifatida ko'rsatilmaydi; hisobotda "sintetik qo'shimcha xarajat" deb yoziladi.

Aniqliklar:
- **7 USD/lot round-turn** pozitsiya hajmiga mutanosib va savdo uchun **bir marta** olinadi: 0.10 lot → 0.70 USD. Kirish va chiqishga alohida-alohida qo'shilmaydi. Qisman yopishda yopilgan hajmga mutanosib taqsimlanadi.
- **1 pip slippage** — *har bir bajarilishga* (kirish va har bir chiqish), zarar tomonga; to'liq savdo uchun jami 2 pip. Avvalgi matnda bu aytilmagan edi; shu ta'rif qat'iylashtirildi (konservativ variant). E'tiroz bo'lsa, faqat birinchi backtestgacha o'zgartiriladi.
- **Pip hajmi instrument spetsifikatsiyasidan:** EURUSD, GBPUSD — 0.0001 (10 point, 1 lot uchun 10 USD); XAUUSD — 0.01 (10 point, 1 lot uchun 1 USD). `EXNESS_BROKER_SPEC.json`.
- **Ochiq savol:** oltinda 1 pip (0.01 USD) median spreadning (0.11–0.17 USD) o'ndan biridan kam, forexda esa 1 pip spreaddan katta. Ya'ni bir xil "1 pip" oltin uchun ancha yumshoq stress. Oltin uchun slippage birligini qayta ko'rish (masalan spread ulushi sifatida) — foydalanuvchi qarori, birinchi backtestgacha.
- **Swap:** har bir ssenariy uch swap ko'rinishida beriladi — 0; joriy stavka o'zgarmas ("tarixiy emas" belgisi bilan); joriy stavka ×2. Ishora o'zgarsa `SWAP-SENSITIVE` (`COST_MODEL_SPEC.md` §4).
