# Jarayon permutatsiyasi protokoli

**DRAFT / NOT APPROVED.** **Versiya:** 0.2 (QORALAMA — muzlatilmagan; blok uzunligi hali tanlanmagan) · **Sana:** 2026-11-15 · **Asos:** D-048, `VALIDATION_PLAN.md` §14.5.
**Holat:** faqat hujjat. Kod yozilmagan, birorta permutatsiya yoki backtest o'tkazilmagan. Birinchi backtestdan oldin v1.0 sifatida muzlatiladi; shundan keyin o'zgarsa — yangi versiya va sababi `decisions.md` da.

## 1. Savol va nol gipoteza

60 ta oldindan ro'yxatdan o'tgan trial ichidan eng yaxshisining IS natijasi — tanlov va tasodifning mahsuli emasmi?

**H0:** xuddi shu qidiruv (60 trial, bir xil xarajat modeli) drift, soat-hafta bo'yicha taqsimot va spread bir xil, lekin barlar orasidagi bog'liqlik yo'q bo'lgan narx qatorida ham shunday yoki undan yaxshi "eng yaxshi" natijani topadi.

Bu test strategiya foydali ekanini isbotlamaydi. U faqat H0 ni rad etish mumkinmi-yo'qligini aytadi.

## 2. Doira

| Band | Qiymat |
|---|---|
| Davr | faqat IS: 2017-04 … 2021-12. OOS va hold-out permutatsiya qilinmaydi va ochilmaydi |
| Dvigatel | faqat Nautilus (MT5 da takrorlanmaydi) |
| Instrumentlar | EURUSD, GBPUSD, XAUUSD — har biri alohida permutatsiya qilinadi |
| Triallar | `TRIAL_REGISTRY.json` dagi 60 trialning hammasi, har permutatsiyada, o'zgarishsiz |
| Xarajat | asosiy (base) ssenariy; SS-06A/B bu testga kirmaydi |
| Takrorlar | n = 200 (kamida). Kamaytirish faqat foydalanuvchi qarori bilan va natijalarni ko'rishdan oldin |

## 3. Permutatsiya sxemasi

Strategiyalar tick oladi va barlarni o'zi quradi, shuning uchun permutatsiya **bar bloklari** darajasida qilinadi, bar ichidagi tick yo'li butunligicha ko'chadi.

1. **Blok o'lchami `PERM_BAR`:** registrdagi eng kichik signal timeframe'i (birinchi to'lqinda H1 deb kutilmoqda — v1.0 da registrdan o'qib yoziladi). Bloklar server vaqti (UTC) to'rida.
2. Har bir blok `k` uchun uch narsa ajratiladi (mid = (bid + ask) / 2):
   - **gap:** `g_k = ln(open_k / close_{k−1})`;
   - **tana:** blok ichidagi har tick uchun `r_{k,i} = ln(mid_i / open_k)`, blok boshidan vaqt siljishi `τ_{k,i}` va spread `s_{k,i}`;
   - **slot:** haftaning soati (0…167), blok boshlanish vaqtidan.
3. **Aralashtirish:** gap'lar o'zaro, tanalar o'zaro, bir-biridan mustaqil — lekin **faqat bir xil slot ichida** (dushanba 10:00 tanasi faqat boshqa dushanba 10:00 tanasi bilan almashadi). Shu bilan sessiya ichidagi volatillik va spread mavsumiyligi, dam olish kuni gap'lari o'z joyida qoladi.
4. **Qayta qurish:** `open'_k = close'_{k−1} · exp(g'_k)`; `mid'_{k,i} = open'_k · exp(r'_{k,i})`; `bid' = mid' − s'/2`, `ask' = mid' + s'/2`, instrument tick o'lchamiga yaxlitlanadi; tick vaqti = manzil blokining boshi + `τ'`. Birinchi narx asl qatordagidek.
5. Bo'sh bloklar (ticksiz soatlar) o'z o'rnida bo'sh qoladi; gap'lar to'ldirilmaydi.

**Nima saqlanadi:** umumiy log-o'zgarish (drift), har slotdagi tana va gap taqsimoti, tick soni, spread to'plami, sessiya tuzilishi.
**Nima buziladi:** barlar orasidagi ketma-ket bog'liqlik — momentum, qaytish, slotdan tashqari volatillik klasterlari.

## 4. Statistika va qaror

- Har qator uchun `T = max` (60 trial bo'yicha) yillik IS Sharpe (kunlik net daromaddan, asosiy xarajat bilan).
- `p = (1 + #{T_perm ≥ T_asl}) / (n + 1)` (Phipson–Smyth; p hech qachon 0 bo'lmaydi).
- **Qaror (taklif):** `p ≤ 0.10` — H0 rad etiladi; aks holda natija `NOT PROVEN`. Chegara birinchi backtestgacha tasdiqlanadi va keyin o'zgarmaydi.
- Ma'lumot uchun (qarorga kirmaydi): har trialning o'z p-qiymati; null taqsimot medianasi va 95-persentili; asl qiymatning persentili.

## 5. Takrorlanuvchanlik va izolyatsiya

- **Seed:** `SHA-256("vektorix-perm-v1|<instrument>|<i>")` ning birinchi 8 bayti, `i = 1…n`. Seed'lar va har qatorning nazorat yig'indisi hisobotga yoziladi.
- **Izolyatsiya:** permutatsiya qilingan qatorlar `data/permuted/` ostida, metadata'da `synthetic = true`; `data/curated/` ga hech narsa yozilmaydi; asl Parquet, ZIP va manifest o'qiladi xolos. Har o'tkazuv oldidan manifest SHA-256 tekshiriladi.
- **Kesh:** permutatsiya o'tkazuvlari asl ma'lumotning bar/indikator keshidan foydalanmasligi test bilan tekshiriladi (kesh kaliti qator hash'ini o'z ichiga oladi).
- **Trial byudjeti:** har permutatsiyada aynan 60 trial; kam yoki ko'p bo'lsa o'tkazuv bekor.

## 6. Har permutatsiya qatori uchun majburiy tekshiruvlar

| # | Tekshiruv | Tolerans |
|---|---|---|
| 1 | tick soni = asl | aniq |
| 2 | umumiy log-o'zgarish = asl | 1e-9 (yaxlitlashdan oldin) |
| 3 | spread to'plami = asl | aniq (yaxlitlashdan oldin) |
| 4 | bid < ask, narxlar musbat | aniq |
| 5 | vaqt belgilari qat'iy kamaymaydi; bloklar to'ri asl bilan bir xil | aniq |
| 6 | har slotdagi tanalar to'plami = asl | aniq |
| 7 | identik permutatsiya (aralashtirishsiz) asl qatorni qaytaradi | tick o'lchamigacha |

## 7. Ma'lum cheklovlar

1. Volatillik klasterlari slotdan tashqarida buziladi — null "tinchroq" bozor bo'lishi mumkin; trendga ergashuvchi strategiya uchun bu H0 ni rad etishni osonlashtirishi ham, qiyinlashtirishi ham mumkin. Shuning uchun bu test DSR, PBO va SPA ni **almashtirmaydi**.
2. Instrumentlar mustaqil permutatsiya qilinadi — instrumentlararo korrelyatsiya buziladi. Triallar instrument bo'yicha alohida bo'lgani uchun `T` ga ta'siri cheklangan, lekin nolga teng emas.
3. Oltinda tick narxi broker oqimiga nisbatan `UNRESOLVED` (`BROKER_TICK_PROVENANCE.md`) — permutatsiya buni tuzatmaydi ham, yomonlashtirmaydi ham.
4. CLOCK_DRIFT oylari IS ichida bor; permutatsiya ularni boshqa slotlarga ko'chirmaydi (slot saqlanadi), lekin shu oylarning tanalari boshqa oylarga tushishi mumkin.
5. **Hisob vaqti noma'lum:** 60 × 200 = 12 000 IS backtest × 3 instrument-qator. v1.0 dan oldin bitta permutatsiyada vaqt o'lchanadi; sig'masa — n yoki sxemani o'zgartirish faqat foydalanuvchi qarori bilan, natijalarni ko'rishdan oldin.

## 8. Trial Registry bilan munosabat

Permutatsiya o'tkazuvlari — diagnostika; DSR dagi N ga kirmaydi, chunki ularning natijasiga qarab hech narsa tanlanmaydi. Agar permutatsiya natijasidan keyin trial, parametr yoki sxema o'zgartirilsa — har o'zgarish yangi trial va bu protokol yangi versiya oladi.

## 9. v1.0 gacha ochiq savollar

1. `PERM_BAR` — registrdan aniq qiymat.
2. Qaror chegarasi (0.10 taklif).
3. Statistika: Sharpe o'rniga net expectancy kerakmi (taklif: Sharpe, chunki DSR bilan bir o'lchovda).
4. Hisob vaqti o'lchovi va n.

## 10. v0.2: qarorlar va sintetik tekshiruv (D-051, 2026-11-15)

### 10.1 Foydalanuvchi qarorlari
- **Takrorlar soni:** 200 — faqat pilot va to'g'rilik testi; **1 000 — optimallashtirishdan keyingi maqsadli yakuniy hajm**; 5 000 — majburiy emas. §2 dagi "n = 200 (kamida)" shu bilan almashtiriladi. p-qiymat qadami: 1/201 = 0.00498 va 1/1001 = 0.001.
- **Har permutatsiyada barcha 60 trial qayta hisoblanadi** va max IS Sharpe qayta olinadi; faqat dastlabki eng yaxshi trialni permutatsiya qilish taqiqlanadi. Trial tanlash mexanizmi o'zgarmaydi.
- **Blok uzunligi (H1) tasdiqlanmagan** — quyidagi natijalar yetarli emas (10.3).
- Optimallashtirilgan hisoblash yo'li to'liq tick darajasidagi etalon bilan ekvivalentligi isbotlanmaguncha ishlatilmaydi.

### 10.2 Hisob xarajati (o'lchangan, pastki chegara)
`research/tools/permutation_cost_estimate.py` → `data/reports/permutation_cost_estimate.json`. Gate 2 replay tezligi (mediana 141 851 tick/s, strategiya mantiqisiz) va IS tick soni (EURUSD 57.5 mln, GBPUSD 65.3 mln, XAUUSD 97.2 mln) dan: bitta permutatsiya (60 trial) ≈ **8.6 yadro-soat**. 18 yadroda: 200 → ≈ 4 kun; 1 000 → ≈ 20 kun; 5 000 → ≈ 100 kun. Haqiqiy vaqt kattaroq bo'ladi (bar qurish, indikatorlar, permutatsiya qatorini yaratish, disk).

Kamaytirish variantlari (tahlil, hech biri joriy qilinmagan):
| Variant | Kutilgan foyda | Ekvivalentlik xavfi |
|---|---|---|
| Bir replay'da bir instrumentning 20 variantini birga hisoblash (tick oqimi bir marta o'qiladi) | ≈ 10–20× | past — natija tick darajasida bir xil bo'lishi kerak; trial-ma-trial solishtirish bilan isbotlanadi |
| Oltin ulushini kamaytirish yo'q; lekin signal bo'lmagan davrlarda tickni o'tkazib yuborish | 2–5× | o'rta — SL/TP va trailing har tickda tekshirilishi shart bo'lgan strategiyalarda noto'g'ri |
| Bar darajasidagi surrogat dvigatel (tick o'rniga M1 OHLC + spread) | ≈ 100× | yuqori — bar ichidagi tartib; faqat asl ma'lumotda trial-ma-trial ekvivalentlik va permutatsiyalarning tasodifiy 5% ida tick etaloni bilan tekshiruvdan keyin |
| Ikki bosqich: surrogat bilan 1 000, eng chekka 10% ini tick etalonida qayta hisoblash | ≈ 10× | o'rta — p-qiymatga ta'siri alohida isbotlanishi kerak |

### 10.3 Sintetik tekshiruv natijalari
`research/tools/permutation_scheme_sim.py` → `data/reports/permutation_scheme_sim.json`. Bozor ma'lumoti va strategiya kodi ishlatilmagan: 200 sintetik qator × 99 permutatsiya, har qatorda 12 480 H1 bar (2 yil), 60 ta MA-kesishuv qoidasi, statistika — eng yaxshi Sharpe; har permutatsiyada 60 qoidaning hammasi qayta hisoblangan. 200 qatorda ulush xatosi ≈ ±1.5–2.5 foiz punkt.

| Dunyo | Blok | Rad etish, α = 0.05 | α = 0.10 | Permutatsiyadan keyin acf(r, 1) | acf(|r|, 1) |
|---|---|---|---|---|---|
| Null, mustaqil | H1 | 6.0% | 11.0% | −0.003 | 0.14 |
| Null, mustaqil | kun | 4.5% | 10.0% | 0.001 | 0.14 |
| Null, mustaqil | hafta | 5.0% | 11.0% | 0.001 | 0.14 |
| Null, GARCH (asl acf(|r|,1) = 0.30) | H1 | 5.0% | 11.5% | −0.001 | 0.11 |
| Null, GARCH | kun | 5.5% | 14.0% | 0.001 | 0.29 |
| Null, GARCH | hafta | 5.0% | 12.5% | 0.001 | 0.30 |
| Alpha AR(1) = 0.03 | H1 | 10.0% | 14.5% | −0.002 | 0.11 |
| Alpha AR(1) = 0.03 | kun | 8.0% | 16.5% | 0.031 | 0.30 |
| Alpha AR(1) = 0.03 | hafta | 7.5% | 14.5% | 0.032 | 0.30 |
| Alpha AR(1) = 0.06 | H1 | 18.0% | 27.5% | 0.002 | 0.11 |
| Alpha AR(1) = 0.06 | kun | 7.5% | 11.5% | 0.065 | 0.30 |
| Alpha AR(1) = 0.06 | hafta | 5.5% | 11.0% | 0.066 | 0.31 |

O'qilishi:
- **False positive (FACT, shu sintetik dunyolarda):** uchala blok uzunligida nominal darajaga yaqin, volatillik klasteri bor nullda ham. H1 blok klasterni buzadi (0.30 → 0.11), lekin bu yerda soxta rad etishni ko'paytirmadi.
- **Power (FACT):** kunlik va haftalik blok kiritilgan bog'liqlikni **o'zi bilan olib o'tadi** (acf 0.065 saqlanadi), shuning uchun null taqsimot ham alpha'ni o'z ichiga oladi va test uni ko'rmaydi (5.5–7.5%). H1 blok uni buzadi va 18% holatda topadi.
- **Umumiy qoida (INFERENCE):** test faqat blokdan **uzunroq** gorizontdagi bog'liqlikka sezgir. Blok qanchalik uzun bo'lsa, volatillik tuzilishi shuncha yaxshi saqlanadi, lekin qisqa gorizontli ustunlik shuncha ko'rinmay qoladi.
- **Power umuman past (FACT):** eng yaxshi holatda ham 18–27%. Sabab bo'lishi mumkin: qator 2 yil (IS 4.75 yil), alpha kuchsiz, 60 MA qoidasi lag-1 bog'liqlikni yomon ushlaydi. Bu test "ustunlik yo'q"ni isbotlamaydi — rad eta olmaslik `NOT PROVEN`, "yo'q" emas.

### 10.4 Hali tekshirilmagan (v1.0 gacha)
1. Ko'p kunlik trend ko'rinishidagi alpha (Turtle D1/H4 foydasining manbai) — kunlik blok uni buzadimi va power qancha.
2. Power'ning qator uzunligiga bog'liqligi (2 yil va 4.75 yil).
3. Strategiya timeframe'iga qarab blok: H1 strategiyalar uchun H1, D1/H4 strategiyalar uchun kun — bitta umumiy `T` statistikasi bilan qanday birlashadi.
4. 999 permutatsiyada o'lcham (99 da p qadami 0.01).
5. Slot ichida aralashtirish o'rniga oddiy aralashtirish bilan farq.

### 10.5 Ikkinchi sintetik tekshiruv: ko'p kunlik trend alpha (D-053, 2026-11-15)

`research/tools/permutation_trend_sim.py` → `data/reports/permutation_trend/*.json`. Bozor ma'lumoti va strategiya kodi yo'q. Har dunyoda GARCH volatillik klasteri va soat-hafta profili bor. Trend alpha: yashirin drift rejimlari (ishora ±1, o'rtacha davomiyligi 10 kun), drift bar boshiga 0.02σ (kuchsiz) yoki 0.04σ (kuchli). Qidiruv: 60 ta MA-kesishuv, kunlik masshtabdagi oynalar (tez 1–10 kun, sekin 5–150 kun); har permutatsiyada **60 qoidaning hammasi** qayta hisoblanib max Sharpe qayta olingan. 199 permutatsiya; 2 yillik qatorlar 200 ta, 4.75 yillik qatorlar 150 ta. Ulush xatosi ≈ ±2–4 foiz punkt.

Rad etish ulushi, α = 0.05 (qavsda α = 0.10):

| Dunyo | Qator | H1 blok | Kunlik blok | Haftalik blok |
|---|---|---|---|---|
| Null | 2 yil | 4.0% (10.0%) | 3.5% (10.0%) | 6.0% (10.5%) |
| Null | 4.75 yil | 4.7% (11.3%) | 5.3% (11.3%) | 5.3% (10.7%) |
| Trend kuchsiz | 2 yil | 5.5% (8.0%) | 5.5% (9.0%) | 5.0% (9.0%) |
| Trend kuchsiz | 4.75 yil | 13.3% (20.0%) | 14.7% (19.3%) | 10.0% (18.0%) |
| Trend kuchli | 2 yil | 24.5% (37.0%) | 21.5% (34.5%) | 13.5% (27.5%) |
| Trend kuchli | 4.75 yil | 36.7% (48.0%) | 36.0% (46.7%) | 22.0% (32.7%) |

Permutatsiyadan keyingi acf(|r|, 1): H1 blok 0.11, kunlik 0.30, haftalik 0.30 (asl 0.30).

O'qilishi:
- **False positive (FACT):** oltita null katakning hammasi nominal darajada (3.5–6.0%).
- **Ko'p kunlik trend uchun kunlik blok H1 blokdan yomon emas (FACT):** 36.0% va 36.7% (kuchli, 4.75 yil), 14.7% va 13.3% (kuchsiz) — farq o'lchov xatosi ichida. Shu bilan birga kunlik blok volatillik klasterini saqlaydi, H1 blok buzadi.
- **Haftalik blok power yo'qotadi (FACT):** 22.0% (kuchli, 4.75 yil) — rejimlar o'rtacha 10 kun davom etgani uchun haftalik blok trendning bir qismini o'zi bilan olib o'tadi.
- **Qator uzunligi muhim (FACT):** 2 yildan 4.75 yilga o'tganda power 24.5% → 36.7% (kuchli) va 5.5% → 13.3% (kuchsiz).
- **Power baribir past (FACT):** eng yaxshi holatda ham 37%. Kuzatilgan eng yaxshi Sharpe medianasi 1.13, null medianasi 0.65 bo'lgan dunyoda test uch holatdan ikkitasida rad eta olmaydi. Demak `p > chegara` "ustunlik yo'q" degani emas.

10.3 bilan birga (INFERENCE): blok signal gorizontidan qisqa bo'lishi shart. Qisqa gorizontli bog'liqlikni (H1 darajasi) faqat H1 blok ko'radi; ko'p kunlik trendni H1 va kunlik blok bir xil ko'radi; haftalik blok ikkalasida ham yutqazadi.

**Taklif (tasdiqlanmagan):** haftalik blok variantlardan chiqarilsin. Tanlov ikki variant orasida qoladi: (a) hamma strategiya uchun H1 blok — sodda, bitta `T`, lekin volatillik klasteri buziladi; (b) strategiya timeframe'iga qarab — H1 strategiyalar (Troika) uchun H1, D1/H4 strategiyalar (Turtle) uchun kunlik blok; bunda `T` instrument × blok guruhlari bo'yicha alohida hisoblanadi yoki bir xil permutatsiya indeksida birlashtiriladi — bu hali ishlab chiqilmagan.

Hali tekshirilmagan: Donchian tipidagi qoidalar (bu yerda MA-kesishuv), 999 permutatsiya, slotsiz aralashtirish, power'ni oshirish yo'llari (boshqa statistika — masalan 60 trial o'rtacha Sharpe yoki eng yaxshi 5 tasining o'rtachasi).

### 10.6 To'rtinchi tekshiruv: registrning haqiqiy tarkibi — reja va tanlov qoidasi (D-054, 2026-11-15; natijalardan OLDIN yozilgan)

**Nega:** 10.3 va 10.5 dagi qidiruvlar (60 bir xil MA qoidasi; 30/30 aralash) `TRIAL_REGISTRY.json` tarkibini aks ettirmagan. 30/30 natijalari (`data/reports/permutation_mixed/`) saqlanadi va **exploratory benchmark** deb belgilanadi; ular v1.0 uchun asos emas.

**Registr tarkibi (FACT, `TRIAL_REGISTRY.json`):** M15 — 21 (NR 12, Breakout 9); H1 — 33 (NR 12, Breakout 9, Troika 12); H4 — 3 (Turtle); D1 — 3 (Turtle). Har instrumentga 20 trial × 3 instrument.

**Simulyatsiya:** `research/tools/permutation_registry_sim.py` → `data/reports/permutation_registry/`. M1 asosli sintetik qator, 3 mustaqil instrument, aynan shu tarkib; strategiyalar o'rnida sintetik o'rinbosarlar (loyihaning strategiya kodi emas). Har permutatsiyada 60 trialning hammasi o'z signal timeframe'iga biriktirilgan blok bilan qayta hisoblanadi va **bitta** `T = max Sharpe` olinadi; guruh p-qiymatlari keyin birlashtirilmaydi. Blok nomzodlari: M15 → M1/M5/M15; H1 → M5/M15/H1; H4 → M15/H1/H4; D1 → H1/H4/D1 (81 konfiguratsiya, bir xil permutatsiyalardan). Dunyolar: mustaqil null; GARCH null; qisqa alpha (4 soatlik rejimlar); ko'p kunlik trend alpha; Donchian 20/10 yo'nalishidagi drift. Uzunlik: 2 va 4.75 yil. Diagnostika: 199 permutatsiya, 100 va 60 qator; seed 101, 102 (2 yil) va 201, 202 (4.75 yil). **Yakuniy tekshiruv: 999 permutatsiya** — bu son natijalarni ko'rishdan oldin belgilandi.

**Tanlov qoidasi (81 konfiguratsiyadan tanlashning o'zi ham tanlov — shuning uchun qoida oldindan yoziladi):**
1. **Saralash (diagnostika bosqichi):** konfiguratsiya nomzod bo'lib qoladi, agar ikkala null dunyoda va ikkala uzunlikda α = 0.05 dagi rad etish ulushi `0.05 + 2·SE` dan oshmasa (`SE = sqrt(0.05·0.95 / qatorlar soni)`).
2. **Tartiblash:** qolganlar orasida uch alpha dunyosi bo'yicha **eng past** power (4.75 yil, α = 0.05) eng yuqori bo'lgani birinchi. Farq 2·SE ichida bo'lsa — teng deb hisoblanadi.
3. **Tenglikda:** bloklari **uzunroq** konfiguratsiya afzal (bozor tuzilishi ko'proq saqlanadi); yana teng bo'lsa — barcha timeframe'da "blok = signal timeframe'idan bir pog'ona past" bo'lgan sodda qoida.
4. **Tasdiqlash (alohida bosqich):** tanlangan **bitta** konfiguratsiya yangi seed'lar bilan (301+), 999 permutatsiyada, yangi qatorlarda qayta sinaladi. Faqat shu tasdiqlash natijasi hisobotga "false positive / power" sifatida kiradi; saralash bosqichi raqamlari — tanlov uchun, isbot uchun emas.
5. **Muvaffaqiyatsizlik sharti:** tasdiqlashda null rad etish ulushi `0.05 + 2·SE` dan oshsa — konfiguratsiya rad etiladi va protokol DRAFT bo'lib qoladi.
6. **Rolni pasaytirish sharti:** tasdiqlangan konfiguratsiyaning eng past power'i (4.75 yil, α = 0.05) **50% dan kam** bo'lsa, permutatsiya testi majburiy darvoza bo'lmaydi — `VALIDATION_PLAN` §14.7 da roli "diagnostika" ga o'zgartiriladi (natija hisobotda ko'rsatiladi, `NOT PROVEN` bermaydi). 50% chegarasi — oldindan tanlangan konvensiya.

**Ma'lum cheklovlar:** sintetik o'rinbosarlar haqiqiy strategiyalarning SL/TP, pending order va xarajat mantig'ini takrorlamaydi; 60–100 qatorda SE ≈ 2.2–2.8 foiz punkt (null) va 5–6 foiz punkt (power); instrumentlar mustaqil (haqiqatda EURUSD va GBPUSD korrelyatsiyali).

### 10.7 Hisoblash benchmarki (reja)
`research/tools/bench_permutation.py` — bir xil qat'iy ish yuki (null_garch, 104 hafta, 12 permutatsiya, seed 4242), bir xil buyruqlar Windows va Linux'da; faqat numpy va pandas. O'lchaydi: worker bo'yicha wall va CPU vaqti, CPU/wall nisbati, peak RSS, 1/2/4/6+ worker masshtabi, BLAS thread'lari 1 ga bog'langan va bog'lanmagan holat, cProfile. Har worker bir xil seed ishlatadi → bir xil `digest` chiqishi shart; boshqa mashinada digest farq qilsa, natijalar takrorlanmaydi deb hisoblanadi. Benchmark bo'sh mashinada o'tkaziladi (hozirgi simulyatsiyalar tugagach). Bu sintetik ish yuki; tick darajasidagi 8.6 yadro-soat/permutatsiya bahosi alohida va unga tenglashtirilmaydi.

### 10.8 Matn tuzatishlari va qarorlar (D-055, 2026-11-15) — §2–§4 dagi eski matndan ustun

Hujjat DRAFT bo'lib qoladi. Quyidagilar §2, §3 va §4 dagi mos jumlalarni almashtiradi (asosiy matn v1.0 da qayta yoziladi):

1. **Takrorlar soni (§2 o'rniga):** pilot va to'g'rilik testi — 200; tasdiqlash va yakuniy qo'llash — **999**. "n = 200 (kamida)" jumlasi bekor.
2. **Blok (§3 o'rniga):** blok uzunligi trialning signal timeframe'iga bog'liq (M15, H1, H4, D1 uchun alohida); bitta H1 blok sxemasi bekor. Aniq qiymatlar registr tarkibidagi simulyatsiya va §10.6 qoidasi bilan tanlanadi, so'ng alohida tasdiqlanadi.
3. **Statistika birligi (§4, qaror):** 60 trialning hammasi uchun **kunlik net daromaddan yillik Sharpe**; `T` — shu qiymatlarning maksimumi. Hozirgi registr simulyatsiyasi har trialning o'z bar chastotasidagi Sharpe'ni ishlatadi — shuning uchun u **saralash** uchun yaroqli, lekin **tasdiqlash bosqichi kunlik birlikda** o'tkaziladi. Ikki birlik orasidagi farq tasdiqlash hisobotida ko'rsatiladi.
4. **Qaror darajasi (§4 o'rniga, qaror):** α = **0.05**. α = 0.10 dagi natija hisobotda faqat ma'lumot uchun ko'rsatiladi. "`p ≤ 0.10`" jumlasi bekor.
5. **Instrumentlararo bog'liqlik (qaror):** hozirgi tajriba o'zgarmaydi (instrumentlar mustaqil). Tasdiqlash bosqichiga qo'shimcha tarmoq qo'shiladi: korrelyatsiyali sintetik instrumentlar va ikki variant — mustaqil permutatsiya hamda uchala instrument uchun **bir xil permutatsiya indeksi**. Bu tarmoq natijasi ham `0.05 + 2·SE` qoidasi bilan baholanadi.
6. **Baholash mexanik:** `research/tools/permutation_registry_analyze.py` §10.6 qoidasini bajaradi; u natijalar kelmasidan oldin yozilgan.
7. **Ochiq qolgan savollar:** kunlik blokda null rad etish ulushining oshishi (exploratory 30/30: 999 permutatsiyada 8.0–12.5%); real ma'lumotdagi to'liqsiz haftalar; qo'shma darvozaning umumiy power'i; hisob xarajati.

### 10.9 Registr tarkibidagi simulyatsiya: 2 yillik qatorlar (DASTLABKI, 2026-11-15 20:49)

Manba: `data/reports/permutation_registry/*_104w_199_s{1,2}.json` (har dunyoga 100 qator, 199 permutatsiya, seed 101 va 102); tahlil — `permutation_registry_analyze.py` (o'zgartirilmagan) → `data/reports/permutation_registry_analysis_104w.json`. 4.75 yillik qatorlar hali hisoblanmoqda; yakuniy tanlov ular kelgach.

| Ko'rsatkich | Natija |
|---|---|
| Null tekshiruvidan o'tgan konfiguratsiyalar | 81 dan 81 (chegara 0.05 + 2·SE = 0.094) |
| Null rad etish, "blok = signal timeframe" | mustaqil 3%, GARCH 5% |
| Power: qisqa alpha (4 soatlik rejimlar) | 12–15% |
| Power: ko'p kunlik trend alpha | 14–16% |
| Power: Donchian 20/10 yo'nalishidagi drift | 100% |
| Eng yaxshi "eng past power" | 15%; 81 konfiguratsiyaning hammasi undan 2·SE (7.1 punkt) ichida |
| Qoida bo'yicha tanlangan (teng bo'lgani uchun eng uzun bloklar) | M15 → M15, H1 → H1, H4 → H4, D1 → D1 |
| Rol qoidasi (eng past power 12% < 50%) | **faqat diagnostika** |

O'qilishi (FACT, shu sintetik dunyolarda, 2 yil):
- Blok uzunligi tanlovi natijaga deyarli ta'sir qilmadi: 81 konfiguratsiya statistik jihatdan farqlanmaydi.
- False positive nominal darajada; exploratory 30/30 da ko'ringan oshish bu yerda 199 permutatsiya bilan takrorlanmadi (999 bilan tasdiqlash bosqichida tekshiriladi).
- Test yashirin rejim ko'rinishidagi ustunlikni 2 yillik qatorda deyarli ko'rmaydi (12–16%), lekin registrdagi qoidaning o'zi yaratgan ustunlikni to'liq ko'radi (100%). Ya'ni power ustunlikning turiga kuchli bog'liq.
- 100% natija ehtiyotkorlik bilan o'qilishi kerak: Donchian dunyosida drift aynan Donchian 20/10 pozitsiyasi yo'nalishida berilgan — bu test uchun eng qulay holat, real bozor uchun dalil emas.

### 10.10 Tasdiqlash bosqichi rejasi (D-056, 2026-11-15; ishga tushirishdan OLDIN yozilgan)

Vosita: `research/tools/permutation_confirm_sim.py`. Joy: HSM, 32 workergacha (foydalanuvchi qarori). Konfiguratsiya: §10.6 qoidasi 4.75 yillik saralash natijasida tanlagan **bitta** blok to'plami (2 yillik dastlabki tanlov: M15→M15, H1→H1, H4→H4, D1→D1). Tasdiqlash boshlangach konfiguratsiya o'zgartirilmaydi.

Saralashdan farqi: statistika — **kunlik net daromaddan Sharpe**; **999 permutatsiya**; yangi sintetik qatorlar va seed'lar (301 dan boshlab, har ish uchun alohida); hech narsa tanlanmaydi.

| Tarmoq | Dunyolar | Uzunlik | Qatorlar (har dunyoga) | Maqsad |
|---|---|---|---|---|
| A — registr ko'zgusi, instrumentlar mustaqil | 2 null | 2 va 4.75 yil | 100 | false positive |
| A | 3 alpha | 2 va 4.75 yil | 60 | power |
| B — instrument 1 va 2 korrelyatsiyali (ρ = 0.7), har biri alohida permutatsiya | 2 null + trend alpha | 2 yil | 100 / 60 | korrelyatsiya false positive'ni buzadimi |
| B — xuddi shu, uchala instrumentga **bir xil permutatsiya indeksi** | 2 null + trend alpha | 2 yil | 100 / 60 | birgalikdagi permutatsiya farq beradimi |

Baholash (oldindan):
1. **False positive:** har null katakda α = 0.05 dagi rad etish ulushi `0.05 + 2·SE` dan oshmasligi kerak (100 qatorda chegara 9.4%). Biror katak oshsa — konfiguratsiya **rad etiladi**, protokol DRAFT bo'lib qoladi.
2. **Rol:** A tarmog'ida 4.75 yildagi uch alpha dunyosining eng past power'i < 50% bo'lsa — test **faqat diagnostika** (`VALIDATION_PLAN` §14.7 da roli o'zgartiriladi). ≥ 50% bo'lsa — majburiy darvoza bo'lishi mumkin (alohida qaror).
3. **Korrelyatsiya:** B tarmog'ida "alohida" variant null chegarasidan oshib, "bir xil indeks" varianti oshmasa — protokolda birgalikdagi permutatsiya majburiy bo'ladi. Ikkalasi ham chegarada qolsa — soddaroq (alohida) variant qoladi. Ikkalasi ham oshsa — konfiguratsiya rad etiladi.
4. α = 0.10 dagi natijalar faqat ma'lumot uchun.

Ma'lum cheklovlar: B tarmog'ida korrelyatsiyali instrumentlardagi kiritilgan drift `sqrt(1 − ρ)` ga kichrayadi (power A bilan to'g'ridan-to'g'ri solishtirilmaydi); 60–100 qatorda SE 2.2 punkt (null) va 5–6 punkt (power); sintetik o'rinbosarlar haqiqiy strategiya emas.

### 10.11 Saralash bosqichi — to'liq natija (2026-11-15 23:34)

Manba: `data/reports/permutation_registry/` (20 fayl: 5 dunyo × 2 uzunlik × 2 seed; 2 yil — 100 qator, 4.75 yil — 60 qator; 199 permutatsiya; bar chastotasidagi Sharpe). Tahlil: `permutation_registry_analyze.py` (o'zgartirilmagan) → `data/reports/permutation_registry_analysis_full.json`.

| Ko'rsatkich | 2 yil | 4.75 yil |
|---|---|---|
| Null tekshiruvidan o'tgan konfiguratsiyalar | 81 / 81 | 81 / 81 |
| Null rad etish, tanlangan konfiguratsiya (mustaqil / GARCH) | 3.0% / 5.0% | 3.3% / 5.0% |
| Power: qisqa alpha | 12% | 31.7% |
| Power: ko'p kunlik trend alpha | 16% | 35.0% |
| Power: Donchian yo'nalishidagi drift | 100% | 100% |

- **Tanlangan konfiguratsiya (qoida bo'yicha):** M15 → M15, H1 → H1, H4 → H4, D1 → D1. Eng yaxshi "eng past power" 36.7%; 81 konfiguratsiyaning hammasi undan 2·SE (12.4 punkt) ichida, shuning uchun tenglik qoidasi eng uzun bloklarni tanladi.
- **Rol (saralash bo'yicha):** eng past power 31.7% < 50% → **faqat diagnostika**. Yakuniy rol tasdiqlash bosqichidan keyin.
- Blok uzunligi tanlovi natijani statistik jihatdan farqlamadi; qator uzunligi esa farqladi (12–16% → 32–35%).
- Bu raqamlar tanlov uchun ishlatildi; isbot sifatida faqat tasdiqlash bosqichi raqamlari hisobotga kiradi.

**Tasdiqlash bosqichi ishga tushirildi** (2026-11-15 23:40, HSM, 32 worker): 166 ish, 1 280 qator, 999 permutatsiya, seed 301–466, ishlar ro'yxati `data/reports/confirm_jobs.json` (`make_confirm_jobs.py`). Natijalar `~/apps/vxbench/out/confirm/` da, tugagach `data/reports/permutation_confirm/` ga ko'chiriladi.

