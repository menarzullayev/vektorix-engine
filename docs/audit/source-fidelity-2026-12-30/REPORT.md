# Eski sinovlarda qoida manbadan to'g'ri ko'chirilganmi (2026-12-30)

Kod: `scripts/audit_source_fidelity/independent.py`, solishtirish: `compare.py` (shu papkada). Qoidalar va manbalar: `RULES.md`.
Mustaqil kod va uning bitimlari eski kod ochilmasdan **oldin** commit qilindi: `d3d6c75`. Reyestr va sinovlar soni o'zgarmadi.

## Xulosa

1. **Eski hisob-kitobga ishonsa bo'ladi.** Mustaqil kod 6 sinovning 5 tasini bitimma-bitim aynan takrorladi. Oltinchisida (`F4-GBPUSD-N60`) eski kodda xato bor, ta'siri kichik (PF 1.097 -> 1.096). Topilgan ikki nuqson tuzatilib qayta hisoblandi: **hech bir sinovning qabul yoki rad qarori o'zgarmadi** (2.3).
2. **Lekin natijalar bizning spetsifikatsiyaga tegishli, asl strategiyalarga emas.** Turtle va NR asl qoidasidan sezilarli farq qiladi. F2, F3, F4 ning tashqi manbasi umuman yo'q: ular loyihaning o'z gipotezasi.
3. "Tayyor strategiya yo'q" hukmi o'zgarmaydi: tekshirilgan 57 sinovda bitimi >= 200 bo'lganlarning eng yuqori PF qiymati 1.15.

## 1. Oltita sinov: eski va mustaqil kod

Ma'lumot, davr (2017-04...2021-12) va xarajat bir xil. 1-to'lqin: haqiqiy spread + joriy swap. F oilalari: spread x1.5 + joriy swap.

| Sinov | Bitim eski / mustaqil | Bir xil kirish | PF eski | PF mustaqil | Holat |
|---|---|---|---|---|---|
| `F2-GBPUSD-k1.0` | 176 / 176 | 176 | 1.683 | 1.683 | aynan (izoh A) |
| `T-BREAKOUT_TARGETS-H1-TP1-GBPUSD` | 105 / 105 | 105 | 1.140 | 1.140 | aynan |
| `F4-GBPUSD-N60` | 253 / 252 | 250 | 1.097 | 1.096 | **eski kod xato** (2.1) |
| `F3-XAUUSD-m1.5` | 133 / 133 | 133 | 0.857 | 0.857 | aynan |
| `T-NR-M15-INF-HARD-EURUSD` | 1490 / 1490 | 1490 | 0.720 | 0.720 | aynan |
| `T-TURTLE-D1-XAUUSD` | 39 / 39 | 39 | 0.607 | 0.607 | aynan |

"Aynan" = kirish va chiqish vaqti, narxi, stop va lot hamma bitimda teng.

**Izoh A.** Birinchi yozuvimda F2 ning 4 ta bitimida stop farq qildi (PF 1.6830 va 1.6829). **Mening xatom:** D-097 (TQ-4) bayramda erta yopilgan kunni 20 kunlik medianadan chiqarishni talab qiladi, men 24 va 31 dekabrni qoldirgan edim. Tuzatgach aynan mos.

**Qo'shimcha tekshiruv.** Shu olti qoida kodi yana 51 ro'yxatdagi sinovni qamraydi, ular ham solishtirildi: 57 tadan 46 tasi aynan mos, 11 tasidagi farq sababi 2.1 va 2.2 da. Eski odatlar mustaqil kodga qo'shilganda 57 tasi ham (17 275 bitim) aynan chiqadi, ya'ni izohlanmagan farq qolmadi.

## 2. Eski kodda topilgan xatolar

### 2.1 F4: bayram oldi kuni keyingi kunga qo'shilib ketgan

- Spetsifikatsiya V3-10: kamida bitta tick bo'lsa D1 bar bor. Eski kod F2 uchun yozilgan kunlar jadvalini ishlatgan; unda bayramda erta yopilgan kun (masalan 2018-12-24) yo'q, shuning uchun uning tick'lari keyingi barga qo'shilgan. ATR va N kunlik ishora siljigan.
- Uch dvigatel ham shu jadvalni olgan, paritet buni ko'rsata olmasdi. Kod auditi (`F1_F3_F4_CODE_AUDIT.md`, F4-01) bu joyni "mos" deb belgilagan.
- **EURUSD va GBPUSD dagi 6 sinovga tegadi.** Oltindagi 3 sinovning bitimlari o'zgarmaydi.
- Yana ikkita mayda farq xato emas, spetsifikatsiya jim joylar: 17:00:00.000 dagi tick qaysi barga tegishli va oltinda teshik oynasi.

### 2.2 1-to'lqin D1 barlari: bir soatlik soxta "yakshanba" barlari

- 2016-2019 qishlarida bozor yakshanba 16:00 Nyu-Yorkda ochilgan. Kun chegarasi 17:00 bo'lgani uchun o'sha bir soat to'liq kunlik bar deb sanalgan: EURUSD va GBPUSD da 51 tadan, diapazoni oddiy kunning taxminan 10% i. Oltinda yo'q.
- Kod spetsifikatsiyaga so'zma-so'z mos ("qisqa kunlar to'liq bar", §7.8), nuqson qoidaning o'zida.
- **Tuzatish:** bu hisobotning birinchi nusxasida men buni "juma yopilishidan keyingi, shanba barlari" deb yozgan edim. Bu noto'g'ri edi, sabab yakshanba ochilishi.

**Qaysi eski sinovlarga tegadi:**

| Daraja | Sinovlar |
|---|---|
| Bitimlar o'zgaradi (6) | Troika D1X8 EURUSD va GBPUSD (4), Turtle D1 EURUSD va GBPUSD (2) |
| Bitim va PF o'zgarmaydi, faqat kunlik Sharpe | qolgan EURUSD va GBPUSD sinovlari: 1266 kundan 34 tasi soxta. 2-to'lqinda o'lchandi, farq ko'pi bilan 1.5% |
| Umuman tegmaydi | oltin; Troika H1X192X2 va boshqa H1, M15, H4 qoidalari; F1-F4 bitimlari |

Turtle D1 (yumshoq ko'rinish): `EURUSD` PF 0.775 -> 0.752, `GBPUSD` 0.697 -> 0.699. Bitim soni 38 va 44, ya'ni 200 dan kam: qaror avvalgidek "namuna yetarli emas".

### 2.3 Tuzatilgan natijalar

Yangi sinov emas: qoida, parametr, davr, xarajat va sinovlar soni (141) o'zgarmadi, faqat kunlik barlar tuzatildi. Eski dvigatel (`84d0cde`) ishlatildi. Nazorat: tuzatishsiz yurgizilganda 6 ta ishning qaror logi saqlangani bilan aynan bir xil chiqdi.

**Troika D1X8, qabul ko'rinishi (eski / tuzatilgan):**

| Sinov | Bitim | PF | O'rtacha, USD | DD, % | Qaror |
|---|---|---|---|---|---|
| `T-TROIKA-D1X8-TP1-EURUSD` | 1274 / 1251 | 0.750 / **0.768** | -6.25 / -6.23 | 80.7 / 79.1 | RAD / RAD |
| `T-TROIKA-D1X8-TP1-GBPUSD` | 1252 / 1218 | 0.915 / **0.906** | -3.67 / -3.93 | 66.5 / 65.6 | RAD / RAD |
| `T-TROIKA-D1X8-TP3-EURUSD` | 707 / 692 | 0.583 / **0.619** | -11.58 / -11.62 | 82.3 / 81.2 | RAD / RAD |
| `T-TROIKA-D1X8-TP3-GBPUSD` | 640 / 606 | 0.840 / **0.789** | -7.64 / -9.32 | 70.9 / 72.7 | RAD / RAD |

Yumshoq ko'rinish (haqiqiy spread + swap):

| Sinov | Bitim | PF | O'rtacha, USD | DD, % |
|---|---|---|---|---|
| `T-TROIKA-D1X8-TP1-EURUSD` | 1301 / 1277 | 0.903 / **0.923** | -3.36 / -2.89 | 47.2 / 41.3 |
| `T-TROIKA-D1X8-TP1-GBPUSD` | 1277 / 1251 | 1.012 / **1.004** | 0.63 / 0.22 | 43.5 / 41.7 |
| `T-TROIKA-D1X8-TP3-EURUSD` | 735 / 717 | 0.716 / **0.742** | -9.21 / -9.05 | 69.4 / 68.9 |
| `T-TROIKA-D1X8-TP3-GBPUSD` | 643 / 634 | 0.888 / **0.840** | -5.49 / -7.10 | 65.0 / 66.1 |

Qattiq stress (SS06B) va P2 ko'rinishlarida ham hammasi zararli (`rerun_fixed_bars.txt`). To'rttalasi ham avvalgi darvozada yiqiladi: G2, PF < 1.2.

**F4, qabul ko'rinishi (eski / tuzatilgan):**

| Sinov | Bitim | PF | O'rtacha, USD | DD, % | Qaror |
|---|---|---|---|---|---|
| `F4-EURUSD-N10` | 288 / 287 | 0.833 / **0.843** | -3.62 / -3.39 | 18.9 / 18.3 | RAD / RAD |
| `F4-EURUSD-N20` | 265 / 266 | 0.800 / **0.792** | -4.73 / -4.90 | 16.9 / 17.3 | RAD / RAD |
| `F4-EURUSD-N60` | 259 / 263 | 0.855 / **0.827** | -3.57 / -4.23 | 18.9 / 20.5 | RAD / RAD |
| `F4-GBPUSD-N10` | 289 / 290 | 0.815 / **0.797** | -3.85 / -4.24 | 18.4 / 19.5 | RAD / RAD |
| `F4-GBPUSD-N20` | 268 / 267 | 0.915 / **0.937** | -2.00 / -1.47 | 12.5 / 11.2 | RAD / RAD |
| `F4-GBPUSD-N60` | 253 / 252 | 1.047 / **1.044** | 1.09 / 1.04 | 9.2 / 9.4 | RAD / RAD |
| `F4-XAUUSD-N10` | 269 / 269 | 0.785 / **0.785** | -3.77 / -3.77 | 14.3 / 14.3 | RAD / RAD |
| `F4-XAUUSD-N20` | 250 / 250 | 0.823 / **0.823** | -3.36 / -3.36 | 9.5 / 9.5 | RAD / RAD |
| `F4-XAUUSD-N60` | 241 / 241 | 0.943 / **0.943** | -1.11 / -1.11 | 9.5 / 9.5 | RAD / RAD |

**F4 xatosi hech bir sinovning qarorini o'zgartirmaydi:** 9 tasi ham G2 da yiqilgan va yiqiladi. Bitta ichki o'zgarish bor: `F4-EURUSD-N60` endi pasayish darvozasidan (G4, 20%) ham o'tmaydi.

## 3. Bizdagi qoida asl manbadan qayerda farq qiladi

Quyidagi raqamlar farq hajmini ko'rsatadi. Bular ro'yxatdan o'tgan sinov emas; tanlash uchun ishlatilsa, yangi sinov sifatida yozilishi kerak.

| Sinov | Qoida varianti | Bitim | PF |
|---|---|---|---|
| Turtle D1 XAUUSD | bizniki: kun yopilishida | 39 | 0.607 |
| | asl: kun ichida, daraja kesilganda | 52 | 0.802 |
| | + foydali yorilishdan keyin o'tkazish, 55 kunlik zaxira | 41 | 0.953 |
| | + birlik qo'shish (4 tagacha) | 132 birlik | 0.938 |
| Breakout H1 TP1 GBPUSD | bizniki: ochiq savdoda yangi signal e'tiborsiz | 105 | 1.140 |
| | asl: yangi signal eskisini almashtiradi | 115 | 1.050 |
| | + TP yopilish narxidan | 115 | 1.039 |
| NR M15 EURUSD | bizniki | 1490 | 0.720 |
| | asl chizma, bar yopilishida kirish | 1380 | 0.710 |
| | Pine sikl qoidasi bilan (INFERENCE) | 1237 | 0.819 |

- **Turtle:** Faith qoidasi kun yopilishini kutmaslikni alohida aytadi. Bizdagi 6 Turtle sinovi asl Turtle tizimini **sinamagan**. Bu ataylab qilingan va hujjatda bor (SS-12, SS-13), lekin natijani "Turtle ishlamaydi" deb o'qib bo'lmaydi.
- **Breakout Targets:** signal, quti, stop formulasi to'g'ri ko'chirilgan. Farq bitta: ochiq savdo paytidagi yangi signal. Asl qoida bilan bu nomzod **yomonlashadi** (1.14 -> 1.05).
- **NR:** Pine hujjatiga ko'ra ekrandagi indikator boshqa narsani hisoblaydi: setup barlarning 91% ida rost (bizda 45%), 1490 bitimdan atigi 6 tasi bir xil kirish. TradingView'da yurgizib tasdiqlanmagan. Bizdagi o'qish muallif izohidagi niyatga mos.
- **NR, kichik farq:** ochiq pozitsiya paytida kesilgan daraja keyin bozor narxida kirish bergan (16 bitim); ularsiz PF 0.709.
- **F2, F3, F4:** Gao va boshq. (2018) hamda Moskowitz va boshq. (2012) boshqa qoidani sinagan (`RULES.md`). Bu natijalar maqolalarni na tasdiqlaydi, na rad etadi.

## 4. Qaysi oilani qayta sinash kerak

| Oila | Qaror |
|---|---|
| F2, F3, Breakout Targets | kerak emas, spetsifikatsiya bo'yicha hisob to'g'ri |
| F4 | qayta hisoblandi (2.3), qaror o'zgarmadi |
| Troika D1X8, EURUSD va GBPUSD (4 sinov) | qayta hisoblandi (2.3), qaror o'zgarmadi |
| Turtle | asl qoida haqida hukm kerak bo'lsa, **to'liq yangi oila** sifatida ro'yxatga olib sinash |
| NR | avval indikatorni TradingView'da bir marta ochib 3-bo'limdagi farqni tasdiqlash, keyin qaror |
| Qoidasi mustaqil tekshirilmagan: F1 (9), Troika (12), NR 20 bar va CLOSEBAS (18) | bu ish ularni qamramadi |

## 5. Oldingi auditga tuzatish

`docs\audit-2026-12-30\AUDIT.md` da 2-to'lqin bitim loglari "topilmadi" deyilgan. Ular bor: `<PROJECT_ROOT>\vxbench-archive-20261127\vxbench\queue\current\res` (612 ta `.trades.csv.gz`). Demak u yerdagi TAXMIN DSR qiymatlarini haqiqiy bitimlardan hisoblash mumkin.

## Cheklovlar

- Troika qayta hisobi eski Troika kodi bilan qilindi. Barlar tuzatilgan, lekin Troika qoidasining o'zi mustaqil qayta yozilmagan.
- Tick ma'lumoti va xarajat jadvali ikkala tomonda bitta; ulardagi xato bu tekshiruvda ko'rinmaydi.
- Mustaqil kod manba jim joylarda spetsifikatsiya qarorlarini oldi, aks holda bitimlarni solishtirib bo'lmasdi.
- F3 uchun ilhom manbasi (Nagel 2012) matni ochilmadi. Pine'da teng pivotlar qoidasi hujjatda topilmadi; ikkala variantda 1 ta bitim farq qiladi (PF 1.138).
