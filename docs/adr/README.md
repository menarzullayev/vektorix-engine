# Architecture Decision Records (ADR)

VektoriX **arxitektura darajasidagi** qarorlari. Arxitektura fazasida boshlandi ([12_ARCHITECTURE](../12_ARCHITECTURE.md)).

> **Eslatma:** Foundation qarorlari [08_DECISION_LOG](../08_DECISION_LOG.md)da qoladi (DL-001…019) — **migratsiya qilinmaydi**. ADR'lar shu yerdan yangi boshlanadi (ADR-001 = birinchi arxitektura qarori). ADR'lar immutable — bekor qilingan ADR yangi ADR bilan almashtiriladi (eski "Superseded" deb belgilanadi, o'chirilmaydi).

## Registry

| ADR | Sarlavha | Holat | Sana |
|-----|----------|-------|------|
| [ADR-001](ADR-001-trading-lifecycle-core-context.md) | Trading Lifecycle = yagona Core Bounded Context (A-006 resolution) | ✅ Accepted | 2026-06-20 |
| [ADR-002](ADR-002-core-modular-monolith.md) | CORE ichida modular monolith (Strategy ↔ Capital + Shared Kernel) | ✅ Accepted | 2026-06-20 |
| [ADR-003](ADR-003-state-based-aggregates-events-as-audit.md) | State-based aggregates; Domain Events = audit/integration (ES emas) | ✅ Accepted | 2026-06-20 |
| [ADR-004](ADR-004-orderintent-account-entity.md) | OrderIntent = Account-owned persisted Entity (local-authoritative until reconciled) | ✅ Accepted | 2026-06-20 |
| [ADR-005](ADR-005-strategy-attribution.md) | Position & OrderIntent carry strategy_instance_id (per-instance flat predicate) | ✅ Accepted | 2026-06-20 |
| [ADR-006](ADR-006-two-class-risk-state.md) | Two-class risk state; Drawdown HWM = durable local-authoritative Account state | ✅ Accepted | 2026-06-20 |
| [ADR-007](ADR-007-duplicate-fill-resolution.md) | Duplicate-fill resolution (OrderIntent 1→N execution facts; FILLED_DEDUPED) | ✅ Accepted | 2026-06-21 |
| [ADR-008](ADR-008-persistence-substrate.md) | Persistence substrate (SQLite→Postgres; transactional outbox; state-snapshot recovery; Account single-writer) — **additive infra**, Core o'zgarmaydi | ✅ Accepted | 2026-06-21 |

## Format
Har ADR: **Status · Context · Decision · Consequences · Alternatives**.
