# F6 — siqilishdan keyingi volatillik kengayishi: aniq spetsifikatsiya va oldindan ro'yxatga olish (DRAFT, muzlatilmagan)

- **Sana:** 2026-12-30 · **Holat:** **MUZLATILDI 2026-12-30, AMENDMENT-4 bilan qayta muzlatilgan (§12f)**; birinchi muzlatish (auditor `ha` dedi) quyidagi sha'lar bilan bekor qilingan, yangilari `PREREG_V4_F6_FREEZE.json` da. Kod commit `3e1ddc5` ([VektoriX#6](https://github.com/menarzullayev/VektoriX/pull/6)) + umumiy risk moduli va walk-forward PR #9 commit `83d5ba7`; muzlatish commit'i va teg `prereg-v4-f6` yozuvi: `<PROJECT_ROOT>\research\phase4\PREREG_V4_F6_FREEZE.json`. Bundan keyingi har qanday o'zgarish yangi sinov va yangi versiya. Hech bir natija hisoblanmagan: bu hujjat yozilganda haqiqiy narx ma'lumotida F6 bitimi, foyda yoki PF hisoblanmagan.
- **Asos:** `<PROJECT_ROOT>\research\claude_science\s2_design\F6_design.md` (de-trending va F1 bilan ustma-ustlik, D-131/D-133), `<PROJECT_ROOT>\research\claude_science\prereg_v4\PREREGISTRATION_v4.DRAFT.md` §5, `<PROJECT_ROOT>\research\claude_science\prereg_v4\OPEN_ITEMS.md` OI-07/OI-08, `<PROJECT_ROOT>\research\phase4\F6_F7_S1_DATA.md`.
- **Kod:** `<PROJECT_ROOT>\repos\VektoriX-wt-f6` (branch `feat/f6-vol-expansion-spec`, `feat/f2-intraday-momentum` asosida, push yo'q). Testlar: `<PROJECT_ROOT>\repos\VektoriX-wt-f6\tests\unit\test_f6.py` (21 ta, hammasi o'tdi).
- **Reyestr bo'lagi:** `<PROJECT_ROOT>\research\phase4\TRIAL_REGISTRY_v4_F6.json` (kodning `f6_trials.build()` natijasi, bayt-bayt).

Belgilar: **FACT** (fayldan o'qilgan yoki kod/testda tekshirilgan), **INFERENCE** (bizning xulosamiz), **ASSUMPTION**, **UNKNOWN**.

---

## 1. F6 nima (sodda)

Bozor tinch va keskin harakatli davrlarga almashadi (volatillik klasterlanadi). Narx bir necha shamcha davomida odatdagidan ancha tor oraliqda yurganda ("siqilish"), keyingi harakat odatda kengroq bo'ladi. F6 shu gipotezaga tayanadi: **siqilish tugab, narx oraliqdan chiqqan tomonga kirib, shu yo'nalishda ushlab turamiz.**

Siqilishni o'lchash: oxirgi 5 ta H4 shamchaning o'rtacha diapazoni / oxirgi 20 tasining o'rtachasi ≤ 0.7. Lekin forex'da soatlar bo'yicha tabiiy tinch davrlar bor (Osiyo sessiyasi). Shuning uchun diapazon avval **haftalik soat sxemasidan (mavsumiylikdan) tozalanadi**, aks holda F6 rad etilgan F1 (Osiyo diapazoni yorilishi) ning boshqacha ko'rinishi bo'lib qoladi. Bu tozalash va F1 bilan ustma-ustlik o'lchovi — F6 uchun majburiy shart (D-131).

**Dalil darajasi (INFERENCE, S0.5 auditi bo'yicha): zaif.** Volatillik klasterlanishi yaxshi tasdiqlangan, lekin yo'nalishning davom etishi tasdiqlanmagan; Phase 2 NR va Turtle natijalari qarshi. Kutilgan natija past; maqsad — sinash va rad etish yoki isbotlash, qo'llab-quvvatlash emas.

## 2. Foydalanuvchi qarorlari (2026-12-30), shu hujjatga ta'siri

| Qaror | Ta'siri |
|---|---|
| F6, F7, F9, F10 uchun jami ≤ 36 sinov, qoidalar natijadan oldin muzlatiladi | F6 ulushi 9 (§5). Qoidalar §3–§9 shu hujjat muzlatilganda qotadi |
| Oldingi sinovlar 96, jami 141, DSR shu bilan | DSR `N = 141` (§7) |
| 2022+ ma'lumot tadqiqotga ochiq | Savdo oynasi 2017-04…2026-10; ma'lumot `<PROJECT_ROOT>\data\curated\exness` da 2026-10 gacha bor (FACT). OOS dalili — walk-forward, mustaqil dalil — demo |
| $50 ga mos kelmaslik rad etmaydi, belgilanadi | §8: min lot zarari > 2% yoki xarajat > riskning 15% bo'lsa bayroq, bitim rad etilmaydi |
| Demo'ga o'tish mezoni | walk-forward PF ≥ 1.1, ≥ 100 bitim, DSR ≥ 90%, xarajat ×1.25 da foyda, DD ≤ 20%; WF'dan yiqilgan rad etiladi (§7) |

## 3. Spetsifikatsiya (oldindan qotiriladi)

| Band | Qoida | Kod / manba |
|---|---|---|
| Instrumentlar | EURUSD, GBPUSD, XAUUSD (Exness Pro, tozalangan tick to'plami). Sabab: S1 sanoqlari faqat shularda bor (243/240/298 epizod) | FACT: `F6_F7_S1_DATA.md` |
| Timeframe | **H4 faqat**, NY-close sutka tarmog'i (shamcha ochilishi NY 17, 21, 01, 05, 09, 13). H1 yo'q (F1 ustma-ustlik xavfi), kunlik yo'q (< 200 epizod) | `tick_bars.ny_close_server_ms` |
| Shamcha | bid bo'yicha OHLC (`time_bars` odati); butun nuqtalarda. Diapazon `R = high − low`. Eslatma: S1 sanoqlari mid bo'yicha edi, farq muzlatishdan oldin qayta sanaladi | |
| Siqilish | `C_t = ATR_dt(5) / ATR_dt(20) ≤ q`, **q = 0.7** (q narvoni yo'q: q = 0.8 sanoq sotib oladi, "siqilish" da'vosini zaiflashtiradi, OI-07) | `f6_signals.compression_ratio` |
| Epizod | ketma-ket (tarmoqda qo'shni) siqilish shamchalarining maksimal ketma-ketligi. Tarmoqdagi uzilish (dam olish kunlari, ma'lumot uzilishi) epizodni kesadi, signal bermaydi (`GAP_CUT`) | `f6_signals.plans` |
| Quti | siqilishning oxirgi shamchasida tugaydigan 5 ta shamchaning max High va min Low'i | |
| Signal | siqilishdan keyingi **birinchi shamcha** (C > q) yopilganda: `close > H_quti + b` → long; `close < L_quti − b` → short; aks holda `NO_BREAK`. `b = s_med` (nuqta; F1 dagi bufer) | |
| Kirish | signal shamchasi **yopilgandan keyin**, keyingi shamchaning birinchi tickida, bozor orderi: long — ask, short — bid. Signal shamcha ichida kirish yo'q (look-ahead yo'q) | |
| Stop-Loss | qarama-qarshi quti chegarasi: long `L_quti − b`, short `H_quti + b`; `D = |kirish − stop|` | |
| Take-Profit | **variant `tp1R`:** `kirish ± 1.0 × D` (limit, TP narxida to'ldiriladi, slippage yo'q — F1 dagi qoida); **variant `time`:** TP yo'q | `target_price` |
| Vaqt bo'yicha chiqish | ikkala variantda ham: kirish shamchasi ochilishidan 12 × H4 = 48 soat o'tgach birinchi tick. Dam olish kunlari oraliqda bo'lsa, bozor ochilgandan keyingi birinchi tick (hafta oxiri gapi K5/G90 bilan stress qilinadi) | |
| Bir vaqtda | bir instrumentda bitta pozitsiya; uchta instrument jami ochiq stop-risk ≤ 3% (loyiha chegarasi 5%) | |
| Pozitsiya hajmi | fixed-fractional, **risk 1%** equity (loyiha standarti 1–2%; real pilotda 0.5–1%), lot qadami 0.01, `lots = floor(equity × risk / (D × nuqta qiymati))`; leverage 100 (testlash diapazoni 1–10x ichida margin tekshiruvi, §8) | `f6_sizing.size_trade` |
| Tashlab ketish | F1 dagi tartib: `WARMUP_DATA`, `LAST_TICK`, `SKIPPED_BLOCKED:gap/P*`, `SKIPPED_COST` (`D_raw < 15 × s_med`), `SKIPPED_BEYOND_LEVEL`, `SKIPPED_SIZE` (faqat lot > max yoki D ≤ 0). Min lot sababli rad etish **yo'q**, bayroq (§8) | `f1_reference` |
| Xarajat | qabul ko'rinishi **S2 + W1 + G90** (K1 ×1.5 spread, K3 S2, XAUUSD slippage 1.5 × spread, K4 W1, K5 G90) — muzlatilgan ko'rinish; S0/S1/S2 yonma-yon hisobotda | `COST_MODEL_V2_DRAFT.md` |
| Kunlik/umumiy risk | kunlik zarar 5% → shu kuni yangi kirish yo'q; DD 10% risk kamaytirish, 15% pauza va audit, 20% bekor (loyiha qoidalari) | |
| Taqiqlanganlar | martingale, averaging, stopsiz savdo, grid, pyramiding — yo'q | |

## 4. Mavsumiylikdan tozalash va oldindan qayd etilgan aniqlashtirishlar

S2 dizayni (`F6_design.md` §1) o'zgarishsiz: BCL shortest-half asosiy (qaror beruvchi), FFF (P = 4) sezgirlik, haftalik qayta baholash, "oynani o'z ichiga olgan shamchani bo'lish" taqiqi, A1–A4 testlari va bekor qilish tarmog'i. Quyidagilar dizaynda yo'q yoki zid bo'lgani uchun **shu hujjatda oldindan** qaror qilindi (hech biri ma'lumotga qarab tanlanmagan, arifmetikadan):

1. **AMENDMENT-1 — baholash oynasi 60 → 150 savdo kuni (QABUL QILINDI 2026-12-30, koordinator: natija ko'rilmasdan oldingi arifmetik tuzatish).** Dizayn: oyna 60 savdo kuni, "bin ≥ 30 kuzatuv" talabi. Arifmetika: 60 kun = 12 hafta, har bir hafta kuni × H4 slot (30 bin) uchun 12 kuzatuv < 30. Demak dizayn asosiy baholagichni har bir binda fallback'ga tushiradi va OD-8 dagi "> ~10% bin fallback → FFF asosiy" qoidasi darrov ishga tushadi. 30 kuzatuv uchun 30 hafta = 150 savdo kuni kerak. Qaror: oyna 150 (kodda `WINDOW_DAYS`). Agar keyinroq bekor qilinsa: OD-8 qoidasi bo'yicha FFF asosiy bo'ladi (kod `method="fff"`), boshqa hech narsa o'zgarmaydi. FACT: testda 60 kun → fallback ulushi 100%, 150 kun → < 5% (`test_thin_bin_fallback_is_counted`, `test_deseasonalise_flattens_the_weekly_pattern`).
2. **σ_day:** dizayn "i−1 kun va undan oldingi" deydi; H4 da bir kunda 6 shamcha — MAD bu yerda juda shovqinli. Qaror: bar kunidan oldingi **5 savdo kunining** (30 shamcha) MAD'i. Look-ahead yo'q (testda tekshirilgan).
3. **Bin:** hafta kuni (0–4, NY-close sutka soati bo'yicha) × H4 slot (0–5) = **30 bin** (120 bin H1 uchun edi).
4. **Hafta chegarasi:** qayta baholash haftaning birinchi shamchasida (yakshanba 17:00 NY), "dushanba 00:00 ET" ning NY-close soatidagi ekvivalenti.
5. **Shortest-half** musbat diapazonga qo'llanganda dispersiya o'lchovi bo'lib qoladi; diapazon `R = f·ε` ko'paytma modelida u `f` ga proportsional, shuning uchun ishlaydi, lekin n = 30 da shovqinli (sintetik testda qoldiq tebranish xom tebranishning ~1/3 qismi). Cheklov sifatida yoziladi; A1–A3 testi aynan shuni hakamlik qiladi.
6. **O4 (yo'nalish mosligi):** dizayndagi "juft mos kelishi" ta'rifi yo'nalishni talab qiladi, shunda O4 doim 1 bo'lib qoladi. Qaror: J va P(F1|F6) — yo'nalish bir xil juftlar bo'yicha; O4 — yo'nalishdan qat'i nazar kun+vaqt bo'yicha mos kelgan juftlar ichida bir xil yo'nalish ulushi (`f6_overlap.match_events_any_side`).
7. **A1 «weekend-edge» chelagi:** yakshanba NY 17:00 da ochiladigan shamcha. Boshqa chelaklar H4 shamcha ochilishi bo'yicha (17 → late, 21/01 → Osiyo, 05 → London, 09 → overlap, 13 → NY tushdan keyin).
8. **Oyna himoyasi:** mavjud `plan_window` 2022+ ni rad etadi va dvigatel kodi auditda, o'zgartirilmaydi. F6 yangi yuklagich/runner'ida o'z oyna himoyasi bo'ladi: ruxsat etilgan oraliq 2016-10 (isitish) … 2026-10 (stage 2 da yoziladi va testlanadi).

## 5. Sinovlar ro'yxati: F6 ulushi — 36 tadan 9

| # | Sinov | Mazmun |
|---|---|---|
| 1–3 | `F6-{EURUSD,GBPUSD,XAUUSD}-tp1R` | q = 0.7, H4, TP = 1R |
| 4–6 | `F6-{EURUSD,GBPUSD,XAUUSD}-time` | xuddi shu, TP yo'q |
| 7–9 | `F6-RESERVE-1…3` (zaxira) | **faqat** oldindan yozilgan holat: A1–A3 asosiy baholagichda yiqilsa FFF ga o'tish (har ta'sirlangan instrument uchun 1 ta yangi sinov). Natijadan keyingi variant uchun ishlatilmaydi |

**Nega 9:** (a) D-133 OD-9 F6 ni ≤ 6 faol sinov bilan cheklagan, 9 gacha oshirish faqat dizayn darvozalari toza o'tsa va hech bir F6 natijasi ko'rilmasdan oldin mumkin; (b) 36 / 4 oila = oila boshiga 9; (c) 6 faol = 3 instrument × 2 chiqish turi (OI-07 tavsiyasi: `q` da variant sarflamaslik). Zaxira 3 ta DSR `N` ga boshidan qo'shiladi (konservativ). Overlap "PARTIAL" chiqsa cheklangan variant cheklanmagan variantning **o'rnini** bosadi, qo'shimcha sinov emas. Boshqa oilalar (F7, F9, F10) ulushini ishlatmasa, F6 ga o'tkazilmaydi.

Variantni tanlash walk-forward ichida (§6) bu 6 sinov orasidan emas, har instrument uchun 2 chiqish turi orasidan o'qitish oynasida tanlanadi va protsedura qismi hisoblanadi, yangi sinov emas.

Faol sinovlar parametr xeshlari: `<PROJECT_ROOT>\research\phase4\TRIAL_REGISTRY_v4_F6.json`.

## 6. Walk-forward

- Savdo oynasi: 2017-04 … 2026-10 (isitish: 2016-10 dan, 150 savdo kuni signalsiz).
- **Rolling:** o'qitish 24 oy, sinov 6 oy, qadam 6 oy. **15 ta fold**: birinchisi o'qitish 2017-04…2019-03, sinov 2019-04…2019-09; oxirgisi sinov 2026-04…2026-10 (qolgan oy oxirgi sinovga qo'shiladi). `f6_walkforward.folds()`.
- Har foldda har instrument uchun 2 chiqish turidan (`tp1R`, `time`) **o'qitish oyidagi sof kutilma (R)** yuqorisi tanlanadi; ikkalasida < 20 bitim yoki teng bo'lsa `tp1R` (shovqin ustida moslashtirish yo'q). Sinov oynasida tanlangan turning bitimlari ketma-ket yig'iladi → instrument bo'yicha **WF seriyasi**. Boshqa hech narsa o'qitilmaydi.
- Qaror beruvchi statistika — instrument WF seriyasi (3 nomzod) + ulardan teng riskli portfel (hisobot uchun).
- Ma'lumot izohi (ASSUMPTION): 2017-04…2021-12 oldingi to'lqinlarda agregat darajada ko'rilgan (kontaminatsiya, hujjat `PREREGISTRATION_v4.DRAFT.md` §11.9); 2022+ ilk marta ochiladi, shuning uchun 2022+ qismi eng toza dalil. Natijani ko'rib qoidani o'zgartirish — yangi sinov.

## 7. Qabul darvozasi va DSR

`f6_walkforward.demo_gate`: **WF PF ≥ 1.1** · **≥ 100 sinov-bitimi** · **DSR ≥ 0.90** · **barcha xarajatlar ×1.25 da sof natija > 0** · **maks DD ≤ 20%** (1% riskda, kunlik equity). WF PF shartidan yiqilgan nomzod **veto** — foyda qanchalik yuqori bo'lmasin rad etiladi (loyiha qoidasi). Hammasi o'tgan nomzod faqat **demo (dry-run) uchun nomzod**; real pul — egasining alohida tasdig'i.

**DSR:** `selection_stats.deflated_sharpe_ratio`, `n_trials = 141` (foydalanuvchi qarori), tanlangan seriya — nomzodning WF kunlik sof qaytimi, `sharpe_of_all_trials` — F6 ning barcha faol sinovlari (+ v4 to'lqini birlashtirilganda boshqa oilalar). **Aniqlandi (2026-12-30):** `N = 141` = 96 oldingi + 36 Exness (yangi, shu jumladan F6) + 9 kripto. `N = 177` endi kerak emas. SPA/PBO to'lqin darajasida v4 to'liq birlashganda.

## 8. $50 / $100 depozitga moslik (bayroq, rad emas)

Strategiya darvozalari $10 000 shartli hisobda (lot qadami ta'siri yo'q) hisoblanadi; $50 va $100 jadvallari — **bir xil bitimlar ro'yxatiga** min lot qoidasi bilan qo'llangan qatlam (hisobot ko'rinishi, yangi sinov emas). **Ikki ko'rinish (koordinator qarori 2026-12-30; yangi sinov emas, bitta yugurish hisoboti):** (a) barcha bitimlar, bayroq bilan; (b) min lotda stop zarari equity ning **3%** idan oshgan bitimlar tashlab ketilgan (loyihaning qat'iy chegarasi), qolgan bitimlar soni ko'rsatiladi (`f6_sizing.keep_in_view_b`). **Demo'ga o'tish (b) bo'yicha baholanadi** (real hisobda faqat shu bajariladi): §7 darvozasi (≥ 100 bitim, PF, DD, DSR) (b) ning WF seriyasida hisoblanadi; (a) — hisobot. Bayroqlar (`f6_sizing`):

- `MINLOT_OVER_RISK` — min lot (0.01) da stop zarari equity ning 2% idan oshsa;
- `COST_OVER_RISK` — spread + slippage stop zararining 15% idan oshsa;
- `MARGIN_OVER_50` — margin equity ning yarmidan oshsa.

**Arifmetika oldindan (FACT, formula; instrument spetsifikatsiyasi Pro, UNVERIFIED: Cent hisob):** EURUSD 0.01 lot = $0.10 / pip → 2% chegara $50 da 10 pip, $100 da 20 pip stop. XAUUSD 0.01 lot = 1 uns: 2% chegara $50 da $1, $100 da $2 stop. H4 quti stoplari bundan ancha keng bo'lishi kutiladi (INFERENCE), shuning uchun $50–$100 da deyarli barcha bitim bayroq oladi va haqiqiy tavakkal 1% emas, 5–40% bo'lishi mumkin. Bu natija hisobotda ochiq ko'rsatiladi. Cent hisobda min hajm 100 marta kichik bo'lishi mumkin (`EXNESS_CENT_ACCOUNT_NOTES.md`, UNVERIFIED) — tekshirilgunicha Pro shartlari ishlatiladi.

## 9. Bekor qilish shartlari (hammasi mexanik)

1. A1–A3 asosiy baholagichda yiqilsa → FFF bir marta; o'tsa qaror beruvchi bo'ladi (zaxira sinov sarflanadi); yiqilsa **F6 to'xtatiladi**, "siqilish sessiya mavsumiyligidan ajralmaydi" negativ natija.
2. F1 bilan ustma-ustlik: `J ≥ 0.50` yoki (`P(F1|F6) ≥ 0.60` va `O4 ≥ 0.80`) → **REDUNDANT, to'xtatiladi**; `0.20 ≤ J < 0.50` yoki `O5 ≥ 0.50` → faqat F1 kirish oynasi `[07:00, 12:00)` London tashqarisidagi variant; `J < 0.20` va `O5 < 0.50` → o'zgarishsiz.
3. A4: Tier-1 yangilik atrofidagi (±15 daq) triggerlar > 20% → mexanik chiqarib tashlanadi va qayta sanaladi.
4. Thin-bin ulushi instrument bo'yicha > 10% bo'lsa (AMENDMENT-1 rad etilgan holat) → shu instrumentda FFF asosiy, signal hosil qilinishidan oldin bir marta qaror qilinadi.
5. Instrument WF seriyasi §7 darvozasidan yiqilsa (xususan WF PF < 1.1) → rad etiladi; qutqarish uchun yangi variant sinash yo'q (yangi variant = yangi sinov, byudjet tugagan bo'lsa mumkin emas).
6. Sinovlar byudjeti (9) tugasa F6 da yangi sinov ochilmaydi.
7. Demo/real bosqichda: DD 10% → risk kamayadi; 15% → avtomatik pauza va audit; 20% → qayta ishlab chiqish yoki bekor.

## 10. Oldin rad etilgan oilalar bilan takrorlanmaslik

| Oila (holat) | Mexanizm | F6 dan farqi | Tekshiruv |
|---|---|---|---|
| F1 (rad etilgan, D-124) | Osiyo diapazoni (00:00–07:00) London ochilishida yoriladi, kunda 1 bitim | F6 vaqtga bog'liq emas: siqilish de-seasonalised H4 nisbati bilan topiladi, har soatda bo'lishi mumkin | **O1–O5 darvozasi (§9.2)** |
| F2 (rad etilgan) | London birinchi soati momentum | F2 vaqt-oynali; F6 holat-asosli | hisobot: F6 kirishlarining F2 kirish oynasiga tushish ulushi (o'lchov, darvoza emas) |
| F3 (rad etilgan) | sessiya ichida haddan oshishdan qaytish (teskari) | F6 trend-davom (yo'nalish qarama-qarshi) | farq mexanizmda |
| F4 (rad etilgan) | haftalik trend | F4 kunlik, N-kunlik; F6 H4 siqilish | farq vaqt shkalasida |
| NR / Turtle (Phase 2) | kunlik NR7, N-kunlik kanal yorilishi | F6 H4 va siqilish nisbati | O6: F6 siqilish kunlarining NR7 bilan ulushi (S1: ~20%); Turtle uchun o'lchov qo'shiladi |
| F5, F8, F11, F12 (S0.5/S1 da rad) | stop-hunt, carry, … | boshqa mexanizm | — |

Darvoza faqat F1 bo'yicha (D-133 tasdiqlagan tuzilma). F2, F4, Turtle bo'yicha o'lchovlar **hisobot**, darvoza emas; ularda yuqori ustma-ustlik chiqsa, bu ochiq cheklov sifatida yoziladi.

## 11. Majburiy hisobot shabloni (har yurish oxirida, $50 va $100 uchun alohida)

| Ko'rsatkich | $50 depozit | $100 depozit |
|---|---|---|
| Net Profit (USD / %) | | |
| Kunlik / haftalik / oylik qaytim | | |
| Win Rate, Profit Factor, Sharpe, Recovery Factor, Expectancy | | |
| Max Drawdown (%) | | |
| Bitimlar soni, o'rtacha davomiylik, kuniga bitim | | |
| Komissiya + slippage (va foydaning qaysi ulushi) | | |
| Bayroqlar: MINLOT_OVER_RISK / COST_OVER_RISK / MARGIN_OVER_50 ulushi | | |
| Ketma-ket zararlarda kapital; bozor rejimlari bo'yicha (faqat bayroq) | | |

Ko'rinishlar yonma-yon: xarajat S0/S1/S2, swap W0/W1/W2, gap G-H/G90 (biri qaror beradi: S2+W1+G90).

## 12. Cheklovlar va ochiq masalalar

1. (Yopildi 2026-12-30) AMENDMENT-1 va N = 141.
2. Dizaynning tashqi iqtiboslari qidiruv natijasi darajasida (`SOURCES.md`), hech biri ochilmagan; A1–A4 va O-chegaralari bizning konventsiya (tashqi dalil yo'q) — OI-14.
3. Ma'lumot kontaminatsiyasi §6; 2022+ qismi hozirgacha ochilmagan edi — shu sababli ham qoidalar natijadan oldin muzlatilishi shart.
4. F6 shamchalari bid bo'yicha, S1 sanoqlari mid bo'yicha; hisoblanadigan bitim soni S1 dagi epizod sonidan past bo'ladi (epizodning bir qismi `NO_BREAK`). INFERENCE: IS dagi 243/240/298 epizod 9.6 yillik oynada ≈ 2 barobar; ≥ 100 sinov-bitimi sharti uchun epizodlarning kamida ~26% i bitimga aylanishi kerak (≈ 390 sinov-epizodidan 100). Haqiqiy ulush noma'lum (UNKNOWN), stage 2 da sanaladi.
5. Tick replay yozildi (`f6_replay.py`, sintetik tickda 10 test): kirish keyingi shamcha birinchi tickida, stop birinchi, gap'da keyingi narx, `END_OF_FOLD`, risk moduli ulanadigan `RiskGate` joyi. Haqiqiy ma'lumotda yurmagan. Shamchalarni tickdan qurish va ma'lumot yuklagichi stage 2 da.

## 12a. Yagona hisob va ma'lumot qatlami (2026-12-30, koordinator talabi)

- **(ESKIRGAN, quyidagi "Mustaqil hisob" bilan almashtirildi) Bitta hisob, uch instrument.** 5% umumiy ochiq risk va kunlik zarar chegarasi uchala instrumentni birga ko'rishi shart. Shuning uchun asosiy yurish — `f6_replay.run_portfolio`: uch instrumentning rejalari kirish vaqti bo'yicha tartiblanib, **bitta `Account`** ustida bajariladi (teng vaqtda instrument nomi bo'yicha). Hajm hisoblash balansi va `RiskGate` shu umumiy hisobdan o'qiydi; bitimning natijasi faqat chiqish vaqtidan keyingi so'rovlarga ko'rinadi (kelajak sizib kirmaydi). WF darvozasi uchun instrument seriyasi — shu umumiy yurishdagi instrument bitimlari.
- **`RiskGate`:** `allow(ts_ms, planned_risk_usd, side, symbol, account)`; `account.balance_at / peak_balance_at / realised_between / open_risk_at`. `closed` qayta chaqiruvi olib tashlandi (natijani erta bildirmaslik uchun). Peak — yopilgan bitimlar bo'yicha; mark-to-market peak stage-2 variantidir.
- **Ma'lumot:** `f6_data.load_ticks` (oy oynasi fayl ochilishidan oldin tekshiriladi: 2016-10…2026-10) va `h4_bars` (NY-close tarmog'ida bid shamchalari, UTC ochilish vaqti bilan, oxirgi to'liq bo'lmagan shamcha tashlanadi, DST maxsus holatsiz). Testlar: NY 17/21/01/05/09/13 ochilishlari qish va yoz haftasida, DST haftasida UTC ochilish 22:00 → 21:00, dam olish kuni shamcha yo'q va tarmoq uziladi, chegara tick'i yangi shamcha ochadi, `tick_bars.time_bars` bilan teng.
- **Haqiqiy ma'lumotda faqat shamcha tuzilishi tekshirildi (signal va natija yo'q):** EURUSD/GBPUSD/XAUUSD × 2017-03…04 (DST bahor), 2018-10…11 (DST kuz), 2024-03…04: tarmoqdan tashqari shamcha 0, tartib o'sib boradi, qo'shni shamchalar oralig'i faqat 4 soat (har namunada 8–9 ta hafta oxiri uzilishi), haftalik 30 shamcha ko'p haftalarda (qolganlari namuna chetlari va bayram haftalari). Reference `time_bars` bilan 150 000 haqiqiy tick'da (EURUSD 2017-03) 15/15 shamcha OHLC bir xil.

## 12b. Mustaqil hisob, portfel hisoboti, mark-to-market DD (koordinator qarori 2026-12-30, natijadan oldin qotirilgan)

1. **Har sinov o'zining alohida hisobida, faqat o'z instrumenti bilan yuradi** (`f6_replay.run`, `start_balance` = 50 va 100 alohida yurishlar; bu kapital ko'rinishi, yangi sinov emas). Sabab: aks holda bir instrumentning natijasi boshqasining hajmi va risk darvozasini o'zgartiradi va sinovlar mustaqil bo'lmay qoladi (DSR/SPA/PBO mustaqillikni talab qiladi). **Demo darvozasi (§7) shu mustaqil yurishlarda hisoblanadi.** Yuqoridagi §12a dagi "instrument seriyasi umumiy yurishdan olinadi" qoidasi **bekor**.
2. **Portfel yurishi** (`run_portfolio`: uch instrument bitta hisobda, ochiq risk ≤ 5%, kunlik zarar chegarasi) — **qo'shimcha hisobot**, yangi sinov emas, darvozaga kirmaydi.
3. **Ko'rinish (b) haqiqiy yurish:** `minlot_loss_cap = 0.03` — min lotda stop zarari equity ning 3% idan oshgan bitim `SKIPPED_MINLOT_OVER_CAP` bilan tashlanadi va balans yo'li shu tashlashdan keyingi bitimlar bo'yicha davom etadi (§8 dagi "bitimlar ro'yxatiga qatlam" ta'rifi o'rniga). Ko'rinish (a) — hech narsa tashlanmaydi, bayroqlar bilan. Demo darvozasi: $50 va $100 uchun **alohida** (b) yurishlarida baholanadi; qaysi kapital(lar) o'tgani hisobotda alohida yoziladi.
4. **Drawdown mark-to-market:** darvoza va hisobotdagi DD ochiq pozitsiyaning suzuvchi P/L ini ham hisobga oladi (`f6_replay.drawdowns`): equity = realizatsiya balansi + ochiq bitimlarning chiqish tomoni kotirovkasidagi suzuvchi P/L (long — bid, short — ask), har bir ochiq bitimning har tick'ida; swap faqat chiqishda. Yopilgan bitimlar bo'yicha DD yonida beriladi. DD ≤ 20% shartida **MTM** DD ishlatiladi; loyiha pog'onalari (10/15/20%) ham MTM bo'yicha.

## 12c. Runner va tanlash (2026-12-30, koordinator: spetsifikatsiya ustun)

- **Tanlash yo'q (AMENDMENT-2, natijadan oldin).** §6 dagi fold ichida `tp1R`/`time` tanlash olib tashlandi: 6 sinov alohida baholanadi (`walk_forward.evaluate_blocks`, 15 qat'iy blok = fold sinov oynalari, hech narsa o'qitilmaydi). O'qitish oynalari endi ishlatilmaydi, blok chegaralari o'zgarmaydi.
- **DSR:** `N = 141`; `trial_sharpes` — shu yurishdagi **barcha** sinovlarning kunlik Sharpe qiymatlari (6 ta, hisobotda `trial_sharpes` sifatida ochiq beriladi), keyin `with_dsr`. v4 to'lqinining boshqa oilalari tayyor bo'lsa, ularning Sharpe qiymatlari havzaga qo'shiladi.
- **Runner:** `f6_runner.py` (ma'lumot → H4 sham → de-trending → signal → replay → `RiskGuard`/`F6Gate` → `TrialRun.from_guard` → walk-forward), `scripts/f6_run.py` (hisobot JSON: bitimlar, PF, DSR, xarajat ×1.25 net, MTM va yopilgan DD, 5 shartli demo darvozasi). Har yurish oxirida `gate.finish()`; chiqish fold chegarasidan keyingi birinchi kotirovkada `END_OF_FOLD`.
- **W1 `m` va kirishlar (FACT, faqat o'qildi):** `<PROJECT_ROOT>\data\reports\w1_m_final.json` (status FINAL, sha256 `a846f9045aff…`; EURUSD 0.009145, GBPUSD 0.003679, XAUUSD 0.021866, `COST_MODEL_v2.0.md` §2 bilan mos), stavkalar `<PROJECT_ROOT>\data\reference\policy_rates.csv` (sha `3fd0ec2e2064…`, rasmiy yurish bilan bir xil), gap katalogi `<PROJECT_ROOT>\data\reports\gaps_catalog_v3_1.json` (rasmiy W1+G90 yurishi manifestida shu nom).
- **Parallel yurish:** `scripts/f6_run.py --workers N --cache DIR`: har (sinov × kapital × ko'rinish) mustaqil birlik, natija tartibi birliklar tartibi bilan bir xil; testda 2 jarayonli natija ketma-ket natijaga aynan teng. Signal keshi (shamlar + rejalar) bir marta hisoblanadi.
- Bog'liqlik: `risk_guard.py` va `walk_forward.py` — PR #9 da (commit `776f53a`); shu PR ularsiz ishlamaydi.

## 12d. Uzluksiz hisob qaror beradi (AMENDMENT-3, auditor talabi, natijadan oldin qotirildi 2026-12-30)

Muammo: 15 blokning har biri hisobni qaytadan boshlasa, `net_usd` va drawdown bitta hisob natijasi bo'lmaydi, 10/15/20% va kunlik zarar qoidalari bloklar orasida o'tmaydi. Qaror:

1. **Demo darvozasi** (PF, bitim soni, DSR, xarajat ×1.25, DD ≤ 20%) **barcha bloklar bo'ylab uzluksiz bitta $50 yoki $100 hisobda** baholanadi: bitta `RiskGuard`, bitta `Account`, birinchi test oyidan (2019-04) 2026-10 gacha (`f6_runner.evaluate_continuous`). **Hisob 20% da to'xtasa sinov yiqiladi** (`halted`). Hisob 6 oylik bo'laklarda tick o'qiydi, ochiq pozitsiya keyingi bo'lakka o'tadi, natija bo'lak o'lchamiga bog'liq emas (testlangan).
2. **Har blok yangi hisobdan boshlanadigan yurish diagnostika** (`--diagnostics`, `evaluate`): strategiya qaysi davrda ishlagani va to'xtashdan keyin nima bo'lishini ko'rsatadi, **qaror bermaydi**.
3. **Hisobot** (`scripts/f6_run.py --out-dir`): `report.json` — har (sinov × kapital × ko'rinish) uchun loyihaning majburiy jadvali ($50 va $100 ustunlari: Net Profit USD/%, kunlik/haftalik/oylik qaytim, Win Rate, PF, MTM va yopilgan DD, Sharpe, Recovery Factor, Expectancy USD va R, bitimlar soni, o'rtacha davomiylik, kuniga bitim, komissiya va slippage va ularning yalpi foydadagi ulushi, bayroqlar ulushi), DSR, `trial_sharpes`, xarajat ×1.25 net, demo darvozasi; **to'liq bitim jurnali** — har sinov/kapital/ko'rinish uchun `journal-*.jsonl`.
4. Uzluksiz yurish bloklar bo'yicha parallel emas; parallellik birliklar (sinov × kapital × ko'rinish) bo'yicha. Bu AMENDMENT-3 §6 dagi "15 fold" ni faqat diagnostika qiladi; qaror oynasi 2019-04…2026-10 o'zgarmaydi.

## 12e. DSR qoidalari va davr kesimi (PR #9, natijadan oldin qotirildi 2026-12-30)

- **DSR:** `N = 141`; `n_sharpes = 6` majburiy (F6 ning ro'yxatga olingan 6 faol sinovi); havzada 6 tadan kam yoki chekli bo'lmagan Sharpe bo'lsa DSR yo'q va darvoza yiqiladi. **Sharpe standart og'ishiga 1/√T pastki chegarasi** (o'xshash variantlar DSR ni shishirmasligi uchun): umumiy `walk_forward`/`selection_stats` qoidasi, interfeys o'zgarmaydi; F6 o'z qiymatini qo'shmaydi. `--trials` bilan 6 tadan kam sinov yurgizilsa DSR hisoblanmaydi.
- **Qaror oynasi:** bitta uzluksiz blok 2019-04…2026-10, `day_of = ny17_day`. Chegarada 20% to'xtash yoki x1.25 da to'xtash darvozani yiqitadi.
- **Davr kesimi:** `walk_forward.by_period` uzluksiz yurishning 15 oylik-yarim bo'lagi bo'yicha hisobot ko'rinishi (bitimlar chiqish vaqti bo'yicha, drawdown kun oxiri equity'sidan). Darvozaga kirmaydi. Fresh-account diagnostikasi (`--diagnostics`) alohida va qaror bermaydi.

## 12f. Hafta oxiri tick'lari (AMENDMENT-4, natijadan oldin, 2026-12-30)

**Topilma (faqat tuzilma, narx natijasi emas):** EURUSD va GBPUSD H4 shamlarida soxta shanba/yakshanba shamlari bor edi (EURUSD 3+48, GBPUSD 4+47 ta, XAUUSD 0). **Sabab:** soat konvertatsiyasi xatosi emas. 2016-11-06 … 2019-03-03 qishlarida (EURUSD 48, GBPUSD 47 yakshanba) broker haftasi yakshanba 16:00 Nyu-Yorkda, ya'ni odatdagi 17:00 dan bir soat oldin ochilgan: ochilish kotirovkalari spreadi keng, soni yuzlab (haqiqiy savdo narxlari). Mos qaror (6 eski sinovni tekshirgan sessiya sababi bilan mos): bu tick'lar tashlanmaydi. Qolgan 2016-10 … 2026-10 oynasida boshqa sabab topilmadi.

**Qoida (bitta joyda, tick yuklagichda `f6_data.clean_ticks`; sham ham, replay ham bir xil tick'larni ko'radi):**
1. Server shanba (NY juma 17:00 … shanba 17:00) tick'lari: **tashlanadi** (juma bari o'zgarmaydi).
2. Server yakshanba (NY shanba 17:00 … yakshanba 17:00): faqat NY yakshanba **16:00–17:00** tick'lari qoladi; **qolganlari tashlanadi**.
3. Qolgan yakshanba tick'lari shamda **dushanbaning birinchi H4 shamiga** qo'shiladi (sham odatdagi vaqtida ochiladi va yopiladi, look-ahead yo'q); replay'da haqiqiy narx sifatida qoladi, stop va chiqish ular bilan ishlaydi.
4. Hisobotda `tick_cleaning`: tashlangan shanba / boshqa yakshanba tick'lari va qoldirilgan erta-ochilish tick'lari soni.

**Butun oyna (2016-10 … 2026-10) o'lchovi, tick sanoqlari:** EURUSD tashlangan shanba 3, boshqa yakshanba 0, qoldirilgan erta-ochilish 17 325 (48 yakshanba); GBPUSD shanba 7, boshqa yakshanba 0, erta-ochilish 17 645 (47 yakshanba); XAUUSD hammasi 0. Qoldirilgan yakshanba tick'larining NY vaqti 16:00–17:00 dan tashqarisi 0. Hafta oxiri shami: 0 (uchala). Shamlar soni: EURUSD 15 666, GBPUSD 15 666, XAUUSD 15 564. Signal bosqichigacha xatosiz o'tdi.

**Bog'langan topilma (signal bosqichi sanog'i, P/L emas):** qoidalar bo'yicha rejalar (kirish signallari, skip'lardan oldin) 2016-10…2026-10 da EURUSD **76**, GBPUSD **64**, XAUUSD **76**. Demo darvozasi har sinov uchun ≥ 100 bitim talab qiladi, shuning uchun har sinov yolg'iz o'zi bu shartdan o'ta olmaydi (natija "namuna yetarli emas" bo'ladi). Bu qoida o'zgartirilmadi; hisobotda ochiq yoziladi.

## 12g. Yurish natijasi va auditor topgan ikki xato (yurishdan keyin, hukmni o'zgartirmaydi)

- **Hukm (2026-12-30, kod `5d39bd5`, teg `prereg-v4-f6-a4`):** F6 demo'ga o'tmadi. 6 sinov × $50/$100 × (a)/(b) = 24 yurishning hammasi darvozada yiqildi; $10 000 hisobot ko'rinishi (a) ham yiqildi (bitim 52–65 < 100, PF 0.22–0.68, DSR ≈ 0). Natijalar: `<PROJECT_ROOT>\data\reports\f6_run_2026-12-30\report.json`, `<PROJECT_ROOT>\data\reports\f6_signal_2026-12-30\report.json` va `signal_report.json`; reyestrda `runs` yozilgan.
- **Signal darajasi ($10 000, (a), 20% to'xtash ishlamadi):** barcha 6 sinovda xarajatgacha ham bitim boshiga R manfiy yoki 0 dan farq qilmaydi; uch instrument birga (tp1R, 178 bitim): xarajatgacha −0.12R [−0.24; −0.00], xarajatdan keyin −0.27R [−0.39; −0.14]. Oltin: swap ta'siridan tashqari sof natija −0.39R, ya'ni oltindagi yo'qotishning asosiy qismi S2 slippage (1.5 × spread) hisobiga.
- **Xato 1 (`make_continuous`):** 6 oylik bo'lak hafta oxirida boshlansa (2022-10-01, 2023-04-01, 2023-10-01) ochiq pozitsiya 0 suzuvchi foyda bilan baholanadi. **Ta'siri: 0** — barcha 72 jurnalda shu uch sanada ochiq bitim yo'q.
- **Xato 2 (W1 swap):** model oltin short'ga pul to'laydi, brokerda 0. 63 ta oltin short'ning 29 tasida musbat swap bor. Signal hisobotida bu swap 0 deb olindi (`net`), swapsiz qiymat ham berildi (`net_noswap`). $50/$100 yurishlarida tuzatilmagan, ularning hukmi o'zgarmaydi.

## 13. Stage 2 rejasi

Audit xabaridan keyin: (1) F6 ma'lumot yuklagichi + oyna himoyasi + replay (mavjud `costs`, `gap_stress`, `w1_swap` qayta ishlatiladi); (2) H4 shamchalar va de-trending A1–A4, FFF fallback ulushi (P/L siz); (3) F1 signal-replay va O1–O6 (P/L siz) → §9.1–9.2 darvozalari; (4) 6 sinov 15 foldda; (5) majburiy $50/$100 hisoboti, DSR (N = 141 va 177), xarajat ×1.25; (6) demo darvozasi hukmi.

## 14. Fayllar (kod, qoralama xeshlar stage 1 oxirida `PREREG_V4_F6_HASHES.json` da)

`<PROJECT_ROOT>\repos\VektoriX-wt-f6\vektorix\backtest\f6_seasonality.py`, `f6_signals.py`, `f6_overlap.py`, `f6_sizing.py`, `f6_walkforward.py`, `f6_trials.py`; `<PROJECT_ROOT>\repos\VektoriX-wt-f6\tests\unit\test_f6.py`.
