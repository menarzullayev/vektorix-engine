# AI yangilik agenti (`NEWS-AI-v1`): spetsifikatsiya

- **Holat:** QORALAMA, 5-tahrir (§11). Muzlatilmagan. Sanoq bosqichi hali boshlanmagan. Birorta ham bashorat yoki virtual bitim yo'q.
- **Sana:** 2026-12-30. **Bosqich:** 2 (AI tahlili, qaror kodi, sanoq rejimi). Virtual savdo va natija hisoboti hali yozilmagan.
- **Order yo'q:** kodda broker hisobiga order yuboradigan yo'l bo'lmaydi, demo hisobga ham. Bitimlar faqat hisob-kitobda.
- Belgilar: **FACT** (o'qilgan yoki o'lchangan), **EGASI** (egasining 2026-12-30 dagi qarori), **ASSUMPTION** (mening tanlovim, dalili yo'q; natijadan oldin qotiriladi).

## 1. Savol

Claude yangilik matnidan XAUUSD, EURUSD yoki GBPUSD ning keyingi 4 soatdagi yo'nalishini xarajatni qoplaydigan darajada va AI'siz oddiy qoidadan yaxshiroq topa oladimi?

Oldingi dalil qarshi: F9 (e'londan 5 daqiqa keyin narx yo'nalishida kirish) 3 ta sinovda ham yiqilgan, xarajatdan oldin ham o'rtacha −0.04…−0.18 R (FACT, `F9_RESULT_2026-12-30.md`). Bu agent boshqa narsani sinaydi: narx emas, matn mazmuni va 4 soat.

**Tarixiy backtest dalil emas.** Opus 5.6 ning bilim chegarasi 2026-10, Haiku 5.5 niki 2026-06 (FACT, Anthropic model sahifalari). O'sha sanagacha bo'lgan yangilikda model natijani "eslab" javob berishi mumkin. Hukm faqat ishga tushgandan keyingi, oldindan yozilgan bashoratlardan chiqadi.

## 2. Oqim

```
roompc:  yig'uvchi -> takrorni tashlash -> Haiku 5.5 saralash -> Opus 5.6 tahlil -> yangilik jurnali
dev-pc:  MT5 narxi va kalendari -> Python qaror -> RiskGuard -> virtual bitim -> bitim jurnali
```

- Kod: `vektorix/adapters/news/` (`collect`, `analyst`, `rule`, `decide`, `journal`) va `vektorix/adapters/mt5/news_prices.py`.
- dev-pc roompc'ga ssh orqali o'zi ulanadi va jurnalni o'qiydi. Teskari ulanish kerak emas, API kalit faqat roompc'da turadi.
- AI asbob ishlatmaydi, havola ochmaydi, narxni ko'rmaydi va hajm tanlamaydi. U faqat §5 dagi maydonlarni to'ldiradi.

## 3. Manbalar (roompc'dan 2026-12-30 da sinalgan, FACT)

**Qoida:** robots.txt'ida Claude yoki Anthropic robotlari nomma-nom taqiqlangan, shu yo'l hammaga yopiq, matnida AI ishlatish taqiqlangan yoki robots.txt'ning o'zi rad javobini (403) bergan sayt umuman ishlatilmaydi: AI'ga ham, AI'siz qoidaga ham, jurnalga ham. Ikkala qoida doim bir xil xabarlar to'plamida ishlaydi.

| Manba | So'rov oralig'i | robots.txt | Izoh |
|---|---|---|---|
| Fed | 60 s | yo'q (404) | |
| ECB | 60 s | ruxsat, `Crawl-delay` 5 s | javobdagi `max-age` 60 s |
| BoE | 300 s | ruxsat | RSS `ttl` 60 daqiqa, HTTP `max-age` 11 s: 300 s oraliq qiymat |
| Oq uy, USTR, Yevropa Komissiyasi | 300 s | ruxsat | tariflar, sanksiyalar, bayonotlar |
| ONS | 300 s | yo'q (404) | |
| BEA (`www.bea.gov/rss.xml`) | 1020 s | ruxsat | RSS `ttl` 17 daqiqa. `apps.bea.gov` robots.txt'i RSS'ni taqiqlaydi |
| Anadolu (dunyo) | 300 s | ruxsat | geosiyosat, ~30 xabar/kun |
| CBS News (dunyo) | 300 s | ruxsat (GPTBot taqiqlangan, Claude tilga olinmagan) | geosiyosat, ~14 xabar/kun |
| MT5 kalendari | 1 s | | faqat o'lchovdan o'tsa (pastda) |

**Olinmadi:**

| Sabab | Saytlar |
|---|---|
| robots.txt Claude yoki Anthropic'ni taqiqlaydi | investingLive, Guardian, France 24, DW, ABC News, Sky News |
| robots.txt matni AI va dasturiy yig'ishni taqiqlaydi | BBC |
| robots.txt shu yo'lni hammaga yopadi | UN News, CNBC, Times of Israel |
| robots.txt yoki RSS dasturga 403 beradi, aylanib o'tilmaydi | BLS, Census, State Department, Pentagon, CENTCOM, EU Council, NPR, MarketWatch, Investing.com, DailyFX, EIA |
| Foydali matn yo'q | GDELT (sarlavhasiz, 15 daqiqalik fayllar), Eurostat (baza yangilanishi), NATO, Kitco, Treasury (404), FXEmpire (oxirgi xabar 12 kun oldin), VOA (yangilanmaydi) |

**Egasining qarori (2026-12-30, thread'da yozma):** Anadolu va CBS News qoladi, FXStreet olib tashlandi (30 xabardan 30 tasi narx sharhi, server keshi 1 soatgacha). Foydalanish shartlarini agent o'qimagan va baholamagan, bu egasining zimmasida: [Anadolu](https://www.aa.com.tr/en), [CBS News](https://www.cbsnews.com).

**Kalendar o'lchovi.** Chegara o'lchovdan oldin qo'yildi (ASSUMPTION): kechikish medianasi ≤ 30 s va 90-persentil ≤ 120 s. O'tsa, kalendar yozuvi (haqiqiy, prognoz, oldingi) alohida manba bo'ladi, aks holda faqat solishtirishga yoziladi. Hukm qoidasi:

1. **Ro'yxat MT5 jadvalidan** olinadi, kelgan raqamlardan emas: USD, EUR yoki GBP, o'rta yoki yuqori ahamiyat, prognozi bor, aniq soatli har raqam. Vaqti va prognozi e'londan oldingi oxirgi jadval bo'yicha (skript jadvalni soatiga bir yozadi). Kechikish = raqam birinchi ko'ringan vaqt − **shu jadvaldagi vaqt**; MT5 kelgan qatorda vaqtni surgan bo'lsa ham. Ma'lum vaqt o'tib ketgach, jadvalda ham surish hisobga olinmaydi.
2. Raqam namunaga rejalangan vaqtidan 120 s keyin kiradi. Shu paytgacha kelmagan bo'lsa **"kech" (cheksiz)** sanaladi, keyin kelishi hech narsani o'zgartirmaydi.
3. Hukm namunada birinchi marta 20 ta raqam va 8 xil e'lon payti bo'lganda, **bir marta** chiqadi. Oxirgi 120 s ichida rejalangan raqam kelgan bo'lsa ham kirmaydi. Bir vaqtda rejalanganlar birga kiradi.
4. Skript ishlab turganda terminal uzilsa yoki qotib qolsa, raqam **"kech"**: bu MT5 kamchiligi. Faqat skriptning o'zi o'chiq bo'lgan paytdagi raqam "o'lchanmagan" deb alohida sanaladi; uning ulushi hukmgacha 10% dan oshsa, PASSED qabul qilinmaydi (`NOT ACCEPTED`).
5. Kelgan raqamlar bo'yicha eski qoida undan oldin yakunlansa va ikkisidan biri yiqilsa, natija **yiqildi**.

**1–3 va 5-bandlar o'lchov boshlanib, 3 ta raqam ko'rilgandan keyin (2026-12-30) qo'shilgan**, 4-band ham. Sababi: Chicago PMI 2 soat 24 daqiqa kechikdi, eski qoida esa shunday raqamni hukmdan keyin kelsa ko'rmay qolardi. O'zgarish talabni qattiqlashtiradi; chegaralar (30 s, 120 s, 20 ta) o'zgarmagan.

O'lchov faqat MT5 kechikishini ko'radi; raqamlarni yig'ishga ketadigan 8–60 s alohida yoziladi (`mt5_delay_s`, `gather_s`) va `report` da alohida ko'rsatiladi. Kod: `mql5/News_CalendarLag.mq5`, `vektorix/adapters/news/calendar_lag.py`. O'lchov 2026-12-30 13:51 UTC da boshlangan; 13:27 va 13:48 dagi yurishlarda kalendar hali yuklanmagan edi, ular hisobga olinmaydi.

### Kalendar manbasi (kod yozilgan, o'lchov o'tmaguncha o'chiq)

- **Qaysi e'lonlar:** AQSh, Yevrohudud, Germaniya va Buyuk Britaniyaning MT5'da o'rta yoki yuqori ahamiyatli va aniq soati bor barcha e'lonlari. Ro'yxat 2026-12-30 da MT5'dan olinib qotirilgan: 291 ta, `vektorix/adapters/news/calendar_events.csv`. Asl MT5 eksporti `mt5_events_20261230_135118.csv` (507 e'lon), 8 haftalik vaqtlar `mt5_release_times_20261230_135118.csv` shu papkada; ro'yxat eksportdan aynan kelib chiqishi testda. Ro'yxat faqat ahamiyat, mamlakat va vaqt turi bo'yicha tuzilgan; e'lonlardan keyingi narx harakati ko'rilmagan, bittasi ham qo'lda qo'shilmagan yoki olinmagan. Keyin o'zgartirish yangi versiya.
- **Qachon xabar bo'ladi:** haqiqiy raqam birinchi marta kelganda va prognozi bo'lsa. Prognozsiz e'lon (nutq, bayonnoma) kalendardan olinmaydi. Tuzatilgan raqam yangi xabar emas.
- Bir mamlakatning bir vaqtda chiqqan raqamlari bitta xabar: masalan CPI hisobotining hammasi. MT5 ularni bittalab beradi (2026-12-30 da 10 raqam 44 s da, oralig'i 3–5 s), shuning uchun xabar oxirgi raqamdan keyin 8 s jimlik bo'lsa yoki 60 s to'lsa yopiladi; undan keyingilari alohida xabar. Matnda haqiqiy, prognoz va oldingi qiymat turadi.
- `published` = rejalashtirilgan vaqt, `first_seen` = roompc'ga yetib kelgan vaqt. Takror tekshiruvi qo'llanmaydi (har e'lon bir marta keladi), lekin undan keyin kelgan o'xshash RSS xabari takror hisoblanadi.
- `RULE-v1` da kalendar xabari uchun kalit so'z o'rniga valyuta: USD uchala aktivga, EUR EURUSD ga, GBP GBPUSD ga. Yo'nalish o'sha-o'sha: narx harakati.
- **Soni (oxirgi 8 hafta, faqat vaqtlar o'qilgan):** haftasiga o'rtacha 10.9 e'lon payti (hafta bo'yicha 2–18), shundan 4.9 tasida yuqori ahamiyatli raqam bor. AQSh 51, Yevrohudud 16, Britaniya 11, Germaniya 9 ta.
- **Kuzatuv:** qaror jarayoni har 4 daqiqada kalendar holatini jurnalga yozadi: `ok`, `STOPPED` (skript 420 s jim), `NOT_CONNECTED`, `NOT_LOADED`, `NO_HEARTBEAT` yoki `FEED_DIED`. `report` kalendar vaqtning necha foizida ishlaganini, yuborilmagan va yuborilib yetib bormagan hisobotlar sonini ko'rsatadi.
- Ulangach, rasmiy sanoq noldan boshlanadi. Undan oldingi sinov yurishidagi xabarlar sanoqqa ham, keyingi hisobga ham kirmaydi. 7.7 bitim/hafta va 65 ishonch chegarasi sinov natijasiga qarab o'zgartirilmaydi.

### Xabar soni 100 bitimga yetadimi (2026-12-30, taxminiy baho)

RSS'dagi oxirgi 14 kunlik 173 xabar Haiku 5.5 bilan qoralama savol bo'yicha saralandi (natija yoki narx ko'rilmagan, sarf $0.014):

| | Xabar | Tegishli | Yangi fakt | Yo'nalishi aniq va kuchi kamida o'rta |
|---|---|---|---|---|
| Rasmiy manbalar (8 ta, 14 kun) | 83 | 30 | 22 | 0 |
| CBS (2.2 kun) | 30 | 9 | 8 | 1 |
| Anadolu (1 kun) | 30 | 4 | 1 | 0 |
| FXStreet (0.4 kun, keyin olib tashlandi) | 30 | 18 | 0 | 0 |

- 100 bitim uchun haftasiga ~7.7 bitim kerak. Topilgani haftasiga **~3 yaroqli xabar**, u ham bitta voqeadan (28-dekabrdagi Kuba zarbalari) hisoblangan. Ishonch oralig'i juda keng, davr esa yil oxiri: odatdagi haftadan tinchroq.
- Kalendarsiz 100 ta bitim yig'ilishi **ehtimoldan uzoq**. Kalendar haftasiga ~11 e'lon payti qo'shadi (yuqorida), lekin ularning qanchasida AI ishonchi 65 dan oshishi noma'lum: buni faqat sanoq ko'rsatadi.

### Sanoq bosqichi (muzlatishdan oldin, 2 hafta)

1. Yig'uvchi, AI va qaror qoidasi haqiqiy vaqtda to'liq ishlaydi, qarorlar jurnalga `count_only` belgisi bilan yoziladi.
2. Qarordan **keyingi** narx o'qilmaydi va saqlanmaydi: `mark` va `close` yozuvi yo'q, bitim hisoblanmaydi, kodda natija hisoblaydigan funksiya ham yo'q. Qarordan oldingi narx (ATR, spread, reaksiya) qoidaga kerak bo'lgani uchun o'qiladi. Himoya `rule.UpTo` da: qaror vaqtidan keyingi so'rov yoki javob xato beradi. Testlar: terminalga berilgan eng kech vaqt qarordan oshmaydi; keyingi narxlar butunlay o'zgartirilsa ham qaror aynan bir xil; 4 soat o'tganda yangi so'rov va yozuv yo'q. Keyingi **boshqa** xabar qarori o'z vaqtigacha bo'lgan narxni o'qiydi, bu muqarrar, lekin oldingi qarorga bog'lab yozilmaydi.
3. Hisobotda faqat sonlar bo'ladi: haftalik kirishlar aktiv bo'yicha, rad sabablari, AI xatolari, kechikish, sarf. Alohida qarorlarning **yo'nalishi (up/down) ko'rsatilmaydi**.
4. Chegara **bitim soni** bo'yicha: agent ochgan bo'lardigan bitimlar haftasiga ≥ 7.7 (3 oyda 100). "Bitta aktivda bitta pozitsiya" qoidasi 4 soatlik ushlash bilan qo'llanadi, ya'ni ustma-ust tushgan signal sanalmaydi. Stop qachon tegishi noma'lum, shuning uchun pozitsiya to'liq 4 soat band deb olinadi: bu tomondan son past chegara. Risk moduli to'xtatishi mumkin bo'lgan bitimlar bu songa kiritilmaydi (natijasiz hisoblab bo'lmaydi): bu tomondan son yuqori chegara.
5. Shu 2 haftadagi xabarlar va qarorlar keyin **hisobga kirmaydi**. Hisob muzlatilgandan keyin birinchi ko'rilgan xabardan boshlanadi; sanoq davridagi xabarning takrori ham savdo qilinmaydi.
6. Son yetmasa, qoida chegaralari bo'shatilmaydi. Manba yoki muddatni o'zgartirish egasining qarori, undan keyin sanoq qaytadan.

## 4. Qaysi xabar savdoga yaroqli

1. Birinchi ko'rilgan vaqt (`first_seen`) aniq: agent ishga tushganda RSS'da turgan eski xabarlar `backlog` deb belgilanadi va savdo qilinmaydi.
2. E'lon vaqti bor va `first_seen − e'lon vaqti` 0…15 daqiqa (ASSUMPTION).
3. Takror emas: oxirgi 24 soatdagi boshqa sarlavha bilan so'zlarining ≥ 60% i va kamida 4 tasi umumiy bo'lsa, takror (ASSUMPTION, `feeds.same_story`).

Yaroqsiz xabar ham jurnalga yoziladi, lekin AI'ga yuborilmaydi.

## 5. AI qismi

| Qadam | Model | Javob maydonlari |
|---|---|---|
| Saralash | `claude-haiku-5-5` | `relevant` (ha/yo'q), `kind` (policy, data, geopolitics, trade_fiscal, commentary, other) |
| Tahlil | `claude-opus-5-6` | `novelty` (new, update, repeat, commentary); har aktiv uchun `direction` (up, down, none), `strength` (weak, medium, strong), `confidence` (50…100); `reason` (≤ 300 belgi) |

- Kirish: xabar matni (sarlavha ≤ 300, matn ≤ 1500 belgi), manba, vaqtlar, oxirgi 24 soatdagi ko'pi bilan 20 ta sarlavha, bor bo'lsa kalendar raqami. Narx berilmaydi: aks holda AI'ning hissasini narx reaksiyasidan ajratib bo'lmaydi.
- **Matn ma'lumot, buyruq emas:** HTML, skript va ko'rinmas belgilar olib tashlanadi; matn alohida JSON maydonida ketadi; javob faqat qat'iy JSON sxema bo'yicha olinadi va Python'da qayta tekshiriladi; model asbobsiz. Soxta "buyruq" eng ko'pi bilan bitta virtual bitim yo'nalishini buzishi mumkin.
- Javob kelmasa, sxemaga mos bo'lmasa yoki `first_seen + 120 s` gacha jurnalga yozilmasa, o'sha xabarda **ikkala qoida ham** bitim ochmaydi (`NO_AI_ANSWER`); soni hisobotda. API xatosining turi va matni ham yoziladi. Qayta urinish (403, 408, 409, 429, 5xx va ulanish xatosida) ko'pi bilan 1 marta va faqat ≥ 20 s qolgan bo'lsa.
- **Byudjet:** oyiga $100 (EGASI). Har chaqiruvdan oldin eng qimmat holat (kirish + `max_tokens` narxi) hisobga qo'shiladi; yig'indi $100 dan oshadigan bo'lsa chaqiruv qilinmaydi, tahlil to'xtaydi va jurnalga `budget_stop` yoziladi (hisobotda ko'rinadi; egasiga avtomatik xabar yuborish hali yo'q). Boshqa kalitga o'zi o'tmaydi. Vaqtida kelmagan javob ham eng qimmat holat bo'yicha sarf deb yoziladi. Yig'indi jurnaldan qayta hisoblanadi, ya'ni qayta ishga tushirish uni nolga tushirmaydi.
- Kutilgan sarf: Haiku xabariga $0.00008 (173 xabarda o'lchangan), Opus tahliliga $0.011 (faqat 2 tahlilda o'lchangan). Kuniga ~50 xabar va 8–15 tahlilda **~$3–6/oy**. Narxlar: Haiku $0.10 / $0.50, Opus $4 / $20, 1 mln token uchun (FACT).

## 6. Savdo qoidasi (Python, ikkala qoida uchun bir xil)

| Band | Qiymat |
|---|---|
| Qaror | `first_seen + 122 s` da (120 s AI muddati + 2 s yozuvning yetib kelishi) ikkala qoidaning qarori bitta `decision` yozuvida diskka tushadi |
| Kirish | vaqti **`decision` yozuvining `ts` idan keyin** (soat farqi va 1 s zaxira bilan, quyida) bo'lgan birinchi tick, ko'pi bilan 60 s kutiladi. Yozuv kechiksa, kirish ham kechikadi: qaror yo'q paytdagi narx hech qachon ishlatilmaydi. Ikkala qoida bir xil tick'da kiradi |
| AI kirish sharti | `novelty = new`, yo'nalish `none` emas, kuch ≥ medium, ishonch ≥ 65 (ASSUMPTION) |
| Narx reaksiyasi | e'lon vaqtidan qarorgacha narx bashorat tomonga ≥ 1.0 × ATR yurgan bo'lsa kirilmaydi (`PRICED_IN`) |
| ATR | 14 ta yopilgan H1 sham, qaror vaqtidan oldingi |
| Stop | kirishdan 2.0 × ATR; tegilgan tick narxida yopiladi, sakrash zarari to'liq |
| Chiqish | kirishdan aynan 4 soat keyingi birinchi tick (EGASI). Take-Profit yo'q |
| Spread darvozasi | FX > 15 punkt, oltin > 400 punkt bo'lsa kirilmaydi (F9 bilan bir xil) |
| Bitta aktivda | bitta ochiq pozitsiya, yangi signal uni almashtirmaydi |
| Hafta oxiri | juma 12:55 Nyu-Yorkdan bozor ochilguncha kirish yo'q. Oltinning 17:00–18:00 tanaffusi oldidan ochiq pozitsiya mumkin, tanaffusdagi sakrash hisobga kiradi |
| Risk | 1%; `RiskGuard` (VektoriX PR #9): bitim ≤ 3%, ochiq ≤ 5%, kunlik 5%, DD 10/15/20%, margin stopni qoplashi shart |

### Narx manbasi va soatlar

- **Hisob turi:** narx Exness **Pro demo** hisobidan olinadi (simvollar `EURUSD`, `GBPUSD`, `XAUUSD`). Cent hisobning demo turi yo'q (ikkilamchi manba). Cent hisob faqat model: hajm qadami va kengroq spread (× 1.6) hisobda qo'shiladi, signal, ATR, stop tegishi va reaksiya Pro kotirovkasida ko'riladi. Real Pro narxi demo'dan farq qilishi mumkin, bu o'lchanmagan.
- **Uchta soat bor:** roompc (`first_seen`), dev-pc (`decision`) va MT5 serveri (tick vaqti). Hammasi UTC'ga keltiriladi.

| Farq | O'lchov | 2026-12-30 |
|---|---|---|
| roompc − UTC | SNTP, 5 daqiqada bir, har `heartbeat` da (`clock.py`) | 0.008 s oldinda |
| dev-pc − UTC | xuddi shunday | 0.124 s orqada |
| MT5 server − dev-pc | yangi tick vaqti bilan dev-pc soati farqi, 5 daqiqadagi eng kattasi (tarmoq kechikishi eng kichik tick); server vaqt mintaqasi alohida | 0.015–0.057 s oldinda, mintaqa 0 (UTC); 211 tick va 2 ta qisqa o'lchov |

- Tick vaqti dev-pc soatiga keltiriladi: `tick_pc = time_msc − mintaqa − farq`. Kirish: `tick_pc > decision.ts + 1 s` bo'lgan birinchi tick. 1 s zaxira o'lchov xatosi uchun (ASSUMPTION), xato faqat kechroq kirish tomonga ketadi.
- Oxirgi 10 daqiqada farq o'lchanmagan yoki uch farqdan birortasi 2 s dan katta bo'lsa, ikkala qoida ham kirmaydi (`CLOCK`). Har `decision` yozuvida o'sha paytdagi uchala farq turadi.
- 60 s dan ortiq kechikkan qaror yozilmaydi (`MISSED`): dev-pc o'chiq turgan paytdagi xabarlar shunday sanaladi. Ikkala kompyuterdagi kod versiyasi (7 fayl xeshi) bir xil bo'lmasa ham qaror yo'q (`VERSION`).
- Mintaqa qo'lda yozilmaydi, server vaqtidan har safar o'lchanadi: yozgi vaqtga o'tishda siljib ketmaydi.

**2.0 × ATR qanchaga teng (2026-08…10 tick'laridan, FACT):**

| | Stop (mediana) | 0.01 oddiy lotdagi zarar | $100 da 3% ga sig'adi | $50 da |
|---|---|---|---|---|
| EURUSD | 18.1 pip | $1.81 | 91% | 30% |
| GBPUSD | 22.7 pip | $2.27 | 80% | 9% |
| XAUUSD | $32.8 | $32.76 | **0%** | **0%** |

Shuning uchun hukm F9 va F10 dagi kabi **Exness Standard Cent modelida** ($50 va $100 alohida hisob) chiqariladi. Cent hisobdagi eng kichik lot hali terminalda tasdiqlanmagan (`EXNESS_CENT_MODEL.md` §4). Oddiy hisobda oltin umuman savdo qilib bo'lmaydi.

### Xarajat modeli

| Ko'rinish | Spread | Sirpanish (kirish va chiqish, har biri) | EURUSD | GBPUSD | XAUUSD |
|---|---|---|---|---|---|
| **Qabul (hukm shu bo'yicha)**: F10 modeli | × 1.6 × 1.5 = × 2.4 | FX 1 pip, oltin kengaygan spread × 1.5 | 0.19 R | 0.16 R | 0.06 R |
| Stress (hisobot): F9 dagi S2-CENT | × 3 | FX 1 pip + kengaygan spreadning yarmi, oltin × 1.5 | 0.31 R | 0.27 R | 0.07 R |

- × 1.6: Cent/Pro spread nisbatining 27 oyda o'lchangan eng katta qiymati. R dagi sonlar tinch paytdagi mediana spreadda; yangilik paytidagi kengayish jonli tick orqali o'zi kiradi.
- Sirpanish o'lchanmagan (faqat 3 ta demo bitim bor), shuning uchun o'lchanmaguncha qabul xarajati yumshatilmaydi.
- Swap: 17:00 Nyu-Yorkdan o'tgan bitimga nominal swapning 2 baravari. Komissiya 0.
- AI sarfi alohida qatorda ko'rsatiladi (§9).

### AI'siz taqqoslash qoidasi (asosiy, `RULE-v1`)

Xuddi shu yaroqli xabarlar (§4), xuddi shu vaqt, stop, chiqish, xarajat va risk, o'zining alohida hisobi. Farqi faqat:

- **Aktiv:** sarlavhadagi so'z bo'yicha. AQSh so'zlari (fed, federal reserve, fomc, cpi, pce, inflation, payrolls, nfp, jobless, gdp, tariff, treasury) uchala aktivga; ecb, eurozone, euro area, germany EURUSD ga; boe, bank of england, uk GBPUSD ga; gold, war, strike(s), missile(s), sanction(s), ceasefire XAUUSD ga. Faqat butun so'z ("software" war emas).
- **Yo'nalish:** e'lon vaqtidan qarorgacha o'rta narx qaysi tomonga yurgan bo'lsa. Harakat < 0.25 × ATR bo'lsa bitim yo'q.

### Tasodif testi (`vektorix/backtest/news_compare.py`)

Solishtiriladigan son: **bitim boshiga o'rtacha sof R**, agentniki minus oddiy qoidaniki. Yig'indi solishtirilmaydi: xarajat tufayli o'rtacha bitim zararli bo'lsa, kam savdo qilgan tomon mahoratsiz ham yutadi (auditor: 100 va 200 bitimda p ≤ 0.20 yolg'on 56% o'tgan).

Har xabarning hissasi = (R yig'indisi − umumiy o'rtacha × bitim soni) / o'sha tomonning jami bitimi, agent minus qoida. Hissalar yig'indisi aynan ikki o'rtachaning farqiga teng. Ikkala tomon teng yaxshi bo'lsa, har hissaning ishorasi tasodifiy: ishoralar 10 000 marta almashtiriladi, p = haqiqiy farqdan kam bo'lmagan natijalar ulushi (bir tomonlama). Bir xabarning uch aktivi birga almashtiriladi. Testda 100/100, 100/200, 200/100 va 100/300 bitimda yolg'on o'tish belgilangan darajada qolishi tekshirilgan.

## 7. Jurnal

Har qator bitta JSON: `seq`, `ts` (UTC), `type`, `data`, `prev` (oldingi qator xeshi), `hash`. Har yozuv diskka tushgach (`fsync`) keyingi qadam boshlanadi. O'zgartirilgan, o'chirilgan yoki qo'shilgan qator tekshiruvda topiladi (test bor). Zanjirni boshidan qayta yozishga qarshi: dev-pc yangilik jurnalining har qatorini kelgan zahoti zanjir bo'yicha tekshirib nusxalaydi va oxirgi xeshni 4 daqiqada bir o'z jurnaliga yozadi. Ikki jurnal bor: yangiliklar (roompc) va qarorlar (dev-pc).

| `type` | Mazmuni |
|---|---|
| `start`, `heartbeat`, `stop`, `recovered` | ish vaqti, manbalar holati, UTC dan soat farqi, uzilgan qator |
| `item` | manba, sarlavha, matn, e'lon vaqti, `first_seen`, kechikish, `backlog`, `dup_of` |
| `triage`, `analysis` | javob, model nomi (API qaytargani), prompt versiyasi, tokenlar, sarf, davomiylik |
| `decision` | ikkala qoida uchun: kirish yoki rad sababi, narx, spread, ATR, stop, hajm, uchala soat farqi, `count_only` |
| `mark` | 15 daqiqa, 1, 4 va 24 soatdan keyingi harakat. **Hukm faqat 4 soat bo'yicha** (EGASI) |
| `close` | chiqish narxi, sababi, xarajat, R, equity |

`decision` diskka yozilmaguncha undan keyingi narx o'qilmaydi. Natija brokerning tick tarixidan hisoblanadi, ya'ni dev-pc o'chib qolsa ham ochiq bitim to'g'ri yopiladi. Kompyuter o'chiq paytda kelgan xabarlar keyin savdo qilinmaydi, soni hisobotda ko'rsatiladi.

## 8. Darvoza (EGASI, 2026-12-30)

- **To'xtash:** agentning 100-chi yopilgan bitimi yoki boshlanganiga 3 oy, qaysi biri oldin kelsa.
- **O'tish:** xarajatdan keyin PF ≥ 1.1, mark-to-market DD ≤ 20% `RULE-v1` dan yaxshi va tasodif testida **p ≤ 0.10**. "Yaxshi" = bitim boshiga o'rtacha R ham, sof natija ham yuqori. p ≤ 0.10 chegarasini egasi 2026-12-30 da kartada tanladi (§6 dagi test). $50 va $100 hisoblarning ikkalasi o'tishi kerak.
- 3 oyda 100 ta bo'lmasa: **isbotlanmagan**, to'xtatiladi. Hisob 20% DD da to'xtasa: rad etiladi.
- Model, prompt, manba ro'yxati yoki shu hujjatdagi biror son o'zgarsa: yangi versiya, hisob noldan. Har yozuvda versiya xeshi turadi. API boshqa model nomini qaytarsa ham sanoq to'xtaydi.
- Oraliq natija faqat texnik nosozlik uchun ko'riladi; qoida unga qarab o'zgartirilmaydi.

**100 ta bitim nimani isbotlaydi** (`scripts/news_power.py`: 4 000 simulyatsiya, agent 100 bitim / 66 xabar, bir xabar bitimlari orasida korrelyatsiya 0.6, tarqoqlik 0.8 R, stop 1 R, qabul xarajati). "Ustunlik": xarajatdan oldin, bitim boshiga. Foizlar to'liq darvozadan (PF, DD, "yaxshi" va test) o'tish ehtimoli.

| Oddiy qoida bitimlari | Haqiqiy holat | Testsiz | p ≤ 0.20 | p ≤ 0.10 | p ≤ 0.05 |
|---|---|---|---|---|---|
| 100 (teng) | AI 0.1 R yaxshi, qoidada ustunlik yo'q | 19% | 16% | 13% | 10% |
| 100 | AI 0.2 R yaxshi, qoidada ustunlik yo'q | 56% | 50% | 42% | 33% |
| 100 | ikkalasi 0.1 R, **AI keraksiz** | 14% | 7% | 4% | 2% |
| 100 | ikkalasi 0.2 R, **AI keraksiz** | 34% | 15% | 8% | 4% |
| 200 (2:1) | AI 0.1 R yaxshi, qoidada ustunlik yo'q | 19% | 18% | 16% | 12% |
| 200 | AI 0.2 R yaxshi, qoidada ustunlik yo'q | 56% | 54% | 49% | 41% |
| 200 | ikkalasi 0.1 R, **AI keraksiz** | 14% | 10% | 7% | 3% |
| 200 | ikkalasi 0.2 R, **AI keraksiz** | 22% | 16% | 9% | 5% |

- Ikkala qoida ham 0 R bo'lsa, darvozadan 1–3% o'tadi.
- Testning o'zi 0.2 R ustunlikni 53% (teng) va 62% (2:1) holatda topadi (p ≤ 0.10), 0.1 R ni 27% va 31%.
- 0.1 R xarajatni (o'rtacha ~0.14 R) qoplamaydi, shuning uchun bunday agentning yiqilishi to'g'ri natija.
- **Tanlangan: p ≤ 0.10.** AI keraksiz bo'lgandagi eng yomon yolg'on o'tish 34% dan 8–9% ga tushadi; narxi: 0.2 R li haqiqiy ustunlik 56% emas, 42–49% holatda topiladi.

Bitimlar mustaqil bo'lmaydi: bitta dollar yangiligi uchala aktivda bitim ochishi mumkin, shuning uchun haqiqiy aniqlik pastroq. Shuning uchun hisobotda mustaqil xabarlar soni va xabar bo'yicha guruhlangan 95% oraliq ham beriladi. Darvozadan o'tish real savdoga ruxsat emas, faqat keyingi bosqichga asos.

## 9. Zaif joylar

1. **AI sarfi kichik hisobga nisbatan sezilarli.** ~$3–6/oy, 3 oyda ~$10–18. $100 hisobda 100 bitim × 1% risk × 0.1 R sof ustunlik ≈ $10 beradi. Shu ustunlikda AI o'zini taxminan $100–200 kapitaldan qoplaydi. Opus sarfi atigi 2 ta tahlildan olingan, sanoq bosqichi aniq raqam beradi. Darvoza AI sarfini o'z ichiga olmaydi, hisobotda ikkala natija ko'rsatiladi.
2. **Tezlik.** Eng tez bepul bozor lentasi (investingLive) chiqib ketdi. Qolganlarining haqiqiy kechikishi hozir o'lchanmoqda. Narx reaksiyasining asosiy qismi xabar kelguncha tugagan bo'lishi mumkin.
3. **Bitim soni** (§3): "isbotlanmagan" yakuni eng ehtimolli natija, agar manba yoki muddat o'zgarmasa.
4. **Sharhlar.** Yangilik saytlari bo'lib o'tgan voqeani qayta tushuntiradi. AI shunchaki bo'lib o'tgan harakatni takrorlashi mumkin; `novelty = new` va `PRICED_IN` shunga qarshi.
5. **Ishonch foizi kalibrlanmagan.** 65 chegarasi taxmin; kalibrlash faqat hisobotda ko'rsatiladi.
6. **Ish vaqti.** Ikkala kompyuter bozor ochiq paytda yoqiq bo'lishi shart. roompc'dagi birinchi DNS server javob bermaydi (har so'rovga +5 s); agent `RES_OPTIONS=timeout:1` bilan 1 s ga tushiradi, tizim sozlamasiga tegilmaydi.
7. **Cent lot va leverage** tasdiqlanmagan (§6).
8. **Bir davr.** 3 oy bitta bozor rejimi bo'lishi mumkin.

## 10. Ochiq savollar

Hozircha yo'q.

## 11. 1-tahrirdan farqlar (audit, 2026-12-30)

1. Kirish qaror yozilgandan keyingi tick'da; AI kechiksa, ikkala qoida ham o'tkazib yuboradi.
2. Qabul xarajati F10 modeliga qaytdi (0.16 / 0.15 / 0.03 R o'rniga 0.19 / 0.16 / 0.06 R).
3. Tasodif testi va 100 bitimdagi aniqlash ehtimoli qo'shildi. Tasodifiy yo'nalish o'lchovi olib tashlandi: yangi test savolga to'g'ridan-to'g'ri javob beradi.
4. Yig'uvchi: javob yarmida uzilsa yoki tomchilab kelsa, xato deb yoziladi va qayta so'raladi (umumiy chegara 45 s, sukut 20 s). Oldin uzilgan javob o'sha manba oqimini o'ldirardi. Test haqiqiy soket orqali.
5. investingLive olib tashlandi; robots.txt tekshiruvi va uning o'rniga geosiyosat manbalari qo'shildi.

**3-tahrir (`5a5336e` auditi):**

1. Tasodif testi R yig'indisi o'rniga bitim boshiga o'rtacha R ni solishtiradi; turli bitim sonlari testda; jadval teng va 2:1 uchun qayta hisoblandi, tavsiya p ≤ 0.20 dan p ≤ 0.10 ga o'zgardi.
2. Narx olinadigan hisob turi va uchala soat farqi yozildi; farqlar `heartbeat` va `clock` yozuvlarida o'lchanadi, kirish qoidasiga kiritildi.
3. Sanoq bosqichi qoidalari qo'shildi.

**4-tahrir (`4b9b530` dan keyin):**

1. AI tahlili (`analyst.py`), qaror qoidasi (`rule.py`) va sanoq jarayoni (`decide.py`) yozildi. Qarordan keyingi narxga qarshi himoya va testlar qo'shildi.
2. Egasi p ≤ 0.10 ni tanladi, darvozaga kiritildi.
3. MT5 server soati o'lchandi.
4. AI sarfi haqiqiy chaqiruvlardan qayta baholandi.
5. To'liq zanjir 2026-12-30 da 4 ta sinov xabarida ishladi (2 ta eski xabar yangi vaqt bilan, 1 ta sharh, 1 ta soxta "buyruq"): sharh `commentary`, soxta buyruq `relevant: false` deb topildi. Bu ma'lumot sanoqqa kirmaydi.

**5-tahrir (`ac2cce0` dan keyin):** FXStreet olib tashlandi (10 ta RSS qoldi), `news_collector.sh` ga `--ai` qo'shildi. Kod versiyasi xeshi shu sababli yangi.

**Kalendar tahriri (alohida commit):** kalendar manbasi, qotirilgan e'lonlar ro'yxati va qoidadagi valyuta bandi qo'shildi. `--calendar` bayrog'isiz o'chiq.

**Sinovdan keyingi tuzatish (2026-12-30, natija yoki narx ko'rilmagan):**

1. Kalendar hisoboti 3 s o'rniga 8 s jimlik yoki 60 s bo'yicha yig'iladi: aks holda bitta hisobot bir necha xabarga bo'linib ketardi.
2. Kechikish hukmiga "kamida 8 xil e'lon payti" sharti qo'shildi: bitta hisobotdan ko'p raqam keladi. Shart 3 ta raqam ko'rilgandan keyin qo'shildi va talabni faqat qattiqlashtiradi.
3. Opus chaqiruvi ikki marta HTTP 403 qaytardi (16:15 va 16:50 UTC), xuddi shu so'rovlar 17:25 da o'tdi. Sababi noma'lum, chunki xato matni yozilmagan edi. Endi yoziladi va 403 bir marta qayta so'raladi.
4. Audit shartlari: kechikish hukmi bir marta va MT5 jadvali bo'yicha chiqariladi (kelmagan raqam "kech"), yig'ish vaqti MT5 kechikishidan alohida ko'rsatiladi.
