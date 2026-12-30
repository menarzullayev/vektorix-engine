# E2 / Artefact 2 — Lifecycle Transition Matrix

**Loyiha:** VektoriX · **Epic:** E2 — Strategy Lifecycle Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** [E2_LIFECYCLE_STATE_MACHINE_SPEC](E2_LIFECYCLE_STATE_MACHINE_SPEC.md), L-1…L-9
**Cheklov:** Kod yo'q.

> To'liq `from → to` jadval. ✅ = allowed, ❌ = forbidden. Har allowed transition uchun: invariant + sabab (pastda).

---

## Transition grid (row = FROM, col = TO)

Qisqartmalar: IDEA, BKT (BACKTESTING), BKC (BACKTEST_COMPLETE), PPT (PAPER_TRADING), PPC (PAPER_COMPLETE), LIVE, HALT (HALTED), RTG (RETIRING), RTD (RETIRED), FAIL (FAILED), ARC (ARCHIVED).

| FROM ↓ \ TO → | IDEA | BKT | BKC | PPT | PPC | LIVE | HALT | RTG | RTD | FAIL | ARC |
|---------------|------|-----|-----|-----|-----|------|------|-----|-----|------|-----|
| **IDEA**      | —    | ✅ T1 | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ T2 | ✅ T3 |
| **BKT**       | ❌   | —   | ✅ T4 | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ T5 | ❌ |
| **BKC**       | ❌   | ✅ T6 | —  | ✅ T7 | ❌ | ❌❗| ❌ | ❌ | ❌ | ❌ | ✅ T8 |
| **PPT**       | ❌   | ❌  | ❌ | —   | ✅ T9 | ❌ | ✅ T10 | ✅ T11 | ❌ | ✅ T12 | ❌ |
| **PPC**       | ❌   | ❌  | ❌ | ✅ T13 | — | ✅ T14 | ❌ | ❌ | ❌ | ❌ | ✅ T15 |
| **LIVE**      | ❌   | ❌  | ❌ | ❌ | ❌ | —   | ✅ T16 | ✅ T17 | ❌ | ✅ T18 | ❌ |
| **HALT**      | ❌   | ❌  | ❌ | ✅ T19a | ❌ | ✅ T19b | — | ✅ T20 | ❌ | ✅ T21 | ❌ |
| **RTG**       | ❌   | ❌  | ❌ | ❌ | ❌ | ❌ | ❌ | —   | ✅ T22 | ❌ | ❌ |
| **RTD**       | ❌   | ❌  | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | —   | ❌ | ✅ T23 |
| **FAIL**      | ❌   | ❌  | ❌ | ❌ | ❌ | ❌ | ❌ | ✅ T24 | ❌ | — | ✅ T25 |
| **ARC**       | ❌   | ❌  | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | — |

❗ **BKC → LIVE** — eng muhim taqiq (L-3, DL-008): state machine'da yo'l **yo'q**.

---

## Allowed transitions — invariant + sabab

| # | From → To | Trigger | Invariant | Sabab |
|---|-----------|---------|-----------|-------|
| T1 | IDEA → BKT | Human: start backtest | — | Lifecycle boshlanishi |
| T2 | IDEA → FAIL | Config invalid / strategiya yuklanmadi | L-5 | Yaroqsiz strategiya |
| T3 | IDEA → ARC | Human: abandon | L-9 | G'oya tark etildi (pozitsiya yo'q) |
| T4 | BKT → BKC | Backtest tugadi, RunResult PASS | L-2, I-016 | Backtest o'tdi |
| T5 | BKT → FAIL | Backtest xato / RunResult FAIL | L-5 | Backtest muvaffaqiyatsiz |
| T6 | BKC → BKT | Human: re-run (yangi param) | — | Qayta sinash |
| T7 | BKC → PPT | **Gate-1**: PASSING BACKTEST RunResult + human | **L-2** | Paper'ga promote |
| T8 | BKC → ARC | Human: abandon | L-9 | Tark etish (pozitsiya yo'q) |
| T9 | PPT → PPC | Paper davri tugadi (human qaror) | — | Paper yakunlandi |
| T10 | PPT → HALT | Human / Risk Engine / ConnectionState | L-4 | Pauza; origin=PAPER saqlanadi |
| T11 | PPT → RTG | Human: stop (paper pozitsiyalar bor) | L-5 | To'xtatish + tozalash |
| T12 | PPT → FAIL | Kritik xato | L-5 | Paper muvaffaqiyatsiz |
| T13 | PPC → PPT | Human: extend paper | — | Paper uzaytirildi |
| T14 | PPC → LIVE | **Gate-2**: PASSING PAPER RunResult + **human approval** + bound Risk Policy | **L-1, L-6** | Live'ga promote |
| T15 | PPC → ARC | Human: abandon | L-9 | Tark etish |
| T16 | LIVE → HALT | Human / Risk Engine / ConnectionState | L-4 | Pauza; origin=LIVE saqlanadi |
| T17 | LIVE → RTG | Human: retire (pozitsiyalar bor) | L-5 | To'xtatish + tozalash |
| T18 | LIVE → FAIL | Kritik xato | L-5 | Live muvaffaqiyatsiz |
| T19a | HALT → PPT | Human: resume (origin=PAPER) | **L-4** | Origin'ga qaytish |
| T19b | HALT → LIVE | Human: resume (origin=LIVE) + Risk Policy bound | **L-4, L-6** | Origin'ga qaytish |
| T20 | HALT → RTG | Human: stop | L-5 | To'xtatish |
| T21 | HALT → FAIL | Kritik xato | L-5 | Muvaffaqiyatsiz |
| T22 | RTG → RTD | Barcha pozitsiyalar flat (E1 exit lifecycle) | **L-5** | Tozalash tugadi |
| T23 | RTD → ARC | Cold storage'ga | L-9 | Terminal record |
| T24 | FAIL → RTG | **Ochiq pozitsiya bor** → majburiy tozalash | **L-5** | Naked position taqiqlanadi |
| T25 | FAIL → ARC | Ochiq pozitsiya **yo'q** | L-5 | Terminal |

---

## Forbidden transitions — kritik (sabab bilan)

| ❌ Forbidden | Invariant | Sabab |
|-------------|-----------|-------|
| **BKC → LIVE** (va IDEA/BKT/PPT → LIVE) | L-3, DL-008 | Paper majburiy — state machine'da yo'l yo'q (arxitektura darajasida) |
| HALT → ARC (to'g'ridan) | L-5, I-004 | Ochiq pozitsiya bo'lishi mumkin → RETIRING majburiy |
| FAIL → ARC (ochiq pozitsiya bilan) | L-5 | Naked position taqiq — RETIRING orqali |
| RTG → LIVE/PPT | — | RETIRING boshlangach orqaga yo'q |
| RTD/ARC → har qanday active | L-9, I-001 | Qayta tirilish yo'q (clone → yangi IDEA) |
| LIVE → PPT/BKT | — | Orqaga downgrade yo'q (yangi instance kerak) |
| HALT → noto'g'ri origin | L-4 | resume faqat origin holatiga |

---

## Matrix invariant tekshiruvi

| Tekshiruv | Holat |
|-----------|-------|
| Har state'ning kamida 1 kirish + 1 chiqishi bor (ARCHIVED'dan tashqari — terminal) | ✅ Dead state yo'q |
| Har active holat (PPT, LIVE) HALTED + RETIRING + FAILED'ga chiqa oladi | ✅ Tiqilib qolish yo'q |
| Har terminal-bo'lmagan holatdan ARCHIVED'ga yo'l bor (to'g'ridan yoki RTG→RTD orqali) | ✅ Orphan yo'q |
| BACKTEST→LIVE yo'li yo'q (matrix bo'ylab) | ✅ DL-008 majburlangan |
| Ochiq pozitsiya bilan ARCHIVED yo'li yo'q | ✅ Naked position himoyasi |

---
*Keyingi: [E2_PROMOTION_GATE_SPEC](E2_PROMOTION_GATE_SPEC.md) — Gate-1/Gate-2 semantikasi.*
