# E3 / Artefact 7 — Architectural Pressure Test

**Loyiha:** VektoriX · **Epic:** E3 — Risk Engine Validation · **Status:** DRAFT v1 (2026-06-20)
**Metod:** 7-rolli adversarial red-team (`wpm84eqe8`). Risk Engine'ni sindirishga urinish.
**Savol:** Risk Engine yangi Aggregate/BC majbur qiladimi? ADR-001..005 buziladimi?

---

## Red-team natijalari (7 rol)

| # | Rol | forcesChange | Verdikt | Severity | findingType |
|---|-----|--------------|---------|----------|-------------|
| 1 | DDD architect | REFINEMENT | ✅ PASS | HIGH | **Drawdown HWM not reconstructible** |
| 2 | Risk architect | REFINEMENT | ✅ PASS | HIGH | reserve→commit adopt-path drift |
| 3 | Trading systems | REFINEMENT | ✅ PASS | HIGH | adopted-position over-cap |
| 4 | Failure engineer | REFINEMENT | ✅ PASS | HIGH | Drawdown HWM source-gate (DEGRADED/stale) |
| 5 | Reliability engineer | REFINEMENT | ✅ PASS | HIGH | **Drawdown HWM crash-recovery** |
| 6 | Red-team reviewer | REFINEMENT | ✅ PASS | **CRITICAL** | commit-basis cap divergence |
| 7 | Domain auditor | REFINEMENT | ✅ PASS | HIGH | HALTED semantics collision (E3↔E2) |

> 🟢 **7/7 PASS. Hech bir STRUCTURAL break. Risk yangi Aggregate Root yoki Bounded Context majbur qilMADI.** ADR-001..005 hammasi turdi.

---

## Core E3 hipoteza — VALIDATED

| Da'vo | Holat |
|-------|-------|
| Risk Policy = stateless Domain Service | ✅ — RP-2 turdi; Account snapshot bo'ylab mediated coupling (ADR-002), hidden reach-in emas |
| Risk State (exposure/daily/drawdown) = Account holati | ✅ — alohida Risk aggregate/BC kerak emas (7/7) |
| Account God-aggregate emas | ✅ — exposure/daily = broker truth'ning sof derivatsiyasi; single-writer coherent |
| Exposure truth = Account | ✅ — EM-1 turdi |

> ADR-004 (OrderIntent[]+Position[] Account ichida) "xavfli seam'larni strukturasiz yopish"ni mumkin qildi — bu E3'da ham ishladi.

---

## Topilgan refinement'lar (kod yozishdan OLDIN)

### 🔴 R1 (HIGH, 3 agent konvergensiyasi) — Drawdown HWM broker'dan tiklanmaydi (#1, #4, #5)
**Muammo:** `peak_equity` = equity'ning running maksimumi — **unrealized swing**'lar bilan boshqariladi. Broker faqat **joriy equity scalar** + **realized deal history** beradi, equity time-series EMAS. Restart/reconnect'da: recomputed peak = current equity → **drawdown = 0** → drawdown circuit **jim qayta qurollanadi**. Bu legacy'ning aynan #7 bo'shlig'i (dead drawdown circuit) — bu safar dead config emas, balki **state-reconstruction modeli peak'ni ko'ra olmaydi**.

**Dalil:** RA-4 + RP-3 + DL-7 "exposure/daily/drawdown = broker reconstructible" deydi. Lekin exposure (snapshot'dan) ✅ va daily-loss (deal history'dan, DL-4) ✅ tiklanadi — drawdown HWM (unrealized-driven peak) ❌ tiklanmaydi.

**Yechim → ADR-006 (two-class risk state):**
- broker-RECONCILED (exposure, daily-loss) — snapshot+history'dan qayta hisoblanadi.
- **DURABLE-LOCAL-AUTHORITATIVE (Drawdown HWM peak)** — persisted, monotone, co-committed (RR-1), restart'da faqat **RAISE** (current equity'ga reset EMAS). Bu ADR-004'ning OrderIntent local-authoritative pattern'ining ikkinchi instance'i.
- **Source gate (#4):** peak faqat CONNECTED+reconciled equity'dan oshiriladi (DEGRADED/stale rad).
- RA-4/RP-3/DL-7/RISK_AUDIT line 54 tuzatiladi (drawdown recompute ro'yxatidan chiqariladi).
- RF13 qo'shiladi.

### 🔴 R2 (CRITICAL) — Commit-basis cap divergence + adopt-path (#6, #2, #3)
**Muammo:** exposure_cap faqat bir marta, **RESERVE**'da, signal'ning **estimated** |entry−SL|'da tekshiriladi. COMMIT (fill) va reconciliation (Case C/D SL change, Case A adopt) **actual** exposure'ni cap'dan oshirishi mumkin — qayta tekshirilmaydi. Case A adopt → reserve'siz to'g'ridan commit → defined-nowhere over-cap holat.

**Yechim:**
- **ADOPT→COMMIT** transition (E1 Case A: reserve'siz commit) — exposure budget lifecycle'ga.
- **Commit-time/reconcile-time cap re-check** (EM-7/RP-8): FILLED→COMMIT'da va Case C/D'da Σ committed ≤ cap qayta tekshiriladi (broker-reconciled qiymatlar).
- **OVER_CAP / reduce-only** Account holati: committed > cap bo'lsa (adopt yoki overshoot) → yangi entry yo'q (HALTED-like), mavjud managed, alert.

### 🟠 R3 (HIGH) — HALTED semantics collision (#7)
**Muammo:** E3 RiskDecision.HALTED (per-evaluation VO, Account-scoped) vs E2 Strategy Instance HALTED (durable lifecycle state, origin bilan) vs L-13 (Account→instance HALT projection, faqat ConnectionState uchun). Daily/drawdown cap HALT Account-wide → ikkala strategiya ham HALTED decision oladi.

**Yechim:** E3 RiskDecision.HALTED = **decision-layer outcome** (bu signal order olmaydi) — E2 lifecycle holatini O'ZGARTIRMAYDI. Daily/drawdown cap = Account risk-state flag; strategiyalar LIVE qoladi, lekin reset'gacha har signal HALTED decision oladi. Layer'lar ajratiladi (decision ≠ lifecycle). Yangi invariant.

---

## YAKUNIY VERDIKT

> ## ⚠️ CONDITIONAL PASS → (gap closure'dan keyin) ✅ FULL PASS
>
> **Core arxitektura (ADR-001..005) VALIDATED** — Risk yangi Aggregate/BC majbur qilmadi. Risk Policy = stateless Service, Risk State = Account holati — to'g'ri.
>
> 7/7 red-team PASS. 3 refinement (1 CRITICAL) kod yozishdan oldin topildi:
> - 🔴 R1 Drawdown HWM durability → **ADR-006** (two-class risk state)
> - 🔴 R2 Commit-time cap re-check + adopt-path → EM-7/RP-8 + OVER_CAP state
> - 🟠 R3 HALTED semantics (E3 decision ≠ E2 lifecycle)

**E3 muvaffaqiyati:** Risk Engine bosim ostida turdi, VA legacy'ning aynan drawdown-circuit bo'shlig'i (bu safar state-model sababli) + commit-basis over-cap **kod yozishdan oldin** topildi. Aynan E3'ning vazifasi.

---
*Manba: adversarial workflow wpm84eqe8 (7 rol, 600k token). Kod yozilmadi.*
