# 08 — Decision Log

**Loyiha:** VektoriX  ·  **Hujjat holati:** Skelet (to'ldirilmagan)

> Bu hujjat hali to'ldirilmagan. Quyidagi bo'limlar — uni qanday to'ldirish bo'yicha yo'riqnoma.

---

## 🎯 Maqsad

Vaqt davomida qabul qilingan **muhim qarorlar**ni va ularning sabablarini qayd etadi (ADR-lite — Architecture Decision Record'ning yengil shakli). Maqsad: kelajakda "nega aynan shunday qaror qildik?" degan savolga aniq javob bo'lishi.

## ✍️ To'ldirish qoidalari

- Har yozuv uchun: **sana, qaror, kontekst/sabab, ko'rib chiqilgan muqobillar, holat**.
- Holat: taklif qilingan / qabul qilingan / bekor qilingan / o'zgartirilgan.
- Faqat muhim va qaytarish qiyin qarorlar yozilsin.
- Qaror o'zgarganda eski yozuv **o'chirilmaydi** — yangi yozuv qo'shilib, eskisi "o'zgartirilgan" deb belgilanadi (tarix saqlanadi).
- Yozuvlar xronologik (eng yangisi tepada yoki pastda — bitta tartib tanlanadi).

## ❓ Keyingi savollar

- Hozircha qayd etilishi kerak bo'lgan qaror bormi?
- Qaror yozuvi uchun qaysi shablon (format) qabul qilinadi?
- Qaror "muhim" deb hisoblanishi uchun mezon nima?
- Yozuvlarni kim va qachon kiritadi?

---

## 📋 Qarorlar ro'yxati

### DL-020 — Tracking tooling: Linear (execution) + Notion (knowledge); GitHub Issues YO'Q
- **Sana:** 2026-06-21
- **Qaror:** Execution/task tracking = **Linear** (epic/task, dependency, progress, DoD). Knowledge (ADR/Architecture/Specs/Research) = **Notion**. **GitHub Issues ishlatilmaydi** — Linear bilan parallel tracker yurmaydi.
- **Sabab:** Ikki parallel tracker = ma'lumot bo'linishi va sinxronizatsiya yuki. Linear = execution, Notion = knowledge — aniq ajratish.
- **Holat:** ✅ Qabul qilingan
- **Keyingi:** Implementation Plan (15) → P0 discovery → Linear board (MCP orqali).

### DL-019 — MVP = "First Strategy To Live" (Python / Telegram / Demo-only)
- **Sana:** 2026-06-20
- **Qaror:** Birinchi MVP = founder bitta strategiyani bitta Account'da idea→backtest→paper→live to'liq lifecycle bo'ylab o'tkazadi. Qotirilgan PRD qarorlari:
  - **Strategiya ifodasi = Python kod** (`on_bar`/`on_tick`); DSL/visual builder/no-code = NON-scope
  - **Monitoring surface = Telegram Bot**; web dashboard = NON-scope
  - **Live = MT5 demo only**; real-money trading = POST-MVP
  - NON-scope: multi-strategy parallel, multi-broker, AI layer, copy trading, Portfolio
- **Sabab:** Eng yupqa to'liq vertikal slice R-006 (founder live'ga yetishi) va A-006 (yagona domen modeli)ni isbotlaydi. Python/Telegram/demo'ni PRD'da qotirib qo'yish — MVP scope'ning sekin kengayishini oldini oladi.
- **Ko'rib chiqilgan muqobillar:** Backtest+paper only (R-006 kechiktiriladi); execution spine first (DL-008 bilan keskinlashadi); config/DSL strategiya (scope creep).
- **Holat:** ✅ Qabul qilingan
- **Ochiq:** RunResult PASS/FAIL policy (aniq sonlar — keyin); backtest data source (arxitektura).

### DL-018 — BacktestResult = RunResult Value Object (Strategy Instance ichida)
- **Sana:** 2026-06-20
- **Qaror:** Backtest/paper natijasi = **RunResult**, immutable Value Object, `mode = BACKTEST | PAPER`. Strategy Instance o'z RunResult tarixini egallaydi. Lifecycle gate'lar (I-002/I-003) tegishli mode'dagi o'tgan RunResult'ni talab qiladi (I-016). Og'ir per-trade detal = tashqi read-projection (aggregat ichida emas).
- **Sabab:** Immutable va backtest/paper bilan simmetrik → umumiy RunResult takrorni oldini oladi. VO-in-aggregate DDD-toza, aggregatni kichik saqlaydi. DL-008 (paper majburiy) ni I-016 orqali ma'lumot bilan ta'minlaydi.
- **Ko'rib chiqilgan muqobillar:** Alohida BacktestResult+PaperResult VO (takror); alohida Entity/Aggregate (lifecycle gate tashqi aggregatga bog'lanadi — murakkabroq).
- **Holat:** ✅ Qabul qilingan — Domain Model tactical qatlam yakunlandi.

### DL-017 — Account = Broker Account (Tenant → Accounts[])
- **Sana:** 2026-06-20
- **Qaror:** Account = **Broker Account** (aniq bir broker/exchange account, masalan MT5 #123456). "Tenant capital container" emas. Tenant (DL-003) N ta Account'ni egallaydi; har Account aniq bitta Provider/Adapter'ga bog'langan (Provider binding).
- **Sabab:** Provider, Adapter, Execution, Reconciliation, ConnectionState, Margin — hammasi aniq bir broker-account atrofida aylanadi (forensic dalil E-002…E-008). DDD-toza. Vision'dagi "turli brokerlar" = Tenant ostidagi turli Account'lar, N↔N murakkabligisiz. Invariantlar: I-014 (strategiya faqat o'z tenant Account'iga ref), I-015 (har Account 1 Provider).
- **Ko'rib chiqilgan muqobillar:** Account = Tenant capital container (portfolio-management modeli — broker-specific reconciliation/connection bilan to'qnashadi).
- **Holat:** ✅ Qabul qilingan
- **Keyingi:** BacktestResult joylashuvi → Domain Model freeze.

### DL-016 — N Strategy Instance → 1 Account; exposure Account darajasida koordinatsiya
- **Sana:** 2026-06-20
- **Qaror:** Strategy Instance ↔ Account cardinality = **N→1**. Har Strategy Instance bitta Account'da ishlaydi; bitta Account ko'p Strategy Instance'ni hostlaydi. Oqibat: `total_exposure_cap` **per-Account** (bitta strategiya emas) — Account o'z strategiyalari bo'ylab exposure'ni atomik koordinatsiya qiladi (I-012, I-013).
- **Sabab:** Vision'ga mos (bitta account'da 5-10 strategiya parallel). Routing sodda. Audit #6 (batched stale-snapshot race) — exposure atomik koordinatsiya qilinmasa nima bo'lishini ko'rsatadi.
- **Ko'rib chiqilgan muqobillar:** 1→1 (Vision'ni qo'llamaydi), N↔N (dalil yo'q, eng murakkab, copy trading — DEFER).
- **Holat:** ✅ Qabul qilingan
- **Keyingi:** O-1 (Account = broker-account yoki tenant?).

### DL-015 — Account = ikkinchi Aggregate Root; ConnectionState Account ichida
- **Sana:** 2026-06-20
- **Qaror:** Forensic audit dalili (E-001…E-012, [DOMAIN_DISCOVERY_EVIDENCE.md]) asosida domen aggregatlari:
  - **Account = ikkinchi Aggregate Root** (kapital/margin/exposure/reconciliation/ConnectionState) — D-1
  - **Position = projection/entity** Account ichida, Aggregate emas (authoritative = broker) — D-2
  - **Risk Policy = Domain Service** (stateless) + Risk Parameters **Value Object** — D-3
  - **Performance/WR = Strategy Instance ichida** (global emas) — D-6
  - **Source of Truth:** broker authoritative + **ConnectionState Account ichida** ("flat" ≠ "unreachable") — D-5
  - **Domain Events kerak** (ulanishi shart) — D-4
- **Sabab:** Legacy audit real dalil berdi: Position'ni authoritative deb hisoblash phantom closure'ga (CRITICAL bug) olib keldi; RiskPolicy.evaluate stateless; rolling-WR global bo'lgani multi-strategy uchun noto'g'ri; "broker flat" va "broker jim" ajratilmagani state corruption keltirdi.
- **Ko'rib chiqilgan muqobillar:** Position alohida Aggregate; Risk Policy Aggregate; Connection-state alohida Session aggregat (O-4 — DEFER, dalil yo'q); Portfolio aggregat (D-7 — DEFER).
- **Holat:** ✅ Qabul qilingan
- **Keyingi:** O-2 (Strategy Instance ↔ Account cardinality).

### DL-014 — Strategy Instance birinchi Aggregate Root
- **Sana:** 2026-06-20
- **Qaror:** Strategy Instance — VektoriX domenining birinchi Aggregate Root. 11 holat, DL-008 ni arxitektura darajasida majburlaydi, butun lifecycle davomida identitetini saqlaydi. Account — ikkinchi Aggregate Root (kapital va risk konteksti).
- **Sabab:** SLCR (north-star metrika) Strategy Instance ni o'lchaydi. A-006 Strategy Instance orqali sinovdan o'tadi. DL-008 (Paper majburiy) faqat state machine orqali arxitektura darajasida majburlanishi mumkin.
- **Ko'rib chiqilgan muqobillar:** Account birinchi Aggregate (DL-006 asosida), Order/Position birinchi Aggregate.
- **Muhim cheklov:** Strategy Instance "qanday" emas, "qaysi holat" ni biladi. BacktestEngine, PaperEngine, LiveEngine logikasi tashqarida.
- **Holat:** ✅ Qabul qilingan

### DL-013 — Documentation Freeze v1
- **Sana:** 2026-06-20
- **Qaror:** 01–07 hujjatlar yakunlanmaguncha arxitektura, DB schema, service diagram, framework tanlovi yoki kod yozilmaydi.
- **Sabab:** A-006 (Trading OS gipotezasi — yagona domen modeli ishlayaptimi?) hali isbotlanmagan. Avval domenni muzlatish, keyin texnologiyani tanlash. Taxmin asosida yozilgan arxitektura — isrof.
- **Ko'rib chiqilgan muqobillar:** Hujjatlashtirishni arxitektura bilan parallel olib borish.
- **Holat:** ✅ Qabul qilingan

### DL-012 — Observability by Default (PP-007)
- **Sana:** 2026-06-20
- **Qaror:** Har signal, order, risk qarori va provider xatosi audit trail'da bo'lishi kerak. Log, metric, trace — feature emas, infratuzilma standarti. Har yangi komponent yozilganda logging birinchi, keyinroq emas.
- **Sabab:** Trading tizimda "nega bu trade yuborildi?" savoliga doim javob topilishi shart. Ko'rinmaslik = kapital xavfi.
- **Ko'rib chiqilgan muqobillar:** Logging'ni keyinroq qo'shish (tech debt sifatida).
- **Holat:** ✅ Qabul qilingan

### DL-011 — Human Override majburiy (PP-006)
- **Sana:** 2026-06-20
- **Qaror:** Tizim avtomatik ishlasa ham oxirgi nazorat odamda. AI yoki strategiya foydalanuvchini bloklay olmaydi. Foydalanuvchi istalgan vaqtda strategiyani to'xtatishi, pozitsiyani yopishi, tizimni override qilishi mumkin.
- **Sabab:** Automation xato qilishi mumkin. Kapital foydalanuvchining — nazorat ham uniki.
- **Ko'rib chiqilgan muqobillar:** Fully autonomous mode (human override yo'q).
- **Holat:** ✅ Qabul qilingan

### DL-010 — Core domen = Trading Lifecycle (broker/exchange-agnostic)
- **Sana:** 2026-06-20
- **Qaror:** VektoriX ning asosiy boshqaruv obyekti strategiya, account yoki broker emas — **butun Trading Lifecycle**. Market Data → Strategy → Backtest → Paper Trading → Risk → Execution → Monitoring → Analytics → P&L. Providerlar (Binance, MT5 va boshqalar) bu lifecycle'ga adapter sifatida ulanadi — platformaning identiteti emas.
- **Sabab:** Biror komponentga (broker, exchange, asset class) bog'liq identitet arxitekturani ifloslaydi va "Crypto platform" yoki "MT5 platform" ga aylanib qoladi. Lifecycle ni boshqarish — bu Trading OS metaforidir: hech bir komponent ustun emas, hammasi yagona qatlam.
- **Ko'rib chiqilgan muqobillar:** Strategy Manager (faqat strategiya), Account Manager (faqat account), birinchi provider ga chuqur integratsiya.
- **Holat:** ✅ Qabul qilingan

### DL-009 — Muammo = infratuzilma "time tax", fragmentatsiya emas
- **Sana:** 2026-06-20
- **Qaror:** VektoriX ning hal qiladigan asosiy muammosi "fragmentatsiya" emas — balki **g'oyadan production trading tizimigacha bo'lgan yo'lning murakkabligi**. Fragmentatsiya sababdir, og'riq esa infratuzilmaga sarflanadigan vaqt va diqqatdir (aka "infratuzilma time tax").
- **Sabab:** Discovery sessiyasida aniq bo'ldi: trader eng ko'p vaqt va energiyasini strategiya o'rniga infra qurish va support ga sarflaydi.
- **Ko'rib chiqilgan muqobillar:** Muammoni "fragmentatsiya" deb ifodalash (ko'proq texnik, kamroq ta'sirli).
- **Holat:** ✅ Qabul qilingan

### DL-001 — Documentation Foundation birinchi
- **Sana:** 2026-06-20
- **Qaror:** Loyiha boshlashda kod/arxitektura/DB yozilmaydi — avval hujjatlashtirish.
- **Sabab:** Noto'g'ri taxminlar asosida yozilgan kod — isrof. Hujjatlashtirish bilim bazasini shakllantiradi.
- **Ko'rib chiqilgan muqobillar:** Avval MVP kod yozish, keyin hujjatlashtirish.
- **Holat:** ✅ Qabul qilingan

### DL-008 — Paper Trading majburiy bosqich
- **Sana:** 2026-06-20
- **Qaror:** Har qanday yangi strategiya pipeline'dan o'tishi shart: Research → Backtest → Paper Trading → Live Trading. To'g'ridan-to'g'ri live trading yo'q.
- **Sabab:** Real pul bilan sinovdan o'tmagan strategiya — to'g'ridan-to'g'ri kapital yo'qotish xavfi.
- **Ko'rib chiqilgan muqobillar:** Backtest yetarli deb hisoblash, paper trading o'tkazib yuborish.
- **Holat:** ✅ Qabul qilingan

### DL-007 — Strategy Engine va Execution Engine qat'iy ajratiladi
- **Sana:** 2026-06-20
- **Qaror:** Strategiya qatlami va order yuborish qatlami qat'iy ajratiladi. Strategiya faqat BUY/SELL signal qaytaradi. Execution Layer orderni yuboradi.
- **Sabab:** Bir xil strategiya backtest, paper trading va live tradingda ishlashi kerak. Ajratmaslik — strategiyalar MT5/Binance API'ga yopishib qoladi, ko'chirib bo'lmaydi.
- **Ko'rib chiqilgan muqobillar:** Strategiya ichida to'g'ridan-to'g'ri API chaqirish.
- **Holat:** ✅ Qabul qilingan

### DL-006 — Capital Preservation First
- **Sana:** 2026-06-20
- **Qaror:** VektoriX ning birinchi vazifasi foyda qilish emas, kapitalni saqlash. Har qanday signal Risk Engine orqali o'tadi. Signal hech qachon Risk Engine'ni bypass qila olmaydi.
- **Sabab:** Ko'p trading tizimlari signalga fokus qiladi. Uzoq muddatli muvaffaqiyat risk managementga bog'liq.
- **Ko'rib chiqilgan muqobillar:** Signal Engine birinchi, risk keyinroq.
- **Holat:** ✅ Qabul qilingan

### DL-005 — AI optional layer (trading-first)
- **Sana:** 2026-06-20
- **Qaror:** VektoriX Trading-first platforma. AI — majburiy emas, optional intelligence layer.
- **Sabab:** Platform AI-dependent bo'lsa, AI komponenti ishlamasa butun tizim to'xtaydi. Core qiymat: market data, strategiya, risk, execution.
- **Ko'rib chiqilgan muqobillar:** AI-first yondashuv (har qadam AI orqali).
- **Holat:** ✅ Qabul qilingan

### DL-004 — Provider/Adapter pattern (initial providers, not permanent)
- **Sana:** 2026-06-20
- **Qaror:** Broker/exchange-agnostic arxitektura. Initial providers: Market data = Binance, Execution = MT5. Adapter pattern orqali kengayadi.
- **Kelajak providers (rejalashtirilgan):** Bybit, Interactive Brokers, Alpaca, Oanda, Tradovate va boshqalar.
- **Sabab:** Bitta providerga bog'liq bo'lish — risk. "Initial" = MVP tanlovi, "doim shunday" emas.
- **Ko'rib chiqilgan muqobillar:** Bitta exchange/broker bilan mahkam integratsiya.
- **Holat:** ✅ Qabul qilingan

### DL-003 — Multi-tenant SaaS arxitekturasi boshidan
- **Sana:** 2026-06-20
- **Qaror:** MVP 1 foydalanuvchi bo'lsa ham, arxitektura boshidan multi-tenant SaaS sifatida loyihalanadi.
- **Sabab:** Keyinchalik refactor qilish — qimmat. Ko'p user, ko'p broker account, ko'p org kelajakda kerak.
- **Ko'rib chiqilgan muqobillar:** Avval single-user, keyin multi-tenant.
- **Holat:** ✅ Qabul qilingan

### DL-002 — Discovery session orqali bilim yig'ish
- **Sana:** 2026-06-20
- **Qaror:** PROJECT_OVERVIEW va VISION'ni to'ldirishdan oldin ketma-ket savol-javob sessiyasi o'tkaziladi.
- **Sabab:** Taxmin qilmaslik — faqat tasdiqlangan ma'lumot hujjatga kiradi.
- **Ko'rib chiqilgan muqobillar:** To'g'ridan-to'g'ri hujjat to'ldirish.
- **Holat:** ✅ Qabul qilingan — session davom etmoqda

---
*Oxirgi yangilanish: 2026-06-20*
