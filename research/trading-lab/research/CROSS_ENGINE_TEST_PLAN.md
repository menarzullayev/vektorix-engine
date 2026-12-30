# CROSS_ENGINE_TEST_PLAN — NautilusTrader va MT5 uchun golden test to'plami

**Sana:** 2026-11-15 · **Holat:** Nautilus tomoni va MT5'siz qismlar BAJARILGAN (82 test o'tdi: 30 golden + 6 bar + 46 oflayn); MT5 tomoni BAJARILDI (sintetik fixture'lar): 16 fixture testerda o'tdi, natija PASS (`GATE2_REPORT.md`) · **Kod:** `repos/VektoriX`, branch `feat/gate2-cross-engine`, commit `39c1334`

## 1. Tamoyil
- Ikkala dvigatelga **bir xil** sintetik tick'lar beriladi. Fixture'lar kichik, deterministik va qo'lda tekshirsa bo'ladigan.
- Narxlar butun sonli point'larda saqlanadi (float matni yo'q).
- **Kutilgan natija dvigateldan olinmaydi**: u fixture ichida qoidadan qo'lda hisoblangan (uchinchi, mustaqil "hakam").
- Dvigatellar qonuniy ravishda turli konvensiyaga amal qilishi mumkin bo'lgan joyda (masalan gap'da stop narxi) ikkala nomzod ham yoziladi va har bir dvigatel qaysi biriga amal qilishi **o'lchanib qayd etiladi**, majburlanmaydi.
- Farq topilsa: yashirilmaydi, sababi tasniflanadi (§5).

## 2. Fayllar

| Fayl | Vazifa |
|---|---|
| `vektorix/backtest/cross_engine_fixtures.py` | fixture'lar, `sequence_digest`, `position_size`, `export()` |
| `vektorix/backtest/cross_engine_nautilus.py` | Nautilus runner (`Scripted`, `run`, `results`) |
| `tests/integration/test_cross_engine_golden.py` | 30 golden test |
| `vektorix/backtest/tick_bars.py` | bar qurish etaloni (`time_bars`, `TickBarBuilder`, tester muvofiqlik qoidasi) |
| `tests/integration/test_cross_engine_bars.py` | Nautilus bar agregatori o'lchovi, 6 test |
| `vektorix/backtest/mt5_ticks.py`, `scripts/gate2_parquet_to_tk.py` | Parquet → `.tk` + `.m1.csv`, digest round-trip |
| `vektorix/backtest/cross_engine_compare.py`, `scripts/gate2_compare_mt5.py` | uch ustunli solishtirish va hukm |
| `tests/unit/test_gate2_offline.py` | yuqoridagi uch modul uchun 46 test (salbiy holatlar bilan) |
| `mql5/Gate2_ScriptedOrders.mq5` | MT5 minimal test EA — **yozilgan, kompilyatsiya/ishga tushirilmagan** |
| `scripts/gate2_export_fixtures.py` | CSV (`time_msc,bid,ask`) + JSON (order'lar, kutilgan natija) eksporti |
| `mql5/Gate2_ImportTicks.mq5` | MT5: import + qayta o'qish skripti — **yozilgan, kompilyatsiya/ishga tushirilmagan** |
| `data/gate2_fixtures/` | eksport qilingan 16 fixture (JSON ichida `orders_spec` — EA kirish satri) |

## 3. Testlar

| ID | Nima tekshiriladi | Fixture mazmuni | Kutilgan natija | Nautilus | MT5 |
|---|---|---|---|---|---|
| GT-01 | Bid/Ask aniqligi | 5 xonali (FX) va 3 xonali (oltin) narxlar: oxirgi nollar, `99999`/`100000` chegarasi, butun narx `2292.000` | tick soni va SHA-256 mos | ✅ PASS | ✅ PASS |
| GT-02 | Bir timestamp'da 1–50 tick, tartib | 1, 2, 5, 50, 1 tick'li guruhlar, ichida narx kamayib boradi | 59 tick, manba tartibida | ✅ PASS | ✅ PASS |
| GT-03 | Dublikatlar | aynan bir xil 3 qator + 2 qator | 6 tick, birlashtirilmagan | ✅ PASS | ✅ PASS |
| GT-04 | Spread o'zgarishi | spread 2 → 50 → 300 → 0 → 2 point; eng keng tick'da market BUY | kirish = o'sha tick'ning ask'i (110300) | ✅ PASS | ✅ PASS |
| GT-05 | Teshik (SOURCE_GAP) | 3 soatlik bo'shliq; SL bo'shliq ortida | teshik ichida 0 tick; SL teshikdan keyingi birinchi tick'da | ✅ PASS | ✅ PASS |
| GT-06 A–E | SL/TP | A: SL aniq tegdi; B: TP aniq tegdi; C: short — SL ask bilan; D: bir timestamp'da avval TP keyin SL; E: aksi | A: −6.00, B: +9.00, C: −5.00, D: TP +9.00, E: SL −11.00 USD | ✅ PASS | ✅ PASS |
| GT-07 | Birinchi/oxirgi tick | birinchi tick'da order; oxirida pozitsiya ochiq | kirish 0-tick ask'ida; majburiy yopish yo'q; float PnL +2.00 | ✅ PASS | ✅ PASS |
| GT-08 | Komissiya va slippage | 1 lot, TP'gacha 90 point | gross +90.00 USD; slippage 0; komissiya dvigatel sozlamasiga teng | ✅ PASS | ✅ PASS (komissiya 0; U6 ochiq) |
| GT-09 | UTC va DST | AQSh (03-10) va Yevropa (03-31) DST o'tishlari atrofidagi tick'lar | timestamp'lar o'zgarmagan | ✅ PASS | ✅ PASS |
| GT-10 | Pozitsiya hajmi | 4 holat: 0.50, 0.37 (pastga yaxlitlash), 0.15, 0 (min lotdan kichik) | lot = floor(risk ÷ (SL × point qiymati) ÷ qadam) × qadam; realizatsiya −100.00 USD = −1% | ✅ PASS | ✅ PASS |
| GT-11 | M1 bar qurilishi | 9 tick: chegaradagi tick (10:01:00.000), ikkita bo'sh daqiqa, tugallanmagan oxirgi daqiqa | chegaradagi tick yangi barni ochadi; bo'sh daqiqada bar yo'q; 5 bar (4 yopilgan) | ⚠️ ichki agregator MOS EMAS (N9–N12); o'z `TickBarBuilder` — ✅ PASS | ✅ PASS (MT5 barlari etalon bilan aynan mos) |
| GT-12 | Nyu-York 17:00 barlari (H4/D1) | AQSh DST ning ikkala o'tishi atrofidagi 8 tick; UTC va "NY-close server vaqti" ko'rinishlari | 5 D1 va 7 H4 bar, qo'lda hisoblangan | ✅ PASS (`ny_close_server_ms` + `time_bars`) | ✅ PASS (GT-12-server: MT5 native H4/D1 barlari mos) |
| GT-13 | TP ustidan sakrash | bid 110050 dan TP 110100 ustidan 110130 ga sakraydi | TP, 2-tick; narx: limit (110100) yoki tick narxi (110130) | ✅ limit narxi | ✅ tick narxi → `CONVENTION` |
| GT-13-L/S | TP ustidan sakrash, ikki tomon | long: avval faqat ask TP dan o'tadi (bitim yo'q), keyin bid sakraydi; short: avval faqat bid o'tadi, keyin ask sakraydi | TP 2-tick'da; narx: limit yoki tick narxi | ✅ limit narxi | ✅ tick narxi → `CONVENTION` |
| GT-14 | Test chegarasi (end guard) | oxirgi soniyada 2 tick; keyingi kunda SL ni uradigan 2 tick (chegaradan tashqari) | chegara ichida 4 tick; bitim faqat kirish; pozitsiya test oxirida ochiq | ✅ PASS | ✅ PASS (`InpEndMsc`) |

Qo'shimcha: `test_fill_index_matches_tick_timestamp` (8 fixture) va eksport round-trip testi.

## 4. Nautilus 1.231 da o'lchangan konvensiyalar (FACT, test bilan)

| # | Kuzatuv | Ahamiyati |
|---|---|---|
| N1 | Bir xil timestamp'li tick'lar `add_data` ga berilgan tartibda yetkaziladi | tick tartibi `seq` bilan saqlanadi |
| N2 | `on_quote_tick` ichida yuborilgan market order **shu tick'ning** ask/bid narxida bajariladi (kechikish 0) | MT5'da ham kechikish 0 qilib sozlanishi kerak |
| N3 | Turgan (resting) SL/TP order'lar tick'ga qarshi strategiya o'sha tick'ni **olishidan oldin** tekshiriladi | bir tick'da "SL urildi" va "yangi signal" tartibi: avval SL |
| N4 | Gap'da stop-market **tetiklagan tick narxida** bajariladi (`market_on_touch`): SL 109900, birinchi tick bid 109700 → 109700 | MT5 konvensiyasi U2 da aniqlanadi; farq bo'lsa SL slippage modeli moslashtiriladi |
| N5 | Limit (TP) order o'z narxida bajariladi; sell-stop bid bilan, buy-stop ask bilan tetiklanadi | GT-06-C |
| N6 | Backtest oxirida ochiq pozitsiya avtomatik yopilmaydi | hisobotda ochiq pozitsiya alohida ko'rsatiladi |
| N7 | Komissiya = `taker_fee × notional`, har bir fill uchun (test instrumentida 0.00002) | MT5 "lot uchun USD" modeliga o'tkazish formulasi kerak |
| N8 | Teshik ichida sintetik tick yaratilmaydi | — |
| N9 | Ichki vaqt-bar agregatori: bar chegarasiga aynan to'g'ri kelgan tick **yopilayotgan** barga tushadi (tick bar taymeridan oldin qayta ishlanadi) | etalon va MT5 qoidasi: bunday tick **yangi** barni ochadi |
| N10 | Standart sozlamada tick'siz interval uchun oldingi Close'dan sun'iy bar yasaladi; `time_bars_build_with_no_updates=False` buni o'chiradi | etalon: bo'sh intervalda bar yo'q |
| N11 | `DataEngineConfig` ning 8 ta kombinatsiyasidan (`interval_type` × `timestamp_on_close` × `build_with_no_updates`) **hech biri** etalon barlarni bermaydi | strategiyalar barni o'zi quradi (D-035) |
| N12 | `timestamp_on_close=False` + `build_with_no_updates=False`: bo'sh intervaldan keyingi bar noto'g'ri (eski) ochilish vaqti bilan belgilanadi | bu kombinatsiya ishlatilmaydi |
| N13 | Tugallanmagan oxirgi bar chiqarilmaydi; bar yopilishi hodisasi chegaradagi tick'dan **keyin** keladi | — |
| N14 | TP (limit) narx ustidan sakrab o'tilganda ham **limit narxida** bajariladi; MT5 tetiklagan tick narxida (yaxshiroq) bajaradi — GT-13 | Nautilus TP foydasini MT5'dan kam ko'rsatadi (konservativ); `CONVENTION` |
| N15 | Bozorning noto'g'ri tomonidagi SL/TP bilan order qabul qilinadi (stop darhol tetiklanadi); MT5 uni "Invalid stops" bilan rad etadi | strategiya kodida stop masofasi tekshiruvi shart |

N9 ning haqiqiy ma'lumotdagi ko'lami (o'lchov, 2 instrument-oy): daraja A (EURUSD 2019-02) da chegaradagi tick 12 ppm, M1 barlarning 0.02 foizida Close farq qiladi; daraja B (XAUUSD 2016-01, soniya aniqligi) da 18 435 ppm, M1 barlarning 73, M15 ning 81, H1 ning 86 foizida Close farq qiladi. Soniyagacha qirqilgan timestamp'da `:00` tick aslida `[00.000, 00.999]` ichida bo'lgan, shuning uchun uni yangi barga berish to'g'ri.

## 5. Taqqoslash mexanizmi

1. **Tick yetkazish:** har dvigatel o'zi ko'rgan `(ts_ms, bid_points, ask_points)` ketma-ketligini chiqaradi → `sequence_digest` (SHA-256) fixture `tick_digest` bilan solishtiriladi.
2. **Ijro:** har dvigatel fill jurnalini bir xil sxemada chiqaradi: `role` (ENTRY/SL/TP), `index`, `ts_ms`, `price` (point), `qty`, `commission`. MT5 uchun minimal test EA (`Gate2_ScriptedOrders.mq5`, ishga tushirilmagan) `tick_index,time_msc,entry,reason,price,volume,commission,profit` yozadi; `cross_engine_compare.load_mt5` uni shu sxemaga o'tkazadi.
3. **Hukm:** har bir test uchun uch ustunli jadval: kutilgan / Nautilus / MT5.
4. **Farq tasnifi:**
   - `DATA` — dvigatel boshqa tick ko'rgan (eng jiddiy; A10 xavfi shu yerda chiqadi);
   - `CONVENTION` — hujjatlashtirilgan, sozlash mumkin bo'lgan farq (stop narxi, komissiya birligi);
   - `BUG` — bizning adapter yoki test EA xatosi;
   - `UNEXPLAINED` — sababi topilmagan. Bitta `UNEXPLAINED` ham Gate 2 ni yopiq qoldiradi.
   - `MISSING` — MT5 natijasi yo'q. Hech qachon o'tgan deb hisoblanmaydi: hamma tekshiruv `MISSING` bo'lsa natija `BLOCKED`, qisman bo'lsa `FAIL`.
   - Skript `BUG` hukmini o'zi bermaydi: fixture ruxsat bergan nomzodlardan tashqaridagi har qanday farq `UNEXPLAINED`, sababi topilgach inson `BUG` ga o'tkazadi.
   - Hozirgi holat (2026-11-15, MT5 build 6320): 22 fixture, 162 tekshiruv, 157 `MATCH`, 5 `CONVENTION` (test oxirida majburiy yopish: GT-04, GT-07; TP ustidan sakrash: GT-13, GT-13-L, GT-13-S), `DATA` = 0, `UNEXPLAINED` = 0 → **PASS**. Haqiqiy oylar bilan birga 264 tekshiruv: `GATE2_REPORT.md`.
5. **Qabul mezoni (taklif):** GT-01…GT-10 da `DATA` va `UNEXPLAINED` = 0; barcha `CONVENTION` farqlari yozib qo'yilgan va Nautilus tomonida modellashtirilgan yoki strategiya natijasiga ta'siri o'lchangan.

## 6. Hali yo'q narsalar (ochiq)
- MT5 tomonidagi hamma narsa: `.mq5` fayllar kompilyatsiya qilinmagan va ishga tushirilmagan; U1–U12 savollariga javob yo'q.
- Slippage > 0 va kechikish (latency) modeli testlari — hozir faqat 0 holati.
- Qisman yopish (3 TP zinapoyasi), pending order'lar, bir vaqtda bir nechta pozitsiya (netting va hedging) — strategiya kodi yozilganda qo'shiladi.
- H4/D1 barlar (Nyu-York 17:00 ga bog'langan, SS-02): `tick_bars` `origin_ms` ni qabul qiladi, lekin DST bilan suriladigan grid uchun alohida test yo'q.
- Haqiqiy ma'lumotning 2–3 oyi bilan paritet (daraja A dan bitta, daraja B dan bitta). Konvertor ikki oyda sinab ko'rilgan (round-trip OK), MT5'ga import qilinmagan.
