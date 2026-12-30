# E4 / Story 3 — Execution Reconciliation Specification

**Loyiha:** VektoriX · **Epic:** E4 — Execution Spine Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** E1 Reconciliation Spec (Case A-E, snapshot completeness gate, RC-1..RC-7), ADR-004/005, [E4_STORY_1/2]
**Cheklov:** Kod yo'q.

> E1 reconciliation **position**-darajasida edi; E4 uni **order/execution**-darajasiga kengaytiradi. Asosiy printsip (E1): broker = truth, **faqat ishonchli snapshot'da** yopadi/o'zgartiradi.

---

## Execution reconciliation sources

| Source | Broker | Lokal | Maqsad |
|--------|--------|-------|--------|
| **Orders** (pending/working) | broker open orders | OrderIntent (WORKING/SUBMITTING) | Order divergence |
| **Deals** (fills, history) | broker deal history | — | Fill truth (ghost fill, UNKNOWN resolve) |
| **Positions** | broker positions | Position projection | Position drift (E1) |
| **Idempotency keys** | order comment/magic | OrderIntent key | Attribution + UNKNOWN resolve |

---

## Execution mismatch case'lari

### EC-1 — Brokerda order bor, lokalda yo'q
| | |
|---|---|
| Detection | broker open order ∉ local OrderIntent[] |
| Klassifikatsiya | (a) bizning order, lokal yo'qolgan (restart); (b) qo'lda/tashqi qo'yilgan |
| Resolution | Key (comment/magic) bo'yicha bog'la → topilsa OrderIntent adopt (WORKING); topilmasa → UNLINKED, human alert. **Auto-cancel YO'Q** |

### EC-2 — Lokalda order bor, brokerda yo'q
| | |
|---|---|
| Detection | local OrderIntent (SUBMITTING/WORKING) ∉ broker orders |
| Klassifikatsiya | Order: (a) hech qachon yetmagan; (b) fill bo'ldi (→ position/deal); (c) reject/cancel/expire bo'ldi |
| Resolution | **Deal history'da key bo'yicha qidir:** fill deal bor → FILLED (position adopt EC-4); reject/cancel deal → terminal; **hech narsa yo'q** → EXPIRED (execute bo'lmagan). *Snapshot ishonchsiz bo'lsa → defer (RC-1)* |

### EC-3 — Position bor, opening order yo'q (ghost fill)
| | |
|---|---|
| Detection | broker position, lekin uni ochgan OrderIntent topilmaydi |
| Klassifikatsiya | Fill event yo'qolgan (ghost fill) yoki tashqi position |
| Resolution | Position deal'idagi key/comment bo'yicha OrderIntent topiladi → bog'la, FILLED. Topilmasa → UNLINKED position, human alert (E1 Case A), strategy_instance_id yo'q → exposure'ga sanaydi |

### EC-4 — Order bor, position yo'q
| | |
|---|---|
| Detection | OrderIntent FILLED deb belgilangan, lekin broker position yo'q |
| Klassifikatsiya | (a) position allaqachon yopilgan (broker-side SL/TP — E1 Case B); (b) fill aslida bo'lmagan (noto'g'ri FILLED) |
| Resolution | Deal history: close deal bor → position yopilgan (trade_record, E1 Case B); ochilish deal'i ham yo'q → FILLED noto'g'ri edi → tuzat (EXPIRED). **History tasdig'isiz yopma** |

### EC-5 — Partial fill mismatch
| | |
|---|---|
| Detection | broker filled volume ≠ local | 
| Resolution | Broker yutadi (E1 Case C); local volume to'g'irlanadi; delta deal → partial trade_record |

### EC-6 — Unknown execution state
| | |
|---|---|
| Detection | OrderIntent UNKNOWN |
| Resolution | **Idempotency key bo'yicha broker lookup** (orders + positions + deals): position/fill → FILLED (adopt); working order → WORKING; reject/cancel deal → terminal; hech narsa → EXPIRED. **Settling delay** (fill kechikib history'ga tushishi mumkin) |

---

## Reconciliation algoritmi (execution)

```
RECONCILING (E1 CS) ichida:
  1. To'liq snapshot: broker orders + deals(history) + positions
  2. SNAPSHOT COMPLETENESS GATE (E1 I-011): ishonchsiz → ANOMALY, hech narsa o'zgartirma
  3. Har local OrderIntent (SUBMITTING/WORKING/UNKNOWN) uchun: key bo'yicha broker'da resolve (EC-2/EC-6)
  4. Har broker order (lokalda yo'q) uchun: adopt yoki alert (EC-1)
  5. Har broker position (OrderIntent'siz) uchun: key bo'yicha bog'la yoki alert (EC-3)
  6. Har local FILLED (position'siz) uchun: deal history tekshir (EC-4)
  7. Volume/SL mismatch (EC-5, E1 Case C/D)
  8. POST-RECONCILE DEDUP: bir key uchun >1 position → DUPLICATE (double-execution) → birini flatten + CRITICAL alert
  9. Barchasi hal → CONSISTENT → CONNECTED; aks holda ANOMALY → halt + alert
```

> **Yangi (E4): qadam 8 — post-reconcile dedup.** Non-idempotent broker'da double execution residual riski → reconciliation'da aniqlanadi (bir intent key → 2 position) va remediate qilinadi.

---

## Invariantlar (Execution Reconciliation)

| # | Invariant | Asos |
|---|-----------|------|
| ER4-1 | UNKNOWN/SUBMITTING order faqat broker (orders+deals+positions) key-lookup bilan hal qilinadi | EX4-5, ADR-003 |
| ER4-2 | Fill/close faqat broker **deal history** tasdig'i bilan (ghost/phantom himoyasi) | E1 RC-1, EC-3/EC-4 |
| ER4-3 | Snapshot ishonchsiz → hech narsa yopilmaydi/o'zgartirilmaydi (defer, ANOMALY) | E1 I-011 |
| ER4-4 | **Post-reconcile dedup:** bir key → >1 position = DUPLICATE → remediate + alert | OL4-3, double-execution |
| ER4-5 | Reconcile atomik (Reconciliation Session, E1 RC-7); CONSISTENT'gacha commit yo'q | E1 RC-7 |
| ER4-6 | Settling delay: UNKNOWN resolve'dan oldin history settle (kechikkan fill) | EC-6 |
| **ER4-7** | **Settling deterministik:** `settling_window` config (E1 Connection params yonida) + **positive settled-condition** (deal-feed cursor/sequence submit-ts'dan o'tgan) — shunchaki fixed wait emas. Lagging-history absence'da resubmit/EXPIRED ruxsat YO'Q (ghost-fill guard) | E4 PT R4 (#3/#4) |
| **ER4-8** | **Flatten serialization:** flatten-emission, reconcile-adopt, RETIRING flat-check Account single-writer ostida (EM-3 kengaytiriladi). **Bounded re-flatten (flatten-epoch):** 2-pass terminate qiladi (cheksiz loop yo'q) | E4 PT R5 (#5), EM-3/RR-4 |
| **ER4-9** | Dedup-flatten (ADR-007) RC-7 atomicity'dan tashqarida write-ahead; CLOSE_UNKNOWN → session ANOMALY → 2-pass | E4 PT R2 (#1), ADR-007 |

---
*Keyingi: [E4_STORY_4_FAILURE_MODE_MATRIX](E4_STORY_4_FAILURE_MODE_MATRIX.md).*
