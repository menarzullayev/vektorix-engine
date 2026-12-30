# GATE2_PLAN — NautilusTrader va MT5 o'rtasida dvigatel validatsiyasi

**Sana:** 2026-11-15 · **Holat: YOPILDI belgilangan doirada (D-043).** 2A ma'lumot va tick replay, 2B.1 barlar (M1/H4/D1), 2B.2 asosiy ijro semantikasi — PASS (264 tekshiruv, `DATA` = 0, `UNEXPLAINED` = 0). Xarajat, PnL, pending order va strategiya pariteti Gate 2 ga kirmaydi; ular strategiya natijalarini qabul qilishdan oldingi majburiy shartlar (`GATE2_REPORT.md` §9.1).
**Bog'liq:** D-003 (Nautilus asosiy + MT5 mustaqil tekshiruv + VektoriX), D-018 (host cheklovlari), D-026 (ma'lumot siyosati), `VALIDATION_PLAN.md` §6.

## 1. Maqsad va chegaralar
- **Maqsad:** bir xil kiruvchi tick'lar, bir xil instrument spetsifikatsiyasi va bir xil xarajat modeli bilan ikki dvigatel bir xil event tartibi va bir xil ijro natijasini beradimi — o'lchash. Farqlarni tasniflash.
- **Kirmaydi:** strategiya foydaliligi, parametr optimizatsiyasi, haqiqiy yoki demo hisobda savdo, uchinchi tomon EA'lari.
- Gate 2 Gate 1 ni almashtirmaydi: ma'lumot yorlig'i `cross_checked` (D-031), manba rasmiyligi tasdiqlanmagan.

## 2. Bosqichlar va holat

| # | Bosqich | Natija | Holat |
|---|---|---|---|
| 2.0 | Rasmiy MQL5 API'ni tekshirish | 12 fakt, 9 ochiq savol (`MT5_CUSTOM_SYMBOL_DESIGN.md` §1–2) | ✅ bajarildi (2 sahifa ochilmadi — U7) |
| 2.1 | Sintetik fixture'lar GT-01…GT-10 | 15 fixture, CSV+JSON eksport | ✅ bajarildi |
| 2.2 | Nautilus tomoni golden testlari | 30 test, 13 o'lchangan konvensiya | ✅ bajarildi (commit `0d6b513`, `39c1334`) |
| 2.3 | MT5 import/qayta o'qish skripti | `mql5/Gate2_ImportTicks.mq5` (CSV yoki `.tk`; ixtiyoriy M1 barlar) | ✅ kompilyatsiya (0 xato, 0 ogohlantirish) va 16 fixture'da bajarildi |
| 2.3a | Parquet → `.tk` + `.m1.csv` konvertori | `mt5_ticks.py`, `scripts/gate2_parquet_to_tk.py` | ✅ bajarildi (2 haqiqiy oyda digest round-trip OK) |
| 2.4 | MT5 muhiti (rasmiy terminal, portable katalog, asosiy Windows profilida — D-036) | ishlaydigan terminal | ✅ o'rnatildi: `mt5/terminal/`, build 6320, imzo Valid (D-038) |
| 2.5 | Tick import POC + round-trip | readback SHA-256 = fixture digest; U1, U4, U5, U8 javoblari | ✅ 16/16 fixture: SHA-256 mos (`DATA` = 0). Haqiqiy oy hali import qilinmagan |
| 2.6 | MT5 minimal test EA + fill jurnali | `Gate2_ScriptedOrders.mq5`, `gate2_compare_mt5.py` | ✅ EA testerda 16 fixture'da bajarildi (MetaQuotes-Demo demo hisobi bilan); solishtirish skripti ✅ |
| 2.7 | Ijro pariteti GT-04…GT-10 | uch ustunli jadval, farq tasnifi; U2, U3, U6 javoblari | ✅ `GATE2_REPORT.md`: kirish/chiqish vaqti, narxi, sababi va hajmi mos; 2 ta `CONVENTION` (test oxirida majburiy yopish). U6 (komissiya) ochiq |
| 2.8 | Bar qurilishi pariteti (M1/H1, UTC chegaralar) | tick → OHLC ikki dvigatelda bir xil | ✅ MT5 M1 barlari (GT-11) etalon bilan aynan mos: chegaradagi tick yangi barni ochadi, bo'sh daqiqada bar yo'q. Nautilus ichki agregatori mos emas, o'z `TickBarBuilder` mos (D-035). H4/D1 (Nyu-York 17:00) hali tekshirilmagan |
| 2.9 | Haqiqiy ma'lumot bilan paritet (2–3 instrument-oy) | bir xil skriptlangan order'lar, bir xil fill'lar | ✅ EURUSD 2017-10 (toza), EURUSD 2019-02 (`CLOCK_DRIFT`), XAUUSD 2016-01 (daraja B, `DEGRADED`): uchalasi PASS; 1 ta yangi `CONVENTION` (TP ustidan sakrash) |
| 2.10 | Strategiya darajasidagi paritet (bitta strategiya, Turtle 20/10) | savdolar ro'yxati mos | ➡️ Gate 2 dan chiqarildi (D-043): strategiya bosqichining majburiy sharti |
| 2.11 | Gate 2 hisoboti va qaror | `GATE2_REPORT.md` | ✅ `GATE2_REPORT.md`; Gate 2 belgilangan doirada yopildi (D-043) |

## 3. Qabul mezonlari (taklif — foydalanuvchi tasdig'i kerak)
1. GT-01…GT-10: `DATA` va `UNEXPLAINED` turidagi farq 0 (`CROSS_ENGINE_TEST_PLAN.md` §5).
2. MT5 testeri bizning tick'larni ishlatganini isbot: tester jurnali va readback (A10 xavfi yopilgan).
3. Har bir `CONVENTION` farqi yozilgan, Nautilus tomonida sozlangan yoki ta'siri o'lchangan.
4. 2.9 da: fill narxlari va vaqtlari aynan mos; PnL farqi faqat hujjatlashtirilgan konvensiyalardan.
5. 2.10 da: savdolar soni va yo'nalishi mos; kirish/chiqish vaqti farqi 0 tick. Mos kelmasa — strategiya backtesti boshlanmaydi.

Agar MT5 bizning tick'larni ishonchli qabul qilmasa (R1/R2), variantlar: (a) MT5'ni faqat daraja A va tie'siz ma'lumot uchun ishlatish; (b) ikkinchi mustaqil tekshiruv sifatida boshqa dvigatel tanlash. Bu alohida qaror bo'ladi.

## 4. Foydalanuvchidan kerak bo'ladigan harakatlar (2.4 uchun)
1. ~~Administrator bo'lmagan alohida Windows foydalanuvchisini yaratish~~ — foydalanuvchi qarori bilan bekor qilindi (D-036): MT5 asosiy profilga, alohida portable katalogga o'rnatiladi. Bu faqat o'zimiz yozgan `Gate2_*` kodi uchun; begona EA ishga tushiriladigan bo'lsa D-018 ning 1-bandi qayta kuchga kiradi.
2. Rasmiy MetaQuotes MT5 o'rnatuvchisini yuklab olish va ishga tushirishga aniq ruxsat (fayl nomi, manba va hajmi so'ralganda ko'rsatiladi).
3. `metatrader5.com` hujjatlari shu kompyuterdan ochilmayapti; portable rejim va tester ini kalitlarini (U7) o'zingiz brauzerda ochib bera olasizmi yoki boshqa tarmoqdan sinab ko'ramizmi — hal qilish.
4. Demo hisob kerak bo'lsa (custom symbol testeri uchun kerak bo'lmasligi mumkin — UNVERIFIED), parolni faqat o'zingiz kiritasiz.

## 5. Parallel ishlar va bog'liqliklar
- **Gate 1 to'liq taqqoslash** (HistData 390 oy) — fonda yuklanmoqda; Gate 2 ga bog'liq emas.
- **`STRATEGY_SPECIFICATIONS.md`** — 2.10 uchun kerak; ochiq qarorlar (SS-xx) foydalanuvchi tasdig'ini kutadi.
- Mavjud ingestion kodi o'zgartirilmagan. Gate 2 ishlari `feat/gate2-cross-engine` branch'ida.

## 6. Xavflar
| Xavf | Daraja | Yumshatish |
|---|---|---|
| Tester real tick o'rniga generatsiya qilingan tick ishlatadi (A10) | yuqori | M1 barlarni o'sha tick'lardan berish; tester jurnalini tekshirish; GT-05 |
| Bir millisekunddagi tartib/dublikatlar MT5'da saqlanmaydi (U4/U5) | o'rta | GT-02/GT-03 readback; daraja B ni MT5 paritetidan chiqarish |
| Stop/SL narxi konvensiyasi farq qiladi (U2) | o'rta | Nautilus `market_on_touch`; MT5 natijasiga qarab slippage modeli |
| MT5 tick bazasi diskni to'ldiradi (U8) | o'rta | avval bitta oy, 15 GB zaxira qoidasi |
| Hujjat sahifalari ochilmaydi (U7) | past | foydalanuvchi brauzeri |

## 7. Bajarilmagan narsalar (aniq ro'yxat)
Gate 2 ni yopish qarori (foydalanuvchi) · komissiya, swap, margin va PnL pariteti · slippage > 0 va kechikish · pending order'lar va qisman yopish · strategiya darajasidagi paritet (Turtle 20/10) · haqiqiy oldingi oy bilan "isitish" · kuzgi DST takrorlanadigan soatida tick bo'lgan holat. To'liq ro'yxat: `GATE2_REPORT.md` §8.

## 8. MT5 tayyor bo'lganda bajariladigan ketma-ketlik
1. `python scripts/gate2_export_fixtures.py data/gate2_fixtures` → `*.csv` fayllarni `<MT5 ma'lumot katalogi>/MQL5/Files/gate2/` ga nusxalash.
2. Har bir fixture uchun `Gate2_ImportTicks` skripti (`InpRates=false`): jurnaldagi "M1 bars after CustomTicksReplace" qatori U1 ga javob beradi; `<id>.readback.csv` hosil bo'ladi.
3. Tester (Every tick based on real ticks, kechikish 0) da `Gate2_ScriptedOrders`: `InpOrders` = JSON'dagi `orders_spec`. Chiqish: `<id>.ticks.csv`, `<id>.fills.csv`, `<id>.bars.csv` (yoki jurnaldagi `GATE2|` qatorlari).
4. `python scripts/gate2_compare_mt5.py <chiqish katalogi> research/GATE2_REPORT.md` → `PASS` / `FAIL` / `BLOCKED`.
5. Haqiqiy oy: `python scripts/gate2_parquet_to_tk.py data/curated/exness <out> EURUSD:2019-02` → `.tk` ni `InpBinary=true` bilan import qilish; avval disk hajmini o'lchash (U8).

## 9. Birinchi ishga tushirish natijalari (2026-11-15, D-039)
- Buyruq: `terminal64.exe /portable /config:<ini>`; `[StartUp] Script=…, Symbol=EURUSD, Period=H1, ScriptParameters=<set>` ishladi (U7 ning shu qismi — FACT, kuzatuv). Yordamchi skriptlar: `mt5/run_import.ps1`, `mt5/run_tester.ps1`.
- Terminal hisobsiz ishga tushdi; demo hisob avtomatik ochilmadi. Skript EURUSD chartida (o'rnatma bilan kelgan `Bases/Default`) bajarildi.
- 16 fixture: `CustomTicksReplace` yozgan soni = manba soni; `CopyTicksRange` qaytargan ketma-ketlikning SHA-256 i fixture digest'iga teng (Python'da tekshirildi). Nusxalar: `data/gate2_mt5_out/*.readback.csv`.
- Tester: `[Tester]` konfiguratsiyasi qabul qilindi, lekin jurnal: `tester not started because the account is not specified`. Demak tester uchun terminalda hisob bo'lishi shart.
- Kuzatuv: terminal `MCP started on 127.0.0.1:22346` deb yozadi — build 6320 lokal portda xizmat ochadi (faqat localhost). Biz undan foydalanmaymiz.

## 10. Tester natijalari (2026-11-15, D-040)
- Buyruq: `mt5/run_all.ps1` (nusxasi `repos/VektoriX/scripts/mt5/`). Har fixture: import (300 "isitish" bari bilan) → tester (`Model=4`, real tick; `ExecutionMode=0`) → `data/gate2_mt5_out/`.
- **Natija: PASS** — 116 tekshiruv, 114 `MATCH`, 2 `CONVENTION`, 0 `DATA`, 0 `UNEXPLAINED`, 0 `MISSING`.
- Tester yetkazgan tick'lar ketma-ketligi 16/16 fixture'da manba bilan SHA-256 bo'yicha bir xil (A10 xavfi sintetik fixture'larda yuzaga chiqmadi; jurnal: "generating based on real ticks").
- Yo'lda topilgan uchta shart (FACT, kuzatuv): (1) test boshlanishidan oldin tarix bo'lmasa tester boshlanishni oxiriga suradi va 0 tick yetkazadi; (2) custom symbol'da `SYMBOL_VOLUME_MAX` berilmasa order "Invalid volume" bilan rad etiladi; (3) asosiy/margin valyutasi USD bo'lmasa tester savdo serveridan haqiqiy EURUSD tick'larini yuklaydi — uchala valyuta USD qilindi.
- Custom symbol terminal majburan to'xtatilsa saqlanmaydi; import skripti ish tugagach `TerminalClose(0)` chaqiradi.
