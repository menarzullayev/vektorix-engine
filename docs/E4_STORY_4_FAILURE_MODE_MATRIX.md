# E4 / Story 4 — Execution Failure Mode Matrix

**Loyiha:** VektoriX · **Epic:** E4 — Execution Spine Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** E4 Story 1-3, E1 (broker truth), ADR-004/005
**Cheklov:** Kod yo'q. Failure-path first.

> Har failure: **Detection · Recovery · Invariant · Residual risk · Severity.** "Residual risk" = mitigation'dan keyin ham qoladigan xavf (halol).

---

## Execution Failure Mode Matrix

| # | Failure | Detection | Recovery | Invariant | Residual risk | Severity |
|---|---------|-----------|----------|-----------|---------------|----------|
| **F1** | **Submit sent, ACK yo'q** | Submit timeout | → UNKNOWN; RECONCILING'da key lookup (orders+deals+positions) | EX4-3, ER4-1 | Lookup in-flight fill'ni o'tkazib yuborishi (settling delay kerak) — 🟡 minimal | 🔴 CRITICAL |
| **F2** | **ACK kelgan, crash** | Restart: OrderIntent ACKNOWLEDGED/SUBMITTING durable | SUBMIT_ATTEMPTED write-ahead (EX4-1) → reconcile key lookup | EX4-1, ER4-1 | Yo'q (write-ahead durable) | 🟠 HIGH |
| **F3** | **Fill bo'lgan, event yo'qolgan (ghost fill)** | Reconcile: broker position, OrderIntent FILLED emas (EC-3) | Key bo'yicha OrderIntent topiladi → FILLED, position adopt | ER4-2, EC-3 | Key topilmasa → UNLINKED → human alert (auto yo'q) | 🔴 CRITICAL |
| **F4** | **Duplicate submit** | Idempotency check + post-reconcile dedup (ER4-4) | UNKNOWN-blocks-resubmit; residual → reconcile'da 2 position bir key → flatten + alert | OL4-1/OL4-3, ER4-4 | **Non-idempotent broker: in-flight window** — 2 fill bo'lishi mumkin → detect+remediate (0 emas) | 🔴 CRITICAL |
| **F5** | **Reconnect after fill** | ConnectionState RECONNECTING→RECONCILING | Snapshot + deal history → fill resolve (EC-2/EC-6) | E1 CS, ER4-1 | Yo'q (broker deal history authoritative) | 🟠 HIGH |
| **F6** | **Cancel race** (cancel vs fill) | Cancel ACK: rejected (filled) yoki done | Broker authoritative (EX4-4); cancel UNKNOWN → reconcile (filled mi cancelled mi?) | EX4-4 | Cancel UNKNOWN window: fill bo'lib qolishi mumkin → reconcile aniqlaydi | 🟠 HIGH |
| **F7** | **Flatten race** (flatten vs in-flight entry) | Flatten target'da yangi UNKNOWN entry yo'q | Flatten + new-entry HALT; in-flight UNKNOWN entry reconcile'da adopt → keyin flatten (2-pass) | ER4-1, E1 RETIRING | **In-flight entry flatten'dan keyin position bo'lishi mumkin** → reconcile + re-flatten kerak | 🔴 CRITICAL |
| **F8** | **Partial fill + restart** | Restart: OrderIntent PARTIALLY_FILLED durable | Reconcile volume (EC-5, E1 Case C); broker volume yutadi | ER4-2, EC-5 | Yo'q | 🟠 HIGH |
| **F9** | **Broker reject** | Reject ACK / deal | REJECTED terminal; exposure release; position yo'q | EX4-3 | Yo'q | 🟡 MEDIUM |
| **F10** | **Unknown state** | OrderIntent UNKNOWN | Key lookup (EC-6) + settling delay → FILLED/WORKING/REJECTED/EXPIRED; resolve bo'lmaguncha resubmit yo'q | EX4-5/EX4-7, ER4-1/ER4-6 | Broker uzoq unreachable → UNKNOWN saqlanadi, trading HALT (deadlock emas — safe halt) | 🔴 CRITICAL |

---

## CRITICAL'lar — Execution Boundary

5 ta CRITICAL (F1, F3, F4, F7, F10) — **broker-truth noaniqlik chegarasida**:

| CRITICAL | Ildiz | Himoya | Residual |
|----------|-------|--------|----------|
| F1 Submit no ACK | Noaniqlik | UNKNOWN + lookup | Settling delay kerak |
| F3 Ghost fill | Event yo'qolish | Deal history adopt | UNLINKED → alert |
| F4 Duplicate | **Non-idempotent broker** | check + dedup | **In-flight window (0 emas)** |
| F7 Flatten race | In-flight entry | 2-pass flatten + HALT | Re-flatten kerak |
| F10 Unknown deadlock | Broker unreachable | Safe HALT, resubmit yo'q | Trading to'xtaydi (xavfsiz) |

> **Eng muhim halol bayonot:** F4 (duplicate) residual riski **non-idempotent broker bilan 0 emas**. Bu legacy ham, har retail tizimi ham duch keladigan irreducible execution riski. VektoriX uni **minimallashtiradi** (write-ahead + UNKNOWN-blocks-resubmit + settling delay) va **detect+remediate** qiladi (post-reconcile dedup). Eliminate emas — contain.

---
*Keyingi: [E4_STORY_5_EXECUTION_TRUTH_MODEL](E4_STORY_5_EXECUTION_TRUTH_MODEL.md).*
