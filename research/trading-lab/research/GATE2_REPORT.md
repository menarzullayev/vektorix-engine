# GATE2_REPORT — NautilusTrader va MT5 pariteti

**Sana:** 2026-11-15 · **Holat: PASS (tekshirilgan doirada)** · Gate 2 **belgilangan doirada YOPILDI** (D-043, §9). Xarajat va PnL pariteti bu doiraga kirmaydi.
MT5 build 6320 (MetaQuotes-Demo demo hisobi, portable), NautilusTrader 1.231. Kod: VektoriX `feat/gate2-cross-engine`. Bu hujjat `research/tools/make_gate2_report.py` bilan natija fayllaridan yaratiladi.

## 1. Xulosa

- Jami tekshiruv: **264** — `MATCH` 256, `CONVENTION` 8, `DATA` 0, `UNEXPLAINED` 0, `MISSING` 0.
- Sintetik fixture'lar: 22 ta, 162 tekshiruv. Haqiqiy ma'lumot: **4 noyob instrument-oy** (4,822,035 tick, uchala instrument) va **6 test o'tkazuvi**: har bir oy UTC soatida, shulardan 2 tasi qo'shimcha ravishda Nyu-York 17:00 soatida ham (bir xil tick'lar, boshqa soat). Dataset 390 instrument-oydan iborat; qolganlari replay bilan tekshirilmagan.
- MT5 tester real tick rejimida custom symbol tick'larini **o'zgartirmasdan, qo'shmasdan va tushirib qoldirmasdan** yetkazadi (SHA-256), shu jumladan bir timestamp'da 57 tagacha tick va 110 soatlik teshik bo'lgan oyda.
- Strategiya kodi yozilmagan, strategiya backtesti o'tkazilmagan.

Hukmlar: `MATCH` = aynan mos; `CONVENTION` = hujjatlashtirilgan konvensiya farqi; `DATA` va `UNEXPLAINED` — Gate 2 ni yopiq qoldiradi; `MISSING` hech qachon o'tgan deb hisoblanmaydi.

## 2. Sintetik fixture'lar

22 fixture: GT-01-fx5, GT-01-gold3, GT-02, GT-03, GT-04, GT-05, GT-06-A, GT-06-B, GT-06-C, GT-06-D, GT-06-E, GT-07, GT-08, GT-09, GT-10, GT-11, GT-12, GT-12-server, GT-13, GT-13-L, GT-13-S, GT-14. To'liq jadval: `GATE2_REPORT_fixtures.md`. `MATCH` bo'lmagan qatorlar:

| Fixture | Tekshiruv | Kutilgan | Nautilus | MT5 | Hukm | Izoh |
|---|---|---|---|---|---|---|
| GT-04 | open position at end of test | left open | left open | closed at 110000 on the last tick | CONVENTION | MT5 tester force-closes at the end of the test |
| GT-07 | open position at end of test | left open | left open | closed at 110030 on the last tick | CONVENTION | MT5 tester force-closes at the end of the test |
| GT-13 | fill 1 (TP) price | [110100, 110130] | 110100 | 110130 | CONVENTION |  |
| GT-13-L | fill 1 (TP) price | [110100, 110130] | 110100 | 110130 | CONVENTION |  |
| GT-13-S | fill 1 (TP) price | [109870, 109900] | 109900 | 109870 | CONVENTION |  |

## 3. Haqiqiy ma'lumot

Har bir oy: Parquet → `.tk` → `CustomTicksReplace` → `CopyTicksRange` (qayta o'qish) → Strategy Tester (real tick, kechikish 0) → tester yetkazgan tick'lar, M1/H4/D1 barlar, 5 ta skriptlangan order (10 bitim).

### 3.1 Oylar va tick'lar

Jadvaldagi har bir qator — bitta test o'tkazuvi. `_NY` qatorlari yangi oy emas: o'sha oyning tick'lari boshqa soatda.

| Test o'tkazuvi | Soat | Daraja | Nega tanlandi | Tick | Bir timestamp'da eng ko'p | Manba SHA-256 | MT5 saqlagan | Tester yetkazgan | Nautilus yetkazgan | Natija | Vaqt, s (import / tester / Nautilus) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| EURUSD_2017-10 | UTC | A | toza baseline (status OK, siljish yo'q, teshik yo'q) | 1,163,181 | 2 | 1f9b185f4883 | 1f9b185f4883 (MATCH) | 1f9b185f4883 (MATCH) | 1f9b185f4883 (MATCH) | **PASS** | 6.1 / 8.7 / 8.2 |
| GBPUSD_2019-11 | UTC | A | uchinchi instrument, toza oy (status OK); AQSh DST o'tishi shu oyda | 672,636 | 2 | 99261d5c083d | 99261d5c083d (MATCH) | 99261d5c083d (MATCH) | 99261d5c083d (MATCH) | **PASS** | 4.6 / 9.6 / 4.7 |
| EURUSD_2019-02 | UTC | A | `CLOCK_DRIFT` belgili oy (bir haftada +1 s) | 931,653 | 2 | bd10089526ae | bd10089526ae (MATCH) | bd10089526ae (MATCH) | bd10089526ae (MATCH) | **PASS** | 8.7 / 8.9 / 6.6 |
| XAUUSD_2016-01 | UTC | B | soniya aniqligi, `DEGRADED` (110 soatlik teshik), 3 xonali narx | 2,054,565 | 57 | 885ef5bd49b0 | 885ef5bd49b0 (MATCH) | 885ef5bd49b0 (MATCH) | 885ef5bd49b0 (MATCH) | **PASS** | 6.7 / 8.9 / 13.1 |
| EURUSD_2017-10_NY | NY-close server time | A | baseline oy, Nyu-York 17:00 soatida | 1,163,181 | 2 | fc63566a7b9a | fc63566a7b9a (MATCH) | fc63566a7b9a (MATCH) | fc63566a7b9a (MATCH) | **PASS** | 8.7 / 7.7 / 9.1 |
| GBPUSD_2019-11_NY | NY-close server time | A | Nyu-York 17:00 soatida, kuzgi DST o'tishi bilan | 672,636 | 2 | 0873a4c2a0b7 | 0873a4c2a0b7 (MATCH) | 0873a4c2a0b7 (MATCH) | 0873a4c2a0b7 (MATCH) | **PASS** | 5.6 / 7.9 / 8.0 |

### 3.2 Barlar: MT5 va mustaqil etalon (`mt5_ticks.bars_np`)

Har bir bar: ochilish vaqti, Open, High, Low, Close va tick soni. Xesh — shu qatorlarning SHA-256 i (12 belgi).

| Oy | Timeframe | To'r | Etalon barlar | MT5 barlar | Etalon xeshi | MT5 xeshi | Farqli barlar | Hukm |
|---|---|---|---|---|---|---|---|---|
| EURUSD_2017-10 | M1 | UTC grid | 31,847 | 31,847 | b1f310149c40 | b1f310149c40 | 0 | MATCH |
| EURUSD_2017-10 | H4 | UTC grid | 137 | 137 | 3ef82ba81f58 | 3ef82ba81f58 | 0 | MATCH |
| EURUSD_2017-10 | D1 | UTC grid | 27 | 27 | d59441376d0d | d59441376d0d | 0 | MATCH |
| GBPUSD_2019-11 | M1 | UTC grid | 29,851 | 29,851 | fec2782df75e | fec2782df75e | 0 | MATCH |
| GBPUSD_2019-11 | H4 | UTC grid | 130 | 130 | b26cafe14427 | b26cafe14427 | 0 | MATCH |
| GBPUSD_2019-11 | D1 | UTC grid | 25 | 25 | cb5a64fddb87 | cb5a64fddb87 | 0 | MATCH |
| EURUSD_2019-02 | M1 | UTC grid | 28,987 | 28,987 | 22b85705a543 | 22b85705a543 | 0 | MATCH |
| EURUSD_2019-02 | H4 | UTC grid | 124 | 124 | 8b9cda0741fe | 8b9cda0741fe | 0 | MATCH |
| EURUSD_2019-02 | D1 | UTC grid | 24 | 24 | c5fd1c8ce580 | c5fd1c8ce580 | 0 | MATCH |
| XAUUSD_2016-01 | M1 | UTC grid | 23,578 | 23,578 | 71d558189891 | 71d558189891 | 0 | MATCH |
| XAUUSD_2016-01 | H4 | UTC grid | 109 | 109 | 38a7f5c719ba | 38a7f5c719ba | 0 | MATCH |
| XAUUSD_2016-01 | D1 | UTC grid | 22 | 22 | ca61774f025c | ca61774f025c | 0 | MATCH |
| EURUSD_2017-10_NY | M1 | NY 17:00 grid | 31,847 | 31,847 | 4cd8efba0806 | 4cd8efba0806 | 0 | MATCH |
| EURUSD_2017-10_NY | H4 | NY 17:00 grid | 133 | 133 | 6094c858e382 | 6094c858e382 | 0 | MATCH |
| EURUSD_2017-10_NY | D1 | NY 17:00 grid | 23 | 23 | 5b8cb7d2386a | 5b8cb7d2386a | 0 | MATCH |
| GBPUSD_2019-11_NY | M1 | NY 17:00 grid | 29,851 | 29,851 | 03af6c7cdcea | 03af6c7cdcea | 0 | MATCH |
| GBPUSD_2019-11_NY | H4 | NY 17:00 grid | 126 | 126 | f52822870d85 | f52822870d85 | 0 | MATCH |
| GBPUSD_2019-11_NY | D1 | NY 17:00 grid | 21 | 21 | 7da5711ee58d | 7da5711ee58d | 0 | MATCH |

- UTC soatidagi oylarda H4 va D1 barlar **UTC to'rida** solishtirilgan (MT5 D1 bari UTC yarim tunda ochiladi).
- `_NY` oylarda tick'lar import qilishdan oldin "NY-close server vaqti"ga (Nyu-York devor soati + 7 soat) o'tkazilgan; MT5 ning o'z H4/D1 barlari shu holda **Nyu-York 17:00 to'rida** bo'ladi va etalon bilan solishtirilgan.

### 3.3 Bitimlar (mustaqil qoida / Nautilus / MT5)

| Oy | Bitimlar | Aynan mos | Konvensiya | Tushuntirilmagan | Chiqish turlari |
|---|---|---|---|---|---|
| EURUSD_2017-10 | 10 | 10 | 0 | 0 | SL: 5 |
| GBPUSD_2019-11 | 10 | 9 | 1 | 0 | SL: 3, TP: 2 |
| EURUSD_2019-02 | 10 | 10 | 0 | 0 | SL: 2, TP: 3 |
| XAUUSD_2016-01 | 10 | 9 | 1 | 0 | SL: 4, TP: 1 |
| EURUSD_2017-10_NY | 10 | 10 | 0 | 0 | SL: 5 |
| GBPUSD_2019-11_NY | 10 | 9 | 1 | 0 | SL: 3, TP: 2 |

`MATCH` bo'lmagan qatorlar:

| Oy | Tekshiruv | Kutilgan | Nautilus | MT5 | Hukm | Izoh |
|---|---|---|---|---|---|---|
| GBPUSD_2019-11 | fill 5 (TP): time and price | TP @ 128770 | 128770 | 128772 | CONVENTION | take-profit jumped over: Nautilus fills at the limit price, MT5 at the better tick price |
| XAUUSD_2016-01 | fill 5 (TP): time and price | TP @ 1073354 | 1073354 | 1073355 | CONVENTION | take-profit jumped over: Nautilus fills at the limit price, MT5 at the better tick price |
| GBPUSD_2019-11_NY | fill 5 (TP): time and price | TP @ 128770 | 128770 | 128772 | CONVENTION | take-profit jumped over: Nautilus fills at the limit price, MT5 at the better tick price |

## 4. Konvensiya farqlari va ularning strategiya dvigatelida qo'llanishi

| # | Farq | Dalil | Solishtirishda | Strategiya backtestida (Nautilus) |
|---|---|---|---|---|
| K1 | **TP ustidan sakrash.** Narx TP darajasidan sakrab o'tsa, MT5 tetiklagan tick narxida (yaxshiroq) bajaradi, Nautilus limit narxida | GT-13 (long), GT-13-L (long, avval faqat ask o'tadi), GT-13-S (short, avval faqat bid o'tadi); XAUUSD 2016-01 dagi bitta bitim | ikkala narx ham ruxsat etilgan nomzod → `CONVENTION` | **limit narxi saqlanadi** (konservativ: foyda MT5'dagidan kam yoki teng). Farq ko'lami har bir strategiya hisobotida "TP sakrashlari soni va summasi" sifatida ko'rsatiladi |
| K2 | **Test oxiridagi ochiq pozitsiya.** MT5 tester uni oxirgi tick'da yopadi (long: bid, short: ask), Nautilus ochiq qoldiradi | GT-04, GT-07 | aynan shu bitim → `CONVENTION`; boshqa har qanday ortiqcha bitim → `UNEXPLAINED` | yopilgan savdo hisoblanmaydi: oxirgi tick narxida baholanadi va alohida satrda ko'rsatiladi; savdolar soni, win-rate va PF ga kirmaydi |
| K3 | **Bozorning noto'g'ri tomonidagi SL/TP.** MT5 order'ni "Invalid stops" bilan rad etadi, Nautilus qabul qiladi | XAUUSD 2016-01 (spread ~445 point, SL 30 point) — sinov dizayni tuzatilgach farq yo'q | sinovlarda stop masofasi kamida 3 spread | strategiya kodi order'dan oldin stop'ni tekshiradi: long uchun `SL < bid < TP`, short uchun `TP < ask < SL`, plyus brokerning minimal stop masofasi (spetsifikatsiya fayli tayyor bo'lganda). Shartga to'g'ri kelmagan signal ochilmaydi va alohida sanaladi |
| K4 | **Tester oxirgi soniyani yetkazmaydi.** `ToDate` dan oldingi kunning 23:59:59 vaqtli tick'lari tushib qoladi | XAUUSD 2016-01: 2 tick; oraliq bir kun uzaytirilgach hammasi yetkazildi | oraliq bir kun uzun; EA `InpEndMsc` dan keyingi tick va bitimlarni e'tiborga olmaydi (GT-14) | Nautilus'da test oralig'i = berilgan ma'lumot oralig'i; qo'shimcha chora kerak emas |
| K5 | **Savdo sessiyalari.** Custom symbol'ning standart sessiyasida yakshanba kungi tick'da order "Market closed" bilan rad etiladi; tick'ning o'zi yetkaziladi | GBPUSD 2019-11 (UTC soati): 2019-11-10 22:11 UTC dagi order | symbol'ga haftaning 7 kuni 00:00–24:00 kotirovka va savdo sessiyasi beriladi | **7 kunlik sessiya — replay uchun texnik yechim, brokerning savdo jadvali emas.** Strategiya qatlami haqiqiy savdo sessiyalarini (instrument spetsifikatsiyasidan) o'zi qo'llaydi: sessiyadan tashqarida order yuborilmaydi va bunday signallar alohida sanaladi. Aks holda test muhitida ruxsat etilgan, lekin brokerda bajarilmaydigan order'lar paydo bo'ladi |

SL bo'yicha farq yo'q: gap'da ikkala dvigatel ham tetiklagan tick narxida bajaradi (GT-05, haqiqiy oylardagi SL bitimlari).

## 5. Test oralig'i chegarasi (end guard)

- GT-14: birinchi kunning oxirgi soniyasida ikkita tick, ikkinchi kunda SL ni uradigan ikkita tick. Tester oralig'i ikkinchi kunni ham qamraydi.
- Natija: EA jurnali faqat chegara ichidagi 4 tick'ni o'z ichiga oladi (SHA-256 mos); chegara tashqarisidagi tick order yubormaydi; tester chegara tashqarisida bajargan SL bitimi natijaga kirmaydi; pozitsiya "test oxirida ochiq" bo'lib qoladi — Nautilus'ga faqat chegara ichidagi tick'lar berilgandagi natija bilan bir xil.
- Salbiy testlar: chegara tashqarisidagi tick jurnalga tushsa `DATA`, chegaradan keyingi bitim natijaga tushsa `UNEXPLAINED`.
- Haqiqiy oylarda `InpEndMsc` = oyning oxirgi tick vaqti.
- Cheklov: guard EA darajasida. Tester o'zi chegaradan keyin ham pozitsiyani boshqaradi; strategiya EA'si yozilganda u chegarada pozitsiyalarni o'zi qayd etishi kerak (K2 qoidasi bo'yicha).

## 6. `CLOCK_DRIFT` haqida aniq bayonot

- **Isbotlangani:** soat siljishi bor oyda (EURUSD 2019-02) ikkala dvigatel bir xil kirish ma'lumotini bir xil qayta ishlaydi. Bu faqat **dvigatellararo paritet**.
- **Isbotlanmagani:** timestamp'larning haqiqiy bozor vaqtiga mosligi. Bu sinov uni tekshirmaydi va tekshira olmaydi — ikkala dvigatel ham siljigan timestamp'ni oladi.
- Timestamp provenance (Gate 1, D-021) va `CLOCK_DRIFT` siyosati (`DATA_ACCEPTANCE_POLICY.md` §4a: metrikalar bilan/ularsiz, `DATA-SENSITIVE` belgisi) **to'liq kuchida qoladi**.

## 7. Yo'lda topilgan texnik shartlar (FACT, kuzatuv, build 6320)

1. Tester hisobsiz ishga tushmaydi (demo hisob yetarli).
2. Test boshlanishidan oldin tarix bo'lmasa tester boshlanishni oxiriga suradi va 0 tick yetkazadi. Sinovlarda oldingi kunga 300 ta tekis M1 bar yoziladi. **Strategiya uchun bu yaramaydi**: indikatorlar sun'iy barlarni ko'rmasligi kerak, oldingi haqiqiy oy import qilinadi.
3. Custom symbol'da `SYMBOL_VOLUME_MAX` berilmasa order rad etiladi.
4. Asosiy/margin valyutasi USD bo'lmasa tester savdo serveridan haqiqiy EURUSD tick'larini yuklaydi. Sinov symbol'larida uchala valyuta USD, kontrakt hajmi 100 000. **Bu sinov sozlamasi, broker spetsifikatsiyasi emas.**
5. Custom symbol terminal majburan to'xtatilsa saqlanmaydi; import skripti `TerminalClose(0)` chaqiradi.
6. `CustomTicksReplace` dan keyin M1 barlar avtomatik quriladi; ular etalon bilan aynan mos.
7. Nautilus ichki bar agregatori etalonga mos emas (chegaradagi tick yopilayotgan barga tushadi) — strategiyalar barni `TickBarBuilder` bilan quradi (D-035).
8. Tezlik: 0.7–2 mln tick uchun import 6–7 s, tester 8–12 s. MT5 tick bazasi bir oy uchun 7–16 MB.

## 8. Tekshirilmagan narsalar

- Komissiya, swap, margin va PnL pariteti (broker spetsifikatsiyasi yo'q; oltinda sinov sozlamasi bilan PnL ma'nosiz).
- Slippage > 0, ijro kechikishi, pending order'lar, qisman yopish, bir vaqtda bir nechta pozitsiya.
- Haqiqiy ma'lumotda TP: jami bir nechta bitim (§3.3); TP qoidasi asosan fixture'larda tekshirilgan.
- 390 instrument-oydan 4 tasi (EURUSD 2, GBPUSD 1, XAUUSD 1); daraja B dan bitta oy; GBPUSD va XAUUSD dan bittadan.
- Kuzgi DST o'tishidagi takrorlanadigan soat ichida tick bo'lgan holat (GBPUSD 2019-11 da bunday tick yo'q edi; etalon bunday faylni rad etadi).
- Strategiya darajasidagi paritet (Turtle 20/10) — strategiya kodi hali yo'q.

## 9. Gate 2 yopilgan doira (D-043)

| Qism | Doira | Qaror |
|---|---|---|
| **2A — Ma'lumot va tick replay** | Parquet → MT5 import; tick soni, tartibi, qiymati (SHA-256); tester replay; uchala instrument; daraja A va B | **PASS** |
| **2B.1 — Barlar** | M1, H4, D1: UTC to'rida 4 oy; Nyu-York 17:00 to'rida H4/D1 2 oy va GT-12 | **PASS** (tekshirilgan timeframe'lar: M1, H4, D1) |
| **2B.2 — Asosiy ijro semantikasi** | market order kirishi; SL va TP (long/short, bid/ask, gap, bir timestamp ichidagi tartib); test oxiri; test chegarasi | **PASS**, 5 ta hujjatlashtirilgan konvensiya bilan (§4) |
| **Keyingi bosqichga** | komissiya, swap, margin, PnL; pending order va qisman yopish; slippage va kechikish; strategiya darajasidagi paritet (Turtle 20/10) | Gate 2 ga kirmaydi; strategiya validatsiyasining birinchi ishlari sifatida rasmiylashtiriladi |

**Qaror (D-043):** Gate 2 yuqoridagi uch qism (2A, 2B.1, 2B.2) doirasida yopildi. `UNEXPLAINED` = 0, `DATA` = 0.

### 9.1 Strategiya natijalarini qabul qilishdan oldingi majburiy shartlar (Gate 2 dan tashqarida, lekin bekor qilinmagan)

1. Exness instrument spetsifikatsiyasi rasmiy manbadan: kontrakt hajmi, tick hajmi va qiymati, min lot, lot qadami, yelka, margin, komissiya, swap, savdo sessiyalari, minimal stop masofasi; MT5 demo bilan solishtirish.
2. Yagona xarajat modeli: spread, komissiya (7 USD/lot round-turn stress ssenariysi), swap, slippage, gap ijrosi.
3. Komissiya, swap va margin bo'yicha Nautilus va MT5 pariteti (PnL tiyingacha).
4. Pending order'lar va qisman yopish golden testlari (strategiya ularni ishlatsa).
5. Strategiya darajasidagi paritet: Turtle 20/10 ikkala dvigatelda bir xil savdolar ro'yxatini beradi.
6. K1–K5 konvensiyalari strategiya kodida §4 dagidek qo'llangan va testlangan.

Bu shartlar bajarilmaguncha 60 ta oldindan ro'yxatdan o'tkazilgan trial bo'yicha backtest boshlanmaydi.

## 10. Yakuniy nazorat (yopishdan oldin tekshirilgan)

- Gate 2 fayllarida `mypy`: xatosiz (12 fayl); `ruff`: xatosiz. Paketning Gate 2 ga aloqasi bo'lmagan eski fayllarida (`strategies.py`, `regime.py`, `adx_di_adapter.py`, `runner.py`) 39 ta `mypy` xatosi bor — ular bu ishdan oldin ham bor edi va tegilmagan (audit ularni qayta yozishga belgilagan).
- To'liq test to'plami oxirgi commit ustida: 490 tadan 490 tasi o'tdi. Ishchi daraxt toza. Push qilinmagan.
- Commit zanjiri: `39c1334`, `60e1105`, `4dafc43`, `540ee35`, `0873df4`, `c4fadee` (`feat/gate2-cross-engine`).
- Testlar statik tur tekshiruvining o'rnini bosmaydi; ikkalasi alohida bajarilgan.

