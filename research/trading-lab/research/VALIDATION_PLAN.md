# Validatsiya rejasi (VALIDATION_PLAN)

**Sana:** 2026-11-15 (v2: D-029 yangilanishi) · **Asos qarorlar:** D-003 (Nautilus + MT5 Tester + VektoriX), D-019/D-020 (Exness tick dataset; D-004 Dukascopy — feed ishlamagani uchun almashtirildi), D-018 (host, cheklovlar bilan; D-005 VM o'rniga), D-006 (Nautilus 1.231), D-026 (ma'lumot qabul siyosati), D-028/D-029 (strategiya qarorlari, davrlar, trial registry).
**Prinsip:** strategiya xarajatlardan keyin, ko'rmagan ma'lumotda va ikki mustaqil dvigatelda musbat natija bermaguncha — "isbotlanmagan". Real kapital haqidagi qaror — faqat foydalanuvchida.

> Bu reja — **taklif**. Qabul mezonlaridagi raqamlar (§7) foydalanuvchi tasdig'idan o'tadi (ochiq qaror).

---

## 1. Arxitektura (kim nima qiladi)

```
Dukascopy bid/ask tick ──► data pipeline (VektoriX adapters/market_data) ──► Parquet katalog
                                                                   │
                         ┌─────────────────────────────────────────┘
                         ▼
         NautilusTrader 1.231 BacktestEngine (QuoteTick, fill/fee/slippage modellari)
                         │  strategiya kodi: VektoriX Strategy → yupqa Nautilus adapteri
                         ▼
         VektoriX validation layer: metrikalar · IS/OOS · walk-forward · Monte Carlo · DSR/PBO
                         │
                         ▼  (faqat finalistlar)
         MT5 Strategy Tester (VM ichida, broker real tick) — mustaqil kross-tekshiruv
                         │
                         ▼
         MT5 demo forward test (VM, D-005) ──► docs/claims.md (🧮 Repo-verified)
```

- VektoriX'ning eski `backtest/runner.py` va `scripts/bt*.py` natijalari **dalil sifatida qabul qilinmaydi** (audit F-01…F-29).
- Har bir strategiya bitta manbadan (VektoriX Strategy) — Nautilus va paper/live uchun bir xil mantiq (A-006 ni haqiqatan bajarish).

## 2. Ma'lumot talablari

| Element | Talab | Manba / izoh |
|---|---|---|
| Instrumentlar | XAUUSD, EURUSD, GBPUSD (+ strategiya talab qilsa US30) **+ har bir strategiyaning asl instrumentlari**: Pirate — CHFJPY, EURCHF, EURAUD, USDCHF, USDCAD; TopBottomEA — GBPCAD, EURSGD, GBPCHF, CHFSGD, GBPSGD (REVIEW RV-18). Asl instrumentda ham, umumiy to'plamda ham sinaladi — natija instrumentga moslashtirilgan (cherry-picked) emasligini tekshirish uchun | kanal kontentida XAUUSD ko'p uchraydi (aniq son usulga bog'liq — REVIEW RV-30) |
| Tick turi | **bid va ask** alohida; ms vaqt tamg'asi 2017-04 dan (daraja A), 2016-01…2017-03 soniya aniqligi (daraja B) | Exness mirror, `unverified_source` (D-019/D-020); HistData faqat solishtirish uchun |
| Davr | **2016-01 … 2026-10** (390 instrument-oy; 2015 SNB davri datasetda yo'q). Qabul qarori uchun faqat daraja A: 2017-04 … 2026-10 (2020 COVID, 2022 stavka sikli kiradi). Avvalgi talab "≥ 2015-01" bekor | **F0 da tekshiriladi (hozircha UNKNOWN, REVIEW RV-17):** har instrument uchun Dukascopy'da tick mavjud bo'lgan birinchi sana, bo'shliqlar, foydalanish shartlari, hajm (tick soni → disk byudjeti; C/D bo'sh joyi ≥ 15 GB qoidasi) |
| Vaqt zonasi | UTC saqlanadi; sessiya filtrlari uchun **DST'ni hisobga olgan** London/NY vaqti hisoblanadi | audit F-08: broker vaqti UTC deb olingan xato |
| Sifat tekshiruvi | bo'shliqlar (dam olish kunlaridan tashqari), dublikat tick, bid>ask, sakrashlar, nol spread; har oy uchun hisobot | data validator (VektoriX `data.py` — FIX) |
| Saqlash | Parquet, oy bo'yicha bo'lingan; xom fayl hash'i qayd etiladi | qayta tiklanuvchanlik |
| Bar yasash | faqat tick'dan, **yopilgan** bar; MTF'da yuqori TF bari faqat yopilgandan keyin ko'rinadi | audit F-01 (ICT look-ahead) |
| Taqqoslash | MT5 demo broker tarixi: spread taqsimoti, swap stavkalari, sessiya vaqtlari | D-004 |

## 3. Xarajat va ijro modeli (majburiy)

| Komponent | Model | Sezgirlik testi |
|---|---|---|
| Spread | tick'dagi haqiqiy bid/ask (konstanta emas) | spread × 1.5 va × 2 |
| Komissiya | lot boshiga (masalan ECN: $7/lot round-turn — broker bo'yicha aniqlanadi) | 0 / bazaviy / × 2 |
| Slippage | market va stop orderlar uchun: N tick yoki volatillikka proporsional; yangilik oynasida kattaroq | 0 / bazaviy / × 3 |
| Gap | SL/stop-order gap'da **gap narxida** to'lanadi (daraja narxida emas) | — | 
| Bar ichida SL va TP | tick ma'lumotida tartib aniq; bar rejimida — konservativ: avval SL | — |
| Swap | broker jadvali (long/short), chorshanba ×3 | swap = 0 vs real |
| Likvidlik | lot hajmi chegarasi; yangilik/rollover soatlarida (21:00–22:00 UTC) spread kengayishi | rollover'da savdo taqiqi bilan va taqiqsiz |
| Ijro kechikishi | signal → order: kamida 1 tick (yoki keyingi bar ochilishi) | 0 / 100ms / 1s |

Natija **har doim** ikki xarajat ssenariysida hisobot qilinadi: asosiy (haqiqiy spread + 0 komissiya + 0 slippage) va stress (spread ×1.5 + 7 USD/lot round-turn + 1 pip slippage) — SS-06 (D-028), §11. Avvalgi "pessimistik (spread×1.5, slippage×3, komissiya×1)" ta'rifi bekor qilingan (D-036 da moslashtirildi).

## 4. Test protokoli

1. **Spetsifikatsiya muzlatiladi** — `STRATEGY_RESEARCH.md`dagi qoidalar, parametrlar diapazoni, gipoteza (qaysi rejimda nima uchun ishlashi kerak) — testdan **oldin** git'ga commit qilinadi.
2. **Data bo'linishi (REVIEW RV-04 bo'yicha qayta ishlangan):**
   - **Rivojlantirish (IS) 2017-04 … 2021-12** (daraja A boshidan; D-029) — barcha tadqiqot, parametr tanlash va **walk-forward faqat shu davr ichida**. Daraja B (2016-01 … 2017-03) — faqat alohida stress-jadval, hech qanday tanlovda ishlatilmaydi.
   - **OOS 2022-01 … 2024-12** (o'zgarmagan) — bitta strategiya oilasi uchun **bir marta**, parametrlar muzlatilgandan keyin. OOS'dan keyin parametr o'zgartirilsa — strategiya OOS'ni "iste'mol qilgan" deb belgilanadi va faqat hold-out bilan baholanadi.
   - **Hold-out 2025-01 … 2026-10** (o'zgarmagan) — faqat finalistlar uchun, MT5 Tester bilan birga; hech qanday tanlovda ishlatilmaydi.
   - **OOS iste'mol jurnali:** har bir OOS ochilishi `trial_registry`ga yoziladi (sana, strategiya, parametr hash, natija) — keyinchalik "nechta strategiya bir xil OOS'ni ko'rdi" hisoblanadi.
3. **Walk-forward (WFA):** faqat IS (2017-04 … 2021-12) ichida — anchored va rolling (masalan 2 yil train / 6 oy test, 6 oyda siljish); WF efficiency = WF-test natijasi / mos train natijasi.
4. **Parametr barqarorligi:** optimal nuqta atrofidagi ±20% qo'shnilar ham musbat bo'lishi kerak ("plato", "cho'qqi" emas).
5. **Monte Carlo:**
   - savdolar tartibini aralashtirish (bootstrap, ≥ 10 000) → max DD va ruin taqsimoti;
   - savdolarni tasodifiy tashlab yuborish (5–10%) → ijro uzilishlariga chidamlilik;
   - xarajatlarni tasodifiy buzish (spread/slippage) → xarajat sezgirligi.
6. **Ko'p sinov / overfitting:**
   - **global** trial registry — `research/TRIAL_REGISTRY.json` (append-only, birinchi to'lqin: 60 trial oldindan ro'yxatdan o'tkazilgan, D-029): barcha strategiyalar × parametrlar × instrumentlar × vaqt oynalari bitta ro'yxatda (kanaldan 34 Pine + 15 MQL nomzod bor — har biri sinov hisoblanadi, rad etilganlari ham);
   - DSR'dagi trial soni N — **strategiyalararo jami** (faqat bitta strategiya ichidagi emas); N va trial'lar orasidagi korrelyatsiya hisobotda ko'rsatiladi;
   - **Deflated Sharpe Ratio** (Bailey & López de Prado) — trial soni bilan tuzatilgan;
   - **PBO** (Probability of Backtest Overfitting, CSCV usuli).
7. **Rejim tahlili:** natija trend/range, yuqori/past volatillik, sessiyalar bo'yicha alohida.
8. **Benchmarklar:** "hech narsa qilmaslik" (0), buy & hold (XAUUSD), oddiy SMA crossover, tasodifiy kirish + bir xil SL/TP/sizing (strategiya tasodifdan yaxshiroqmi?).
9. **MT5 kross-tekshiruv (finalistlar):** bir xil qoidalar MQL5'da yoziladi (yoki bir xil signal fayli), MT5 Tester "Every tick based on real ticks"; savdolar soni, kirish vaqtlari va natija taqqoslanadi.
10. **Paper / demo forward:** VM'da MT5 demo, ≥ 8 hafta va ≥ 100 savdo (qaysi biri kechroq bo'lsa); backtest kutilmasi bilan solishtiriladi.

## 5. Metrikalar (aniq ta'riflar)

| Metrika | Formula / ta'rif |
|---|---|
| Net Expectancy | xarajatlardan keyin savdo boshiga o'rtacha PnL (pul va R birligida) = P_w·AvgWin − P_l·AvgLoss (AvgWin/AvgLoss allaqachon xarajatli — ikki marta ayirilmaydi) |
| Profit Factor | Σ yutuq / |Σ zarar| (xarajatdan keyin) |
| Sharpe Ratio | kunlik equity daromadlari asosida, yillashtirilgan (√252), risk-free = 0; savdo darajasida emas |
| Sortino Ratio | xuddi shu, faqat salbiy kunlik daromadlar std'si |
| Max Equity DD | mark-to-market equity (ochiq pozitsiyalar bilan) bo'yicha eng katta pasayish, % va pul |
| Max Balance DD | faqat yopilgan savdolar balansi bo'yicha |
| Win Rate | yutuqli savdolar ulushi (nol natijalar alohida) |
| Avg Win / Avg Loss | xarajatdan keyin; nisbati ham |
| Risk of Ruin | Monte Carlo: equity belgilangan chegaraga (masalan −50%) tushish ehtimoli |
| Recovery Factor | Net profit / Max Equity DD |
| Qo'shimcha | savdolar soni, o'rtacha ushlab turish vaqti, eng uzun zararli seriya, oylik daromadlar taqsimoti, DSR, PBO, WF efficiency |

Har bir metrika **bitta** modulda hisoblanadi (VektoriX audit F-11: asosiy metrikalar yo'q; metrika kodi `scripts/bt*.py` bo'ylab takrorlangan), unit testlari ma'lum javobli sintetik ma'lumot bilan.

## 6. Dvigatelning o'zini validatsiya qilish (strategiyalardan oldin)

Nautilus + VektoriX qatlami quyidagilarni o'tmaguncha hech qanday strategiya natijasi qabul qilinmaydi:
- **Golden testlar:** qo'lda hisoblangan kichik ssenariylar (1 savdo BUY/SELL, spread, komissiya, gap SL, bar ichida SL+TP, swap 3x) — kutilgan PnL tiyingacha mos.
- **Look-ahead testi:** kelajak ma'lumotini buzib (shift) qayta ishga tushirish — natija o'zgarmasligi kerak bo'lgan joylarda o'zgarmasligi.
- **Determinizm:** bir xil kirish → bir xil natija (hash).
- **MT5 bilan kalibrlash — ikki bosqich (REVIEW RV-05):**
  1. **Dvigatel pariteti (bir xil ma'lumot):** tick'lar MT5'ga *custom symbol* sifatida import qilinadi (dastlabki rejada Dukascopy edi; amalda sintetik fixture'lar GT-01…GT-11 va Exness curated tick'lari — `GATE2_PLAN.md`) → avval skriptlangan order'lar, keyin bitta deterministik strategiya (Turtle 20/10) ikkala dvigatelda bir xil tick'da. Kutilma: savdolar ro'yxati (vaqt, yo'nalish) **aynan** mos; har bir PnL farqi hujjatlashtirilgan sababga (komissiya yaxlitlash, swap vaqti, contract size) bog'lanadi. Tushuntirilmagan farq — dvigatel/adapter xatosi.
  2. **Ma'lumot-manba sezgirligi (broker tick):** xuddi shu strategiya MT5 broker real tick'da. Bu bosqich **gate emas** — Dukascopy va broker tick farqining strategiyaga ta'sirini o'lchaydi (spread taqsimoti, sessiya vaqtlari). Skalper/M1 strategiyalar uchun farq katta bo'lishi kutiladi va aynan shu o'lchanadi.
  - Raqamli tolerantliklar (masalan "≤ 2% savdo, ≤ 5% PnL") — **asoslanmagan taxmin edi**; 1-bosqichda empirik aniqlanadi (D-007 bilan birga tasdiqlanadi).
- Audit F-01…F-29 dan Critical/High bo'lganlarning har biri uchun regressiya testi.

## 7. Qabul mezonlari (TAKLIF — foydalanuvchi tasdig'i kerak)

| Bosqich | Mezon (barchasi bajarilishi shart) |
|---|---|
| IS → OOS ga o'tish | IS'da pessimistik xarajat bilan PF ≥ 1.2, savdolar ≥ 200, parametr platosi bor |
| OOS dan o'tish | OOS'da PF ≥ 1.1 va Net Expectancy > 0 (pessimistik xarajat bilan); WF efficiency ≥ 0.5; DSR > 0.95 ehtimol; PBO < 0.3 |
| Risk | Max Equity DD ≤ 20% (1% risk/savdo da); MC 95-persentil DD ≤ 30%; Risk of Ruin (−50%) < 1% |
| Benchmark | tasodifiy kirish benchmarkidan statistik jihatdan yaxshiroq (p < 0.05) |
| MT5 kross-tekshiruv | §6 1-bosqich (bir xil ma'lumot): savdolar aynan mos, PnL farqlari tushuntirilgan; 2-bosqich (broker tick): pessimistik xarajat bilan natija hali ham musbat |
| Demo forward | ≥ 8 hafta va ≥ 100 savdo; natija backtest MC taqsimotining 5–95% oralig'ida; ijro farqlari (slippage, spread) o'lchangan |
| Grid / martingale / recovery | **alohida yuqori-risk sinf**: faqat tadqiqot uchun; MC'da ruin ehtimoli va eng yomon ekspozitsiya hisoboti majburiy; real hisobga tavsiya etilmaydi |

**D-008 tasdiqlangan; D-014 qo'shimchalari (2026-11-15):**

| Qo'shimcha mezon | Qoida | Natija belgisi |
|---|---|---|
| Minimal namuna | IS ≥ 200 savdo, OOS ≥ 100 savdo | kam bo'lsa — `INSUFFICIENT SAMPLE` (qabul ham, rad ham emas) |
| Ishonch oralig'i | bootstrap (≥ 10 000) bo'yicha expectancy 95% CI pastki chegarasi > 0 (pessimistik xarajat bilan); PF, Sharpe CI hisobotda | CI 0 ni kesib o'tsa — `NOT PROVEN` |
| Rejimlar | trend/range (masalan ADX yoki Hurst bo'yicha) × yuqori/past volatillik (ATR persentili) — har biri alohida | biror rejimda PF < 0.8 yoki DD chegaradan oshsa — `REGIME-DEPENDENT` (alohida qaror) |
| Dvigatel mosligi | Nautilus ↔ MT5 mosligi **faqat dvigatelga ishonch beradi**, strategiya foydasini isbotlamaydi | foyda faqat §7 mezonlari bilan |

Bitta mezon bajarilmasa — strategiya "REJECTED" yoki "NEEDS WORK" (sababi bilan) va `claims.md`ga yoziladi.

## 8. Bosqichlar va mas'uliyat

| Faza | Ish | Chiqish |
|---|---|---|
| F0 | Muhit: Python 3.13 venv + Nautilus 1.231; Dukascopy yuklagich; Hyper-V VM + MT5 (D-005) | `docs/ENVIRONMENT.md`, data katalog |
| F1 | Dvigatel validatsiyasi (§6), metrikalar moduli, ADR "Backtest — Nautilus" | golden testlar yashil |
| F2 | Strategiyalar navbati (D-007) — spetsifikatsiya → kod → IS | per-strategy hisobot |
| F3 | WFA, MC, DSR/PBO, OOS | qabul/rad |
| F4 | MT5 Tester kross-tekshiruv (finalistlar) | moslik hisoboti |
| F5 | VM'da MT5 demo forward | demo hisobot |
| F6 | **Foydalanuvchi qarori** (real kapital haqida) | — |

## 9. Kanal EA'lari (compiled) uchun alohida protokol

Faqat D-005 doirasida (VM, DLL o'chiq, demo): compiled `.ex4/.ex5` ning savdo xatti-harakati MT5 Tester'da (VM ichida) kuzatiladi — maqsad "foyda" emas, **analitika**: savdo chastotasi, grid/martingale belgilari, lot o'sishi, SL mavjudligi, DD profili. Natija `EA_CATALOG.md`ga "xatti-harakat profili" sifatida yoziladi.

**DLL aniqlash (REVIEW RV-20):** `.ex4/.ex5` ichidagi DLL importini statik aniqlab bo'lmaydi (shifrlangan). Shuning uchun "DLL talab qiladigan EA" ro'yxati oldindan to'liq emas. Himoya — dvigatel darajasida: "Allow DLL imports" o'chiq bo'lsa, MT5 terminal DLL chaqiruvini **bajarmaydi** va EA'ni xato bilan to'xtatadi; bu xatti-harakat (terminal jurnali) ham qayd etiladi. Shu sababli har bir test snapshot'dan boshlanadi va tarmoq yopiq.

## 10. Ma'lumot siyosati va filtr sezgirligi (D-022, ChatGPT audit 2026-11-15)

**Ma'lumot qatlami qoidalari (majburiy):**
1. Raw ZIP va curated Parquet'dan hech qanday qator o'chirilmaydi; anomaliya faqat `flags` bilan belgilanadi.
2. **Teshiklar to'ldirilmaydi**: forward-fill ham, sintetik tick ham yo'q. `SOURCE_GAP` va `INSTRUMENT_GAP` (kalendar bilan tushuntirilmagan) davrlarda backtest "ma'lumot yo'q" deb hisoblaydi: ochiq pozitsiya shu davrda baholanmaydi/to'ldirilmaydi, yangi order qabul qilinmaydi; teshikdan keyingi birinchi tick — yangi bozor holati (gap).
3. `ts_precision=second` fayllar millisekund fayllar bilan **bitta ketma-ketlikda aralashtirilmaydi**: tick tartibi `seq` bo'yicha, soniya ichidagi vaqt noma'lum. Bu davrda bar ichidagi SL/TP tartibi va slippage faqat konservativ qoida (SL-birinchi) bilan modellashtiriladi.
4. Kalendar: `exness_calendar.py` (versiyalangan, ma'lumotdan chiqarilgan; DST ta'siri `observed_calendar` da ko'rinadi). Instrumentga xos: oltin — kunlik ~1 soatlik tanaffus; FX — tanaffussiz.

**Filtr siyosatlari (har bir strategiya har biri bilan sinaladi):**

| Siyosat | Qoida | Maqsad |
|---|---|---|
| **P0 — filtrsiz** | hamma tick, faqat `crossed`/`non_monotonic` = FAIL | eng xom natija |
| **P1 — yengil** | P0 + `jump_outlier` va `holiday_window` tick'larida yangi order yo'q (mavjud pozitsiyalar saqlanadi) | soxta ochilish kotirovkalaridan himoya |
| **P2 — o'rta** | P1 + `spread_outlier` tick'lari bo'yicha fill rad etiladi (spread > 8× sessiya medianidan) | keng spread'da soxta fill |
| **P3 — qattiq** | P2 + `duplicate` qatorlar olib tashlangan ko'rinish + SOURCE_GAP davrlari oldidan/keyin 1 soat buferda savdo yo'q | maksimal konservativ |

**Sezgirlik testi (qabul mezoni):**
- Har bir strategiya × instrument uchun P0…P3 natijalari **bir xil** xarajat modeli va bir xil parametrlar bilan hisoblanadi; jadval: expectancy, PF, max DD, savdolar soni, rad etilgan/filtrlangan tick ulushi.
- **Barqarorlik sharti:** P0 va P3 orasida expectancy ishorasi o'zgarmasligi va PF farqi ≤ 0.15 bo'lishi kerak. Aks holda strategiya `DATA-SENSITIVE` deb belgilanadi va qabul qilinmaydi (anomaliyalardan foyda qilgan bo'lishi mumkin).
- Filtr tomonidan chiqarilgan savdolar alohida hisobot qilinadi: ularning PnL hissasi (agar foyda asosan filtrlangan tick'lardan kelsa — qizil bayroq).
- Raw ma'lumot **o'zgarmaydi**; filtr — backtest konfiguratsiyasi, ma'lumot emas. Natija har doim `unverified_source` yorlig'i bilan hisobot qilinadi (D-022).
- 110 soatlik SOURCE_GAP (2016-01) — oddiy bozor yopilishi sifatida **emas**, arxiv teshigi sifatida ko'riladi (uch instrumentda bir vaqtda).

## 11. v2 yangilanishi (D-029, 2026-11-15)
- **Dataset:** Exness mirror 2016-01 … 2026-10, `unverified_source`; butunlik auditi o'tgan (D-024); HistData bilan namuna taqqoslash (D-025), to'liq taqqoslash davom etmoqda.
- **Ma'lumot siyosati:** `data-sources/DATA_ACCEPTANCE_POLICY.md` v1.0 (D-026) — daraja A/B, 5 WARN guruhi, 7 `DEGRADED` instrument-oy (metrikalar ular bilan va ularsiz). §10 filtr siyosatlari (P0–P3) o'zgarmagan.
- **Davrlar:** IS 2017-04 … 2021-12 · OOS 2022-01 … 2024-12 · hold-out 2025-01 … 2026-10. OOS va hold-out chegaralari avvalgi rejadagidek; faqat IS boshi 2015 dan 2017-04 ga surildi (hech qanday natija ko'rilmasdan oldin).
- **`DEGRADED` oylarning joylashuvi:** 2021-03 (uchala instrument) IS ichida; 2016-01 va 2016-06 daraja B da. WFA oynasi chegarasi 2021-03 teshigi ustiga qo'yilmaydi.
- **Strategiyalar:** birinchi to'lqin 4 strategiya, `STRATEGY_SPECIFICATIONS.md` v1.0 §7 (D-028); §2 dagi Pirate/TopBottomEA instrumentlari birinchi to'lqinga kirmaydi (dataset faqat EURUSD, GBPUSD, XAUUSD).
- **Xarajat:** asosiy (haqiqiy spread) va stress (spread ×1.5 + 7 USD/lot + 1 pip); §7 dagi "pessimistik xarajat" = stress ssenariy.
- **Ko'p sinov:** N ≥ 60 (`TRIAL_REGISTRY.json`). Xarajat/kapital/filtr ko'rinishlari trial emas.
- **Tartib:** Gate 1 (manba) → Gate 2 (dvigatel pariteti, `GATE2_PLAN.md`) → strategiya implementatsiyasi → IS → OOS → hold-out → demo. Gate 2 yopilmaguncha strategiya backtesti boshlanmaydi.
- **Eskirgan havolalar:** §1 va §8 dagi "Hyper-V VM" (D-005) o'rnida D-018 host cheklovlari amal qiladi; §2 dagi "Dukascopy" o'rnida Exness.

## 12. Gate 2 yopilgandan keyingi tartib (D-043, 2026-11-15)
1. Exness instrument spetsifikatsiyasi (rasmiy manba, keyin MT5 demo bilan solishtirish) — versiyalangan fayl.
2. Yagona xarajat modeli (spread, komissiya, swap, slippage, gap ijrosi).
3. Turtle 20/10: mustaqil signal va order qoidalari, keyin Nautilus va MT5 orasida strategiya darajasidagi golden testlar.
4. Faqat shundan keyin 60 ta oldindan ro'yxatdan o'tkazilgan trial, IS/OOS/hold-out qoidalari bilan.
Majburiy shartlar ro'yxati: `GATE2_REPORT.md` §9.1. Konvensiyalar K1–K5: o'sha hujjat §4.

## 13. Xarajat ssenariylari va qabul mezonlari (D-045, 2026-11-15 — birorta backtestdan oldin)
- §11 dagi "stress (spread ×1.5 + 7 USD/lot + 1 pip)" endi ikki ssenariy: **SS-06A** (Pro-realistik: spread ×1.5, komissiya 0, slippage 1 pip har bajarilishga) va **SS-06B** (SS-06A + 7 USD/lot round-turn). Ta'rif: `STRATEGY_SPECIFICATIONS.md` §7.4.
- §7 dagi "pessimistik xarajat bilan" degan barcha talablar **SS-06A** ga tegishli (asosiy qabul mezoni). **SS-06B** da faqat Net Expectancy > 0 talab qilinadi.
- Modellashtiriladigan hisob: Exness **Pro**, MT5, USD, yelka 1:100, market execution, kapital 10 000 USD (`EXNESS_BROKER_SPEC.md` §2).
- Swap: uch ko'rinish yonma-yon (0 / joriy / joriy ×2).
- Xarajat va swap ko'rinishlari trial emas (§11 dagi qoida o'zgarmagan): 60 trial soni o'zgarmaydi.

## 14. Qo'shimcha nazoratlar (D-048, 2026-11-15 — birorta backtestdan oldin)

Manba: `research/tg-mql5-algo-trading/SYNTHESIS.md` (T1–T5) va foydalanuvchi qarori. **Asosiy strategiya konfiguratsiyalari va oldindan ro'yxatdan o'tgan 60 trial o'zgarmaydi.** Quyidagilar — nazorat va diagnostika; ular `TRIAL_REGISTRY.json` dagi 60 trialga qo'shilmaydi va alohida `diagnostics` bo'limida qayd etiladi. **Agar biror diagnostika natijasiga qarab parametr, ofset, blok uzunligi yoki filtr tanlansa, o'sha urinishlarning har biri trial hisobiga (DSR dagi N ga) kiritiladi.**

### 14.1 MT5 real-tick yaxlitligi (har bir tester o'tkazuvi uchun, majburiy)
Uch mustaqil shartning **hammasi** bajarilishi kerak; bittasi buzilsa natija `DATA` deb belgilanadi va qabul qilinmaydi:
1. **Jurnal:** tester jurnalida shu o'tkazuv uchun `real ticks discarded`, `real ticks absent`, `tick prices mismatch`, `every tick generation used` satrlari soni = 0; `real ticks begin from` sanasi test boshidan kech emas.
2. **Tick soni:** testerga yetkazilgan ticklar soni (EA `OnTick` sanog'i va jurnaldagi `N ticks`) = kutilgan son (`.tk` faylidagi shu oraliqdagi yozuvlar; K4 konvensiyasi bo'yicha oxirgi soniya hisobga olinadi). Farq ruxsat etilmaydi (0).
3. **Mustaqil replay:** Nautilus tomonidagi tick ketma-ketligi bilan taqqoslash (`gate2_compare_mt5.py`) — `UNEXPLAINED` = 0.
Faqat jurnal xabariga tayanilmaydi: "History Quality 100%" va jurnalda xabar yo'qligi alohida-alohida yetarli emas.

### 14.2 Xarajat yopilishi (reconciliation)
- Har bir **pozitsiya** uchun: `net_i = gross_i + swap_i + commission_i`, bu yerda `gross_i` — faqat narx farqidan natija; `swap_i` va `commission_i` **ishorali** (xarajat manfiy, kredit musbat). Qisman yopishlar pozitsiya identifikatori bo'yicha yig'iladi.
- Tolerans: pozitsiya uchun `|net_i − (gross_i + swap_i + commission_i)| ≤ 0.01` hisob valyutasida (MT5 2 xonagacha yaxlitlaydi); umumiy natija uchun `≤ 0.01 × pozitsiyalar soni`. Nautilus tomonida yaxlitlashsiz hisoblanadi, tolerans `1e-9`.
- Umumiy: `Σ net_i` = hisobotdagi net foyda; SS-06B dagi sintetik 7 USD/lot alohida ustunda turadi va Pro komissiyasi bilan aralashtirilmaydi.
- Buzilsa: natija `UNEXPLAINED`, sabab topilmaguncha qabul qilinmaydi.

### 14.3 Monte Carlo: blokli bootstrap (§4.5 dagi i.i.d. aralashtirish o'rniga)
- Usul: **stationary bootstrap** (Politis–Romano; geometrik uzunlikdagi bloklar, aylanma), ≥ 10 000 qayta tanlash. Tartib xavfini ajratish uchun qo'shimcha: **blokli permutatsiya** (xuddi shu bloklar, qaytarmasdan).
- Blok uzunligi: har strategiya × instrument uchun **faqat IS savdolari** (2017-04 … 2021-12) asosida Politis–White avtomatik tanlovi bilan aniqlanadi, butun songa yaxlitlanadi, pastdan 5 savdo bilan chegaralanadi; qiymat OOS ochilishidan **oldin** `TRIAL_REGISTRY.json` ga yoziladi. OOS va hold-out natijalariga qarab o'zgartirilmaydi.
- §7 dagi "bootstrap (≥ 10 000) bo'yicha expectancy 95% CI" mezoni endi shu blokli bootstrap bilan hisoblanadi. i.i.d. natija solishtirish uchun yonida ko'rsatiladi, qabulga ta'sir qilmaydi.

### 14.4 Bar chegarasi sezgirligi
- Asosiy konfiguratsiya (ofset 0) ga nisbatan bar chegaralari **±1, ±2, ±3 daqiqaga** suriladi (6 qo'shimcha o'tkazuv), ticklar o'zgarmaydi.
- Tegishlilik: M15, H1, H4, D1 signal timeframe'lari uchun bajariladi. **M1 uchun bajarilmaydi** — butun daqiqali siljish o'sha to'rni qaytaradi. Birinchi to'lqinda: Turtle (D1/H4), Troika (H1), Breakout va NR (o'z timeframe'i) — har biri uchun tegishliligi hisobotda yoziladi.
- Bu **faqat diagnostika**: eng yaxshi ofset tanlanmaydi, hisobotda 7 qiymatning min / mediana / max va ishora barqarorligi beriladi. Expectancy ishorasi biror ofsetda o'zgarsa — `BAR_SENSITIVE` bayrog'i; CLOCK_DRIFT oylari bor instrumentlarda bu bayroq natijani `NOT PROVEN` ga tushiradi.

### 14.5 Tanlov xavfiga qarshi qo'shimcha testlar (faqat Nautilus tomonida)
- **SPA / Reality Check** (Hansen; White): 60 trialning kunlik net daromad matritsasi (benchmark = 0), stationary bootstrap ≥ 2 000, blok uzunligi 14.3 dagi qoida bilan (IS dan). Hisobotda eng yaxshi trialning yakka p-qiymati va SPA p-qiymati yonma-yon.
- **Jarayon permutatsiyasi:** narx qatori permutatsiya qilinadi va **butun qidiruv bir xil trial byudjeti (60) bilan** har permutatsiyada qayta o'tkaziladi; n ≥ 200; `p = (1 + #{null ≥ kuzatilgan}) / (n + 1)`; statistika — 60 trial ichidagi eng yaxshi IS Sharpe. Faqat IS davrida. Permutatsiya sxemasi (bar darajasi, bar ichidagi tick yo'lini saqlash, spreadni saqlash) alohida `PERMUTATION_PROTOCOL.md` da **birinchi backtestdan oldin** muzlatiladi — hozircha yozilmagan.
- Bu ikki test DSR va PBO ni almashtirmaydi; to'rttasi birga hisobotga kiradi. Qabul chegaralari (§7) o'zgarmaydi; SPA p > 0.10 yoki permutatsiya p > 0.10 bo'lsa natija `NOT PROVEN` deb belgilanadi (taklif — birinchi backtestgacha tasdiqlanadi).

### 14.6 Trial Registry va DSR/PBO bilan muvofiqlik
- 60 trial — o'zgarmas; 14.1–14.5 dagi o'tkazuvlar `diagnostics` sifatida sanaladi (strategiya × instrument uchun 6 bar-ofset o'tkazuvi, permutatsiya va bootstrap takrorlari) va DSR dagi N ga **kirmaydi**, chunki ular natijasiga qarab hech narsa tanlanmaydi.
- Tanlov boshlangan zahoti (ofset, blok uzunligi, filtr, parametr) — har urinish yangi trial; N oshiriladi va DSR qayta hisoblanadi.
- PBO: S = 16 blok, C(16,8) = 12 870 bo'linish; chegara 0.3 — oldindan ro'yxatdan o'tgan konvensiya (universal chegara mavjud emas).

### 14.7 To'rt statistik nazoratning vazifalari (bir-birining o'rnini bosmaydi)

| Nazorat | Qaysi savolga javob beradi | Nimani qayta tanlaydi / aralashtiradi | Kirish ma'lumoti | Qaysi qarorga ta'sir qiladi | Nimaga javob bermaydi |
|---|---|---|---|---|---|
| **Jarayon permutatsiyasi** (`PERMUTATION_PROTOCOL.md`) | Butun qidiruv (60 trial) bog'liqligi buzilgan narx qatorida ham shunday "eng yaxshi" natijani topadimi? | **narx qatorini** (bloklar); har permutatsiyada **barcha 60 trial qayta hisoblanadi** va max IS Sharpe qayta olinadi | IS narxlari + to'liq backtest | IS bosqichi darvozasi: `p > chegara` → butun to'lqin `NOT PROVEN`, OOS ochilmaydi | yakka strategiyaning kelajakdagi foydasi; xarajatga chidamlilik |
| **SPA / Reality Check** | Eng yaxshi trial benchmarkdan (0) ustunligi 60 ta ichidan tanlanganini hisobga olganda ham ahamiyatlimi? | triallarning **kunlik daromadlarini** (stationary bootstrap, hamma trial uchun bir xil indekslar) | 60 × kunlar daromad matritsasi; qayta backtest kerak emas | IS darvozasi (permutatsiya bilan birga); finalist tanlanganidan keyin OOS da takrorlanadi | narx qatoridagi tuzilma; ortiqcha moslashuv ehtimoli |
| **DSR** | Tanlangan trialning Sharpe'i trial soni, uzunlik, asimmetriya va kurtozis uchun tuzatilgach ham 0 dan kattami? | hech narsa (analitik) | tanlangan trial daromadlari + 60 trial Sharpe'lari dispersiyasi | qabul mezoni §7: DSR > 0.95 | triallar korrelyatsiyasi taxminiy hisobga olinadi |
| **PBO (CSCV)** | IS da eng yaxshi bo'lgan trial OOS bo'laklarida medianadan pastga tushish ehtimoli qancha? | **vaqt bloklarini** IS/OOS ga kombinator bo'lish (S = 16) | 60 × kunlar daromad matritsasi | qabul mezoni §7: PBO < 0.3 | natija foydali ekani; faqat reyting barqarorligi |
| **Blokli bootstrap** (§14.3) | Tanlangan strategiyaning expectancy va max DD si savdolar tartibi va tanlanmasiga qanchalik bog'liq? | tanlangan strategiyaning **savdolarini** (bloklar bilan) | bitta strategiya savdolari | qabul mezoni §7: expectancy 95% CI pastki chegarasi > 0; DD va ruin taqsimoti | tanlov xatosi (u bitta strategiyani berilgan deb oladi) |

Tartib: (1) permutatsiya va SPA — to'lqin darajasida, IS da; (2) DSR va PBO — finalist tanlovida; (3) blokli bootstrap — finalistning o'zi uchun; (4) OOS va hold-out — eng oxirida, bir marta. Birortasi boshqasining o'rniga o'tmaydi; birortasi muvaffaqiyatsiz bo'lsa natija `NOT PROVEN`.

## 15. XAUUSD: alohida ishonchlilik segmenti (D-050, 2026-11-15)

Asos: `research/data-sources/BROKER_TICK_PROVENANCE.md` — oltinda tick narxi broker demo oqimiga nisbatan `UNRESOLVED` (17–20% tickda 0.55…1.5 spread farq; H1 high/low faqat ~50% barda bir xil). XAUUSD loyihadan chiqarilmaydi, lekin uning natijalari EURUSD/GBPUSD bilan **bir xil ishonchlilik darajasida qabul qilinmaydi** va umumiy jadvalga qo'shib yuborilmaydi.

Har bir XAUUSD natijasi alohida bo'limda, quyidagi besh qism bilan beriladi:

1. **Oddiy natija** — dataset qanday bo'lsa shunday, asosiy xarajat bilan.
2. **Spread va slippage stressi** — SS-06A/SS-06B; oltin uchun slippage birligi `COST_MODEL` v1.0 da belgilanadi.
3. **CLOCK_DRIFT** — bayroqli oylar bilan va ularsiz natija yonma-yon.
4. **Broker-matching cheklovi** — solishtiruv faqat 2026 yil, demo server; status satri har hisobotda takrorlanadi.
5. **Narx farqiga sezgirlik** — signal darajasiga 1.5 × joriy spreaddan yaqin kelgan kirish/chiqishlar `MARGINAL` deb belgilanadi; natija ular bilan va ularsiz. Bu diagnostika: hech narsa tanlanmaydi, trial soniga kirmaydi.

Qoidalar:
- Narxlar **tuzatilmaydi**, ikki oqim **birlashtirilmaydi**, broker ticklari dataset o'rniga qo'yilmaydi.
- XAUUSD bo'yicha eng yuqori yorliq — `PROVISIONAL`: §7 mezonlarining hammasi bajarilsa ham, provenance `UNRESOLVED` turguncha `ACCEPTED` berilmaydi.
- XAUUSD triallari DSR/PBO/SPA hisobidan chiqarilmaydi (ular ro'yxatdan o'tgan); faqat hisobotdagi talqin alohida.

