# ChatGPT "to'liq holat tahlili" — tekshiruv (2026-11-15)

Manba: `D:\chatgpt\global.txt` (781 satr). Har bir da'vo ish maydonidagi hujjat yoki o'lchov bilan solishtirildi. Model fikri dalil emas; bu yerda faqat fayllarda topilgani yozilgan.

## 1. To'g'ri (hujjat bilan mos)

| Da'vo | Dalil |
|---|---|
| 539 EA, 206 indikator, 14 / 50 manba kodli, 466 faqat kompilyatsiya qilingan, DLL/EXE bilan kelgan 13 EA | `EA_CATALOG.md` §1 |
| 94 manba fayl, eksfiltratsiya topilmagan; yagona xavfsizlik High `mt4R.mqh`; binarlar 1 Critical, 7 High, bloklangan | `SECURITY_AUDIT.md` §1 |
| 119 Pine skript | `STRATEGY_RESEARCH.md`, `SECURITY_AUDIT.md` |
| VektoriX auditi 29 topilma (4 Critical, 8 High); engine/clock/risk saqlanadi, runner qayta yoziladi, ICT adapter karantinda | `VEKTORIX_AUDIT.md` §6, `decisions.md` D-003 |
| Nautilus 1.231, Python 3.13 | `decisions.md`, o'rnatilgan versiya |
| 731.32 mln tick, 729.53 mln dublikatsiz, 390 ZIP, 9.04 GB | `DATA_QUALITY_REPORT.md`, manifest |
| Daraja A 345 fayl / daraja B 45 fayl | siyosat §2 |
| 181 teshik: 150 HistData'da bor, 31 ikkalasida jim; >24 soatlik 7 tasining hammasi HistData'da qoplangan | `CROSS_SOURCE_COMPARISON.md` §4 |
| Narx farqi medianasi, p99 va korrelyatsiya oraliqlari | o'sha hisobot §1 |
| HistData: 2016–2018 AQSh DST, 2019+ Yevropa DST; 2026 da 44 467 tartibsiz qator (43 179 tasi oltin); 2023 qamrov bo'shliqlari | o'sha hisobot §3, §5 |
| `cross_checked` ma'nosi va chegaralari; Parquet'da `unverified_source=true` qolgan | `DATASET_PROVENANCE.md` §10 |
| 20 variant × 3 instrument = 60 trial (2 / 4 / 6 / 8) | `TRIAL_REGISTRY.json` (6 / 12 / 18 / 24) |
| IS / OOS / hold-out oynalari; PF ≥ 1.1, DD ≤ 20%, DSR > 0.95, PBO < 0.3 | `VALIDATION_PLAN.md` §7, §11 |
| Kapital 10 000 / 1 000 USD, 1% risk, stress: spread ×1.5 + 7 USD/lot + 1 pip | `STRATEGY_SPECIFICATIONS.md` §7 SS-04, SS-06 |
| Ochiq: doji qoidasi INFERENCE, swap qiymatlari, Troika PDF o'qilmagan, instrument spetsifikatsiyasi | spetsifikatsiya §7.3 |
| MT5 real-tick rejimi daqiqa bariga zid tick'larni tashlashi mumkin | `MT5_CUSTOM_SYMBOL_DESIGN.md` A10, A15 |

## 2. Noto'g'ri yoki eskirgan

| Da'vo | Haqiqat |
|---|---|
| "CLOCK_DRIFT 37 va 47 orasida tafovut bor" (Risk #2, Priority 1) | **Tafovut yo'q.** 47 = haftalik skanda siljishi ≠ 0 bo'lgan barcha instrument-oylar; ulardan 37 tasi daraja A (belgi oladi), 10 tasi daraja B (belgi olmaydi, siyosat §4a). Hisobot matni buni aniq aytmagan edi — jumla qo'shildi |
| "Bar chegarasiga ta'siri hali o'lchanmagan" (Risk #5, Priority 2) | **O'lchangan** (D-034, `CLOCK_DRIFT_BAR_IMPACT.md`): FX barlarining 1.6–4.1 foizida Close, 0.15–0.44 foizida High/Low ≥ 1 pip o'zgaradi |
| "Data Acceptance Policy v1.3" | Hozir v1.5 (v1.4: bar ta'siri natijasi; v1.5: izoh). Qoidalar v1.2 dan beri o'zgarmagan |
| "15 fixture, 29 golden test, 412 test" | Hozir 16 fixture, 30 golden + 6 bar + 46 oflayn test, jami 465 (commit `39c1334`) |
| "Import EA kompilyatsiyasi, cross-engine comparison — kutilmoqda" | Kod yozilgan (test EA, import skripti, solishtirish skripti); kompilyatsiya va ishga tushirish kutilmoqda. Solishtirish hozir `BLOCKED` qaytaradi |
| "`$7/lot` bir tomonga yoki round-turn ekani aniq yozilishi kerak" | Yozilgan: **round-turn** (SS-06, GT-08 fixture) |
| "NR favqulodda SL: quti balandligining qo'shimcha 2 baravari" | Aniqrog'i: kirish chegarasidan 2× quti, ya'ni qarama-qarshi chegaradan yana 1 quti (SS-29, D-029) |
| "Alohida Windows user kerak" | Foydalanuvchi qarori bilan bekor qilindi (D-036) |

## 3. ChatGPT ko'rmagan yangi topilma
- Nautilus 1.231 ichki bar agregatori bar chegarasidagi tick'ni yopilayotgan barga beradi; hech bir sozlama buni tuzatmaydi (D-035). Daraja B da barlarning 73–86 foizida Close farq qiladi. Strategiyalar barni o'zi quradi.

## 4. Haqiqatan ochiq qolgan ishlar (ChatGPT to'g'ri ko'rsatgan)
1. MT5 ijro pariteti (Gate 2) — asosiy blocker.
2. Instrument spetsifikatsiyasi va xarajat modeli: kontrakt hajmi, min lot, lot qadami, tick qiymati, swap, komissiya.
3. Provenance: Exness mirror rasmiyligi va HistData asl manbasi (D-021).
4. Doji qoidasi, Troika PDF.
5. Hujjatlar mosligi — shu tekshiruvda topilgan uchta nomuvofiqlik tuzatildi: `VALIDATION_PLAN.md` dagi eski "slippage×3" ta'rifi va Dukascopy havolasi; siyosat §7 dagi eski yorliq; `TRIAL_REGISTRY.json` hali "v1.0" spetsifikatsiyaga ishora qiladi (registr faqat qo'shiladigan bo'lgani uchun o'zgartirilmadi, spetsifikatsiya v1.1 da qoidalar o'zgarmagan).
