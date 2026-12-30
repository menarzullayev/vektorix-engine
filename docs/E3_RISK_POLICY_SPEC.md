# E3 / Artefact 1 — Risk Policy Spec

**Loyiha:** VektoriX · **Epic:** E3 — Risk Engine Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** DL-006 (Capital Preservation First), PP-005 (Risk Before Execution), D-3 (Risk Policy = Domain Service), ADR-002/004/005, I-005/I-012/I-013, E1 (Exposure Ledger)
**Cheklov:** Kod yo'q.

> Markaziy arxitektura qarori: **Risk Policy = stateless Domain Service + Risk Parameters (VO).** Risk STATE (exposure, daily loss, drawdown) = **Account aggregat holati** (Capital module), broker truth bilan reconciled. Risk Engine = Policy (qoidalar) Account state (holat) ustida.

```
Risk Parameters (VO)      Risk State (Account aggregat ichida)
─────────────────────     ──────────────────────────────────
limits config             Exposure Ledger · Daily Loss Accum · Drawdown HWM
(o'zgarmas, tuninglanadi)  (broker truth bilan reconciled)
        │                            │
        └────────► Risk Policy (Domain Service, STATELESS) ◄──┘
                   evaluate(signal, account_risk_snapshot) → RiskDecision
```

---

## Nega yangi aggregat EMAS (oldindan)

Exposure, daily loss, drawdown — hammasi Account'ning broker truth'idan (positions, balance, equity) **hosil bo'ladi / reconciled**. Ularni alohida aggregatga ajratish → Account invariantlari ikki aggregatga bo'linadi → exposure-check + position-open cross-aggregate transaction (E1 phantom-closure sinfini qaytaradi). Shuning uchun **Risk State = Account state**, **Risk Policy = stateless Service**. ADR-002 saqlanadi.

---

## Risk limitlar — trigger / action / recovery

| Limit | Ta'rif | Truth manbai | Trigger | Action | Recovery |
|-------|--------|--------------|---------|--------|----------|
| **Position sizing** | risk_per_trade × equity / SL_distance | Account equity (broker) + signal SL | Har signal | Lot hisoblanadi; budjetga sig'masa CONDITIONAL (kamaytirish) yoki REJECTED | — |
| **Max exposure** (per-Account) | Jami risk-to-stop ≤ exposure_cap × equity | Account Exposure Ledger (E1) | Har signal evaluate | Sig'masa → REJECTED yoki CONDITIONAL (sig'adigan hajmga) | Pozitsiya yopilganda budjet bo'shaydi |
| **Max concurrent positions** | Ochiq pozitsiyalar soni ≤ N | Account Position[] (reconciled) | Har signal | Limitda → REJECTED | Pozitsiya yopilganda |
| **Max loss per trade** | Bitta trade SL = fixed risk (E1: $5 band) | Signal SL + sizing | Har signal | SL band'dan tashqarida → REJECTED | — |
| **Max daily loss** | Kunlik realized loss ≤ daily_loss_cap | Account Daily Loss Accum (E3 Artefakt 4) | Har signal + close | Cap'ga yetdi → **HALTED** (yangi entry yo'q) | Kunlik reset'da |
| **Max account drawdown** | (peak_equity − equity) ≤ drawdown_cap | Account Drawdown HWM | Har signal + equity update | Cap'ga yetdi → **HALTED** + risk override (legacy'da dead edi) | Inson review / yangi peak |
| **Strategy limits** | Per-strategy max exposure / max loss | Account state, strategy_instance_id filter (ADR-005) | Har signal (o'sha strategiya) | Strategiya limiti → REJECTED (faqat o'sha strategiya) | O'sha strategiya pozitsiyasi yopilganda |
| **Portfolio limits** | Strategiyalar bo'ylab jami (per-Account) | Account aggregat (I-012) | Har signal | Account-level cap (max exposure bilan bir xil) | — |

> **Daily loss + drawdown = HALTED** (system-level stop, per-signal REJECT emas) — bu legacy'ning eng katta bo'shlig'i edi (audit: drawdown circuit dead config). E3 ularni **wired** qiladi.

---

## Limit ierarxiyasi (baholash tartibi)

```
1. SYSTEM gate'lar (HALTED bo'lsa to'xta):
   ├─ kill switch faol?
   ├─ ConnectionState ≠ CONNECTED? (E1 I-017 — stale snapshot'da risk yo'q)
   ├─ daily loss cap yetilgan?
   └─ drawdown cap yetilgan?
        ↓ biror HALT → RiskDecision = HALTED (yangi entry yo'q)
2. SIGNAL gate'lar (per-signal REJECT):
   ├─ SL band (max loss per trade)
   ├─ session/news/margin (E1 filters)
   └─ market data freshness (Artefakt 6)
3. EXPOSURE gate'lar (Account budjet):
   ├─ max concurrent positions
   ├─ strategy exposure limit (ADR-005 filter)
   └─ account/portfolio exposure cap (reserve)
4. SIZING:
   └─ budjetga sig'sa APPROVED; qisman sig'sa CONDITIONAL (kamaytirilgan); sig'masa REJECTED
```

---

## Risk Parameters (VO) — joy

| Parametr | Daraja | Joy |
|----------|--------|-----|
| risk_per_trade, exposure_cap, max_concurrent | Account / Strategy | Risk Parameters VO, Strategy Instance'ga bound (I-005, L-6) |
| daily_loss_cap, drawdown_cap | Account | Risk Parameters VO (Account-level) |
| SL band (floor/ceiling) | Account | Risk Parameters VO (E1 stop_loss) |

> Risk Parameters = **immutable VO** (RunResult kabi). Aniq sonlar = policy (product emas). LIVE'ga bound Risk Policy shart (I-005, L-6, Gate-2).

---

## Invariant'lar (Risk Policy)

| # | Invariant | Asos |
|---|-----------|------|
| RP-1 | Har signal Risk Policy'dan o'tadi; bypass yo'q (entry orderlar) | PP-005, DL-006 |
| RP-2 | Risk Policy stateless — har baholash account_risk_snapshot funksiyasi | D-3 |
| RP-3 | Risk State = Account holati, **two-class (ADR-006):** exposure+daily-loss broker-RECONCILED; Drawdown HWM durable local-authoritative (restart'da RAISE-only, source-gate: faqat CONNECTED equity'dan) | ADR-002/003/006, E1 |
| **RP-8** | exposure_cap COMMIT-time va reconcile-time (Case C/D/A) qayta tekshiriladi (broker-reconciled qiymatlar); committed > cap → **OVER_CAP / reduce-only** Account holati (yangi entry yo'q, mavjud managed, alert) | E3 Pressure Test R2 (#6/#3), I-012 |
| RP-4 | LIVE'da bound Risk Policy shart | I-005, L-6 |
| RP-5 | daily loss / drawdown cap → HALTED (system stop), per-signal REJECT emas | DL-006, legacy gap |
| RP-6 | Per-strategy limitlar strategy_instance_id filter orqali (ADR-005) | ADR-005, L-11 |
| RP-7 | Exposure check + reserve atomik (Account darajasida, concurrent strategiyalar) | I-013, E1 RC-7 |

---
*Keyingi: [E3_RISK_DECISION_LIFECYCLE](E3_RISK_DECISION_LIFECYCLE.md).*
