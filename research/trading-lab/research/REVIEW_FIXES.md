# REVIEW tuzatishlari jurnali

**Sana:** 2026-11-15 · **Manba:** `REVIEW.md` (mustaqil tanqidiy review: 34 topilma — High 5, Medium 18, Low 11; spot-check 46 — OK 31, WRONG 11, CANNOT VERIFY 4).
Asl hujjatlar o'chirilmadi: tuzatishlar joyida kiritildi va har birida `REVIEW RV-xx` belgisi qoldirildi; v1 hisobot `REPORT_v1.md`da saqlanadi.

## Yangi dalillar (review talab qilgan)

| Fayl | Mazmun |
|---|---|
| `tg-takrorlanmas-robotlar/evidence/mql5_signal_titles_2026-11-15.tsv` | 31 signal sahifa sarlavhasi (28 "not found", 3 mavjud) — RV-10 |
| `…/evidence/authenticode_2026-11-15.csv` | 40 PE uchun Authenticode status/signer/thumbprint — RV-09 |
| `…/evidence/defender_loose_files.txt`, `defender_nested.txt` | loose `files\` va ichma-ich arxivlar uchun Defender — topilma yo'q — RV-03 |
| `…/evidence/word_macros.txt` | 26 `.doc/.docx` — VBA makro yo'q (olevba) — RV-03 |
| `…/evidence/nested_extract.txt`, `scan_nested/` | 11 ichma-ich arxiv ochildi va skanerlandi (yangi: ikkinchi `srvcli.dll`) — RV-03 |
| `…/scan_v2/`, `scan_loose_v2/` | tuzatilgan skaner (pozitsion `lookahead_on`, `.ex4` import, Windows DLL import qoidalari) — RV-06 |

## Holat bo'yicha

| RV | Severity | Holat | Qayerda |
|---|---|---|---|
| RV-01 | High | ✅ tuzatildi — shortlist ustiga risk sinfi/BLOCK jadvali va "tavsiya emas" ogohlantirishi | `EA_CATALOG.md` §4 |
| RV-02 | High | ✅ tuzatildi — har 3 signal uchun balans va equity DD; dalilsiz xulosa olib tashlandi | `REPORT.md` §3.1, `claims.md` E02 |
| RV-03 | High | ✅ tuzatildi — qo'shimcha skaner + qamrov bo'limi | `SECURITY_AUDIT.md`, `_binaries.md` §0 |
| RV-04 | High | ✅ tuzatildi — WFA faqat IS ichida, OOS iste'mol jurnali, global trial registry, strategiyalararo DSR | `VALIDATION_PLAN.md` §4 |
| RV-05 | High | ✅ tuzatildi — ikki bosqichli MT5 kalibrlash (bir xil ma'lumot = paritet gate; broker tick = sezgirlik); raqamli tolerantliklar "asoslanmagan" deb belgilandi | `VALIDATION_PLAN.md` §6, §7 |
| RV-06 | Medium | ✅ tuzatildi — skaner regeksi + 2 yangi qoida; 138 `lookahead_on` | `tools/static_scan.py`, `_binaries.md` §3 |
| RV-07 | Medium | ✅ 39 PE / 22 noyob; 34 DLL / 20 nom | `_binaries.md` §0, `REPORT.md` §1 |
| RV-08 | Medium | ✅ 80 MQL arxivda (94 jami); ≥ 31 Pine MPL-2.0 | `REPORT.md` §1 |
| RV-09 | Medium | ✅ xom Authenticode natijasi saqlandi | `evidence/` |
| RV-10 | Medium | ✅ sarlavhalar saqlandi; "sotuvchi yopgan" → UNKNOWN | `REPORT.md` §3.1, `claims.md` E01 |
| RV-11 | Medium | 🟡 qisman — ogohlantirish qo'shildi; aniq CONFIRMED soni F2 da qayta sanaladi | `STRATEGY_RESEARCH.md` §1 |
| RV-12 | Medium | ✅ parol uchraydigan postlar to'liq ro'yxati (regeks nomzodlari, turi bo'yicha; qiymatlarsiz) | `REPORT.md` §4 |
| RV-13 | Medium | ✅ #1224, #5473, #3117/#3234 — FACT/INFERENCE ajratildi | `REPORT.md` §4 |
| RV-14 | Medium | ✅ D01 statusi "faqat hujjat-ichki moslik", ichki ziddiyat qayd etildi | `claims.md` D01 |
| RV-15 | Medium | ✅ B07–B09 → ❔ Unverified | `claims.md` |
| RV-16 | Medium | ✅ "FACT" → "CLAIMED (dokumentatsiya)"; swap F1 da birinchi tekshiriladi | `ENGINE_COMPARISON.md` |
| RV-17 | Medium | ✅ Dukascopy mavjudligi/hajmi F0 tekshiruviga qo'yildi (hozircha UNKNOWN) | `VALIDATION_PLAN.md` §2 |
| RV-18 | Medium | ✅ Pirate/TopBottom asl instrumentlari data rejasiga qo'shildi | `VALIDATION_PLAN.md` §2 |
| RV-19 | Medium | ✅ "eksfiltratsiya topilmadi" faqat manbali 94 fayl uchun — chegara yozildi | `SECURITY_AUDIT.md` |
| RV-20 | Medium | ✅ ex4/ex5 DLL'ni statik aniqlab bo'lmasligi va terminal darajasidagi himoya tushuntirildi | `VALIDATION_PLAN.md` §9 |
| RV-21 | Medium | ✅ errata | `VEKTORIX_AUDIT.md` oxiri |
| RV-22 | Medium | ✅ DV7 paket darajasida High | `_binaries.md` BIN-12 |
| RV-23 | Medium | ✅ §6 tarixiy deb belgilandi, amaldagi rejaga havola | `REPORT.md` §6 |
| RV-24 | Low | 🟡 SEA qator soni tuzatildi (6092); "14 vs 15 EA" farqi (e-Regr) — keyingi katalog yangilanishida | `EA_CATALOG.md` |
| RV-25 | Low | ✅ fxbank24.ru faqat DLLFisher'da | `_binaries.md` BIN-08 |
| RV-26 | Low | ✅ errata | `VEKTORIX_AUDIT.md` |
| RV-27 | Low | ✅ metrika nusxalari izohi tuzatildi; demo muddati VALIDATION_PLAN bo'yicha | `VALIDATION_PLAN.md` §5, `REPORT.md` §6 |
| RV-28 | Low | ✅ xom skaner ro'yxatiga dispozitsiya qo'shildi | `_binaries.md` §3 |
| RV-29 | Low | ✅ jurnal ID'lari uchun `X-` prefiksi izohi | `claims.md` |
| RV-30 | Low | ⏳ ochiq — mavzular soni usulga bog'liq; REPORT §1 dagi sonlar "regeks usuli: `flags.py`" deb qayta hisoblanadi | `REPORT.md` §1 |
| RV-31 | Low | ✅ D-010: `chunks/*.txt` da 39 qiymat `[REDACTED]` (2 o'tish; qolgan raqamli credential: 0); redaksiyagacha nusxa `chunks_backup_pre_redaction/` (lokal zaxira); asl eksport va `extracted/` o'zgarmagan. Eslatma: 1-o'tish tekshiruvida bitta investor-parol qiymati sessiya chiqishida ko'rinib qoldi | `tg-takrorlanmas-robotlar/chunks/` |
| RV-32 | Low | ✅ #1116/#5904 domenlari vaqt-serverlar — "imkoniyat" deb yumshatildi | `REPORT.md` §4 |
| RV-33 | Low | ⏳ ochiq — `.url` domenlari (forexwinners.net, forexcracked.com) provenans tahliliga qo'shiladi (INFERENCE sifatida) | — |
| RV-34 | Low | ✅ S1 ifodasi yumshatildi | `REPORT.md` §5 |

**Natija:** 34 dan 30 tasi tuzatildi, 2 tasi qisman (RV-11, RV-24), 2 tasi ochiq (RV-30, RV-33 — Low).
