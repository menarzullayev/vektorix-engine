# Qarorlar jurnali (trading workspace)

Har bir qaror: sana, savol, variantlar, CTO tavsiyasi, **foydalanuvchi tanlovi**, oqibatlari. Qarorlar AskUserQuestion orqali tasdiqlanadi.

---

## D-001 — Uchinchi tomon manba kodlari siyosati (2026-11-15)
- **Variantlar:** (A) litsenziya bo'yicha 3 daraja — *CTO tavsiyasi*; (B) hammasini o'qib o'rganamiz; (C) faqat tavsifdan clean-room.
- **Tanlov: B** — barcha `.mq4/.mq5/.mqh/.pine` kodlar, tijoriylari ham, mantiq darajasida o'qiladi va o'rganiladi.
- **Foydalanuvchi izohi:** "Kodni nusxalamaymiz, lekin o'rganamiz. Ular baribir foyda olib kelishiga ishonmayman. Lokal muhitda sinab ko'rib, o'zimizga analitika olamiz — o'zimizning strategiyalarimizni kuchaytirib o'lchash uchun."
- **Oqibatlar / chegaralar:**
  - Uchinchi tomon kodi VektoriX/trading-lab repolariga **ko'chirilmaydi**; o'z implementatsiyamiz mantiq tavsifidan yoziladi.
  - Tijoriy manbalar (masalan *South East EA (SOURCE CODE)*) faqat lokal tahlil uchun; tarqatilmaydi, push qilinmaydi.
  - "Sinab ko'rish" (compiled `.ex4/.ex5` yoki manbani compile qilib ishga tushirish) — **alohida qaror** (VM izolyatsiyasi), D-005 ga qadar hech narsa ishga tushirilmaydi.

## D-002 — Arxivlar (2026-11-15)
- **Variantlar:** (A) faqat matnli fayllarni chiqarish — *CTO tavsiyasi*; (B) to'liq chiqarib statik skaner; (C) arxivlarga tegmaslik.
- **Tanlov: B** — hammasi izolyatsiyalangan papkaga chiqariladi; DLL/EXE uchun hash, PE import, strings tahlili; **hech narsa ishga tushirilmaydi**.
- **Oqibatlar:** chiqarish papkasi `research/tg-takrorlanmas-robotlar/extracted/` — ishonchsiz ma'lumot; Microsoft Defender reaksiyasi bo'lsa qayd etiladi (karantin — o'zi bir dalil). Parolli arxivlar parolsiz chiqarilmaydi.

## D-003 — Backtest dvigateli (2026-11-15)
- **Variantlar:** (A) VektoriX + MT5 Tester tekshiruvi — *CTO tavsiyasi*; (B) faqat VektoriX; (C) MT5 Tester asosiy; (D) yangi kutubxona.
- **Tanlov: ochiq (muhokama).** Foydalanuvchi: "VektoriX'dagi kod ancha avval AI agentlar tomonidan yozilgan, kamchiliklari ko'p bo'lishi mumkin, o'lchanmagan. O'zimiz yaxshilab muhokamalar asosida o'lchab quramiz — VektoriX'ni davom ettiramiz."
- **Keyingi qadam:** VektoriX'ning mustaqil kod auditi (`VEKTORIX_AUDIT.md`) → muhokama → D-003 yakuniy qarori.

## D-004 — Tarixiy ma'lumot manbasi (2026-11-15)
- **Variantlar:** (A) Dukascopy tick + MT5 demo — *CTO tavsiyasi*; (B) faqat MT5 broker tarixi; (C) pullik tick data.
- **Tanlov: A.** Kamchilik sezilsa foydalanuvchi pullik variantni topib sotib oladi.

## D-005 — Compiled EA sinov muhiti (2026-11-15)
- **Variantlar:** (A) Hyper-V VM, DLL'siz — *CTO tavsiyasi*; (B) Hyper-V VM, DLL bilan; (C) Windows Sandbox; (D) hech narsa ishga tushirilmaydi.
- **Tanlov: A.** D: diskda Hyper-V VM, snapshot, admin bo'lmagan user, faqat demo hisob, tarmoq yopiq yoki broker allowlist, MT5 "Allow DLL imports" doim o'chiq; DLL talab qiladigan EA'lar ishga tushirilmaydi.
- **Asos (statik skaner, `SECURITY_AUDIT.md`):** packed/shifrlangan `launcher.exe`, `API.dll`, `DataProcessor.dll`; wininet API'sini eksport qiluvchi `zininet.dll`, `5448216.dll`; tizim DLL nomidagi `srvcli.dll`; `License_Manager_Az7.dll` (URLDownloadToFile + ShellExecute). Defender: topilma yo'q (faqat signature).

## D-003 holati (2026-11-15)
- VektoriX auditi (`research/VEKTORIX_AUDIT.md`): 29 topilma (4 Critical, 8 High) — backtester cost-aware validatsiya uchun ishonchli emas.
- Foydalanuvchi moyilligi: **ochiq dvigatel + VektoriX portlari** ("eng professional; ishni AI agentlar qiladi — qiyinchiliksiz professional natija"). Savol: undan yuqori variant bormi? → dvigatellar solishtirmasi (`research/ENGINE_COMPARISON.md`) va qayta muhokama.

## D-003 — Backtest arxitekturasi (YAKUNIY, 2026-11-15)
- **Variantlar:** (A) Nautilus + MT5 Tester + VektoriX — *CTO tavsiyasi*; (B) Nautilus + VektoriX portlari; (C) LEAN + VektoriX. Asos: `research/ENGINE_COMPARISON.md`.
- **Tanlov: A.**
  - Asosiy tadqiqot/backtest: **NautilusTrader** (Dukascopy bid/ask → QuoteTick).
  - Mustaqil hakam: finalistlar **MT5 Strategy Tester**da broker real tick bilan qayta tekshiriladi; natijalar mos kelmasa — rad.
  - **VektoriX**: domen (Strategy Instance, Account), `core/risk`, walk-forward / Monte Carlo / metrikalar, orkestratsiya; o'z `backtest/runner.py` nafaqaga (audit: REWRITE), `ict_adapter.py` karantin.
- **Oqibat:** ADR-001…008 va A-006 qayta ko'rib chiqiladi (yangi ADR: "Backtest dvigateli — NautilusTrader").

## D-006 — Nautilus versiyasi (2026-11-15)
- **Variantlar:** (A) 1.231 barqaror, 2.0 GA'da migratsiya — *CTO tavsiyasi*; (B) 2.0 RC.
- **Tanlov: A.** Alohida venv, Python 3.13; bizning kod Nautilus'ga yupqa adapter qatlami orqali bog'lanadi.

## D-007 — Birinchi to'lqin strategiyalari (2026-11-15)
- **Variantlar:** (A) kontrol + 3 eng aniq — *CTO tavsiyasi*; (B) faqat Troika + kontrol; (C) MQL nomzodlar birinchi; (D) barcha A-sinf.
- **Tanlov: A** — Turtle/Donchian 20/10 (kontrol) → Troika → Breakout Targets + ATR SL/3TP moduli → NR2/NR20 + Inside Bar (to'g'rilangan t+1 variant). Qolganlari — 2-to'lqin. Har biri global trial registry'ga yoziladi.

## D-008 — Qabul mezonlari (2026-11-15)
- **Variantlar:** (A) taklif qilingan — *CTO tavsiyasi*; (B) qattiqroq; (C) yumshoqroq.
- **Tanlov: A** (`VALIDATION_PLAN.md` §7, pessimistik xarajat bilan): OOS PF ≥ 1.1 va expectancy > 0; WF efficiency ≥ 0.5; DSR > 0.95; PBO < 0.3; max equity DD ≤ 20% (1% risk); MC 95-persentil DD ≤ 30%, ruin(−50%) < 1%; tasodifiy-kirish benchmarkidan yaxshiroq (p < 0.05). MT5 tolerantliklari — F1 da empirik aniqlanadi (RV-05).

## D-009 — C-sinf (grid/martingale/recovery) EA'lar (2026-11-15)
- **Variantlar:** (A) faqat risk-simulyatsiya — *CTO tavsiyasi*; (B) chetlatish; (C) VM'da demo ham.
- **Tanlov: A hozircha.** Foydalanuvchi: "demo keyinroq muhokamalardan keyin o'ylab, qayta keng miqyosda qaror qilamiz" → VM demo (C) — **ochiq**, keyinroq alohida muhokama.

## D-010 — Maxfiylik: tahlil nusxalaridagi uchinchi shaxs credential'lari (2026-11-15, REVIEW RV-31)
- **Variantlar:** (A) nusxalarda redaksiya — *CTO tavsiyasi*; (B) shunday qoldirish.
- **Tanlov: A** — `chunks/*.txt` dagi login/parol qiymatlari `[REDACTED]`; asl eksport va `extracted/` ga tegilmaydi; redaksiyadan oldingi nusxa zaxirada.

## D-011 — Redaksiyagacha zaxira (2026-11-15)
- **Variantlar:** (A) o'chirish — *CTO tavsiyasi*; (B) 7-Zip AES-256; (C) shunday qoldirish.
- **Tanlov: C.** `chunks_backup_pre_redaction/` lokal qoladi (D: diskda, OneDrive/sync tashqarisida, git emas — 2026-11-15 tekshirildi). Hech qayerga nusxalanmaydi/push qilinmaydi.

## D-012 — Dukascopy ma'lumot darajasi (2026-11-15)
- **Variantlar:** (A) M1 bid/ask + tick faqat final — *CTO tavsiyasi*; (B) darhol to'liq tick; (C) avval bitta instrument.
- **Tanlov: B** — XAUUSD, EURUSD, GBPUSD, 2015 → hozir, tick (bid/ask). Hajm F0 da o'lchanadi; disk byudjeti D-015 bilan.

## D-013 — F0 tartibi (2026-11-15)
- **Variantlar:** (A) avval Python+Nautilus+data — *CTO tavsiyasi*; (B) hammasi parallel, VM ham; (C) avval VM.
- **Tanlov: B.** Hyper-V hozir **o'chiq** (InstallState=2) — uni foydalanuvchi yoqadi (admin + reboot; tizim sozlamasi, agent o'zgartirmaydi). Python/Nautilus/data qismi bilan parallel.

## D-014 — Qabul mezonlariga qo'shimchalar (2026-11-15)
- **Tanlov: hammasi** (4/4, barchasi CTO tavsiyasi): (1) minimal savdolar: IS ≥ 200, OOS ≥ 100, aks holda `INSUFFICIENT SAMPLE`; (2) bootstrap 95% CI: expectancy CI pastki chegarasi > 0 (pessimistik xarajat), PF/Sharpe CI hisobotda; (3) rejimlar: trend/range × yuqori/past volatillik alohida, biror rejimda PF < 0.8 yoki DD chegaradan oshsa — `REGIME-DEPENDENT`; (4) qoida: **dvigatellar mosligi ≠ strategiya foydasi**.

## D-015 — Disk byudjeti (2026-11-15)
- **Variantlar:** (A) avval o'lchab, keyin to'liq — *CTO tavsiyasi*; (B) tashqi disk; (C) davrni qisqartirish.
- **Tanlov: A** — har instrumentdan 1 oy tick → Parquet(zstd) hajmi → 10 yilga ekstrapolyatsiya; 15 GB bo'sh joy qoidasi buzilsa yuklashdan oldin to'xtab so'raladi.

## D-017 — Kod joyi (2026-11-15)
- **Variantlar:** (A) VektoriX, `feat/nautilus-engine` + ADR-009 — *CTO tavsiyasi*; (B) yangi repo; (C) trading-lab.
- **Tanlov: A.** Golden testlar birinchi; eski `backtest/runner.py` va `ict_adapter.py` karantin; main'ga faqat PR orqali.

## D-016 — VM OS → muhit qayta muhokamada (2026-11-15)
- Foydalanuvchi: "VM ishlatmasdan shu Windows Pro muhitimda ishlasak bo'ladimi? Shuni muhokama qilaylik." → D-005/D-013 qayta ko'rib chiqiladi (pastdagi D-018).

## D-018 — Ish muhiti: host, cheklovlar bilan (2026-11-15) — D-005 va D-013 (VM qismi) o'rnini bosadi
- **Variantlar:** (A) host + Windows Sandbox — *CTO tavsiyasi*; (B) hammasi host'da, cheklovlar bilan; (C) D-005 (Hyper-V VM).
- **Tanlov: B.** Hyper-V VM qurilmaydi.
- **Majburiy cheklovlar (begona EA ishga tushirilgan har qanday holatda):**
  1. Alohida **standart (admin emas) Windows foydalanuvchisi** — uni foydalanuvchi yaratadi (tizim sozlamasi); bu profilda Telegram/GitHub/server credential'lari, MCP sessiyalari bo'lmaydi.
  2. MT5 **portable** nusxasi (rasmiy MetaQuotes installer), alohida papkada; asosiy MT5 bilan aralashmaydi.
  3. "Allow DLL imports" = **off**, "Allow WebRequest" = **off**, "Allow algo trading" faqat sinov paytida.
  4. Faqat **demo** hisob; real hisob/credential bu terminalga hech qachon kiritilmaydi.
  5. BIN-01…BIN-14 DLL/EXE terminal papkasiga **ko'chirilmaydi**.
- **Qolgan xavf (qabul qilingan):** MT5 terminal zaifliklari orqali sandbox'dan chiqish ehtimoli; izolyatsiya VM'dagidan zaifroq. O'zimiz yozgan kod uchun xavf yo'q.
- **D-009 (C-sinf demo)** — hali ochiq; yuqoridagi cheklovlar o'sha qarorda ham amal qiladi.

## D-019 — Tick manbasi (2026-11-15)
- **Dalil:** `research/data-sources/DATA_SOURCES.md` (Dukascopy datafeed 429/503; Exness mirror Standard 2016-01+, Raw_Spread 2020-01+; ChatGPT "2015+" noto'g'ri; mirror rasmiyligi UNVERIFIED).
- **Variantlar:** (A) Exness pilot + mustaqil taqqoslash — *CTO tavsiyasi*; (B) Dukascopy S3; (C) HistData; (D) faqat Hugging Face.
- **Tanlov: A.** Pilot yuklashga ruxsat berildi: 9 ZIP, 96 MB, `data/exness_pilot/` (hash: SHA256SUMS.txt). 10 yillik to'liq yuklash — alohida qaror (D-020).
- **Pilot natijasi:** `research/data-sources/PILOT_QUALITY_REPORT.md` — Q-01 (2016 = soniya aniqligi, haqiqiy tick emas), Q-02 (bayram ochilishida soxta kotirovkalar), Q-03 (dublikat), Q-04 (float shovqin).
- **D-012 ga ta'siri:** "to'liq tick" 2016 davr uchun Exness'dan bajarilmaydi.

## D-020 — Pilotdan keyin yuklash (2026-11-15)
- **Variantlar:** (A) pilotni kengaytirish + 2-manba — *CTO tavsiyasi*; (B) darhol to'liq Exness 2016–2026; (C) faqat 2020+; (D) Dukascopy S3.
- **Tanlov: B** (tavsiyaga qarshi). Manifest: 390/390 fayl mavjud, 5.79 GB (`data/exness_full/manifest.csv`); disk qoidasi (≥15 GB bo'sh) buzilmaydi.
- **Qabul qilingan xavflar:** (1) 2016 davri soniya aniqligida (Q-01); (2) mustaqil taqqoslash manbasi yo'q; (3) mirror rasmiyligi va foydalanish shartlari tekshirilmagan.
- **Yumshatish:** ingest qoidalari (dublikat, yaxlitlash, spread/sakrash filtri, bayram ochilishi belgisi) golden testlar bilan majburiy; 2017–2020 uchun millisekundga o'tish yili aniqlanadi; mustaqil manba (HistData/Dukascopy S3) keyinroq qo'shilishi mumkin — ochiq.

## D-022 — Data pipeline ishonchliligi (2026-11-15; ChatGPT 10 bandli topshiriq asosida)
- **Qabul qilindi va bajarildi (VektoriX `feat/nautilus-engine`, commit `258e4e3`):** raw ZIP o'zgarmaydi; hech qator o'chirilmaydi (flag); raw float + int32 scaled narx; ts aniqligi metadata (`second`/`millisecond`); dublikat raw/dedup alohida; per-file SHA256/qatorlar/ts diapazoni/status; idempotent (SHA256 + pipeline versiyasi); `unverified_source` yorlig'i; CSV diskka yozilmaydi (ZIP→Parquet oqimi); 15 GB zaxira nazorati. 29 yangi test (jami 348 yashil).
- **ChatGPT tavsiyasidan farq:** `Decimal` o'rniga float64 raw + int32 scaled ishlatildi (Parquet'da samarali va aniq taqqoslanadi; raw matnga qaytish `repr` bilan mumkin).
- **Qoida:** data sifati aniqlanmaguncha strategiya backtesti boshlanmaydi. Mezon: to'liq ingest + `DATA_QUALITY_REPORT.md` ko'rib chiqilishi + D-021 hal bo'lishi (yoki foydalanuvchi bilib turib o'tkazib yuborishi).
- **O'z xatom (tuzatildi):** pilot tahlilida pandas 3 `datetime64[us]` birligi noto'g'ri hisoblangan → "bo'shliq 0" xato; qayta hisoblangach Q-06/Q-07 topildi.

## D-023 — Yakuniy data audit topshirig'i (2026-11-15; ChatGPT 8 band)
- **Bajarildi (pilotda, to'liq ma'lumotda yuklash tugagach takrorlanadi):** (1) sekund ichidagi taqsimot — **Q-01 talqinim tuzatildi** (2016 = ko'p-tickli, timestamp qirqilgan; `seq` ustuni); (2) 110 soatlik teshik **SOURCE_GAP** (3 instrumentda bir vaqtda), to'ldirilmaydi; (3) kalendar ma'lumotdan chiqarilgan (`exness_calendar.py`, DST ko'rinadi); (4) filtr sezgirlik rejasi P0…P3 (`VALIDATION_PLAN.md` §10); (5) CSV matni Parquet'dan aynan tiklanadi — har fayl uchun majburiy tekshiruv (pilot: 14.6M qatorda 0 nomuvofiqlik); (7) `unverified_source` o'zgarmadi.
- **Kutilmoqda (yuklash tugagach):** (6) 390 fayl bo'yicha yakuniy `DATA_QUALITY_REPORT.md`; (8) to'liq pipeline'ni qayta ishga tushirib idempotentlik, checksum va manifest yaxlitligi.
- **Qoida:** strategiya backtesti shu audit tugamaguncha muhokamaga chiqarilmaydi.

## D-024 — To'liq Exness dataset qabul qilindi (butunlik darajasida), 2026-11-15
- **Qaror (CTO tavsiyasi, ChatGPT D-022/D-023 talabi bo'yicha):** 390 oylik fayl, 731,320,421 qator ZIP→Parquet nusxasi sifatida butun deb tan olinadi (mustaqil audit: qator soni, SHA-256, `seq`, oy chegaralari, fayllararo overlap, CSV matn tiklanishi — hammasi 0 nomuvofiq; idempotentlik 390/390 `skipped`).
- **Qabul QILINMAGAN:** manbaning bozor narxiga mosligi. Status `unverified_source` saqlanadi (D-021 ochiq).
- Kalendar v3: HOLIDAY_CLOSURE + AQSh bayram sessiyalari; SOURCE_GAP 110 (2016-01-22→27, 110 soat saqlanadi), INSTRUMENT_GAP 71 — sababi UNKNOWN, to'ldirilmaydi.
- **Strategiya backtesti hali boshlanmaydi** — foydalanuvchi auditni qabul qilguncha. Keyingi shart: strategiya darajasidagi event-driven golden testlar (tie-order sezgir strategiyalar uchun).
- Artefaktlar: `research/data-sources/{DATA_QUALITY_REPORT.md, INGESTION_MANIFEST.json, INTEGRITY_AUDIT.json, DATASET_PROVENANCE.md}`; VektoriX commit `b77026f`.

## D-025 — Gate 3 siyosati (taklif) va Gate 1 namuna taqqoslashi, 2026-11-15
- **Gate 3:** `research/data-sources/DATA_ACCEPTANCE_POLICY.md` — daraja A (2017-04+) / B (2016-01…2017-03), 5 WARN guruhi siyosati, 7 `DEGRADED` instrument-oy. Holat: TAKLIF, foydalanuvchi tasdig'i kutilmoqda.
- **Gate 1 (D-021 qisman):** Exness va HistData 15 instrument-oyda solishtirildi (`CROSS_SOURCE_COMPARISON.md`): mid farq medianasi FX 0.05–0.15 pip, korrelyatsiya 0.961–0.995, vaqt siljishi 0 s; Exness soati haqiqiy UTC (NFP bilan tekshirildi); 24 soatdan uzun 3 SOURCE_GAP hodisasi = Exness arxiv bo'shlig'i (HistData'da tick bor).
- HistData soati FAQ'dagidek emas (o'lchov: UTC−5 qish / UTC−4 yoz, Yevropa DST); XAUUSD 2026-06 da tartibsiz qatorlar. HistData faqat solishtirish uchun.
- **Ochiq:** yorliqni `cross_checked_sample` ga ko'tarish (foydalanuvchi qarori); to'liq 390 oy taqqoslash; Exness shartlari; Dukascopy hali ochilmayapti.

## D-026 — Gate 3 qabul siyosati tasdiqlandi, 2026-11-15
- **Qaror (foydalanuvchi):** `DATA_ACCEPTANCE_POLICY.md` v1.0 APPROVED, tavsiya etilgan variant bo'yicha.
- Daraja A (2017-04 … 2026-10) — qabul qarorlari faqat shu davrga asoslanadi. Daraja B (2016-01 … 2017-03) — stress-davr, alohida jadval, soniya ichidagi tartibga sezgir strategiyalar baholanmaydi.
- 7 DEGRADED instrument-oy: metrikalar ular bilan va ularsiz; sun'iy tick va forward-fill yo'q.
- Kichik SOURCE_GAP/INSTRUMENT_GAP — UNKNOWN; avtomatik "bozor yopiq" deb tasniflanmaydi.
- **Yorliq:** `unverified_source` saqlanadi; ko'tarish masalasi to'liq (390 oy) taqqoslashdan keyin ko'riladi.
- **Keyingi ish:** HistData bilan barcha 390 instrument-oyni solishtirish; kuzgi DST o'tishini kunma-kun o'lchash; 130 kichik + 44 o'rta teshik yozuvini tekshirish.
- Bu qaror Gate 1 (mustaqil manba) yoki Gate 2 (dvigatel validatsiyasi) ni yakunlangan deb hisoblamaydi.

## D-027 — Gate 2 tayyorgarligi (HistData yuklanishi bilan parallel), 2026-11-15
- **Holat:** Gate 2 boshlanmagan; faqat tayyorgarlik. MT5 o'rnatilmagan.
- Rasmiy MQL5 hujjatlari tekshirildi (CustomTicksReplace/Add, CopyTicksRange, MqlTick, CustomSymbolCreate, tester): 12 fakt, 9 ochiq savol — `research/MT5_CUSTOM_SYMBOL_DESIGN.md`. `metatrader5.com` sahifalari ochilmadi (ECONNRESET).
- Asosiy xavf (rasmiy hujjat): real-tick rejimida tester daqiqa bariga zid tick'larni tashlab, o'rniga generatsiya qilingan tick ishlatadi.
- Sintetik fixture'lar GT-01…GT-10 (15 ta) va Nautilus golden testlari (29 ta, o'tdi): VektoriX branch `feat/gate2-cross-engine`, commit `0d6b513`. O'lchangan Nautilus konvensiyalari — `research/CROSS_ENGINE_TEST_PLAN.md` §4 (gap'da stop tetiklagan tick narxida; turgan order'lar strategiya tick'ni olishidan oldin tekshiriladi).
- `mql5/Gate2_ImportTicks.mq5` yozilgan, **kompilyatsiya qilinmagan va ishga tushirilmagan**.
- Reja va qabul mezonlari (taklif): `research/GATE2_PLAN.md`. Strategiya spetsifikatsiyalari: `research/STRATEGY_SPECIFICATIONS.md` (qoralama).
- **Foydalanuvchidan kerak:** alohida admin bo'lmagan Windows foydalanuvchisi; MT5 o'rnatuvchisini yuklash/ishga tushirishga ruxsat; Gate 2 qabul mezonlarini tasdiqlash.

## D-028 — Strategiya spetsifikatsiyalari bo'yicha 32 qaror (SS-01…SS-32), 2026-11-15
- **Qaror (foydalanuvchi, AskUserQuestion 5 bosqich):** to'liq jadval `research/STRATEGY_SPECIFICATIONS.md` §7.
- Taklifdan farq qilganlari: D1 chegarasi Nyu-York 17:00 (SS-02); kapital 10 000 USD asosiy + 1 000 USD alohida jadval (SS-04); ikki xarajat ssenariysi, stress = spread ×1.5 + 7 USD/lot + 1 pip (SS-06); Turtle D1 va H4 (SS-14); Troika ADR ikki usul (SS-15) va chiqish TP1/TP3 (SS-19); Breakout Targets H1 va M15 (SS-21); NR H1 va M15 (SS-31), muddat 20/cheksiz (SS-27), SL qattiq/yopilish (SS-29).
- Troika asl fayli topildi va solishtirildi: qoidalar mos; SS-18 (SELL simmetriyasi) va SS-20 FACT sifatida yopildi. Asl skript kirish barida SL/TP ni tekshirmaydi va bar ichida TP'ni SL'dan oldin ko'radi — biz takrorlamaymiz.
- **Oqibat:** 20 variant × 3 instrument = 60 trial; DSR/PBO shu son bilan hisoblanadi.
- Backtest hali boshlanmagan. Ochiq: NR yopilish-SL uchun favqulodda SL, instrument spetsifikatsiyasi, `VALIDATION_PLAN.md` ni yangilash.

## D-029 — NR favqulodda SL, davrlar va trial registry, 2026-11-15
- **NR yopilish asosidagi SL (foydalanuvchi):** favqulodda qattiq SL = quti qarama-qarshi chegarasidan yana 1 quti balandligi (kirish chegarasidan 2× quti); hajm shu masofadan. Shu bilan eng yomon holatda zarar 1% (gap'dan tashqari).
- **Davrlar (foydalanuvchi):** IS 2017-04 … 2021-12 · OOS 2022-01 … 2024-12 · hold-out 2025-01 … 2026-10 (OOS va hold-out avvalgi rejadagidek; natija ko'rilmasdan oldin belgilandi).
- **Trial registry:** `research/TRIAL_REGISTRY.json` + `.md` — 60 trial oldindan ro'yxatdan o'tkazildi, append-only (skript mavjud faylni qayta yozishni rad etadi). DSR/PBO uchun N ≥ 60.
- **`VALIDATION_PLAN.md` v2:** Dukascopy → Exness, davrlar, D-026 siyosati, stress xarajat, Gate tartibi (§11).
- **Gate 1 to'liq taqqoslash:** EURUSD/GBPUSD (260 instrument-oy) boshlandi; XAUUSD HistData yuklanishi tugagach.
- MT5 POC foydalanuvchi harakatini kutmoqda (alohida Windows foydalanuvchisi, o'rnatish ruxsati).

## D-030 — Gate 1 to'liq taqqoslash yakunlandi (Exness va HistData, 390 instrument-oy), 2026-11-15
- **Holat:** taqqoslash BAJARILDI (390/390, yetishmayotgan oy yo'q). Hisobot: `research/data-sources/CROSS_SOURCE_COMPARISON.md` (to'liq); namuna hisoboti `CROSS_SOURCE_COMPARISON_sample15.md` da saqlangan. HistData: 390 ZIP, 6.1 GB, `data/histdata/`.
- **Narxlar (FACT):** FX oylik mid farq medianasi 0.05–0.25 pip, korrelyatsiya 0.920–0.996; oltin 0.08–1.70 (×0.10 USD), korrelyatsiya 0.878–0.998. Chegaradan oshgan oy yo'q; korrelyatsiyasi 0.90 dan past bitta oy (XAUUSD 2021-08, 0.878).
- **Teshiklar (FACT):** 181 yozuvning 150 tasida HistData'da tick bor (Exness arxiv bo'shlig'i), 31 tasida HistData ham jim (UNKNOWN, "bozor yopiq" deb tasniflanmaydi).
- **HistData soati (FACT):** 2016–2018 AQSh DST sanalarida, 2019 dan Yevropa DST sanalarida suriladi; FAQ'dagi "DST'siz EST" noto'g'ri. D-025 dagi "Yevropa DST" xulosasi faqat 2019+ uchun to'g'ri.
- **Yangi topilma (INFERENCE):** Exness timestamp'lari ba'zi davrlarda siljigan — 2017-04/05 (bir necha soniya kech, eng ko'pi ~6–7 s), 2018-10, 2019-04, 2021-04…06 (1–2 s erta), 2021-08. Uchala instrumentda bir xil; 8 ta rejali yangilik chiqishi bilan tekshirildi (HistData barqaror, Exness o'zgaruvchan). Uchinchi manba bilan tasdiqlanmagan.
- **O'zgarmagan:** yorliq `unverified_source`; Parquet/ZIP; ingestion kodi; `DATA_ACCEPTANCE_POLICY.md` v1.0.
- **Foydalanuvchi qarori kutilmoqda:** (1) yorliqni ko'tarish; (2) soat siljishi bor oylarni siyosatga qo'shish (masalan `CLOCK_DRIFT` belgisi: bar chegarasidagi tick'lar ta'siri o'lchanmagan); (3) D-021 ni yopish yoki uchinchi manba (Dukascopy) bilan davom ettirish.

## D-031 — Dataset yorlig'i `cross_checked` ga ko'tarildi, 2026-11-15
- **Qaror (foydalanuvchi):** `unverified_source` → `cross_checked` (HistData bilan 390/390 instrument-oy taqqoslash asosida, D-030).
- **Ma'nosi:** butunlik va ikkinchi manba bilan narx mosligi tasdiqlangan. Mirror'ning rasmiyligi, foydalanish shartlari va "bozor haqiqati" **tasdiqlanmagan**. Ta'rif: `DATASET_PROVENANCE.md` §10.
- Parquet metadata'siga tegilmadi (`vektorix.unverified_source='true'` texnik maydon sifatida qoladi); ingestion kodi o'zgarmadi. Yorliq hujjatlar va backtest hisobotlarida qo'llanadi.
- `DATA_ACCEPTANCE_POLICY.md` v1.1 (faqat yorliq; qoidalar o'zgarmagan).
- **Hali ochiq:** timestamp siljishi bor davrlar siyosati; D-021 (uchinchi manba / rasmiy provenance); Gate 2 (MT5).

## D-032 — `CLOCK_DRIFT` belgisi siyosatga qo'shildi, 2026-11-15
- **Qaror (foydalanuvchi):** soat siljishi bor instrument-oylar alohida belgi bilan yuritiladi. Backtestdan chiqarilmaydi; metrikalar ular bilan va ularsiz beriladi; ishora o'zgarsa `DATA-SENSITIVE`; timestamp'lar tuzatilmaydi. `DATA_ACCEPTANCE_POLICY.md` v1.2 §4a.
- **Ro'yxat (FACT, o'lchov):** 34 instrument-oy, 13 kalendar oy — `research/data-sources/CLOCK_DRIFT_MONTHS.json`.
- **Qo'shimcha skan:** qo'shni 19 instrument-oy tekshirildi (jami 52/390). Yangi topilgan davrlar: 2021-03 ikkinchi yarmi (uchala instrument), 2022-09-15 … 2022-10 birinchi haftasi (uchala instrument), 2019-03, 2021-07 oxirgi haftasi.
- **D-030 ga tuzatish:** "uchala instrumentda bir xil" 2019-04 uchun noto'g'ri edi — 2019-03/04 siljishi faqat EURUSD'da (GBPUSD, XAUUSD = 0). 2021-07 da GBPUSD = 0.
- **Ochiq:** siljish sababi; bar chegarasiga ta'siri; qolgan 338 instrument-oyda haftalik skan; uchinchi manba (D-021).

## D-033 — Soat siljishi skani barcha 390 instrument-oyda yakunlandi, 2026-11-15
- **Holat:** BAJARILDI (foydalanuvchi ruxsati bilan). 390/390 instrument-oy, 1891 hafta, xato 0. Natija: `data/reports/cross_source_lag_drift.json`.
- **Natija (FACT):** qo'shimcha 338 instrument-oyda daraja A bo'yicha faqat 3 ta yangi yozuv: EURUSD 2019-02, 2019-05, 2019-11 (har biri +1 s, GBPUSD va XAUUSD = 0). `CLOCK_DRIFT`: 34 → 37 instrument-oy (16 kalendar oy). Boshqa davrlarda yashirin siljish topilmadi.
- **Talqin:** uchala instrumentda bir xil davrlar (2017-04/05, 2018-10, 2021-03…08, 2022-09/10) umumiy sababga ishora qiladi (INFERENCE). 2019 dagi faqat-EURUSD yozuvlari boshqa tabiatli; sababi UNKNOWN.
- `DATA_ACCEPTANCE_POLICY.md` v1.3 (faqat ro'yxat; qoida D-032 dagidek). Parquet, ZIP, manifest o'zgarmagan.
- **Ochiq:** 1 s dan kichik va hafta ichidagi qisqa siljish; bar chegarasiga ta'sir; uchinchi manba (D-021).

## D-034 — Soat siljishining barlarga ta'siri o'lchandi, 2026-11-15
- **Holat:** BAJARILDI (foydalanuvchi ruxsati bilan; faqat o'qish). Hisobot: `research/data-sources/CLOCK_DRIFT_BAR_IMPACT.md`; vosita `research/tools/clock_drift_bar_impact.py`.
- **Natija (FACT):** 37 `CLOCK_DRIFT` instrument-oyda tick'lar o'lchangan siljishga surilganda FX barlarining 1.6–4.1 foizida Close, 0.15–0.44 foizida High/Low kamida 1 pipga o'zgaradi; oltinda (pip 0.10 USD) Close 2–10%, High/Low 0.4–1.5%. Eng katta bitta bar farqi: FX 22 pip, oltin 5.5 USD (yangilik bar chegarasiga tushganda).
- **Qaror:** siyosat qoidasi o'zgarmaydi (v1.4, faqat natija qo'shildi). Bu what-if o'lchov; dataset o'zgartirilmagan.
- **Ochiq:** strategiya natijasiga ta'sir (backtestda `CLOCK_DRIFT` bilan/ularsiz); ask/spread barlari; uchinchi manba (D-021).

## D-035 — Gate 2 ning MT5'siz qismi yozildi; barlar strategiya ichida quriladi, 2026-11-15
- **Holat:** BAJARILDI (foydalanuvchi ruxsati bilan). VektoriX `feat/gate2-cross-engine`, commit `39c1334`; to'liq test to'plami 465 o'tdi. Push qilinmagan.
- **Yozildi:** bar etaloni `tick_bars.py` va GT-11 fixture; Parquet → `.tk` + `.m1.csv` konvertori; uch tomonlama solishtirish (`MATCH/CONVENTION/DATA/UNEXPLAINED/MISSING`); MT5 test EA `Gate2_ScriptedOrders.mq5` va import skriptiga `.tk`/M1 qo'shimchasi.
- **Topilma (FACT, Nautilus 1.231, test bilan):** ichki vaqt-bar agregatori etalon qoidani (chegaradagi tick yangi barni ochadi, bo'sh intervalda bar yo'q) backtestda takrorlay olmaydi — 8 ta sozlama kombinatsiyasining hech biri. Daraja A da ta'siri kichik (EURUSD 2019-02: M1 barlarning 0.02%), daraja B da katta (XAUUSD 2016-01: 73–86% barda Close farq qiladi).
- **Texnik qaror (CTO):** strategiyalar barni Nautilus agregatoridan olmaydi, `TickBarBuilder` bilan quote tick'lardan o'zi quradi. Bu MT5 hujjatlashtirilgan qoidasi bilan bir xil. Foydalanuvchi e'tiroz bildirsa qayta ko'riladi.
- **Bajarilmagan:** MT5 o'rnatilmagan; ikkala `.mq5` kompilyatsiya qilinmagan va ishga tushirilmagan; solishtirish hozir `BLOCKED` (43 tekshiruv, hammasi `MISSING`); U1–U12 ochiq; H4/D1 (Nyu-York 17:00) grid testi yo'q.

## D-036 — MT5 asosiy Windows profiliga o'rnatiladi; ChatGPT holat tahlili tekshirildi, 2026-11-15
- **Qaror (foydalanuvchi):** "MT5 uchun alohida Windows foydalanuvchisini yaratib o'tirmaymiz, shu yerga o'rnataveramiz." D-018 ning 1-bandi Gate 2 uchun qo'llanmaydi.
- **Asos:** D-018 cheklovlari "begona EA ishga tushirilgan har qanday holat" uchun yozilgan; Gate 2 da faqat o'zimiz yozgan `Gate2_*` kodi ishlaydi (D-018: "o'zimiz yozgan kod uchun xavf yo'q").
- **Saqlanadigan cheklovlar:** rasmiy MetaQuotes o'rnatuvchisi; alohida portable katalog; DLL importi va WebRequest o'chiq; real hisob va parol kiritilmaydi; BIN DLL/EXE ko'chirilmaydi; begona EA ishga tushirilmaydi. Begona EA sinovi (D-009) boshlansa — alohida foydalanuvchi talabi qayta kuchga kiradi.
- **Holat:** o'rnatish hali bajarilmagan. O'rnatuvchi: `mt5setup.exe`, `download.mql5.com`, 23.8 MB (HEAD so'rovi bilan tekshirildi, fayl yuklanmadi).
- **ChatGPT tahlili:** `research/CHATGPT_REVIEW_2026-11-15.md`. Asosiy raqamlar to'g'ri; 2 ta xavf eskirgan yoki noto'g'ri (37/47 "tafovuti" yo'q; bar ta'siri o'lchangan). Uchta hujjat nomuvofiqligi tuzatildi (`VALIDATION_PLAN.md`, siyosat v1.5, hisobotdagi 37/47 izohi).

## D-037 — Keyingi bosqich tartibi (foydalanuvchi qarorlari), 2026-11-15
- **MT5:** hozir o'rnatiladi (rasmiy `mt5setup.exe`, alohida portable katalog `<PROJECT_ROOT>\mt5\`).
- **Instrument spetsifikatsiyasi va xarajat modeli:** avval Exness rasmiy saytidagi kontrakt spetsifikatsiyasi versiyalangan faylga yoziladi, keyin MT5 demo hisobidagi qiymatlar bilan solishtiriladi (demo parolini faqat foydalanuvchi kiritadi).
- **D-021:** MT5 broker tick tarixi uchinchi manba sifatida solishtiriladi (cheklov: odatda faqat oxirgi yillar mavjud; 2017 va 2021 siljish davrlari qamralmasligi mumkin). Natijagacha D-021 ochiq.
- **Strategiya kodi:** Gate 2 yopilguncha yozilmaydi. Backtest taqiqi o'zgarmagan.

## D-038 — MT5 o'rnatildi, Gate 2 kodi kompilyatsiya qilindi, 2026-11-15
- **O'rnatish (FACT):** `mt5setup.exe` (SHA-256 `a879492dd9d7b168…`, imzo: MetaQuotes Ltd, Valid) `/auto /path:` kalitlari bilan `mt5/terminal/` ga o'rnatildi; terminal, MetaEditor va tester build 5.0.0.6320, uchalasining imzosi Valid. `C:/Program Files` ga hech narsa yozilmadi. O'rnatuvchi `%APPDATA%/MetaQuotes` ichida bitta ma'lumot katalogi yaratdi (portable bo'lmagan birinchi ishga tushirish izi).
- **Kompilyatsiya (FACT):** `Gate2_ImportTicks.mq5` va `Gate2_ScriptedOrders.mq5` MetaEditor `/portable /compile` bilan — ikkalasi **0 xato, 0 ogohlantirish**.
- **Hali bajarilmagan:** terminal portable rejimda hali ishga tushirilmagan; skript va EA bajarilmagan; U1–U12 ochiq. Solishtirish `BLOCKED`.
- **To'xtash nuqtasi:** terminal birinchi ishga tushganda demo hisob ochish oynasi chiqishi yoki demo hisob avtomatik ochilishi mumkin (UNVERIFIED). Hisob yaratish foydalanuvchi ruxsatini talab qiladi.

## D-039 — MT5 tick import POC o'tdi; tester hisob talab qiladi, 2026-11-15
- **Bajarildi (FACT):** terminal portable rejimda hisobsiz ishga tushdi; 16 fixture `CustomTicksReplace` bilan import qilindi va `CopyTicksRange` bilan qayta o'qildi; Python'da SHA-256 16/16 mos (`DATA` = 0). Bir timestamp'dagi 50 tick tartibi va aynan bir xil dublikatlar saqlanadi (U4, U5). M1 barlar tick'lardan avtomatik quriladi (U1).
- **Bajarilmadi:** Strategy Tester — jurnal: "tester not started because the account is not specified". Demo hisob avtomatik ochilmadi.
- **Kerak (foydalanuvchi):** portable terminalda demo hisob ochish (File → Open an Account). Foydalanuvchi bunga ruxsat bergan; ism, e-pochta va parol kiritish — uning o'zi bajaradigan ish.
- **Holat:** solishtirish 16 `MATCH`, 27 `MISSING` → `FAIL`. Tester aynan bizning tick'larni yetkazishi hali isbotlanmagan (A10).

## D-040 — Gate 2: sintetik fixture'larda Nautilus va MT5 pariteti PASS, 2026-11-15
- **Natija (FACT, MT5 build 6320, MetaQuotes-Demo demo hisobi):** 116 tekshiruv — 114 `MATCH`, 2 `CONVENTION`, 0 `DATA`, 0 `UNEXPLAINED`. Hisobot: `research/GATE2_REPORT.md`; xom natijalar `data/gate2_mt5_out/`; kod VektoriX `feat/gate2-cross-engine` (push yo'q).
- **Isbotlangani:** tester real tick rejimida bizning tick'larni aynan yetkazadi (16/16 SHA-256); kirish va SL/TP vaqti, narxi, sababi, hajmi Nautilus va qo'lda hisoblangan kutilma bilan bir xil; gap'da SL tetiklagan tick narxida; short SL ask bilan; bir timestamp ichidagi tartib saqlanadi; MT5 M1 barlari etalon bilan aynan mos.
- **`CONVENTION` (2):** MT5 tester test tugaganda ochiq pozitsiyani oxirgi tick'da yopadi, Nautilus yopmaydi. Hisobotlarda ochiq pozitsiya alohida ko'rsatiladi (N6).
- **Chegaralar:** faqat 4–59 tick'li sintetik fixture'lar; komissiya 0 (U6 ochiq); swap, slippage > 0, kechikish, qisman yopish, pending order'lar, H4/D1 barlar tekshirilmagan; haqiqiy oy import qilinmagan; qabul mezonlari foydalanuvchi tomonidan tasdiqlanmagan. **Gate 2 hali yopilmagan.**
- Parol fayli (`D:/mt5-creds.txt`) o'qilmadi; terminal hisobni o'zi saqlaydi.

## D-041 — Gate 2: haqiqiy ma'lumotda paritet PASS (3 instrument-oy), 2026-11-15
- **Natija (FACT):** EURUSD 2017-10 (toza baseline), EURUSD 2019-02 (`CLOCK_DRIFT`), XAUUSD 2016-01 (daraja B, `DEGRADED`) — uchalasida tester yetkazgan tick'lar manba bilan SHA-256 bo'yicha bir xil (1.16 mln, 0.93 mln, 2.05 mln tick); M1/H4/D1 barlar aynan mos; 10 tadan bitimning vaqti va narxi uch tomonda bir xil. `DATA` = 0, `UNEXPLAINED` = 0. Hisobot: `research/GATE2_REAL_DATA.md`.
- **Tuzatish:** avval taklif qilingan EURUSD 2019-02 `CLOCK_DRIFT` belgili oy edi (ChatGPT to'g'ri ko'rsatdi); baseline sifatida toza oy olindi, 2019-02 alohida stress testi bo'ldi.
- **Yangi konvensiyalar:** (1) TP ustidan sakrashda MT5 tick narxida, Nautilus limit narxida bajaradi (GT-13, N14); (2) MT5 spread ichidagi stop bilan order'ni rad etadi, Nautilus qabul qiladi (N15); (3) tester `ToDate` dan oldingi 23:59:59 tick'larni yetkazmaydi — oraliq bir kun uzaytiriladi.
- **Siyosat:** test oxiridagi ochiq pozitsiya yopilgan savdo hisoblanmaydi, oxirgi tick narxida baholanib alohida ko'rsatiladi (`GATE2_REAL_DATA.md` §5). Nyu-York 17:00 barlari MT5'da tick'larni "NY-close server vaqti"ga o'tkazib import qilish orqali olinadi (GT-12, §4).
- **Chegaralar:** PnL/margin pariteti haqida xulosa yo'q (custom symbol sozlamasi — sinov sozlamasi); komissiya, swap, slippage, kechikish, pending order'lar tekshirilmagan. Strategiya kodi yozilmadi, backtest o'tkazilmadi. **Gate 2 hali yopilmagan** — yopish foydalanuvchi qarori.

## D-042 — Gate 2: qamrov kengaytirildi (GBPUSD, Nyu-York 17:00, test chegarasi, TP simmetriyasi), 2026-11-15
- **Natija (FACT):** jami 264 tekshiruv — 256 `MATCH`, 8 `CONVENTION`, 0 `DATA`, 0 `UNEXPLAINED`. 22 sintetik fixture va 4 instrument-oy (EURUSD 2017-10, GBPUSD 2019-11, EURUSD 2019-02, XAUUSD 2016-01); EURUSD 2017-10 va GBPUSD 2019-11 qo'shimcha ravishda Nyu-York 17:00 soatida. Yagona hisobot: `research/GATE2_REPORT.md` (`research/tools/make_gate2_report.py` bilan yaratiladi).
- **Hisobotdagi noaniqlik tuzatildi:** haqiqiy oylarda H4/D1 avval faqat UTC to'rida solishtirilgan edi; Nyu-York 17:00 to'ri faqat fixture'da edi. Endi ikki haqiqiy oyda ham tekshirildi; har timeframe uchun bar soni, xesh va farqlar jadvali §3.2 da (18 qator, farqli bar 0).
- **Yangi:** GT-13-L/GT-13-S (TP ustidan sakrash, ikki tomon), GT-14 va EA'dagi `InpEndMsc` (test chegarasidan keyingi tick va bitimlar natijaga kirmaydi), custom symbol'ga 7 kunlik sessiya (aks holda yakshanba kungi order "Market closed").
- **`CLOCK_DRIFT`:** dvigatellararo paritet isbotlandi; timestamp'ning haqiqiy bozor vaqtiga mosligi bu sinov bilan isbotlanmaydi — Gate 1 (D-021) va siyosat §4a kuchida qoladi.
- **Konvensiyalar K1–K5 va ularning strategiya dvigatelida qo'llanishi:** `GATE2_REPORT.md` §4 (TP limit narxida qoladi — konservativ; test oxiridagi pozitsiya yopilgan savdo emas; stop masofasi tekshiruvi; test chegarasi; sessiyalar).
- **Taklif (qaror foydalanuvchida):** Gate 2 ni uch qism bo'yicha yopish — 2A ma'lumot va tick replay, 2B.1 barlar (M1/H4/D1), 2B.2 asosiy ijro semantikasi; komissiya, swap, margin, PnL, pending order, qisman yopish va strategiya pariteti keyingi bosqichga rasmiy o'tkaziladi. Strategiya kodi yozilmadi, backtest o'tkazilmadi.

## D-043 — Gate 2 belgilangan doirada yopildi, 2026-11-15
- **Asos:** foydalanuvchi yuborgan yakuniy baho (ChatGPT tahlili): "Shu chegaralar bilan Gate 2'ni yopish — texnik va metodologik jihatdan asosli qaror", uch nazorat sharti bilan. Uchala nazorat bajarildi. Foydalanuvchi e'tiroz bildirsa, bu yozuv qayta ochiladi.
- **Yopilgan doira:** 2A — ma'lumot va tick replay: PASS. 2B.1 — bar pariteti (M1, H4, D1; UTC to'ri 4 oy, Nyu-York 17:00 to'ri 2 oy): PASS. 2B.2 — asosiy ijro semantikasi: PASS, 5 ta hujjatlashtirilgan konvensiya (K1–K5) bilan. Dalil: `research/GATE2_REPORT.md` — 264 tekshiruv, 256 `MATCH`, 8 `CONVENTION`, 0 `DATA`, 0 `UNEXPLAINED`.
- **Qamrov chegarasi:** 390 instrument-oydan 4 noyob oy replay bilan tekshirilgan (6 test o'tkazuvi). Butun dataset tekshirildi degani emas.
- **Doiradan tashqarida (tasdiqlanmagan):** broker xarajatlari va PnL — komissiya, swap, margin; pending order va qisman yopish; slippage va kechikish; strategiya darajasidagi paritet. Ular strategiya natijalarini qabul qilishdan oldingi **majburiy shartlar** (`GATE2_REPORT.md` §9.1).
- **Nazoratlar:** (1) Gate 2 fayllarida mypy va ruff xatosiz, 490/490 test oxirgi commit `c4fadee` ustida, ishchi daraxt toza; yo'lda test faylida bitta qoldiq tur xatosi topilib tuzatildi. Paketning eski, tegilmagan fayllarida 39 mypy xatosi qolgan. (2) Hisobotda noyob instrument-oylar (4) va test o'tkazuvlari (6) alohida ko'rsatildi. (3) 7 kunlik sessiya replay uchun texnik yechim deb yozildi; strategiya qatlami brokerning haqiqiy sessiyalarini qo'llaydi.
- **Keyingi tartib:** Exness spetsifikatsiyasi → xarajat modeli → Turtle 20/10 kodi va strategiya pariteti → 60 trial. Strategiya kodiga o'tish mumkin; backtest majburiy shartlar bajarilgach boshlanadi.

## D-044 — Exness spetsifikatsiyasi va xarajat modeli: qoralama, 2026-11-15
- **Tasdiq:** foydalanuvchi D-043 ga e'tiroz bildirmadi ("Gate 2'ni belgilangan doirada yopish qarorini ma'qullayman"). Paketning eski fayllaridagi 39 mypy xatosi — alohida texnik qarz.
- **Bajarildi:** `research/EXNESS_BROKER_SPEC.md` + `.json` v0.1, `research/COST_MODEL_SPEC.md` v0.1, `research/BROKER_SPEC_REVIEW.md`. Manba: Exness yordam markazining 8 sahifasi, Internet Archive suratlari orqali (jonli sayt bu tarmoqdan ochilmadi: 403 / ulanish uzilishi / login'ga yo'naltirish).
- **Tuzatish (INFERENCE):** dataset "Standard" emas, **Pro** hisob kotirovkasi — Exness'da Standard instrumentlari `m` qo'shimchali, mirror'da `EURUSDm` alohida bor, biz qo'shimchasiz fayllarni olganmiz.
- **FACT:** Standard va Pro'da komissiya yo'q; Raw Spread 3.5 USD/lot bir tomon; server UTC+0; dataset sessiya vaqtlari e'lon qilingan jadvalga soniyagacha mos.
- **Bajarilmadi:** Exness MT5 demo eksporti (hisob yo'q), sayt–MT5 solishtiruvi, broker tick tarixi bilan cross-check. Eksport skripti `mql5/Export_SymbolSpec.mq5` tayyor (0 xato, MetaQuotes demo'da sinalgan).
- **Qaror kutilmoqda:** hisob turi; stress komissiyasi; asosiy ssenariyda swap; Exness demo hisobi. Strategiya kodi va backtest boshlanmadi.

## D-045 — Hisob turi Pro; SS-06 ikki darajali stress; swap uch ko'rinishda, 2026-11-15
- **Qarorlar (foydalanuvchi, birorta backtestdan oldin):**
  1. Modellashtiriladigan hisob: Exness **Pro Demo**, MT5, USD, yelka 1:100, Market execution, virtual depozit 10 000 USD. Real hisob ochilmaydi. Qo'shimchasiz nom Pro ekanining yakuniy isboti emas — Pro demo spreadi dataset bilan solishtiriladi.
  2. SS-06 bekor qilinmaydi, ajratiladi: **SS-06A** Pro-realistik stress (spread ×1.5, komissiya 0, slippage 1 pip) — asosiy qabul mezoni (PF, DD, DSR, PBO, musbat expectancy); **SS-06B** SS-06A + 7 USD/lot round-turn — qo'shimcha chidamlilik mezoni (expectancy musbat). 7 USD Pro komissiyasi sifatida ko'rsatilmaydi; hajmga mutanosib, savdo uchun bir marta (0.1 lot → 0.70 USD).
  3. Swap: uch ko'rinish yonma-yon (0 / joriy o'zgarmas / joriy ×2); ishora o'zgarsa `SWAP-SENSITIVE`.
  4. Exness demo hisobini foydalanuvchi hozir ochadi.
- **Aniqlashtirish (CTO, e'tiroz bo'lsa birinchi backtestgacha o'zgartiriladi):** 1 pip slippage — har bir bajarilishga (kirish va har chiqish), zarar tomonga; to'liq savdo uchun 2 pip. Pip: forex 0.0001, oltin 0.01.
- **Ochiq:** oltin uchun slippage birligi (1 pip = 0.01 USD spreadga nisbatan juda kichik); qabul mezoni qaysi swap ko'rinishiga tayanadi.
- Hujjatlar: `STRATEGY_SPECIFICATIONS.md` v1.2 §7.4, `VALIDATION_PLAN.md` §13, `COST_MODEL_SPEC.md` v0.2, `EXNESS_BROKER_SPEC.md`/`.json` v0.2.

## D-046 — Exness Pro demo: spetsifikatsiya eksporti va broker tick solishtiruvi, 2026-11-15
- **Hisob (FACT-MT5, `data/broker_spec/Exness-MT5Trial15_20261115_113224.csv`):** demo, USD, 1:100, `RETAIL_HEDGING` (`margin_mode_raw` 2, `hedge_allowed` 1, `fifo_close` 0), margin call 30%, stop out 0%, server = UTC+0. Symbol yo'li `Pro\Forex\…` — dataset Pro kotirovkasi ekani endi FACT.
- **Tuzatish:** birinchi eksportdagi `RETAIL_NETTING` va `tick_value 0` — skript serverga ulanishdan oldin o'qigan standart qiymatlar edi. Skript endi ulanishni kutadi (`mql5/Export_SymbolSpec.mq5`).
- **Symbol (FACT-MT5):** kontrakt 100000 / 100000 / 100 oz; lot 0.01–200, qadam 0.01; stop/freeze 0; Market execution; point qiymati 1 lot uchun 1.00 / 1.00 / 0.10 USD; 1 lot margin = narx × kontrakt / 100; swap (point, nominal): EURUSD −5.6/0, GBPUSD −1.3/−1.4, XAUUSD −471.7/0, uch karra chorshanba.
- **Broker tick solishtiruvi, 2026-10-19…23, birga-bir moslash (FACT):** dataset ticklarining EURUSD 98.03%, GBPUSD 98.96%, XAUUSD 80.87% i broker terminali tarixida bir xil (bid, ask) bilan topildi; vaqt farqi har kuni o'zgarmas −41 ms (p1 −49, p99 −38); spreadlar bir xil. **Vaqt belgilari tuzatilmadi, dataset fayllari o'zgartirilmadi.**
- **Ochiq (UNKNOWN):** oltindagi 80.9% sababi (INFERENCE: ikki nuqta tezroq oqimni turlicha namunalaydi); −41 ms qaysi tomon soatiga tegishli; broker terminali tick tarixi 2025-06 va undan oldin bo'sh (2026-01-12 bor, 2025-06-16 yo'q) — demak **CLOCK_DRIFT davrlarini broker tarixi bilan tekshirib bo'lmaydi**, bu davrlar uchun yagona tashqi manba HistData bo'lib qoladi; swap amalda yechiladimi; komissiya (faqat bitim tarixidan).
- **Rasmiylik (FACT):** Exness Personal Area'dagi "Tick history" sahifasi `ticks.ex2archive.com` ga havola beradi — dataset manbai rasmiy.

## D-047 — "MQL5 Algo Trading" kanali tahlili: topilmalar va takliflar, 2026-11-15
- **Bajarildi:** 4 728 post tasniflandi (48 Haiku agenti + deterministik iqtibos tekshiruvi: 786/787), eng muhim 50 sahifa o'qildi, 4 tasi jonli sahifada tekshirildi. Hujjat: `research/tg-mql5-algo-trading/SYNTHESIS.md`.
- **FACT:** tester jurnalimizda `real ticks discarded/absent/every tick generation` — 0 marta; barcha real oy o'tkazuvlari real ticklarda o'tgan (Gate 2 ga qo'shimcha dalil).
- **FACT (sahifa):** tester joriy swapni butun tarixga qo'llaydi; testerda `TimeGMT = TimeTradeServer = TimeCurrent`; "History Quality 100%" real tick isboti emas.
- **Xulosa:** kanalda to'rt strategiyaning birortasi uchun qabul qilinadigan dalil yo'q (generatsiya ticklari, nol komissiya, bir yillik testlar).
- **Takliflar T1–T7** — qaror kutilmoqda (SYNTHESIS §5).

## D-048 — Qo'shimcha nazoratlar va keyingi tartib, 2026-11-15
- **Qarorlar (foydalanuvchi):**
  1. To'rt nazoratning hammasi qabul qilindi: MT5 real-tick yaxlitligi (jurnal + tick soni + mustaqil replay — faqat logga tayanilmaydi); `gross + swap + commission = net` yopilishi (ishorali komissiya, aniq tolerans); Monte Carlo uchun blokli bootstrap (blok uzunligi IS dan oldindan, OOS/hold-outga qarab o'zgarmaydi); bar chegarasi sezgirligi ±1/±2/±3 daqiqa (M15/H1/H4/D1; M1 emas; eng yaxshi ofset tanlanmaydi).
  2. Jarayon permutatsiyasi va SPA/Reality Check — ikkalasi ham, Nautilus tomonida.
  3. Swap/komissiyani demo hisobda 0.01 lot bilan bir kecha ushlab tekshirishga ruxsat (faqat demo).
  4. **Tartib:** broker tick provenance (chegaralangan) → COST_MODEL v1.0 → Turtle 20/10. Strategiya kodi va backtest hozircha boshlanmaydi.
- **Shart:** asosiy konfiguratsiya va 60 trial o'zgarmaydi; diagnostikalar alohida qayd etiladi; natijaga qarab tanlov boshlansa, urinishlar trial hisobiga kiradi.
- Hujjat: `VALIDATION_PLAN.md` §14. `PERMUTATION_PROTOCOL.md` hali yozilmagan (birinchi backtestgacha).

## D-049 — Broker tick provenance yakunlandi (D-021 hisoboti), 2026-11-15
- Hujjat: `research/data-sources/BROKER_TICK_PROVENANCE.md`. Chiqish mezonlari E1–E5 bajarildi; 390 instrument-oy qayta tekshirilmaydi.
- **FACT:** EURUSD 97.5–98.6% (bir kun 93.7%), GBPUSD 98.6–99.0% tick broker oqimida aynan bir xil; qolgani asosan ±1 point. Spread taqsimotlari (median/p90/p95/p99) uchala instrumentda bir xil. Vaqt ofseti −43…−40 ms, 2026-01…10 davomida barqaror, instrumentga bog'liq emas.
- **FACT:** XAUUSD — tick hodisalari 96.4–97.5% mos, lekin 16.6–20.1% tickda narx boshqa: mediana 0.55 spread, p90 aynan 1.5 spread (±252 / ±273 point), tizimli ishorasiz. Avvalgi "namunalash farqi" taxmini noto'g'ri edi.
- **Status:** EURUSD, GBPUSD — `STRONGLY_SUPPORTED`; XAUUSD — hodisa/vaqt/spread `STRONGLY_SUPPORTED`, tick narxi `UNRESOLVED` (sababi noma'lum). `CONFIRMED` yo'q: faqat 2026, demo server.
- **Qaror:** vaqt belgilari tuzatilmaydi, dataset o'zgartirilmadi (manifest `585573a7939c5d7d`).
- **COST_MODEL v1.0 uchun takliflar (qaror kutilmoqda):** oltin slippage birligi spreadga bog'lansin (0.5× realistik, 1.5× og'ir); oltinda breakout darajasiga 1.5 spreaddan yaqin signallar `MARGINAL`.

## D-050 — Tashqi baho (ChatGPT) tekshirildi; nazoratlar bajarildi, 2026-11-15
- **Fakt tekshiruvi:** bahodagi raqamlar hisobotga mos. Ikki aniqlik: (1) "oltinda 19–24% tick farq qiladi" — bu aynan mos bo'lmagan ticklarning hammasi (DT + B + D); "shu lahzada boshqa narx" toifasining o'zi 16.6–20.1%. (2) "4 732 dan 4 728" — eksportda 4 732 xabar, 4 tasi matnsiz giveaway yozuvi (id 456, 464, 3069, 3087); hujjatlashtirildi.
- **Qabul qilindi:** XAUUSD loyihada qoladi, lekin alohida ishonchlilik segmenti bilan va eng yuqori yorlig'i `PROVISIONAL` (`VALIDATION_PLAN.md` §15). Narxlar tuzatilmaydi, oqimlar birlashtirilmaydi.
- **Bajarildi:** tester jurnali tekshiruvi avtomatlashtirildi (`vektorix/backtest/mt5_journal.py`, `scripts/mt5_journal_check.py`, 9 test, shundan 7 tasi salbiy). Gate 2 ning olti real o'tkazuvi: jurnal `OK`, yetkazilgan tick soni = `.tk` faylidagi son (6/6). `PERMUTATION_PROTOCOL.md` v0.1 qoralama yozildi (kod yo'q). `DATASET_PROVENANCE.md` §14: tarixiy broker cross-check yo'qligi va CLOCK_DRIFT o'z kuchida ekani.
- **Bajarilmadi:** demo swap/komissiya testi (bozor yakshanba 22:05 UTC da ochiladi); COST_MODEL v1.0 (swap testidan keyin). Strategiya kodi va backtest boshlanmadi.
- **Tartib (o'zgarmadi):** swap/komissiya testi → PERMUTATION_PROTOCOL v1.0 va §14 muvofiqligi → COST_MODEL v1.0 → Turtle 20/10 pariteti → 60 trial.

## D-051 — Swap protokoli tuzatildi; permutatsiya soni va sintetik tekshiruv, 2026-11-15
- **Tuzatish:** "pozitsiya dushanba 00:00 UTC gacha tursa yetarli" degan gapim xato edi. FACT (Exness yordam markazi, arxiv 2026-10-04): swap du–ju, qishda 22:00 GMT+0, shanba–yakshanba qo'llanmaydi. Birinchi rollover — dushanba 22:00 UTC, uch karra — chorshanba 22:00 UTC.
- **FACT (yordam markazi, arxiv 2026-03-09):** hisoblar sukut bo'yicha swap-free; EURUSD, GBPUSD, XAUUSD ro'yxatda; status savdo faolligiga bog'liq va bekor qilinishi mumkin. **Administration fee — UNKNOWN** (Client Agreement matni ochilmadi); demo'da kuzatilmasligi real hisob uchun isbot emas.
- **Qarorlar (foydalanuvchi):** rollover testi va swap-free maqomi testi alohida natija; uch swap ssenariysi (0 / joriy / ×2) saqlanadi; permutatsiya: 200 — pilot, 1 000 — optimallashtirishdan keyingi maqsad, 5 000 — majburiy emas; har permutatsiyada barcha 60 trial qayta hisoblanadi; H1 blok tasdiqlanmagan; optimallashtirish faqat tick etaloni bilan ekvivalentligi isbotlangach.
- **O'lchov:** bitta permutatsiya ≈ 8.6 yadro-soat (pastki chegara); 1 000 ta ≈ 20 kun 18 yadroda — hozirgi holatida qabul qilinmadi.
- **Sintetik natija:** false positive uchala blokda nominal; kunlik/haftalik blok qisqa gorizontli alpha'ni ko'rmaydi (5.5–7.5%), H1 ko'radi (18%), lekin power umuman past. Hujjat: `PERMUTATION_PROTOCOL.md` v0.2 §10; vazifalar jadvali `VALIDATION_PLAN.md` §14.7; test protokoli `COST_MODEL_SPEC.md` oxirida.

## D-052 — GitHub bilan ishlash tartibi, 2026-11-15
- **Qarorlar (foydalanuvchi, 9 band):** (1) VektoriX branchi push + PR + merge; (2) tadqiqot hujjatlari `trading-lab` reposida; (3) CI: pytest + ruff + mypy (toza fayllar ro'yxati); (4) main himoyasi: PR + yashil CI; (5) pre-registration: commit + annotated tag + SHA-256, v1.0 muzlatilgach; (6) Issues + milestone'lar; (7) sirlar: uch qatlam; (8) repoga faqat matn va kichik JSON, qolgani manifestda; (9) eski repolar — avval ko'rib chiqish.
- **Bajarildi:** VektoriX PR #1 merge qilindi (`cf7cb92`), CI yashil (`cb0b39b` da). trading-lab PR #1 merge qilindi (`cda5801`): 498 fayl, 6.9 MB + `WORKSPACE_MANIFEST.json` (5 292 fayl, 783 MB, SHA-256). 4 milestone, 12 issue.
- **CI topgan xato:** `.gitignore` dagi `data/` qoidasi `legacy-trade/src/scalp/data/` manba paketini ham yashirgan — u hech qachon commit qilinmagan, toza klonda 13 test fayli import qila olmasdi. Tuzatildi.
- **Cheklovlar:** GitHub Free tarifida private repoda ruleset (403) va secret scanning yoqilmaydi — (4) va (7) ning GitHub qismi bajarilmadi. Ruff butun repoda toza emas (461 topilma, eski fayllar) — CI da ruff va mypy `ci/strict-files.txt` ro'yxatida majburiy, qolgani texnik qarz (VektoriX issue #2).
- **Qoida:** hujjatlar workspace'da tahrirlanadi, `research/tools/sync_to_trading_lab.py` bilan ko'chiriladi; push faqat foydalanuvchi so'raganda.

## D-053 — Trend-alpha simulyatsiyasi; repo tarixi auditi, 2026-11-15
- **Simulyatsiya (FACT, sintetik):** false positive barcha bloklarda nominal (3.5–6.0%). Ko'p kunlik trend alpha uchun kunlik blok H1 blok bilan teng power beradi (36.0% va 36.7%, kuchli alpha, 4.75 yil) va volatillik klasterini saqlaydi; haftalik blok yutqazadi (22.0%). Qator uzunligi power'ni oshiradi (24.5% → 36.7%). Power baribir past — rad eta olmaslik "ustunlik yo'q" emas.
- **Holat:** `PERMUTATION_PROTOCOL.md` v0.2 — `DRAFT / NOT APPROVED`; blok uzunligi tanlanmagan. Taklif: haftalik blokni chiqarish; H1 (hamma uchun) yoki timeframe'ga qarab (H1 / kun) — foydalanuvchi qarori. Annotated tag qo'yilmagan.
- **Repo tarixi auditi (`research/tools/git_history_secret_audit.py`, qiymatlar chiqarilmadi):** `Trading` tarixidagi 2 ta eski commit'da Telegram token va chat ID qolgan (`75cbfb3` faqat daraxtdan o'chirgan) — token bekor qilinishi kerak (foydalanuvchi); tarixni qayta yozish alohida qaror. `Trading/MT_STEP_BY_STEP.md` da 8 belgili parolga o'xshash qiymat — misolmi yoki haqiqiymi UNKNOWN. Boshqa barcha topilmalar placeholder. Maxfiy kalit, GitHub token, API hash to'rt repoda ham topilmadi.

## D-054 — Permutatsiya: registrning haqiqiy tarkibi bilan qayta sinov; tanlov qoidasi oldindan, 2026-11-15
- **Qarorlar (foydalanuvchi):** timeframe'ga qarab blok — keyingi tekshiruv uchun gipoteza (v1.0 emas); haftalik blok nomzodlardan chiqarildi; simulyatsiya `TRIAL_REGISTRY` ning aniq tarkibi bilan qayta o'tkaziladi (M15 21, H1 33, H4 3, D1 3); 30/30 natijalari exploratory benchmark sifatida saqlanadi; yakuniy tekshiruv 999 permutatsiya; natija qoniqarsiz bo'lsa testni diagnostika roliga tushirish ko'rib chiqiladi; PC va Ubuntu serverlarida hisoblash benchmarki.
- **Mening xatoim:** 30/30 simulyatsiyani registr tarkibini tekshirmasdan qurganman; M15 triallari (21 ta) uchun blok umuman belgilanmagan edi.
- **Oldindan yozildi (natijalarsiz):** 81 konfiguratsiyadan tanlash qoidasi, alohida tasdiqlash bosqichi (yangi seed, 999 permutatsiya), muvaffaqiyatsizlik sharti va rolni pasaytirish sharti (eng past power < 50%) — `PERMUTATION_PROTOCOL.md` §10.6.
- **Holat:** simulyatsiya fonda; protokol `DRAFT / NOT APPROVED`. Registr, strategiya parametrlari va 60 trial o'zgarmadi; strategiya backtesti boshlanmagan.
- **PC o'lchovi (FACT, simulyatsiya paytida):** i7-13700F (16 fizik / 24 mantiqiy yadro), 31.8 GB RAM, NVMe SSD. 15 worker har biri bitta yadroning 96–99% ini oladi, RSS 36–120 MB; jami ~1.4 GB. Cheklovchi omil — CPU (yuklanish 99%), RAM va disk emas. Har jarayonda 24 thread ochilgan (BLAS hovuzi), lekin CPU ulushi bir yadro atrofida — haddan tashqari yuklanish belgisi ko'rinmadi; benchmarkda alohida tekshiriladi.

## D-055 — Kechki savol-javob: optimallashtirish, xarajat modeli, protokol, 2026-11-15
- **Qarorlar (foydalanuvchi, 12 savol):**
  1. GPU optimallashtirish boshlanmaydi. Birinchi navbatda CPU: bir instrumentning 20 variantini bitta tick replay'da hisoblash va sirpanuvchi min/max. Prototip yuki — **Gate 2 skriptli orderlari** (strategiya kodi emas). Mustaqillik usuli — avval tadqiqot. Benchmark **HSM'da, hozir**; chegarasi: 32 workergacha, qisqa yugurishlar, 1 GB dan kam disk, oxirida o'chiriladi.
  2. COST_MODEL (v0.3): oltin slippage 0.5× / 1.5× joriy spread; qabul mezoni `SWAP-CURRENT`; gap ijrosi pessimistik; administration fee alohida ssenariysiz UNKNOWN; oltinda `MARGINAL` belgisi. v1.0 demo testdan keyin.
  3. Permutatsiya: statistika — kunlik net daromaddan Sharpe; qaror α = 0.05 (0.10 faqat hisobotda); tasdiqlash 999 permutatsiya; instrumentlararo korrelyatsiya tasdiqlash bosqichida qo'shimcha tarmoq.
  4. Demo swap testi — rejalashtirilgan vazifa bilan. Bugungi hujjatlar trading-lab ga kecha oxirida bir marta. Roadmap matni (D-056 da aniqlashtirildi): **real kapitalni joylashtirish — loyiha doirasidan tashqarida**; **demo forward — yakuniy strategiya validatsiyasining bir qismi**. "Real kapital ishlatilmaydi" qoidasi o'zgarmagan.
- **Tuzatish (mening noaniqligim):** savolda gap ijrosini "tick narxi (pessimistik)" deb yozgan edim. Pessimistik tomon SL uchun tick narxi, **TP uchun esa limit narxi** (ijobiy slippage hisobga olinmaydi). COST_MODEL §5 ga shu aniq shaklda yozildi.
- **Prototip (FACT):** `vektorix/backtest/multi_replay.py` — bitta engine, `OmsType.HEDGING`, har variant alohida Nautilus strategiyasi, chiqish orderlari o'z pozitsiya id siga bog'langan. 4 test: umumiy replay'da har variant yakka replay'dagi bilan aynan bir xil fill oladi; bitta variantni olib tashlash boshqalarini o'zgartirmaydi. **Cheklov:** hisob umumiy (balans, margin) — equity'dan hajm hisoblaydigan strategiya o'z daftarini yuritishi kerak; bu hali sinalmagan.
- Strategiya kodi va backtest boshlanmagan.

## D-056 — Kechki ikkinchi savol-javob: mustaqillik, hisob tekshiruvi, tasdiqlash joyi, 2026-11-15
- **Qarorlar (foydalanuvchi):** to'rt ish hozir bajariladi (moliyaviy mustaqillik testi, swap skriptiga hisob tekshiruvi, korrelyatsiya nazorati dizayni, real kapital matni); permutatsiya testining roli 4.75 yillik natijadan keyin aniqlanadi; **HSM'dagi Nautilus muhiti (≈1 GB) doimiy qoladi**; **tasdiqlash bosqichi HSM'da, 32 workergacha**.
- **Real kapital (aniqlashtirildi):** joylashtirish loyiha doirasidan tashqarida; demo forward — yakuniy validatsiyaning bir qismi.
- **Moliyaviy mustaqillik (FACT, 9 test):** har variant o'z daftarini yuritadi (boshlang'ich equity, realizatsiya qilingan PnL, band margin, equity egri chizig'i) va hajmni faqat shundan hisoblaydi. Umumiy replay'da fill, hajm va equity egri chizig'i yakka replay'dagi bilan aynan bir xil; "halokatli" variant qo'shilganda boshqalari o'zgarmaydi; o'z margin chegarasi oshsa variant orderni o'zi o'tkazib yuboradi.
- **Topilma (FACT, sababi o'qilmagan):** Nautilus 1.231 bu venue sozlamasida 1 000 USD lik umumiy margin hisobida 60–70 lotlik orderlarni rad etmasdan to'ldiradi. Demak umumiy hisob variantlarni bog'lamaydi, lekin u **margin modeli ham emas**: margin, margin call va stop out faqat o'z daftarimizda modellashtirilishi kerak. Bu `COST_MODEL` §6 ga ta'sir qiladi (stop out'ni dvigatel hisoblamaydi).
- **Swap skripti:** uch shart (demo, "Trial" server, kutilgan hisob raqami) bajarilmasa order yuborilmaydi. Raqam faqat `mt5/swaptest_account.local` da (git'ga va trading-lab ga kirmaydi), solishtiriladi, chiqarilmaydi. Salbiy sinov: noto'g'ri raqam → `REFUSED`; to'g'ri raqam → o'tdi.
- **Tasdiqlash rejasi** ishga tushirishdan oldin `PERMUTATION_PROTOCOL.md` §10.10 ga yozildi (tarmoqlar, qatorlar soni, baholash qoidalari).
- VektoriX: branch `feat/multi-replay-prototype`, commitlar `8ca11b4`, `d5cf429`; push qilinmagan.

## D-057 — Saralash tugadi, tasdiqlash boshlandi; bitta replay benchmarki, 2026-11-15
- **Saralash (FACT, sintetik):** 81 konfiguratsiyaning hammasi null tekshiruvidan o'tdi; qoida "blok = signal timeframe" ni tanladi; eng past power 4.75 yilda 31.7% (2 yilda 12%) → saralash bo'yicha rol "faqat diagnostika". Batafsil: `PERMUTATION_PROTOCOL.md` §10.11.
- **Tasdiqlash:** HSM'da 32 worker bilan ishga tushirildi (166 ish, 999 permutatsiya, kunlik Sharpe, korrelyatsiya tarmog'i). Reja va baholash qoidalari §10.10 da oldindan yozilgan. Natija kelguncha protokol DRAFT.
- **Bitta replay benchmarki (FACT, HSM, EURUSD 2017-10, skriptli orderlar):** 20 variant bitta replay'da 22.1 s, 20 ta alohida replay'da 173.3 s — 7.9 barobar; fill digest bir xil. Haqiqiy strategiyalar uchun koeffitsiyent o'lchanmagan (`REVIEW_2026-11-15_COMPUTE_AND_PROTOCOLS.md` §5).
- **HSM:** muhit `~/apps/vxbench/` (975 MB) doimiy; serverning `~/AGENTS.md` fayliga 15-bo'lim qo'shildi.
- **Demo swap testi:** oltita bir martalik Windows vazifasi (`VektoriX-SwapTest-*`): ochish 2026-11-16 10:00, suratlar 11-17 va 11-19 kunlari 02:50 / 03:15, yopish 11-19 03:30 (Toshkent vaqti).

## Ochiq qarorlar
- **D-021** — mustaqil ikkinchi tick manbasi (HistData yoki Dukascopy S3) va Exness foydalanish shartlari.
- **D-009 (C)** — C-sinf EA'larni VM'da demo'da ishga tushirish (keyinroq keng muhokama).
- Compiled EA'lar xatti-harakat profili (VALIDATION_PLAN §9) ham D-009 muhokamasi bilan birga.
