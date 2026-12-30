# MT5_CUSTOM_SYMBOL_DESIGN — Parquet tick'larini MT5 Custom Symbol'ga kiritish loyihasi

**Sana:** 2026-11-15 · **Holat:** POC BAJARILDI: import, qayta o'qish va tester (16 fixture, PASS). Javoblar §2a da. Haqiqiy oy hali import qilinmagan. · **Bog'liq:** `GATE2_PLAN.md`, `CROSS_ENGINE_TEST_PLAN.md`, D-018 (host cheklovlari)

Belgilar: **FACT** = rasmiy MQL5 hujjatida o'qildi (havola bilan, 2026-11-15); **UNVERIFIED** = hujjatda topilmadi yoki sahifa ochilmadi; **POC** = birinchi ishga tushirishda o'lchanadi.

## 1. Rasmiy API bo'yicha tasdiqlangan faktlar

| # | Fakt | Manba |
|---|---|---|
| A1 | `int CustomTicksReplace(symbol, long from_msc, long to_msc, const MqlTick& ticks[], uint count=WHOLE_ARRAY)`; qaytaradi: yangilangan tick soni yoki −1 | mql5.com/en/docs/customsymbols/customticksreplace |
| A2 | Massiv **saralanmaydi**; tick'lar `time_msc` bo'yicha kamaymaydigan tartibda bo'lishi shart. Bir millisekundda bir nechta tick bo'lishi mumkin | shu sahifa |
| A3 | Almashtirish **kunma-kun** bajariladi. Tartib buzilgan tick uchrasa shu kunda to'xtaydi: oldingi kunlar almashtirilgan, shu kun va keyingilari o'zgarmagan holda qoladi | shu sahifa |
| A4 | Massivda biror davr uchun ma'lumot bo'lmasa, o'sha davr tarixda "teshik" bo'lib qoladi (o'chirish kabi ishlaydi) | shu sahifa |
| A5 | `CustomTicksAdd` symbol Market Watch'da tanlangan bo'lishini talab qiladi va broker serveridan kelgan tick'ni taqlid qiladi; aks holda `CustomTicksReplace` ishlatiladi | mql5.com/en/docs/customsymbols/customticksadd |
| A6 | `time_msc` nol bo'lmasa `time = time_msc/1000`; flaglar qiymati > 0 bo'lgan maydonlardan olinadi; `TICK_FLAG_BUY/SELL` custom symbol tarixiga yozilmaydi | shu sahifa |
| A7 | `int CopyTicksRange(symbol, MqlTick& ticks[], uint flags=COPY_TICKS_ALL, ulong from_msc=0, ulong to_msc=0)`; ikkala chegara ham **kiradi**; indeks 0 = eng eski tick; xatolar: `ERR_HISTORY_TIMEOUT`, `ERR_HISTORY_SMALL_BUFFER`, `ERR_NOT_ENOUGH_MEMORY` | mql5.com/en/docs/series/copyticksrange |
| A8 | `MqlTick`: `datetime time; double bid; double ask; double last; ulong volume; long time_msc; uint flags; double volume_real` | mql5.com/en/docs/constants/structures/mqltick |
| A9 | `CustomSymbolCreate(name, path="", origin=NULL)`; nom ≤ 31 belgi, faqat lotin harflari, raqamlar va `. _ & #`; hamma custom symbol `Custom` bo'limida | mql5.com/en/docs/customsymbols/customsymbolcreate |
| A10 | Tester "Every tick based on real ticks" rejimida: daqiqa barida tick bo'lmasa — tick'lar **generatsiya qilinadi**; tick'lar daqiqa barining OHLC/hajmiga zid bo'lsa — **tashlab yuboriladi** va o'rniga generatsiya qilingan tick'lar ishlatiladi (daqiqa ma'lumoti ishonchliroq deb hisoblanadi) | mql5.com/en/docs/runtime/testing |
| A11 | Testerda spread tarixiy ma'lumotdan olinadi; `TimeLocal()`, `TimeTradeServer()`, `TimeGMT()` bir xil qiymat qaytaradi | shu sahifa |
| A12 | Testerda `WebRequest`, `SendMail`, `SendFTP`, `Alert` va h.k. bajarilmaydi; DLL lokal agentda faqat "Allow import DLL" ruxsati bilan | shu sahifa |
| A13 | `int CustomRatesReplace(symbol, datetime from, datetime to, const MqlRates& rates[], uint count=WHOLE_ARRAY)`; M1 tarixi uchun; oraliqdan tashqaridagi barlar e'tiborga olinmaydi; OHLC to'g'ri bo'lishi shart | mql5.com/en/docs/customsymbols/customratesreplace |
| A14 | `MqlRates`: `datetime time` (davr **boshlanish** vaqti), `open, high, low, close`, `long tick_volume`, `int spread`, `long real_volume` | mql5.com/en/docs/constants/structures/mqlrates |
| A15 | Tester real tick rejimida: daqiqaning birinchi/oxirgi tick'i bar Open/Close ga teng, hech bir tick High/Low dan chiqmasligi kerak; aks holda o'sha daqiqaning hamma tick'i tashlanadi. Yangi daqiqa bari daqiqa boshlanganda emas, **tick kelganda** ochiladi | mql5.com/en/docs/runtime/testing |
| A16 | `FileReadArray` BIN fayldan satrsiz struktura massivini o'qiydi; `CopyRates` 3 xil chaqiruv, xato −1; `DEAL_TIME_MSC`, `DEAL_ENTRY_IN/OUT`, `DEAL_REASON_SL/TP/EXPERT`; `SYMBOL_FILLING_FOK=1`, `IOC=2`; `StringSplit(string, ushort, string&[])` | tegishli ma'lumotnoma sahifalari (2026-11-15) |

## 2. Tasdiqlanmagan (UNVERIFIED) — POC'da aniqlanadi

| # | Savol | Nega muhim |
|---|---|---|
| U1 | `CustomTicksReplace` dan keyin M1 barlar tick'lardan **avtomatik** quriladimi yoki `CustomRatesReplace` kerakmi | A10: bar va tick mos kelmasa tester bizning tick'larni tashlab, sun'iysini ishlatadi — bu butun validatsiyani buzadi |
| U2 | Tester SL/TP ni qaysi narxda bajaradi: tetiklagan tick narxida yoki SL/TP darajasida (ayniqsa gap'da) | Nautilus o'lchovi: gap'da tetiklagan tick narxida (`market_on_touch`) |
| U3 | Long SL/TP bid bilan, short ask bilan tetiklanadimi | rasmiy tester sahifasida aytilmagan |
| U4 | Bir xil `time_msc` li tick'lar qayta o'qilganda kiritilgan tartibda qaytadimi | 2016 fayllarda soniyada 57 tagacha tick |
| U5 | Aynan bir xil takroriy qatorlar (ts, bid, ask) saqlanadimi yoki birlashtiriladimi | dublikatlar siyosati (W3) |
| U6 | Custom symbol uchun komissiya testerda qanday beriladi | xarajat modeli pariteti |
| U7 | Portable rejim (`/portable`), ini orqali testerni ishga tushirish kalitlari | `metatrader5.com` shu kompyuterdan ochilmadi (ECONNRESET) |
| U8 | Tick bazasining diskdagi hajmi va import tezligi | disk byudjeti (§6) |
| U9 | Bitta chaqiruvdagi tick soni chegarasi | hujjatda chegara ko'rsatilmagan |
| U10 | `MqlRates.spread` qaysi qiymat (birinchi, eng kichik, o'rtacha) | ma'lumotnomada faqat "Spread" deyilgan; `.m1.csv` da uchala qiymat saqlanadi, import skripti birinchisini beradi |
| U11 | Tester agenti `FILE_COMMON` katalogiga yoza oladimi | ma'lumotnomada faqat agentning o'z `MQL5/Files` "qum qutisi" aytilgan; EA har qatorni jurnalga ham `GATE2|` bilan chiqaradi |
| U12 | Testerda SL/TP bitimi `OnTick` dan oldin tarixga tushadimi (fill indeksi) | EA `OnTradeTransaction` ga tayanmaydi: har tick'da tarixni skanlaydi; haqiqiy vaqt `DEAL_TIME_MSC` dan olinadi |

## 2a. POC'da olingan javoblar (2026-11-15, build 6320 — FACT, kuzatuv)

| # | Javob | Dalil |
|---|---|---|
| U1 | `CustomTicksReplace` dan keyin M1 barlar **avtomatik quriladi**: GT-11 da 5 bar (etalon ham 5), GT-09 da 9, GT-05 da 2. OHLC qiymatlari hali solishtirilmagan | import skripti jurnali: "M1 bars after CustomTicksReplace" |
| U4 | Bir xil `time_msc` li tick'lar (GT-02: 50 tagacha) **kiritilgan tartibda** qaytadi | readback SHA-256 = fixture digest |
| U5 | Aynan bir xil takroriy qatorlar (GT-03) **saqlanadi**, birlashtirilmaydi | readback SHA-256 = fixture digest |
| U7 (qisman) | `mt5setup.exe /auto /path:"…"` jim o'rnatadi; `terminal64.exe /portable /config:<ini>`; `[StartUp] Script/Symbol/Period/ScriptParameters`; `metaeditor64.exe /portable /compile:"…" /log:"…"` — ishladi. Hujjat sahifasi hali o'qilmagan | kuzatuv |
| U8 (qisman) | 16 kichik fixture diskda ahamiyatsiz joy oladi; haqiqiy oy hali o'lchanmagan | `Bases/Custom` |
| — | Tester hisobsiz ishga tushmaydi: "tester not started because the account is not specified" | tester jurnali |
| A10 xavfi | Real tick rejimida tester bizning tick'larni **aynan** yetkazdi (16/16 SHA-256 mos), sun'iy tick qo'shmadi, teshik ichida ham (GT-05) | `<id>.ticks.csv`, `GATE2_REPORT.md` |
| U2 | Gap'da SL **tetiklagan tick narxida** bajariladi (GT-05: SL 109900, bajarilish 109700) — Nautilus bilan bir xil (`market_on_touch`) | fill jurnali |
| U3 | Long SL/TP bid bilan, short SL ask bilan tetiklanadi (GT-06-A/B/C) | fill jurnali |
| U11 | Tester agenti `FILE_COMMON` katalogiga yoza oladi | fayllar yozildi |
| U12 | SL/TP bitimi tetiklagan tick'ning `OnTick` chaqiruvida tarixda ko'rinadi; `DEAL_TIME_MSC` = o'sha tick vaqti | fill jurnalidagi indeks |
| — | Bir timestamp'dagi tick'lar tartibi ijroga ta'sir qiladi va saqlanadi (GT-06-D: TP, GT-06-E: SL) | fill jurnali |
| — | Test tugaganda ochiq pozitsiya oxirgi tick'da majburan yopiladi (long: bid) — Nautilus yopmaydi → `CONVENTION` | GT-04, GT-07 |
| — | Tester oldingi tarixsiz 0 tick yetkazadi; `SYMBOL_VOLUME_MAX` va USD valyutalar shart (`GATE2_PLAN.md` §10) | tester jurnali |

Bu javoblar kichik sintetik fixture'larga tegishli. Haqiqiy oy (millionlab tick, daraja B dagi soniyada 57 tagacha tick) uchun A10 xavfi **hali tekshirilmagan**. U6 (komissiya), U9 (tick soni chegarasi), U10 (`MqlRates.spread`) ochiq.

## 3. Muhit (D-018 cheklovlari — o'zgarmaydi)
- ~~Alohida, administrator bo'lmagan Windows foydalanuvchisi~~ — D-036 bilan bekor qilindi (faqat o'z kodimiz ishlaydi; begona EA uchun D-018 1-bandi saqlanadi). MT5 asosiy profilda, alohida portable katalogda.
- Rasmiy MetaQuotes o'rnatuvchisi; yuklab olish va ishga tushirish uchun foydalanuvchining aniq ruxsati kerak.
- Alohida ma'lumot katalogi (portable rejim, U7 tasdiqlangach). Faqat demo hisob yoki hisobsiz tester.
- DLL importi va WebRequest o'chirilgan. Kanal `BIN` DLL'lari hech qachon nusxalanmaydi.
- **Uchinchi tomon EA'lari ishga tushirilmaydi.** Faqat o'zimiz yozgan `Gate2_*` skript va minimal test EA.
- Haqiqiy pul, haqiqiy hisob va parollar ishlatilmaydi.

## 4. Custom Symbol sxemasi

| Xususiyat | Sintetik fixture | Haqiqiy ma'lumot (keyinroq) |
|---|---|---|
| Nom | `GT_EURUSD`, `GT_XAUUSD` | `EX_EURUSD`, `EX_GBPUSD`, `EX_XAUUSD` |
| Guruh | `Custom\Gate2` | `Custom\Exness` |
| `SYMBOL_DIGITS` | 5 / 3 | Parquet `price_decimals` dan |
| `SYMBOL_POINT`, tick size | 10^−digits | xuddi shunday |
| Kontrakt hajmi, lot qadami | 100000, 0.01 | DECISION-NEEDED (broker spetsifikatsiyasi) |
| Spread | suzuvchi, tick'dan | suzuvchi, tick'dan |
| Vaqt | UTC (fixture va Parquet `ts`) | UTC; testerda server vaqti = UTC deb qaraladi (A11) |
| Sessiyalar | 24 soat | DECISION-NEEDED: sessiya jadvalini bermaslik (tick bor bo'lsa savdo bor) taklif etiladi |

## 5. Konvertor: Parquet → `MqlTick[]`

```
Parquet (oy) --python--> <symbol>_<YYYY-MM>.tk   (ikkilik, o'zgarmas yozuv)
             --MQL5 FileReadArray--> MqlTick[] --CustomTicksReplace--> tick bazasi
             --CopyTicksRange--> readback --python--> SHA-256 solishtirish
```

- **Yozuv formati (taklif):** `int64 time_msc`, `float64 bid`, `float64 ask` — 24 bayt, little-endian, sarlavhasiz. `bid`/`ask` = `bid_i`/`ask_i` ÷ 10^digits (Parquet'dagi butun narxdan, float shovqinisiz).
- **Tartib:** qatorlar Parquet'dagi `seq` tartibida yoziladi. A2 bo'yicha bir millisekunddagi tick'lar ruxsat etilgan; ularning tartibi massiv tartibi bilan beriladi.
- **Daraja B (soniya aniqligi):** `time_msc = soniya × 1000`; soniya ichidagi vaqt **o'ylab topilmaydi**.
- **Bo'laklash:** har bir instrument-oy alohida fayl va alohida `CustomTicksReplace` chaqiruvi. A3 tufayli har chaqiruvdan oldin tartib tekshiriladi (`IsNonDecreasing`).
- **Teshiklar:** massivda yo'q davr = tarixda teshik (A4). Hech narsa to'ldirilmaydi. A10 tufayli teshik ichida tester o'zi tick generatsiya qilmasligini POC'da tekshirish shart.
- **Flaglar:** Parquet `flags` (anomaliya belgisi) MT5'ga o'tmaydi; filtr siyosatlari (P0–P3) MT5 tomonida qo'llanmaydi — MT5 faqat P0 (xom) ko'rinish bilan solishtiriladi.
- **Kod holati:** Python tomoni **yozilgan va sinalgan** (`vektorix/backtest/mt5_ticks.py`, `scripts/gate2_parquet_to_tk.py`): vaqt orqaga ketsa fayl yozilmaydi; `.tk` qayta o'qilib digest solishtiriladi; M1 barlar o'sha tick'lardan (`.m1.csv`). Ikki haqiqiy oyda sinaldi: EURUSD 2019-02 — 931 653 tick, 22.4 MB; XAUUSD 2016-01 — 2 054 565 tick, 49.3 MB, bir timestamp'da 57 tagacha tick; ikkalasida round-trip OK. MT5 tomoni (`mql5/Gate2_ImportTicks.mq5`: CSV yoki `.tk`, ixtiyoriy `CustomRatesReplace`) **yozilgan, kompilyatsiya qilinmagan va ishga tushirilmagan**.

## 6. Disk va xotira
- `MqlTick` = 60 bayt (A8 dan hisoblangan). Eng katta oy ≈ 8.2 mln tick → ≈ 0.5 GB RAM. Butun dataset 731 mln tick → bir vaqtda yuklab bo'lmaydi, oyma-oy.
- MT5 tick bazasining diskdagi hajmi UNKNOWN (U8). **Qoida:** avval bitta oy import qilinadi, hajm o'lchanadi, keyin butun instrument uchun ekstrapolyatsiya; bo'sh joy 15 GB dan pastga tushadigan bo'lsa import to'xtatiladi.
- To'liq 390 oy importi Gate 2 uchun **shart emas**: paritet testi sintetik fixture'lar + 2–3 haqiqiy oy bilan o'tkaziladi.

## 7. Round-trip tekshiruvi (POC qabul mezoni)
1. Har bir fixture uchun: `CopyTicksRange` natijasi `<id>.readback.csv` ga yoziladi.
2. Python: readback SHA-256 = fixture `tick_digest` (ts, bid, ask, tartib).
3. `GT-02` (50 ta bir xil timestamp) va `GT-03` (dublikatlar) alohida ko'rib chiqiladi — U4, U5 javobi shu yerdan chiqadi.
4. Biror fixture mos kelmasa: farq hujjatlashtiriladi, MT5 "mustaqil cross-check" sifatida qaysi sinf strategiyalar uchun yaroqliligi qayta baholanadi. Natija yashirilmaydi.

## 8. Ma'lum xavflar
- **R1 (yuqori):** A10 — tester tick'larni bar bilan solishtirib tashlab yuborishi mumkin. Yumshatish: M1 barlarni o'sha tick'lardan o'zimiz hisoblab `CustomRatesReplace` bilan berish va tester jurnalida "real ticks" ulushini tekshirish.
- **R2:** U4/U5 — bir xil millisekunddagi tartib yoki dublikatlar saqlanmasa, daraja B (2016–2017-03) MT5'da ishonchli takrorlanmaydi.
- **R3:** vaqt zonasi — MT5 "server vaqti" tushunchasi; bar chegaralari UTC'da bo'lishi uchun tick'lar UTC'da beriladi va broker serveriga ulanilmaydi.
- **R4:** `metatrader5.com` hujjatlari bu kompyuterdan ochilmayapti; U7 uchun foydalanuvchi brauzeridan tekshirish kerak bo'lishi mumkin.
