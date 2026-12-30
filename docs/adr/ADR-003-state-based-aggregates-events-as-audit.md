# ADR-003 — State-based aggregates; Domain Events = audit/integration (Event Sourcing EMAS)

**Status:** ✅ Accepted · **Sana:** 2026-06-20 · **Bog'liq:** O-3, D-5, I-010, I-011, AC-7, ADR-001, [12_ARCHITECTURE](../12_ARCHITECTURE.md)

---

## Context

O-3: Domain Events truth (event-sourced) mi yoki audit-log (projection) mi?

**Hal qiluvchi taranglik — D-5 bilan zidlik:**
```
Event Sourcing deydi:        Sizning domeningiz (D-5) deydi:
  Event Log = Truth            Broker State = Truth
  Aggregate State = Projection Account Aggregate = Projection
```

Misol (phantom closure sinariosi):
```
MT5 └─ Position #123
VektoriX disconnect → brokerda SL urildi, position yopildi
VektoriX qayta ulandi
→ Event Log haqiqat EMAS; haqiqat broker ichida
```

Account/Capital tomonida to'liq Event Sourcing **konseptual ravishda noto'g'ri model** — chunki haqiqat brokerda, lokal event log'da emas.

## Decision

> **Aggregatlar state-based.** Joriy holat = lokal truth (brokerga qarshi reconciled). **Domain Events** emit qilinadi, lekin ular **immutable audit record + integration message** — truth EMAS. **Event Sourcing ishlatilmaydi** (aggregat holati event'lardan tiklanmaydi). **Broker = trading state uchun authoritative source of truth bo'lib qoladi.**

Domain Events (audit/integration uchun):
```
StrategyPromotedToPaper/Live · SignalGenerated · RiskApproved/Rejected
OrderSubmitted · PositionOpened/Closed · FlattenExecuted
ConnectionLost/Restored · StrategyStateChanged · KillSwitchToggled
```
Bu event'lar **Monitoring, Telegram, Audit Trail, Metrics** uchun. **Account/Position/Margin holati ular orqali rebuild qilinmaydi.**

## Consequences

**Ijobiy:**
- ✅ **D-5 bilan to'liq mos** — broker authoritative, reconciliation modeli buzilmaydi.
- ✅ **Phantom closure fix saqlanadi** (I-010/I-011, AC-7) — forensic audit #1 CRITICAL qayta ochilmaydi.
- ✅ Event store / snapshot / versioning / replay murakkabligi YO'Q.
- ✅ Monitoring BC uchun event stream mavjud (PP-007, DL-012).
- ✅ MVP uchun bitta persistence/debug/invariant modeli.

**Cheklov/savdo:**
- Time-travel / full replay yo'q (maqbul — aniq biznes ehtiyoj chiqsa qayta ochiladi).

## Alternatives

- **Event Sourcing (truth):** rad etildi — D-5 bilan zid (broker authoritative), event store murakkabligi.
- **Hybrid (Strategy ES, Capital state-based):** rad etildi — MVP'da 2 xil persistence/debug/invariant modeli, foyda deyarli yo'q. Strategy lifecycle oddiy state machine; uni ES qilishning biznes qiymati hozir ko'rinmaydi.
