# VEK-2 — BrokerPort Contract Validation

**Loyiha:** VektoriX · **Phase:** P0 · **Linear:** [VEK-2](https://linear.app/narzullayevme/issue/VEK-2) · **Status:** DRAFT v1 (2026-06-21)
**Asos:** [VEK-1 MT5 Capability Audit](VEK-1_MT5_CAPABILITY_AUDIT.md) (F-A…F-G), ADR-001/004/007, E4 (Execution Spine), DL-007, A-006
**Cheklov:** Kod yo'q. Faqat **kontrakt** (tech-free interface + semantika). Adversarial review board.

> BrokerPort = Core'ning broker bilan yagona chegarasi (ADR-001/004). U **SimBroker + MT5** ikkalasini implement qila olishi shart (A-006). VEK-1 fakt'larini Port semantikasiga singdiradi.

---

## BrokerPort interface (yakuniy kontrakt)

```
BrokerPort (Port — Core belgilaydi; MT5Adapter + SimBrokerAdapter implement qiladi)

  Connection:
    connect() → ConnectionResult            # initialize+login (F: None=fail)
    disconnect()
    is_reachable() → bool                    # terminal_info().connected (E1 ConnectionState)

  Account (read, broker truth):
    get_account() → AccountSnapshot | UNREACHABLE   # None=error ≠ flat (F-D)

  Positions/Orders (read, broker truth):
    list_positions() → list[Position] | UNREACHABLE  # None→UNREACHABLE, ()→FLAT (F-D, anti-phantom)
    list_orders() → list[Order] | UNREACHABLE
    get_deals(window: ServerTimeWindow, magic, comment_tag) → list[Deal] | UNREACHABLE  # F-C
    get_deals_by_ticket(order_ticket | position_id) → list[Deal]                         # F-G linkage

  Pre-validation:
    check_order(req) → CheckResult           # order_check — funds/params, joylashtirmasdan (F-E)

  Write (entry/exit/modify):
    submit(req: OrderRequest) → SubmitResult  # taxonomy pastda
    modify(position_id, sl, tp) → SubmitResult
    cancel(order_ticket) → SubmitResult

  Symbol:
    get_symbol_spec(symbol) → SymbolSpec      # incl filling_modes bitmask (F-F)
    get_tick(symbol) → Tick | None            # narx (market order price)
```

> **Adapter-agnostic:** har metod broker-neutral tип qaytaradi (ACL — MT5 specifics Adapter ichida). SimBrokerAdapter bir xil kontraktni in-memory bajaradi → backtest=live (A-006, legacy E-008 yopiladi).

---

## SubmitResult taxonomy (F-A, F-G singdirilgan)

| Outcome | MT5 manbai | Position? | Keyingi |
|---------|-----------|-----------|---------|
| **ACCEPTED** | retcode `DONE(10009)` / `PLACED(10008)` | bor (FILLED) yoki working | result.order/deal/position_id capture |
| **PARTIALLY_FILLED** | retcode `DONE_PARTIAL(10010)`, result.volume < requested | qisman | qolgan: cancel yoki working (filling rejimiga qarab) |
| **REJECTED** | retcode reject (`REQUOTE 10004`, `PRICE_OFF 10021`, `INVALID_FILL 10030`, `NO_MONEY`, …) | yo'q | terminal; exposure release |
| **UNKNOWN** | `None` YOKI retcode `TIMEOUT(10012)`/`CONNECTION(10031)` | **noma'lum** | reconciliation lookup (faqat broker hal qiladi) |

> **Muhim (F-G):** ACCEPTED'da `result.order` (order ticket), `result.deal` (deal ticket), `position_id` capture qilinadi. **position_id** = barqaror join key (umrbod o'zgarmas).

---

## UNKNOWN_REASON taxonomy (F-A — ikki flavor)

| Reason | MT5 | Serverga yetdi? | Duplicate riski | Resolution |
|--------|-----|------------------|------------------|------------|
| **NO_DISPATCH** | `order_send` → `None` (IPC/library fail) | **Deyarli yo'q** | Past | reconcile lookup; topilmasa retry ehtiyot bilan |
| **TIMEOUT** | retcode `TIMEOUT(10012)` | **HA** (so'rov yuborildi, javob kech/yo'q) | **Yuqori** | faqat reconcile lookup; resubmit YO'Q |
| **CONNECTION_LOST** | retcode `CONNECTION(10031)` | Ehtimol | Yuqori | reconcile lookup |
| **CRASH_MID_SUBMIT** | write-ahead SUBMIT_ATTEMPTED bor, result yo'q | Noma'lum | Yuqori | restart → reconcile lookup |

> Legacy ikkalasini ham RAISE qildi (farqlamadi). VektoriX `NO_DISPATCH`ni `TIMEOUT/CONNECTION`'dan ajratadi — duplicate riski farq qiladi. **E4 EX4-3 refinement.**

---

## position_id linkage strategy (F-D)

```
submit ACCEPTED → capture {order_ticket, deal_ticket, position_id}
   position_id = ochgan order ticket (umrbod o'zgarmas, MT5 kontrakt)
   OrderIntent[K] ↔ position_id binding (durable)
Reconcile: deal.position_id / order.position_id orqali join
   history_*_get(position=position_id) → o'sha position'ning barcha deal/order'lari
```
> Legacy `order_ticket == position_ticket` deb conflate qildi (hedging'da mo'rt). VektoriX **position_id** ishlatadi. MVP netting (Exness/XM) bo'lsa order≈position, lekin dizayn position_id'ga tayanadi.

---

## Reconciliation lookup contract (F-B, F-C singdirilgan)

```
lookup_unknown(intent) → Resolution:
  1. Agar order_ticket/position_id ma'lum (qisman result kelgan) → get_deals_by_ticket (aniq)
  2. Aks holda → get_deals(window=ServerTimeWindow(submit_ts ± Δ), magic, comment_tag)
       + list_positions/list_orders filter (magic + comment_tag)
  3. Match: magic (filter) + qisqa-unique comment_tag (best-effort) → position_id orqali tasdiq
  4. Topildi → ACCEPTED/FILLED (adopt); topilmadi (ishonchli window) → EXPIRED
```

| F-B (comment/magic ishonchsizligi) | Yechim |
|------------------------------------|--------|
| comment truncate bo'ladi | comment_tag = **qisqa unique suffix** (truncation'ga chidamli); best-effort |
| magic EA bo'ylab umumiy | magic = filter (per-strategy/tier), unique emas |
| **Yechim** | magic + qisqa comment_tag BIRGA + position_id linkage bilan tasdiq |

| F-C (settling cursor yo'q) | Yechim |
|----------------------------|--------|
| MT5'da "settled" watermark yo'q | **ServerTimeWindow** — history'ni **server/terminal time**'da submit_ts ni qamrab so'rash |
| "deals late" = timezone artefakti | naive UTC EMAS — broker server time (Clock konversiyasi, E1) |
| Wait emas | window bilan so'rash; ticket bo'lsa ticket bilan (aniqroq) |

> **E4 ER4-7 refinement:** "positive settled-condition / deal-feed cursor" → **ServerTimeWindow query by (magic + comment_tag) + ticket-when-available**.

---

## order_check integration (F-E)

```
submit(req):
  pre = check_order(req)        # order_check — funds/params, joylashtirmasdan
  if pre.rejected → REJECTED (UNKNOWN bo'lmaydi)   # UNKNOWN surface kichrayadi
  else → write-ahead SUBMIT_ATTEMPTED → order_send → SubmitResult
```
> order_check ko'p reject'ni (margin yetmasligi, noto'g'ri param) UNKNOWN bo'lmasdan oldin ushlaydi.

---

## filling-mode negotiation (F-F)

```
get_symbol_spec(symbol).filling_modes (bitmask) → broker ruxsat bergan rejim tanlanadi
   (IOC/FOK/RETURN config emas, symbol_info'dan)
INVALID_FILL(10030) → retry boshqa supported rejim bilan (bir marta)
```

---

## Failure semantics (xulosa)

| MT5 holati | BrokerPort javobi |
|-----------|-------------------|
| `order_send` None | SubmitResult(UNKNOWN, NO_DISPATCH) |
| retcode TIMEOUT/CONNECTION | SubmitResult(UNKNOWN, TIMEOUT/CONNECTION_LOST) |
| `positions_get` None | UNREACHABLE (FLAT EMAS — F-D, anti-phantom, I-011) |
| `positions_get` () | FLAT (ishonchli) |
| `history_*_get` None | UNREACHABLE (defer reconcile) |
| DONE_PARTIAL | PARTIALLY_FILLED |

---

## Invariantlar (BrokerPort)

| # | Invariant | Asos |
|---|-----------|------|
| BP-1 | `list_positions`/`get_account` None = UNREACHABLE, () = FLAT — hech qachon collapse qilinmaydi | F-D, I-011, anti-phantom |
| BP-2 | submit UNKNOWN → UNKNOWN_REASON bilan (NO_DISPATCH vs TIMEOUT/CONNECTION) | F-A, EX4-3 |
| BP-3 | UNKNOWN faqat reconciliation lookup bilan hal qilinadi (ServerTimeWindow + magic + comment_tag + position_id) | F-B/F-C, ER4-7 |
| BP-4 | Idempotency app-side: write-ahead + check-before-submit; broker dedup YO'Q | VEK-1, ADR-007 |
| BP-5 | position_id = durable join key; order==position conflation YO'Q | F-D |
| BP-6 | submit'dan oldin order_check (UNKNOWN surface kamaytirish) | F-E |
| BP-7 | filling-mode symbol_info'dan negotiate qilinadi | F-F |
| BP-8 | SimBrokerAdapter bir xil kontraktni bajaradi (A-006) | DL-007, A-006 |

---

## Findings (review board format)

| Finding | Evidence | Arch impact | ADR impact | Risk | Recommendation | Confidence | Needs-live? |
|---------|----------|-------------|------------|------|----------------|------------|-------------|
| BrokerPort kontrakt VEK-1 fakt'larini to'liq sindiradi (SubmitResult + UNKNOWN_REASON + position_id) | VEK-1 F-A…G | Port semantikasi aniqlandi; yangi aggregate/BC YO'Q | ADR-004/007 **aniqlashtiriladi** (o'zgarmaydi) | 🟡 MEDIUM | Kontrakt freeze | 🟢 HIGH | order_send timeout aniq xulqi: **YES** |
| Idempotency app-side (magic+comment_tag+position_id) | F-B | OL4-2 aniqlash | ADR-007 clarify | 🟠 HIGH | comment_tag qisqa-unique; position_id linkage | 🟢 HIGH | comment truncation: **YES** |
| ServerTimeWindow reconcile (cursor o'rniga) | F-C | ER4-7 aniqlash | E4 clarify | 🟠 HIGH | server-time window query | 🟢 HIGH | history time-window xulqi: **YES** |
| SimBroker = same Port (A-006) | DL-007 | backtest=live build-time isboti | — | 🟢 LOW | SimBrokerAdapter P1'da | 🟢 HIGH | NO |

---

## DoD holati
✅ BrokerPort interface · ✅ SubmitResult taxonomy · ✅ UNKNOWN_REASON taxonomy · ✅ position_id linkage · ✅ reconciliation lookup contract · ✅ order_check · ✅ filling negotiation · ✅ state machine (E4 mos) · ✅ invariantlar (BP-1..8). 🔴 Live: order_send timeout, comment truncation, filling modes (VEK-5).

> **Kontrakt FREEZE-ga tayyor** — live-confirmation bandlari Port semantikasini o'zgartirmaydi (faqat aniq qiymatlarni tasdiqlaydi).

---
*Manba: VEK-1 + ADR-004/007 + E4. Kod yozilmadi.*
