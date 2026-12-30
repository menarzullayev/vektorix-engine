# Hisoblash benchmarki va protokollar review'i — 2026-11-15 kechqurun

**Holat:** hisobot. Hech bir protokol FINAL emas. Strategiya backtesti boshlanmagan; GitHub'ga push qilinmagan.
Belgilar: **FACT** — o'lchandi; **INFERENCE** — xulosa; **UNKNOWN** — noma'lum.

## 1. Server benchmarki

Vosita: `research/tools/bench_permutation.py`. Ish yuki qat'iy: registr tarkibidagi sintetik permutatsiya (null_garch, 104 hafta, 12 permutatsiya, seed 4242, 3 instrument, 60 trial, 6 blok uzunligi). BLAS thread'lari 1 ga bog'langan. Har worker bir xil seed ishlatadi — bir xil `digest` chiqishi shart.

### 1.1 Mashinalar (FACT, 2026-11-15 20:17 Toshkent)

| | PC | <SERVER_SERVICE> | hsm (<SERVER_HOST>) |
|---|---|---|---|
| CPU | i7-13700F, 16 fizik / 24 mantiqiy (8P + 8E) | Core Ultra 9 285K, 24 yadro (8P + 16E), HT yo'q | 2 × Xeon Platinum 8380, 80 fizik / 160 mantiqiy |
| Arxitektura | x86_64 | x86_64 | x86_64 (VMware mehmon) |
| RAM | 31.8 GB (6 GB bo'sh) | 125 GB (116 GB bo'sh) | 787 GB (335 GB bo'sh) |
| Disk | NVMe 954 GB | NVMe 1.8 TB + 931 GB; `/home` 1.5 TB bo'sh | `/home` 6.0 TB, 94% band, 350 GB bo'sh |
| Yuklanish (o'lchov oldidan) | 85–99% (simulyatsiya) | 0.50; 98% bo'sh | 3.7; 97–98% bo'sh; diskdan ~50 MB/s o'qish (boshqa foydalanuvchilar) |
| OS / Python | Windows 11 / 3.13.12 | Ubuntu 22.04.5 / 3.10.12 | Debian 12 jail / 3.11.2 |
| numpy / pandas | 2.5.4 / 3.1.1 | 2.2.6 / 2.3.3 (vaqtinchalik venv) | 2.4.0 / 2.3.3 |
| Jonli xizmatlar | — | davomat tizimi (1 yadro ~77%, GPU 16/32 GB), <SERVER_SERVICE> xizmati | universitet saytlari, botlar, DB (umumiy server) |

`ai` va `attendance` — <SERVER_SERVICE> mashinasining boshqa hisoblari; `<SERVER_USER>` — hsm mashinasining boshqa hisobi (jonli universitet saytlari). Ular alohida hisoblash resursi emas.

### 1.2 Masshtab (FACT)

| Worker | <SERVER_SERVICE>: bitta ish yuki, s | <SERVER_SERVICE>: soatiga ish yuki | hsm: bitta ish yuki, s | hsm: soatiga ish yuki |
|---|---|---|---|---|
| 1 | 2.73 | 1 299 | 5.27 – 6.35 | 554 – 671 |
| 2 | 3.25 | 1 895 | 5.30 | 1 270 |
| 4 | 3.27 | 3 776 | 5.56 | 2 382 |
| 8 | 3.58 | 6 967 | 5.35 – 5.42 | 4 677 – 4 895 |
| 12 | 3.72 | 9 872 | — | — |
| 16 | 4.07 | 11 804 | 5.49 | 9 237 |
| 20 | 4.67 | 12 977 | — | — |
| 32 | — | — | 5.96 | 15 438 |
| 64 | — | — | 7.57 | 27 084 |

- **<SERVER_SERVICE>** bitta yadroda eng tez (2.73 s), lekin 8 tez yadrodan keyin sekin yadrolar ishga tushadi: 20 workerda samaradorlik 0.58. 16 dan 20 ga o'tish atigi 10% qo'shadi.
- **hsm** bitta yadroda 2–2.3 barobar sekin, lekin 64 workergacha samaradorlik 0.84. 64 workerda <SERVER_SERVICE>'ning eng yuqori ko'rsatkichidan **2.1 barobar** ko'p ish bajaradi. 64 dan ortig'i o'lchanmadi.
- **Peak RAM:** har worker 149–154 MB (ikkala serverda).
- **PC:** bo'sh holatdagi o'lchov yo'q (simulyatsiya band qilgan). Band holatda o'sha ish yuki 11.4 s oldi — bu taqqoslash uchun yaroqsiz.

### 1.3 Takrorlanuvchanlik (FACT)
`digest = d68ea8df4eab79b3` — PC, <SERVER_SERVICE> va hsm'da, barcha worker sonlarida bir xil (9 kasr xonagacha yaxlitlangan 436 statistika). Python 3.10 / 3.11 / 3.13 va numpy 2.2 / 2.4 / 2.5 orasida farq chiqmadi.

### 1.4 BLAS thread'lari (FACT)
hsm'da bog'lanmagan holatda CPU sarfi 1.8 barobar oshdi, wall vaqti o'zgarmadi. <SERVER_SERVICE>'da farq kichik (0.96 va 0.82–0.87). Qoida: har doim `OMP_NUM_THREADS=1` va shunga o'xshashlar. PC'dagi hozirgi simulyatsiya bog'lanmagan holda ishga tushirilgan; Windows'da worker CPU ulushi 98% atrofida, ya'ni ortiqcha sarf ko'rinmadi, lekin alohida o'lchanmagan.

### 1.5 Profil (FACT, <SERVER_SERVICE>, bitta worker)
| Qism | Ulush (taxminan) |
|---|---|
| pandas sirpanuvchi min/max (`tmin`/`tmax`) | 55–60% |
| permutatsiya (`permute`: tasodifiy matritsa + argsort) | 30% |
| qolgani (Donchian sikli, Sharpe, agregatsiya) | 10–15% |

Tezlashtirish imkoniyati (INFERENCE, sinalmagan): sirpanuvchi min/max ni bir marta hisoblab bir necha qoidada qayta ishlatish; M1 blok nomzodi eng qimmat (750 ming elementli argsort). Har qanday optimallashtirish avval `digest` o'zgarmasligini ko'rsatishi shart.

### 1.6 Qaror uchun xulosa (tavsiya, qaror emas)
1. **Sintetik simulyatsiyalar uchun** hsm 64 worker bilan PC'dagi 10 workerdan taxminan 5–6 barobar ko'p ish bajaradi (INFERENCE: PC'ning band holatdagi tezligidan; bo'sh PC o'lchovi yo'q).
2. **To'siqlar:** hsm — umumiy universitet serveri (egasining roziligi kerak), SSH yopilsa jarayon o'ladi (supervisord yoki launcher kerak), disk 94% band. <SERVER_SERVICE> — jonli davomat tizimi bor; 16 workerdan oshirmaslik kerak.
3. **Tick darajasidagi haqiqiy hisob** (8.6 yadro-soat/permutatsiya) bu benchmark bilan o'lchanmagan: unga dataset (8.5 GB) va Nautilus muhiti kerak, disk o'qish tezligi ham rol o'ynaydi. Ko'chirishdan oldin alohida qaror va alohida benchmark kerak.
4. To'liq ish yuki hech qaysi serverga ko'chirilmadi.

## 2. PERMUTATION_PROTOCOL v0.2 — review va ochiq savollar

### 2.1 Hujjatning ichki nomuvofiqliklari (tuzatilishi kerak, mazmun qarori emas)
1. §2 hali "n = 200 (kamida)" deydi; §10.1 bo'yicha 200 — pilot, 1 000 — maqsad, tasdiqlash bosqichi 999.
2. §3 bitta H1 blokni tasvirlaydi; §10.6 bo'yicha blok signal timeframe'iga bog'liq. Asosiy matn qayta yozilmagan.
3. §4 statistikani "kunlik net daromaddan yillik Sharpe" deb belgilaydi; simulyatsiyalar esa har trialning o'z bar chastotasidagi Sharpe'ni ishlatadi. Ikkalasi bir xil narsa emas — qaysi biri protokol ekani tanlanishi kerak.
4. §4 qaror chegarasi `p ≤ 0.10`; barcha simulyatsiyalar α = 0.05 da baholangan.

### 2.2 Ochiq metodologik savollar
| # | Savol | Holat |
|---|---|---|
| Q1 | Har timeframe uchun blok uzunligi (81 konfiguratsiyadan) | registr simulyatsiyasi kutilmoqda; tanlov qoidasi §10.6 da oldindan yozilgan |
| Q2 | Kunlik blokda null rad etish ulushi oshadimi | exploratory 30/30 da 999 permutatsiya bilan 8.0% va 10.8% (120–200 qator; har biri ≈ 2.4 SE); 199 permutatsiya bilan 3.0–3.7%. Hal qilinmagan |
| Q3 | Power: tasdiqlangan eng past power < 50% bo'lsa test diagnostika roliga tushadi | qoida yozilgan; natija yo'q |
| Q4 | Real ma'lumotda to'liqsiz haftalar: bayramlar, `SOURCE_GAP`, DST tufayli sessiya siljishi — slot bo'yicha almashtirish qanday ishlaydi | belgilanmagan. Simulyatsiyalar to'liq 24×5 haftani faraz qiladi |
| Q5 | Instrumentlar mustaqil permutatsiya qilinadimi yoki bir xil permutatsiya indeksi bilan (EURUSD–GBPUSD korrelyatsiyasini saqlash uchun) | belgilanmagan; simulyatsiyada instrumentlar mustaqil |
| Q6 | Statistika: max Sharpe o'rniga kuchliroq variant (masalan eng yaxshi 5 tasining o'rtachasi) | sinalmagan |
| Q7 | Qo'shma darvoza: permutatsiya, SPA, DSR, PBO ning har biri alohida `NOT PROVEN` bersa, umumiy power qancha | hisoblanmagan |
| Q8 | Hisob xarajati: 999 permutatsiya ≈ 8 600 yadro-soat (tick darajasida, pastki chegara) | optimallashtirish variantlari §10.2 da; hech biri isbotlanmagan |
| Q9 | Sintetik o'rinbosarlar haqiqiy strategiyalarning SL/TP va pending order mantig'ini takrorlamaydi | ma'lum cheklov; strategiya kodi yozilgach qayta sinash kerakmi — qaror yo'q |

## 3. COST_MODEL — v1.0 gacha qolgan qarorlar

### 3.1 Eskirgan yozuvlar (`COST_MODEL_SPEC.md`; fakt allaqachon bor, hujjat yangilanmagan)
1. §2: "`tick_value` bilan solishtirish — PENDING-MT5" → FACT: 1 lot uchun 1 point = 1.00 / 1.00 / 0.10 USD (`EXNESS_BROKER_SPEC.md`).
2. §4: "Stavkalar UNKNOWN (PENDING-MT5)" → FACT (nominal, 2026-11-15): EURUSD −5.6 / 0; GBPUSD −1.3 / −1.4; XAUUSD −471.7 / 0 point; uch karra chorshanba.
3. §5: "`stops_level` PENDING-MT5" → FACT: 0 point; freeze level 0.

### 3.2 Qarorlar
| # | Qaror | Bog'liqlik | Taklif |
|---|---|---|---|
| C1 | Swap amalda yechiladimi; komissiya 0 mi | demo test (dushanba va chorshanba 22:00 UTC rollover) | test natijasini kutish |
| C2 | Qabul mezoni qaysi swap ko'rinishiga tayanadi (0 / joriy / ×2) | C1 | swap-free status savdo faolligiga bog'liq bo'lgani uchun — joriy stavka (SWAP-CURRENT); SWAP-0 faqat ma'lumot uchun |
| C3 | Oltin slippage birligi | provenance §6 | 0.5 × joriy spread (realistik), 1.5 × (og'ir) |
| C4 | FX slippage: 1 pip har bajarilishga | D-045 | o'zgarishsiz |
| C5 | Administration fee (UNKNOWN) | Client Agreement matni | alohida ssenariy ochilmaydi; SWAP-2X uni qoplaydi deb yoziladi va UNKNOWN deb belgilanadi |
| C6 | Oltinda darajaga 1.5 spreaddan yaqin signallar `MARGINAL` | `VALIDATION_PLAN` §15 | qabul (diagnostika) |
| C7 | Margin: yelka 1:100, margin call 30%, stop out 0% modelga kiradimi | broker spec | kiradi; pozitsiya hajmi 1% risk qoidasida bo'lgani uchun amalda cheklovchi emas — testda tekshiriladi |
| C8 | Gap ijrosi konvensiyasi (K1: MT5 tick narxida, Nautilus limit narxida to'ldiradi) | Gate 2 | modelda bitta qoida tanlanishi kerak; taklif — tick narxi (pessimistik tomon) |
| C9 | Tarixiy swap noma'lumligi | — | uch ko'rinish bilan chegaralanadi; `SWAP-SENSITIVE` bayrog'i saqlanadi |

C1 bajarilmaguncha v1.0 muzlatilmaydi. C3–C9 ni hozir hal qilish mumkin.

## 4. Simulyatsiya holati (20:19)
10 worker faol, har biri 76.5 daqiqa CPU; xatolik yo'q; natija fayllari hali yozilmagan (2 yillik bosqich oxirida yoziladi). ETA: 2 yillik 20:28–20:50; 4.75 yillik 22:35–23:25.

## 5. Bitta replay'da 20 variant — HSM benchmarki (2026-11-15 21:00, FACT)

Vosita: `repos/VektoriX/scripts/bench_multi_replay.py`; xom chiqish: `data/reports/bench/hsm_multi_replay_2026-11-15.txt`. Ma'lumot: EURUSD 2017-10, 1 163 181 tick. Yuk: Gate 2 uslubidagi skriptli orderlar (har variantda 8 order, SL/TP bilan) — strategiya emas. Nautilus 1.231.0, Python 3.12, HSM.

| Rejim | Wall, s | Shundan tick obyektlarini qurish | Replay | Peak RAM |
|---|---|---|---|---|
| 1 variant, 1 replay | 9.41 | 2.11 | 7.19 | 767 MB |
| 20 variant, **bitta** replay | 22.06 | 2.34 | 19.49 | 766 MB |
| 20 variant, **20 ta alohida** replay (etalon) | 173.25 | 31.98 | 140.27 | 800 MB |

- **Tenglik:** ikkala rejimda fill digest bir xil (`a0f12810767a1362`, 320 fill) — barcha worker sonlarida.
- **Tezlashish: 7.9 barobar** (173.25 / 22.06). Har qo'shimcha variant replay vaqtiga ≈ 0.65 s qo'shadi (yakka replay 7.19 s ning ≈ 9% i).
- **Masshtab:** 1 → 8 workerda soatiga variant-replay: bitta replay rejimi 3 107 → 22 447 (samaradorlik 0.90); alohida rejim 419 → 3 288.
- **RAM:** worker boshiga ≈ 770 MB (tick obyektlari); 32 worker ≈ 25 GB.

Cheklovlar (bu raqamni haqiqiy strategiyalarga ko'chirib bo'lmaydi):
1. Skriptli orderlarning har tickdagi ishi juda kichik (sanagich va lug'at qidiruvi). Haqiqiy strategiyada bar qurish, indikator va order mantiqi har variant uchun har tickda bajariladi — tezlashish kichikroq bo'ladi; qancha — o'lchanmagan.
2. Bitta oy, bitta instrument (5 xonali); oltin sinalmagan.
3. Variantlar bitta hisobni bo'lishadi; moliyaviy mustaqillik o'z daftari bilan ta'minlanadi (9 test, `tests/integration/test_multi_replay.py`); dvigatel marginni majburlamaydi.
4. Tick obyektlarini qurish (2.1–2.3 s) hozir Python siklida; alohida optimallashtirilmagan.
