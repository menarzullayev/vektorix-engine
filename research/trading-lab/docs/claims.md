# Da'volar reyestri (claims ledger)

Trading va AI agentlar bo'yicha muhokamada (Claude ↔ ChatGPT, 2026-11-14) ilgari surilgan da'volar.
Qoida: **modellarning kelishuvi dalil emas.** Status faqat dalil turiga qarab qo'yiladi.

## Status shkalasi

| Status | Ma'nosi |
|---|---|
| ✅ **Verified** | Birlamchi manba (rasmiy hujjat, maqola matni) **ochib o'qildi** va da'vo unda bor |
| 🧮 **Repo-verified** | Da'vo o'zimizning repo/ma'lumotdan kod yoki hisob bilan tekshirildi |
| 🟡 **Partial** | Birlamchi manba faqat qidiruv natijasida ko'rindi yoki faqat ishonchli ikkilamchi manba bor |
| ⚖️ **Disputed** | Manbalar bir-biriga zid |
| ❔ **Unverified** | Tasdiqlovchi manba topilmadi |
| ❌ **False** | Birlamchi manba da'voni rad etadi |

Ustunlar: **Topdi** — da'voni kim birinchi keltirgan; **Tekshirdi** — kim va qanday (C = Claude, G = ChatGPT).
"G: tasdiqladi" — ChatGPT tasdiqladi deb aytgan, lekin manbasi bu yerda ochib ko'rilmagan.

---

## A. Platformalar va brokerlar

| ID | Da'vo | Status | Dalil | Topdi | Tekshirdi |
|---|---|---|---|---|---|
| A01 | TradingView MCP public beta 2026-09-16; order joylamaydi; watchlist/alert boshqaradi; Essential+ tarif; OAuth; betada kechikkan data | 🟡 Partial | [MCP docs](https://www.tradingview.com/mcp/docs), [Finance Magnates](https://www.financemagnates.com/forex/tradingview-adds-mcp-as-retail-brokers-adopt-ai-trading-tools/) | C | C: qidiruv; G: tasdiqladi |
| A02 | MT5 Build 6060 (2026-07-23): ichki AI agent + MCP; agent order joylay oladi; ruxsatlarni foydalanuvchi boshqaradi | 🟡 Partial | [MetaQuotes news 5538](https://www.metaquotes.net/en/metatrader5/news/5538), [AI in MT5](https://www.metatrader5.com/en/news/2476) | C | C: qidiruv; G: tasdiqladi |
| A03 | cTrader Algo'da C# bilan birga Python rasman qo'llab-quvvatlanadi (5.4 dan) | 🟡 Partial | [Spotware](https://www.spotware.com/news/ctrader-introduces-native-python-support-algorithmic-trading/), [cTrader help](https://help.ctrader.com/ctrader-algo/) | C, G | C: qidiruv |
| A03a | cTrader Python e'loni sanasi 2026-08-11 | ❔ Unverified | — | G | — |
| A04 | Kraken NinjaTrader'ni $1.5 mlrd'ga sotib oldi (e'lon 2025-03, yakun 2025-05) | 🟡 Partial | [The Block](https://www.theblock.co/post/347293/kraken-ninjatrader-acquisition-1-5-billion-usd-largest-ever-crypto-tradfi-deal), [Finance Magnates](https://www.financemagnates.com/cryptocurrency/kraken-completes-15b-ninjatrader-acquisition-as-funded-accounts-jump-26-in-q1/) | C | C: qidiruv; G: tasdiqladi |
| A05 | NinjaTrader MCP: agent order joylay oladi (`place_order`, Orders: Full Access); faqat NinjaTrader va Tradovate foydalanuvchilari; Live va Demo alohida endpoint | ✅ Verified | [docs.ninjatrader.com/mcp](https://docs.ninjatrader.com/mcp) — sahifa ochildi | G | C: sahifa o'qildi |
| A05a | NinjaTrader MCP beta faqat Demo'da | ⚖️ Disputed | [Safety](https://docs.ninjatrader.com/mcp/safety) (qidiruv xulosasi: "beta runs on Demo") ↔ asosiy sahifa Live endpoint'ni ham tasvirlaydi | C | — |
| A05b | NinjaTrader MCP'da har bir order **foydalanuvchi tasdig'idan** o'tadi | ❔ Unverified | Hujjatda faqat **pre-trade risk check** ko'rindi | G | C: topilmadi |
| A05c | NinjaTrader MCP beta e'loni 2026-09-14 | ❔ Unverified | Sahifada sana yo'q | G | C: topilmadi |
| A06 | IBKR: 2026-06-01 Claude integratsiyasi; 2026-06-22 ChatGPT va Grok, optsion/futures; AI ko'rsatmalari "AI Instructions" bo'limida mijoz tasdig'i bilan | 🟡 Partial | [IBKR 6-1-26](https://investors.interactivebrokers.com/en/general/about/mediaRelations/6-1-26.php), [IBKR 6-22-26](https://www.interactivebrokers.co.uk/en/general/about/mediaRelations/6-22-26.php) | C | C: qidiruv; G: tasdiqladi |
| A07 | IBKR Autonomous Trading (2026-10-21): AI Partition; 75 000+ instrument; ruxsat berilgan mijozlarda **har bir orderni tasdiqlamasdan** yuborish | 🟡 Partial | [IBKR 10-21-26](https://investors.interactivebrokers.com/en/general/about/mediaRelations/10-21-26.php) (fetch 403), [Bernama](https://bernama.com/en/region/news.php?id=2624090) | G | C: qidiruv + sindikatsiya |
| A07a | "IBKR'da har bir AI ko'rsatmasi mijoz tasdig'idan o'tadi" (umumiy da'vo, 2026-11 holati uchun) | ❌ False (eskirgan) | A07 ga zid: oktabrdan beri tasdiqsiz rejim ham bor. Iyun holati uchun to'g'ri (A06) | C (iyun), G (noyabr jadvali) | C |
| A08 | IBKR rasmiy "Available Countries and Territories" ro'yxatida O'zbekiston bor; xizmat qiluvchi entity — IBLLC-US | 🟡 Partial | [Country list](https://www.interactivebrokers.com/en/accounts/open-account-country-list.php), [Entity jadvali](https://guides.interactivebrokers.com/dam/Content/References/Country_IB_Entity.htm) — rasmiy sahifa, qidiruv natijasida | G | C: rasmiy sahifa snippeti |
| A09 | IBKR NAPP'ning mahalliy professional ishtirokchilar reyestrida yo'q | ❔ Unverified | — | G | — |
| A10 | Robinhood Agentic Trading 2026-05-27: MCP; alohida agent hisobi; dastlab aksiyalar | 🟡 Partial | [Robinhood newsroom](https://robinhood.com/newsroom/robinhood-is-now-open-to-agents), [support](https://robinhood.com/us/en/support/articles/robinhood-agents-overview/) | C | C: qidiruv; G: tasdiqladi |
| A11 | Schwab MCP pilot 2026-11-12: faqat Claude; thinkorswim orqali savdo; hamma savdo mijoz tasdig'i bilan; RIA'lar kirmaydi | 🟡 Partial | [RIABiz](https://riabiz.com/a/2026/11/13/schwab-surprises-analysts-with-extra-rapid-launch-of-own-mcp-servers-also-leaping-from-read-only-to-agentic-get-stuff-done-ai-it-leaves-rias-out-for-now-and-makes-anthropics-days-numbered-as-schwabs-exclusive-llm) — ikkilamchi, ochib o'qildi | C | C: ikkilamchi manba o'qildi |
| A12 | Webull MCP: order yaratish/o'zgartirish/bekor qilish; har bir order tasdiqlanadi; e'lon 2026-06-11 | ❔ Unverified | Faqat qidiruv xulosasi; birlamchi manba topilmadi | C, G | — |
| A13 | Coinbase for Agents (2026-06); Agent Controls 2026-11-11: max trade size, 24 soatlik limit, portfel auto-stop — server tomonida; product permissions "tez orada" | 🟡 Partial | [Coinbase blog](https://www.coinbase.com/blog/coinbase-for-agents), [PYMNTS](https://www.pymnts.com/cryptocurrency/2026/coinbase-gives-customers-more-control-over-agentic-trades/), [Bankless](https://www.bankless.com/read/news/coinbase-adds-server-side-limits-for-ai-trading-agents) | G | C: qidiruv |
| A13a | Coinbase auto-stop standart chegarasi | ⚖️ Disputed | Skrinshotda 10%, matnda 5% misol | C | — |
| A14 | Alpaca: ochiq kodli MCP server, standart rejim paper trading | 🟡 Partial | Faqat ikkilamchi manbalar | C | — |
| A14a | Alpaca MCP 2025-yil noyabrda chiqqan | ❔ Unverified | — | G | — |

## B. Tadqiqotlar va statistika

| ID | Da'vo | Status | Dalil | Topdi | Tekshirdi |
|---|---|---|---|---|---|
| B01 | **KTD-Fin** (arXiv 2605.28359, 2026-05-27): 10 ta LLM agent, CSI300, 2024–2026, faqat narx ma'lumoti, anonimlashtirilgan; 9/10 agentda selection alpha manfiy | ✅ Verified | [arXiv abs](https://arxiv.org/abs/2605.28359), [HTML](https://arxiv.org/html/2605.28359) — ochildi | G | C: abstract + Table 5 o'qildi |
| B01a | Claude Opus 4.7: selection alpha **+0.2%** (jamlangan, yillik emas); mualliflar bahosi — **"at par"**; portfel +51.8% = bozor +35.0 + uslub +16.6 + tanlov +0.2 | ✅ Verified | Table 5, §5.2 | G (raqam), C (talqin) | C |
| B01b | "Opus 4.7 musbat alpha ko'rsatgan" | ❌ False (talqin) | Mualliflar "at par" deydi, ya'ni nolga teng | G | C |
| B02 | Herculean agentic benchmark: agentlar trading/market insight'da yaxshiroq, hedging/auditing'da qiynaladi | ❔ Unverified | — | G | — |
| B03 | BoE + FCA so'rovi (2026-10-26): 80% agent ishlatadi, ~2% keng avtonomiya beradi | 🟡 Partial | [BoE report](https://www.bankofengland.co.uk/report/2026/artificial-intelligence-in-uk-financial-services-2026), [BERI](https://www.beri.net/article/bank-of-england-fca-ai-survey-2026-agents-80-percent-2-percent-autonomy-third-party-ai-oversight) | G | C: qidiruv |
| B03a | So'rov hajmi | ⚖️ Disputed | 196 yoki 105 respondent (manbalar farq qiladi) | C | — |
| B04 | Alpha Arena 1-mavsum (2025, $10k real pul, kripto): Qwen 3 Max g'olib (~+20–22%), ko'pchilik zarar ko'rgan | 🟡 Partial | [traderank.ai](https://www.traderank.ai/alpha-arena-leaderboard) — ikkilamchi; G: +20.3% (qayta hisob) | C | G: qayta hisob |
| B05 | Alpha Arena 1.5-mavsum: 32 natijadan 5 yoki 6 tasi musbat; portfel ~⅓ ga tushgan | ⚖️ Disputed | Manbalar soni ham, metodologiyasi ham farq qiladi | C | G: 5/32 |
| B06 | Alpha Arena 2-mavsum natijalari e'lon qilinmagan | 🟡 Partial | Ikkilamchi manbalar | C | — |
| B07 | ESMA 2018: chakana CFD hisoblarining 74–89% i zarar ko'radi | ❔ Unverified | C xotirasidan; G "tasdiqladi" (manbasiz) — qoida: modellar kelishuvi dalil emas (REVIEW RV-15) | C | — |
| B08 | Chague, De-Losso, Giovannetti (2019): 300+ kun day trading qilganlarning 97% i zarar ko'rgan | ❔ Unverified | xuddi shunday | C | — |
| B09 | Barber, Lee, Liu, Odean (2014): Tayvanda day treyderlarning <1% i xarajatlardan keyin barqaror foyda qiladi | ❔ Unverified | xuddi shunday | C | — |

## C. Xavfsizlik va regulyatorlar

| ID | Da'vo | Status | Dalil | Topdi | Tekshirdi |
|---|---|---|---|---|---|
| C01 | 2026-05: Grok + Bankrbot Morse kodli prompt injection; ~3 mlrd DRB token (~$150–200k, o'sha paytdagi narxda) | 🟡 Partial | [OECD.AI incident](https://oecd.ai/en/incidents/2026-05-04-4a73) — media asosidagi reyestr, OECD tergovi emas | C | G: aniqlik kiritdi |
| C02 | Token nomi/tavsifi orqali prompt injection hujumlari | 🟡 Partial | [TokenPost](https://www.tokenpost.com/news/technology/25397) | C | — |
| C03 | FINRA 2026 Oversight Report: "human in the loop"siz avtonom agentlar xavf sifatida; AI uchun alohida qoida yo'q | 🟡 Partial | [vdf.ai sharhi](https://vdf.ai/blog/finra-ai-guidance/) — ikkilamchi | C | G: tasdiqladi |
| C04 | SEC FY2026 exam priorities: firmalarning AI haqidagi da'volari va AI nazorati tekshiriladi | 🟡 Partial | ikkilamchi | C | G: tasdiqladi |
| C05 | Foster va Sherman 2026-06-23 SEC raisi Atkins'ga agentli trading bo'yicha xat yozgan; ochiq javob yo'q | 🟡 Partial | [PDF](https://foster.house.gov/sites/evo-subsites/foster-evo.house.gov/files/evo-media-document/foster_sherman-request-for-information-re-agentic-trading-6.23.2026.pdf) — qidiruvda topildi, ochilmadi | C | G: tasdiqladi |
| C06 | ESMA 2026-02-26 supervisory briefing: AI ishlatilganda ham MiFID II algo-trading qoidalari amal qiladi | 🟡 Partial | ikkilamchi | C | G: tasdiqladi |

## D. O'zimizning repolar (kod bilan tekshirilgan)

| ID | Da'vo | Status | Dalil | Izoh |
|---|---|---|---|---|
| D01 | MrCasino 4 yillik backtest **hujjati** (`DEMO_TRADING_PROJECTIONS.md`) win rate 56.3%, PF 0.89, o'rtacha yutuq +$295, o'rtacha zarar −$428 deydi | 🧮 Repo-verified (faqat hujjat-ichki moslik) | backtest takrorlanmagan; hujjat ichida ziddiyat: "risk 1%/savdo" ↔ "avg loss 4.3% balans" (REVIEW RV-14) | `repos/Trading/DEMO_TRADING_PROJECTIONS.md:16-19` | PF qayta hisoblandi: 166.1 / 187.0 = 0.888 — faylga mos |
| D02 | MrCasino EV ≈ **−$21 / savdo** (0.563×295 − 0.437×428) | 🧮 Repo-verified | D01 dan hisob | Umumiy statistikadan hisoblangan, savdo darajasidagi ma'lumotdan emas |
| D03 | MrCasino'da walk-forward/out-of-sample faqat reja; `scripts/results/` da OOS natija yo'q | 🧮 Repo-verified | `repos/Trading/scripts/generate_report.py:269` ("Keyingi yaxshilanishlar") | `grep` bo'yicha |
| D04 | trading-lab — real pulsiz, komissiyadan keyingi natijani qog'ozda o'lchaydi | 🧮 Repo-verified | `repos/trading-lab/README.md:3,15` | Kod sifati tekshirilmagan |
| D05 | VektoriX'da risk holati va kill switch nazarda tutilgan; ADR'lar bor | 🟡 Partial | `repos/VektoriX/.gitignore:23-24`, `docs/adr/ADR-001…` | Faqat `.gitignore` yozuvlari va ADR fayllari bor. Implementatsiya tekshirilmagan |

## E. "Takrorlanmas Robotlar" kanali (batafsil: `research/tg-takrorlanmas-robotlar/REPORT.md`)

| ID | Da'vo | Status | Dalil | Izoh |
|---|---|---|---|---|
| E01 | Kanal keltirgan 31 ta mql5 signaldan 28 tasining sahifasi mavjud emas ("trading signal not found") | ✅ Verified | `research/tg-takrorlanmas-robotlar/evidence/mql5_signal_titles_2026-11-15.tsv` | olib tashlanish sababi — UNKNOWN; "survivorship" — INFERENCE |
| E02 | Mavjud 3 signal: SEA balans DD 3.52% / equity DD 53.87%; Luna AI Pro balans 87.01% / equity 30.11%; Bitcoin Scalp Pro balans 71.38% / equity 14.02% | ✅ Verified | `analysis/verification.md` (mql5 sahifalari, 2026-11-14) | REVIEW RV-02 bo'yicha ikkala DD turi ko'rsatildi (oldin tanlab keltirilgan edi) |
| E03 | Kanaldagi 28 ta myfxbook track record | ❔ Unverified (BLOCKED) | WebFetch 403, brauzerda Cloudflare tekshiruvi | aylanib o'tilmadi |
| E04 | Kanal pullik mql5 Market EA'larini tekin/crack holda tarqatadi | ❔ INSUFFICIENT EVIDENCE | 142 Market havola + ~200 "fix/unlock" fayl nomi — faqat nom va havola; fayl o'zgartirilgani/litsenziyasizligi tekshirilmagan | v2 (2026-11-15) da 🟡 dan pasaytirildi |
| E04a | Postlarda "robotlarni buzish/crack qilib berish" xizmati **e'lon qilingan** | ✅ Verified (matn) | #406, #1439, #5634 — `REPORT.md` §2 iqtiboslari | xizmat bajarilgani — UNKNOWN |
| E04b | Arxivlarda 21 noyob nomli DLL, 3 EXE, 2 LNK **mavjud** | ✅ Verified (ro'yxat) | `7z l` → `archive_listing.tsv` | zararliligi — UNKNOWN |
| E05 | "$100 → $42 000", "oylik 50–90%", "93% guaranteed" va h.k. | ❔ Unverified | dalil keltirilmagan | — |

---

## Tuzatishlar jurnali (kim, nimada xato qilgan)

> ID'lar E-bo'limi da'volari bilan to'qnashmasligi uchun jurnal yozuvlari `X-` prefiksi bilan o'qiladi (X-E01 … X-E08; REVIEW RV-29). REVIEW (2026-11-15) natijasidagi barcha tuzatishlar: `research/REVIEW.md` → `research/REVIEW_FIXES.md`.

| # | Xato | Kim | Qanday topildi |
|---|---|---|---|
| E01 | TezTradeRobot'dagi `7123456789:AAHxxxx…` namuna qiymatini haqiqiy token deb aytdim | C | Kontekst bilan qidiruv (`x` lar, namunaviy MT4 qiymatlari) |
| E02 | Kalit regex'i raqamli kalitlarni (`MT5_*`) o'tkazib yuborgan — MT5 parollari dastlab ko'rinmagan | C | Commit qilishdan oldin diff'ni ko'rib chiqishda |
| E03 | `tar` Windows yo'lida `C:` ni xost deb tushunib arxivni ochmagan → soxta "toza" natija | C | Ochilgan fayllar sonini tekshirish (`--force-local`) |
| E04 | "IBKR'da har bir order tasdiqlanadi" — oktabrdan beri eskirgan | C | G keltirgan A07 |
| E05 | "IBKR rasmiy ro'yxatini topa olmadim" — ro'yxat bor ekan | C | G e'tirozi → rasmiy sahifa qidiruvi |
| E06 | "Opus 4.7 musbat alpha" — mualliflar "at par" deydi | G | C maqola jadvalini o'qidi |
| E08 | "Kanal pullik robotlarning buzilgan nusxalarini tarqatadi" — fakt sifatida yozilgan (REPORT v1) | C | Foydalanuvchi e'tirozi → v2 da FACT/UNKNOWN ajratildi |
| E07 | Noyabr jadvalida IBKR uchun yana "har bir ko'rsatma tasdiqlanadi" deb yozilgan (o'zi keltirgan A07 ga zid) | G | C |

## Ochiq savollar

- A05a / A05b — NinjaTrader MCP: Live ishlaydimi, foydalanuvchi tasdig'i majburiymi?
- A07 — IBKR Autonomous Trading O'zbekiston rezidentlariga (IBLLC-US) ochiqmi?
- A09 — IBKR'ning O'zbekistondagi huquqiy maqomi (NAPP reyestri).
- A12 — Webull MCP'ning birlamchi manbasi.
- B05 — Alpha Arena 1.5-mavsum yakuniy natijalari.

## Yangilash tartibi

1. Yangi da'vo → yangi qator, status `❔ Unverified`.
2. Birlamchi manba **ochib o'qilsa** → `✅`. Faqat qidiruvda ko'rinsa → `🟡`.
3. Da'vo kod yoki ma'lumot bilan tekshirilsa → `🧮`.
4. Status o'zgarsa, eski qatorni o'chirmaslik kerak: yonidan `a/b` qator qo'shiladi yoki **Tuzatishlar jurnali**ga yoziladi.

## F. Ma'lumot manbalari (D-019)

| ID | Da'vo | Status | Dalil | Topdi | Tekshirdi |
|---|---|---|---|---|---|
| F01 | ChatGPT: Exness tick arxivi 2015-yildan | ❌ False | mirror: Standard XAUUSD/EURUSD 2015-01 = 404, 2016-01 = 200; Raw_Spread 2020-01 dan (`research/data-sources/probe_*.txt`) | G | C |
| F02 | Exness 2016 fayllari millisekund tick | ❌ False | 3/3 fayl 2016-01: 100% timestamp `.000Z` (soniya aniqligi) — `PILOT_QUALITY_REPORT.md` Q-01 | G | C |
| F03 | Dukascopy bepul datafeed ishlaydi | ⚠️ Not working (2026-11-15) | HTTP 429 → 503 → ulanish yo'q; sababi UNKNOWN | C | C |
| F04 | ticks.ex2archive.com — Exness'ning rasmiy servisi | ❔ Unverified | rasmiy sahifa statik HTML'da havola bermaydi; brauzerda ochilmadi | G | C |
| F05 | Exness to'liq dataset (390 oy) ZIP→Parquet'da buzilmagan | ✅ Verified (2026-11-15) | `INTEGRITY_AUDIT.json`: 731,320,421 = 731,320,421 qator, SHA/seq/overlap/roundtrip 0 nomuvofiq; idempotentlik 390/390 | G | A |
| F06 | Exness dataset haqiqiy bozor narxini aks ettiradi | ❔ Unverified | mustaqil manba bilan taqqoslanmagan (D-021) | G | C |
| F07 | HistData vaqti 'EST, DST'siz' (sayt FAQ) | ❌ False (o'lchov) | Exness (UTC, NFP bilan tasdiqlangan) ga nisbatan qishda −5 soat, yozda −4 soat; o'tish mart oxirgi yakshanbasi — `CROSS_SOURCE_COMPARISON.md` | G | A |
| F08 | Exness narxlari mustaqil manbaga mos | ⚠️ Partially verified | 15/390 instrument-oy, mid farq med ≤0.15 pip (FX); HistData asl manbasi UNKNOWN | G | B |
| F09 | Exness 2016-01, 2016-06, 2021-03 uzilishlari bozor yopilishi edi | ❌ False | shu vaqtlarda HistData'da 135k–470k tick | C | A |
| F07a | F07 aniqlashtirish: HistData soati | ✅ Verified (o'lchov, 390 oy) | 2016–2018 AQSh DST sanalarida, 2019+ Yevropa DST sanalarida UTC−5/−4 orasida suriladi — `CROSS_SOURCE_COMPARISON.md` §3 | G | A |
| F08a | F08 yangilanishi: Exness narxlari mustaqil manbaga mos | ✅ Verified (390/390 instrument-oy) | FX mid farq med 0.05–0.25 pip, korr. 0.920–0.996; oltin korr. 0.878–0.998; HistData asl manbasi UNKNOWN, shuning uchun "bozor haqiqati" emas | G | A |
| F10 | Exness'dagi tushuntirilmagan teshiklar arxiv bo'shlig'i | ⚠️ 150/181 Verified, 31 Unknown | 150 tasida HistData'da tick bor; 31 tasida ikkala manba jim | C | A |
| F11 | Exness timestamp'lari hamma davrda aniq UTC | ❌ Partially false (INFERENCE) | 2017-04/05, 2018-10, 2019-04, 2021-04…06, 2021-08 da 1–7 s siljish; 8 yangilik chiqishi bilan tekshirildi — §2.1–§2.2 | C | B |
| F12 | Dataset yorlig'i `cross_checked` | ✅ Qaror (D-031) | butunlik (D-024) + 390/390 narx mosligi (D-030); rasmiylik va shartlar UNKNOWN | G | A |
| F11a | F11 aniqlashtirish: siljish hamma instrumentda bir xil | ❌ Partially false | 2019-03/04 faqat EURUSD; 2021-07 da GBPUSD = 0; boshqa davrlarda uchala instrumentda bir xil. `CLOCK_DRIFT` 34 instrument-oy (D-032) | C | A |
| F11b | Belgilangan davrlardan tashqarida soat siljishi yo'q | ✅ Verified (1 s aniqlikda, haftalik) | 390/390 instrument-oy skanlandi; `CLOCK_DRIFT` 37 instrument-oy; 1 s dan kichik siljish o'lchanmagan (D-033) | C | A |
| F13 | Soat siljishi barlarni sezilarli o'zgartirmaydi | ⚠️ Partially true (o'lchov) | FX: Close ≥1 pip 1.6–4.1% bar, High/Low ≥1 pip 0.15–0.44%; oltin Close 2–10%; yangilik bar chegarasida bo'lsa 22 pip / 5.5 USD gacha — `CLOCK_DRIFT_BAR_IMPACT.md` (D-034) | C | A |
| F14 | Nautilus ichki bar agregatori MT5 qoidasi bilan bir xil bar beradi | ❌ False (o'lchov, Nautilus 1.231) | chegaradagi tick yopilayotgan barga tushadi; 8 sozlamaning hech biri etalonni bermaydi; daraja B da 73–86% barda Close farq qiladi — `CROSS_ENGINE_TEST_PLAN.md` N9–N13 (D-035) | C | A |
| F15 | MT5 tester custom symbol tick'larini aynan yetkazadi va Nautilus bilan bir xil bajaradi | ✅ Verified (16 sintetik fixture, build 6320) | 116 tekshiruv: 114 MATCH, 2 CONVENTION (test oxirida yopish), 0 DATA, 0 UNEXPLAINED — `GATE2_REPORT.md` (D-040). Haqiqiy oyda tekshirilmagan | C | A |
| F15a | F15 yangilanishi: haqiqiy ma'lumotda ham MT5 tester tick'larni aynan yetkazadi | ✅ Verified (3 instrument-oy, 4.15 mln tick) | SHA-256 mos; barlar mos; bitim vaqti/narxi mos; 1 CONVENTION (TP ustidan sakrash) — `GATE2_REAL_DATA.md` (D-041). PnL/margin tekshirilmagan | C | A |
| F15b | F15 yangilanishi: uchala instrumentda, M1/H4/D1 (UTC va Nyu-York 17:00) barlarda paritet | ✅ Verified (4 instrument-oy + 2 NY varianti, 22 fixture; 264 tekshiruv) | 256 MATCH, 8 CONVENTION, 0 DATA, 0 UNEXPLAINED — `GATE2_REPORT.md` (D-042). Xarajat/PnL tekshirilmagan | C | A |
| F16 | Gate 2 yopildi | ✅ Qaror (D-043), cheklangan doira | ma'lumot/tick replay, M1/H4/D1 barlar, asosiy ijro; xarajat va PnL pariteti tasdiqlanmagan; 4/390 instrument-oy replay bilan tekshirilgan | G | A |
| F17 | Dataset Exness Standard hisob kotirovkasi | ❌ Ehtimol noto'g'ri (INFERENCE) | Standard = `m` qo'shimchali (Exness jadvali); mirror'da `EURUSDm` alohida; dataset qo'shimchasiz = Pro — `EXNESS_BROKER_SPEC.md` §3 (D-044) | C | A |
| F18 | Dataset sessiya vaqtlari Exness e'lon qilgan jadvalga mos | ✅ Verified (2026-01, 2026-07; uch instrument) | forex 20:59/21:05 va 21:59/22:05; oltin tanaffusi soniyagacha mos — `EXNESS_BROKER_SPEC.md` §7 | C | A |
