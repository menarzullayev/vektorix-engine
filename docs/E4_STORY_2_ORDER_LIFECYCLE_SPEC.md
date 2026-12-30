# E4 / Story 2 — Order Lifecycle Specification

**Loyiha:** VektoriX · **Epic:** E4 — Execution Spine Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** [E4_STORY_1](E4_STORY_1_EXECUTION_STATE_MACHINE.md), ADR-004/005, E1 Order/Exit Lifecycle, DL-007 (Strategy/Execution ajratish)
**Cheklov:** Kod yo'q.

> Order turlari, idempotency, ticket binding, position adoption. **Eng nozik joy: broker idempotency** — MT5 native client-order-id dedup'ni qo'llab-quvvatlamaydi.

---

## Order turlari

| Tur | Maqsad | Risk gate? | Idempotency key |
|-----|--------|-----------|-----------------|
| **Entry** | Yangi exposure ochish | ✅ APPROVED/CONDITIONAL (PP-005) | intent-id (signal'dan) |
| **Exit** | Bitta pozitsiyani yopish | ❌ (risk kamaytiradi, E1) | **target ticket**'ga bog'langan (E1 EX-1) |
| **Flatten** | Barcha (yoki strategiya) pozitsiyalarni yopish | ❌ | har target ticket uchun alohida exit |
| **Modify** | SL/TP o'zgartirish | ❌ | target ticket |
| **Cancel** | Pending order bekor qilish | ❌ | target order |

> **Entry vs Exit idempotency farqi (E1):** entry resend = duplicate (2× exposure); exit resend = **reversal** (qarama-qarshi tomon). Shuning uchun alohida key strategiyasi.

---

## ⚠️ Broker idempotency — eng nozik masala

**Muammo:** MT5 (va ko'p retail broker) **native idempotency key / client-order-id dedup**'ni qo'llab-quvvatlamaydi. Ya'ni broker "bu key allaqachon yuborilgan" deb avtomatik rad eta olmaydi.

VektoriX idempotency = **broker-enforced EMAS, balki check-before-submit + UNKNOWN-blocks-resubmit:**

```
1. Submit'dan oldin: idempotency_key OrderIntent'da persist (SUBMIT_ATTEMPTED, write-ahead)
2. Key brokerga COMMENT/MAGIC orqali embed qilinadi (broker order'da saqlanadi, keyin topiladi)
3. Resubmit'dan oldin: broker'da key bo'yicha qidiriladi (orders/positions/deals)
4. UNKNOWN → resubmit YO'Q (lookup tasdiqlamaguncha)
```

**Residual risk (irreducible):** submit in-flight (yuborildi, ACK yo'q) paytida lookup "key yo'q" deyishi mumkin, lekin order brokerga yetib borgan/fill bo'lgan bo'lishi mumkin. Bu **non-idempotent broker bilan ishlovchi har tizimning irreducible execution riski**.

**Mitigation (window minimallashtirish):**
| Chora | Ta'sir |
|-------|--------|
| Write-ahead SUBMIT_ATTEMPTED (E1 OL-1') | Crash'dan keyin "yuborilgan bo'lishi mumkin" ma'lum |
| UNKNOWN-blocks-resubmit | Ko'r-ko'rona resend yo'q |
| **Settling delay** | UNKNOWN resolve'dan oldin broker history "settle" bo'lishini kutish (fill kechikib history'ga tushishi mumkin) |
| Post-reconcile dedup | Reconciliation'da duplicate aniqlansa (2 pozitsiya bir key bilan) → birini flatten + alert |
| Strategy attribution (ADR-005) | Adopted position kimники ekanini aniqlash |

> **Halol bayonot:** double-execution xavfi **0 emas** (broker idempotent bo'lmasa) — u **minimallashtiriladi** (window) va **detect+remediate** qilinadi (post-reconcile dedup). Bu E4'ning eng muhim haqiqati.

---

## Asosiy holatlar — qaror qoidalari

| Holat | Qaror |
|-------|-------|
| **Partial fill** | PARTIALLY_FILLED; reconcile Case C volume; qolgan WORKING yoki cancel |
| **Modify** | target ticket SL/TP; ACK yo'q → modify UNKNOWN → reconcile Case D (broker SL/TP truth) |
| **Cancel** | pending order bekor; fill race → broker authoritative (EX4-4); cancel UNKNOWN → reconcile |
| **Broker reject** | REJECTED (terminal, position yo'q) |
| **Timeout** | UNKNOWN (EX4-3) |
| **Duplicate submit** | idempotency check + UNKNOWN-blocks-resubmit; residual → post-reconcile dedup |
| **Retry** | faqat lookup "execute bo'lmagan" tasdiqlasa (E1 OL-2) |

---

## Ticket binding & Position adoption

```
FILLED → broker ticket beriladi
   → OrderIntent.idempotency_key ↔ broker ticket binding (reconcile'da topish uchun)
   → Position yaratiladi: ticket + strategy_instance_id (ADR-005) + OrderIntent ref
```

**Position adoption (reconcile Case A — ghost fill):**
```
Broker'da position bor, lokalda yo'q (ghost fill — fill event yo'qolgan):
   → idempotency key (comment/magic) bo'yicha OrderIntent topiladi
      ├─ topildi → o'sha OrderIntent FILLED, Position adopt (strategy_instance_id mavjud)
      └─ topilmadi → UNLINKED position → human alert (E1 Case A, auto-flatten yo'q)
```

---

## Invariantlar (Order Lifecycle)

| # | Invariant | Asos |
|---|-----------|------|
| OL4-1 | Idempotency = check-before-submit + UNKNOWN-blocks-resubmit (broker-enforced EMAS) | broker reality |
| OL4-2 | Key brokerga embed (comment/magic) — reconcile'da topish uchun | EX4-5 |
| OL4-3 | Double-execution xavfi minimallashtiriladi (window) + detect+remediate (post-reconcile dedup) | residual risk |
| OL4-4 | Exit/flatten idempotency = target ticket (reversal himoyasi) | E1 EX-1/EX-2 |
| OL4-5 | FILLED → ticket↔key binding + Position(strategy_instance_id) | ADR-004/005 |
| OL4-6 | Adopted position key bo'yicha OrderIntent'ga bog'lanadi; bog'lanmasa human alert | E1 Case A |
| **OL4-7** | **MODIFY/CANCEL alohida command lifecycle:** MODIFY_SUBMITTING → {MODIFY_APPLIED / MODIFY_REJECTED / MODIFY_UNKNOWN}. MODIFY_UNKNOWN → broker SL/TP truth bilan resolve (E1 Case D) — SL noma'lum holatda qolmaydi (kapital riski) | E4 PT R3 (#2) |

---
*Keyingi: [E4_STORY_3_EXECUTION_RECONCILIATION](E4_STORY_3_EXECUTION_RECONCILIATION.md).*
