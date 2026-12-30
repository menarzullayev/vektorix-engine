# VEK-1 — MT5 API Capability Audit

**Loyiha:** VektoriX · **Phase:** P0 — Environment & Contracts Discovery · **Linear:** [VEK-1](https://linear.app/narzullayevme/issue/VEK-1) · **Status:** DRAFT v1 (2026-06-21)
**Metod:** Ikki manba konvergensiyasi — (A) legacy-trade'ning **real ishlaydigan** MT5 integratsiyasi (`mt5_broker.py` va h.k., empirik dalil) + (B) MetaTrader5 Python paketi rasmiy hujjatlari.
**Cheklov:** Kod yo'q. Bu — fakt yig'ish. Live MT5 terminal'da tasdiqlash kerak bo'lgan bandlar 🔴 NEEDS-LIVE belgilangan.

> Bu E4 va ADR-007'ning eng katta noma'lumi — "MT5 ↔ Broker Truth Boundary". Asosiy savol: **MT5 idempotent order qo'llab-quvvatlaydimi?**

---

## Yakuniy verdikt

> **MT5'da NATIVE idempotency / client-order-id YO'Q** (HIGH confidence, ikkala manba tasdiqladi). → **ADR-007 va E4'ning "double-execution residual irreducible" modeli TO'G'RI.** Idempotency app-side bo'lishi shart (check-before-submit + UNKNOWN-blocks-resubmit + post-reconcile dedup).
>
> Lekin audit **5 ta arxitektura-refinement** ham topdi (pastda) — ulardan ikkitasi (F-B, F-C) ADR-007/E4'ni aniqlashtiradi.

---

## VEK-1 savollariga javob

| # | Savol | Javob | Confidence |
|---|-------|-------|------------|
| a | Native idempotency / client-order-id? | **YO'Q.** `request_id` = terminal-assigned (dedup emas); `external_id` = broker-assigned. Faqat `magic`(ulong) + `comment`(str) caller-controllable, lekin server **dedup qilmaydi** | 🟢 HIGH |
| b | order_send timeout/disconnect'da? | **Ikki holat:** (1) `None` qaytaradi → IPC/library fail → so'rov serverga **deyarli yetmagan**; (2) `MqlTradeResult` + retcode `TIMEOUT(10012)`/`CONNECTION(10031)` → serverga **yetdi**, javob yo'qoldi → **TRUE UNKNOWN** | 🟢 HIGH |
| c | UNKNOWN'ni comment/magic bilan topish? | **HA**, agar har so'rov tag qilinsa. magic+comment order/deal/position'ga persist bo'ladi va `positions_get`/`orders_get`/`history_*_get`'da qaytadi. Caveat: comment truncate bo'lishi mumkin; magic EA bo'ylab umumiy | 🟡 MEDIUM |
| d | Partial fill? | **HA** — `TRADE_RETCODE_DONE_PARTIAL(10010)`; `result.volume` = tasdiqlangan fill. IOC partial mumkin, FOK yo'q, RETURN qoldiqni live order qiladi | 🟢 HIGH |
| e | positions_get None vs []? | **HA, hujjatlangan kontrakt:** `None` = error, `()` = flat. Legacy ikkalasini collapse qildi (phantom-closure ildizi) | 🟢 HIGH |
| f | Settling cursor / "history current" watermark? | **YO'Q** — explicit cursor/sequence yo'q. "Deals late" = ko'pincha **timezone/time-window artefakti** (history server-time'da), real settlement lag emas | 🟡 MEDIUM |
| g | Ticket identity barqarorligi? | **Barqaror** — 4 ta server-assigned id: ORDER · DEAL · POSITION_ID (=ochgan order ticket, position umri bo'yi **o'zgarmas**) · (hedging per-position). Linkage durable: `result.order`/`result.deal`, `deal.position_id`, `history_*_get(position=...)` | 🟢 HIGH |

---

## MT5 capability matrix (asosiy)

| Feature | Qo'llab? | Eslatma |
|---------|----------|---------|
| `order_send` | ✅ (faqat **SYNC**, async YO'Q) | None=IPC fail; retcode success/reject |
| `order_check` / `order_calc_margin` | ✅ | Order'ni **joylashtirmasdan** validatsiya/margin — pre-submit |
| `positions_get` / `orders_get` | ✅ | None=error, ()=flat; filter: symbol/ticket/group |
| `history_deals_get` / `history_orders_get` | ✅ | `(ticket=)` / `(position=)` / `(date_from,date_to)` — **server time** |
| `symbol_info().filling_modes` | ✅ | Broker ruxsat bergan filling rejimlari bitmask |
| `last_error()` / `terminal_info().connected` | ✅ | IPC fail vs trade retcode farqlanadi |
| Filling: FOK / IOC / RETURN | ✅ | IOC partial mumkin |
| `TRADE_RETCODE_*` | ✅ | DONE(10009) · DONE_PARTIAL(10010) · PLACED(10008) · REQUOTE(10004) · TIMEOUT(10012) · CONNECTION(10031) |
| Native idempotency / client-order-id | ❌ | **Yo'q** — magic+comment app-side |
| async order_send | ❌ | Yo'q — concurrency caller tomonidan |

---

## 🔑 Arxitektura-refinement topilmalari (P0-8 consolidation uchun)

### F-A — UNKNOWN ikki flavor (EX4-3 aniqlash)
order_send `None` (serverga yetmagan, **past** duplicate riski) vs `TIMEOUT/CONNECTION` retcode (yetdi, javob yo'q, **true** UNKNOWN). Legacy ikkalasiga ham RAISE qildi. **VektoriX: ajratish** — `None` → ehtimol-yuborilmagan (ehtiyot bilan retry mumkin); `TIMEOUT/CONNECTION` → true UNKNOWN (faqat lookup hal qiladi). → E4 EX4-3 refinement.

### F-B — 🔴 Idempotency key recovery: comment yolg'iz ishonchsiz (ADR-007/OL4-2 refinement)
- `comment` brokerlar tomonidan **truncate/overwrite** qilinishi mumkin (legacy uni qaytarib o'qimaydi ham).
- `magic` EA bo'ylab **umumiy** (per-strategy/tier, per-order EMAS) → bitta order'ni unique aniqlay olmaydi.
- **Yechim:** lookup = `magic` + **qisqa unique comment** (truncation'ga chidamli) BIRGA; va barqaror **order→deal→position_id linkage**'ga tayanish. comment = best-effort, magic = filter, position_id = durable join. → **OL4-2/ADR-007 OL aniqlanadi:** idempotency tag = magic + short-unique-suffix; recovery position_id linkage bilan kuchaytiriladi.

### F-C — 🔴 Settling cursor YO'Q (ER4-7 refinement)
MT5'da "settled" cursor/watermark yo'q. Men ER4-7'da spec qilgan "positive settled-condition (deal-feed cursor advanced)" **mavjud EMAS**. → **ER4-7 to'g'irlanadi:** UNKNOWN resolution = history'ni `(magic + comment)` bilan **server-time oynasida** (submit-ts ni qamrab) so'rash; ticket bo'lsa `(ticket=)` bilan. "Deals late" = timezone artefakti, kutish emas. Time-window **server/terminal time** ishlatishi SHART (naive UTC fresh deal'larni o'tkazib yuboradi — legacy xatosi sinfi).

### F-D — ✅ Stable position_id linkage (E4 ER4/EC kuchaytirish)
Legacy `order ticket == position ticket` deb conflate qildi (hedging'da mo'rt). MT5'da **position_id** (ochgan order ticket, umrbod o'zgarmas) bor; `deal.position_id`/`order.position_id` unga ishora qiladi. → VektoriX **position_id linkage** ishlatadi (conflation emas). MVP netting (Exness/XM gold) bo'lsa order≈position, lekin dizayn position_id'ga tayanadi.

### F-E — order_check pre-validation (UNKNOWN surface kamaytirish)
`order_check()` order'ni joylashtirmasdan funds/params validatsiya qiladi. → submit'dan oldin order_check → ko'p reject'lar UNKNOWN bo'lmasdan oldin ushlanadi (UNKNOWN yuzasi kichrayadi). Yangi imkoniyat.

### F-F — Filling-mode negotiation (minor)
`symbol_info().filling_modes` bitmask broker ruxsat berganini aytadi. Legacy config'dan hardcode qildi, `INVALID_FILL(10030)`'da retry qilmadi. → VektoriX symbol_info'dan qo'llab-quvvatlanadigan rejimni tanlaydi.

### F-G — Partial fill handling (E4 tasdiqlandi)
`DONE_PARTIAL(10010)` + `result.volume` < requested. Legacy faqat DONE tekshirdi (silent under-fill). → E4 partial-fill handling (PARTIALLY_FILLED) **kerak** — tasdiqlandi.

---

## 🔴 NEEDS-LIVE-CONFIRMATION (MT5 demo + secrets bilan, VEK-5'dan keyin)

Bular faqat real Exness/XM demo terminal'da tasdiqlanadi (smoke test):
1. Real broker timeout'da order_send aniq qaytarishi (None vs TIMEOUT vs CONNECTION).
2. Target broker comment'ni truncate qiladimi (broker-specific).
3. Demo symbol qaysi filling_modes ruxsat beradi (XAUUSD/GOLD).
4. Demo account **netting vs hedging** (order≈position farazi).
5. order_send Python-side timeout uzunligi (cfg.connection.timeout_ms ta'siri).

---

## DoD holati

| DoD bandi | Holat |
|-----------|-------|
| Capability matrix hujjatlangan | ✅ |
| Idempotency = broker-enforced YOKI check-before-submit | ✅ **check-before-submit** (native yo'q) |
| Settling-window feasibility | ✅ — cursor YO'Q; server-time-window query (F-C) |
| Live confirmation | 🔴 5 band qoldi (VEK-5 demo connection kerak) |

> **Xulosa:** VEK-1 hujjat-darajasida **deyarli yopildi**. Core qaror (idempotency app-side) tasdiqlandi va ADR-007 to'g'riligini isbotladi. 5 refinement (F-A…F-G) P0-8 consolidation'da arxitekturaga singdiriladi (F-B/F-C → ADR-007/E4 OL/ER aniqlash). 5 live-confirmation bandi MT5 demo ulangach smoke-test bilan yopiladi.

---
*Manba: workflow we89z058f (legacy MT5 deep-read + MT5 Python API research). Kod yozilmadi.*
