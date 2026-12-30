# E2 / Artefact 5 — Lifecycle Failure Mode Matrix

**Loyiha:** VektoriX · **Epic:** E2 — Strategy Lifecycle Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** E2 Artefakt 1-4 (State Machine, Transition Matrix, Promotion Gate, Restart/Recovery)
**Cheklov:** Kod yo'q.

> Har failure: **expected behavior · invariant · mitigation · severity.** Severity = agar dizayn bo'yicha hal qilinmasa qanchalik xavfli.

---

## Severity ta'rifi

| Severity | Ma'no |
|----------|-------|
| 🔴 CRITICAL | Naked position / kapital yo'qotish / DL-008 bypass / state corruption |
| 🟠 HIGH | Duplicate promotion / illegal state / restart inconsistency |
| 🟡 MEDIUM | Stale data / noaniqlik / kechikkan transition |

---

## Lifecycle Failure Mode Matrix

| # | Failure | Expected behavior | Invariant | Mitigation | Severity |
|---|---------|-------------------|-----------|------------|----------|
| LF1 | **Promote crash** (transition paytida) | Atomik state-write: yo old state (retry mumkin) yo new state. Yarim transition yo'q | RR-1, RR-2 | State-based recovery — durable holatdan re-derive | 🟠 HIGH |
| LF2 | **Double promote** (bir intent 2 marta) | 2-chi command: current ≠ expected_from → no-op/rejected. Bir marta promote bo'ladi | RR-3, PG-1 | Optimistic from-state + idempotency token | 🟠 HIGH |
| LF3 | **Stale RunResult** (eski run natijasi bilan promote) | Promotion verdict run tugaganda muhrlangan (immutable); gate muhrlangan verdict'ni o'qiydi. Eski RunResult'ni qayta ishlatib bo'lmaydi (mode + timestamp tekshiruvi) | PG-1, PG-5 | RunResult muhrlash + mode mosligi + so'nggi run referensi | 🟡 MEDIUM |
| LF4 | **Missing RunResult** (promote, lekin RunResult yo'q) | Gate REJECT — PASSING RunResult yo'q → promote bo'lmaydi | PG-2, PG-3, L-1/L-2 | Gate sharti: mavjud PASSING RunResult majburiy | 🔴 CRITICAL (DL-008 bypass aks holda) |
| LF5 | **Halted during promote** (promote paytida HALT keldi) | Promote atomik: yo bajariladi (keyin HALT keyingi command) yo bajarilmaydi (HALT avval, promote stale → rejected). Ikkalasi aralashmaydi | RR-3, RR-4 | Single-writer AR + optimistic version; HALT va promote serialize qilinadi | 🟠 HIGH |
| LF6 | **Retiring during open position** | RETIRING ochiq pozitsiyalarni yopadi (E1 exit lifecycle); barchasi flat bo'lguncha RETIRED'ga o'tmaydi. Account HALTED bo'lsa → RETIRING_BLOCKED | L-5, T22, E1 EX-4 | RETIRING → RETIRED faqat flat tasdig'i bilan; broker-side stops himoya | 🔴 CRITICAL (naked position aks holda) |
| LF7 | **Archived strategy revive** (ARCHIVED'ni qayta ishga tushirish) | REJECTED — ARCHIVED terminal (I-001, L-9). Qayta ishlatish = **clone → yangi IDEA** (yangi Strategy Instance, yangi identity) | L-9, I-001 | ARCHIVED'dan hech qanday transition yo'q (matrix) | 🟠 HIGH |
| LF8 | **Concurrent command** (bir instance'ga 2 command) | Single-writer AR; optimistic version; 1-chi qo'llaniladi, 2-chi stale version bilan → REJECTED | RR-4 | Aggregate = consistency boundary; version check | 🟠 HIGH |
| LF9 | **FAILED with open positions** (live xato + ochiq pozitsiya) | FAILED terminal EMAS — RETIRING orqali tozalash (T24); pozitsiya yopilmaguncha ARCHIVED yo'q | L-5, T24/T25 | FAILED → RETIRING (ochiq pozitsiya) → RETIRED → ARCHIVED | 🔴 CRITICAL (naked position) |
| LF10 | **Promote without bound Risk Policy** (LIVE'ga risk policy'siz) | Gate-2 REJECT — bound Risk Policy yo'q → LIVE'ga o'tib bo'lmaydi | L-6, I-005, PG-3 | Gate-2 sharti: bound Risk Policy majburiy | 🔴 CRITICAL (DL-006 bypass aks holda) |
| LF11 | **HALTED origin lost** (restart'da resume qaerga?) | HALTED `origin` durable atribut; restart'da saqlanadi; resume faqat origin'ga | L-4, RR-2 | origin = durable Strategy Instance holati qismi | 🟠 HIGH |
| LF12 | **Stale snapshot promote** (Account reconcile bo'lmasdan live) | LIVE recovery: Capital reconcile (E1) AVVAL; ConnectionState ≠ CONNECTED bo'lsa snapshot yo'q (E1 I-017) | RR-5, E1 I-017 | Capital recovery (E1) lifecycle recovery (E2)'dan oldin | 🟠 HIGH |

---

## CRITICAL'lar — qayerga to'planadi

4 ta CRITICAL (LF4, LF6, LF9, LF10) — **promotion va termination chegaralarida**:

| CRITICAL | Ildiz | Himoya |
|----------|-------|--------|
| LF4 Missing RunResult | DL-008 bypass | Gate sharti (PASSING RunResult) |
| LF10 No bound Risk Policy | DL-006 bypass | Gate-2 sharti (I-005) |
| LF6 Retiring open position | Naked position | E1 exit lifecycle + RETIRED gate |
| LF9 FAILED open position | Naked position | FAILED → RETIRING (T24) |

→ E2'ning eng nozik joylari: **promotion gate'lar** (DL-008/DL-006 bypass) va **termination** (naked position). Ikkalasi ham E1 (exit lifecycle) + gate semantikasi bilan yopilgan.

---
*Keyingi: [E2_ARCHITECTURAL_PRESSURE_TEST](E2_ARCHITECTURAL_PRESSURE_TEST.md) — 7-agent red-team.*
