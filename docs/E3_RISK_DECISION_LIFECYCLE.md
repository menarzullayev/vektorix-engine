# E3 / Artefact 2 — Risk Decision Lifecycle

**Loyiha:** VektoriX · **Epic:** E3 — Risk Engine Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** PP-005 (Risk Before Execution), ADR-004 (OrderIntent), [E3_RISK_POLICY_SPEC](E3_RISK_POLICY_SPEC.md)
**Cheklov:** Kod yo'q.

> Signal'dan order'gacha to'liq lifecycle. RiskDecision = Risk Policy.evaluate'ning **immutable output VO** — u uzoq yashaydigan FSM emas, balki bitta baholashning natijasi. Lekin u OrderIntent (E1/ADR-004) yaratilishini boshqaradi.

---

## To'liq lifecycle (Signal → Execution)

```
Strategy (signal) ──► Risk Evaluation (Risk Policy, stateless) ──► RiskDecision (VO)
                                                                       │
            ┌──────────────────┬──────────────────┬───────────────────┤
        APPROVED          CONDITIONAL          REJECTED            HALTED
            │                  │                  │                   │
   OrderIntent yaratiladi  OrderIntent yaratiladi  (order yo'q)     (order yo'q)
   (as-requested)         (modified size)        log + audit       log + audit
            │                  │                  (terminal)        (system stop)
            └────────┬─────────┘
                     ▼
           OrderIntent.APPROVED (E1/ADR-004)
                     │ submit
                     ▼
           SUBMITTING → ... (E1 Order Lifecycle)
```

> **PP-005 zanjiri:** OrderIntent FAQAT APPROVED yoki CONDITIONAL RiskDecision'dan keyin yaratiladi. REJECTED/HALTED → order yo'q. **Bu yagona choke point** — bypass yo'q.

---

## RiskDecision states (VO outcome'lari)

| State | Ma'no | OrderIntent? | Audit |
|-------|-------|--------------|-------|
| **APPROVED** | Barcha gate o'tdi; sizing as-requested | ✅ yaratiladi (so'ralgan hajm) | RiskApproved event |
| **CONDITIONAL** | Approved, lekin **majburiy modifikatsiya** (hajm budjetga sig'adigan darajaga kamaytirildi) | ✅ yaratiladi (kamaytirilgan hajm) | RiskConditional event (original vs modified) |
| **REJECTED** | Per-signal gate fail (SL band, session, news, concurrent, strategy limit) | ❌ | RiskRejected event (qaysi gate) |
| **HALTED** | System-level stop faol (kill switch, daily loss cap, drawdown cap, ConnectionState ≠ CONNECTED) | ❌ | RiskHalted event (qaysi stop) |

> **CONDITIONAL** nega alohida (APPROVED'ga qo'shilmaydi)? Audit aniqligi uchun: "as-requested approved" va "capped-to-budget approved" farqlanishi kerak (PP-007). Muqobil: APPROVED + adjustment flag — lekin alohida state audit'ni tozaroq qiladi.

---

## REJECTED vs HALTED — muhim farq

| | REJECTED | HALTED |
|---|----------|--------|
| Daraja | Per-signal | System (Account-level) |
| Sabab | Bu signal limitdan o'tmadi | Account butun yangi entry uchun yopiq |
| Keyingi signal | Baholanadi (REJECTED bir signalga xos) | Ham HALTED (stop bartaraf bo'lmaguncha) |
| Recovery | — (signal o'tib ketdi) | Stop bartaraf (daily reset / drawdown review / reconnect / kill switch off) |

---

## Transition matrix (evaluation → decision → next)

| Holat / shart | Natija | Keyingi |
|---------------|--------|---------|
| Kill switch / daily-loss cap / drawdown cap / ConnectionState≠CONNECTED | **HALTED** | order yo'q; audit; signal log |
| SL band tashqari / session / news / margin fail | **REJECTED** | order yo'q; audit |
| concurrent limit / strategy limit / exposure cap (umuman sig'masa) | **REJECTED** | order yo'q; audit |
| exposure budjetga **qisman** sig'adi | **CONDITIONAL** | OrderIntent (kamaytirilgan); reserve commit |
| barcha gate o'tdi, budjet to'liq | **APPROVED** | OrderIntent (as-requested); reserve commit |
| (APPROVED/CONDITIONAL'dan keyin) | → OrderIntent.APPROVED | E1 Order Lifecycle |

> HALTED gate'lar **birinchi** baholanadi (system stop signal gate'laridan oldin) — RP Artefakt 1 ierarxiyasi.

---

## RiskDecision ↔ OrderIntent chegarasi (E3 ↔ E1)

| | RiskDecision (E3) | OrderIntent (E1/ADR-004) |
|---|-------------------|---------------------------|
| Nima | Risk baholash natijasi (VO, immutable) | Durable order Entity (Account-owned) |
| Yashash | Bitta baholash; audit record | APPROVED→…→FILLED/UNKNOWN/… |
| Bog'lanish | APPROVED/CONDITIONAL → OrderIntent yaratadi | RiskDecision ref + strategy_instance_id (ADR-005) |

> Exposure **reserve** APPROVED/CONDITIONAL paytida (E1 Exposure Ledger); **commit** fill'da; **release** reject/expire'da. Atomik (RP-7, I-013).

---

## Invariant'lar (Risk Decision)

| # | Invariant | Asos |
|---|-----------|------|
| RD-1 | OrderIntent faqat APPROVED/CONDITIONAL RiskDecision'dan keyin | PP-005, RP-1 |
| RD-2 | RiskDecision immutable VO; har biri audit event chiqaradi | PP-007, RP-2 |
| RD-3 | HALTED system-level (qaysi stop), REJECTED per-signal (qaysi gate) — farqlanadi | RP-5 |
| RD-4 | CONDITIONAL original + modified ikkalasini audit qiladi | PP-007 |
| RD-5 | Exposure reserve APPROVED/CONDITIONAL'da, commit fill'da, release reject/expire'da — atomik | I-013, RP-7 |
| **RD-6** | E3 RiskDecision.HALTED = **decision-layer outcome** (bu signal order olmaydi) — E2 lifecycle HALTED holatini **O'ZGARTIRMAYDI**. Daily/drawdown cap = Account risk-state flag; strategiyalar LIVE qoladi, lekin reset'gacha har signal HALTED decision oladi. (Decision layer ≠ lifecycle layer) | E3 Pressure Test R3 (#7), E2 L-4/L-13 |

---
*Keyingi: [E3_EXPOSURE_MODEL_SPEC](E3_EXPOSURE_MODEL_SPEC.md).*
