# E5 / Story 1 — Monitoring Truth Model

**Loyiha:** VektoriX · **Epic:** E5 — Monitoring & Control Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** ADR-001 (Monitoring & Control = supporting context), ADR-003 (Domain Events = audit/integration, ES yo'q), PP-007, E4 (UNKNOWN = honest)
**Cheklov:** Kod yo'q. Telegram bot/infra/schema yo'q.

> Markaziy savol: *Monitoring qatlami Founder'ni noto'g'ri ma'lumot asosida noto'g'ri qarorga olib kelmaydimi?* Asosiy javob: **Monitoring = projection, truth EMAS — va u o'z noaniqligini (staleness, UNKNOWN, disconnection) HECH QACHON yashirmaydi.**

---

## Ta'riflar

| Termin | Ta'rif | Authoritative? |
|--------|--------|----------------|
| **Truth** | Core (broker-reconciled): Account, Strategy Instance, OrderIntent, Position, Risk State | ✅ (ADR-003) |
| **Audit** | Sodir bo'lgan narsaning **immutable record**i (Domain Events) — alert va forensics manbai | ✅ (record sifatida) |
| **Monitoring** | Core truth + Domain Events ustidagi **READ projection** (status, dashboard) | ❌ — eventual, lag qilishi mumkin |
| **Alert** | Domain Event'dan hosil qilingan **push** notification (insonni xabardor qilish) | ❌ — projection |
| **Projection** | Display uchun read model (eventually-consistent) | ❌ |

```
Core (TRUTH, broker-reconciled)
   │ emit Domain Events (audit/integration, ADR-003)
   ▼
Monitoring & Control (SUPPORTING context, ADR-001)
   ├─ Audit Trail (immutable record — PP-007)
   ├─ Projection (status/dashboard — eventual, lag mumkin)
   └─ Alerts (push — Telegram, unreliable channel)
        ▲ Control commands (HALT/RESUME/FLATTEN) Core'ga kiradi
```

---

## Uchta asosiy printsip

### P1 — Monitoring HECH QACHON authoritative emas
Kapitalga ta'sir qiluvchi qarorlar **Core** tomonidan majburlanadi, monitoring tomonidan emas. Monitoring o'chsa/lag qilsa ham Core xavfsizlikni saqlaydi (auto-halt on disconnect, server-side stops). Monitoring = oyna, dvigatel emas.

### P2 — Uncertainty HECH QACHON yashirilmaydi
Monitoring o'z **freshness**ini (timestamp, ConnectionState) ko'rsatadi va noaniqlikni (UNKNOWN orderlar, reconcile mismatch, disconnection) **eksplitsit** qiladi. UNKNOWN hech qachon aniq holatga collapse qilinmaydi (E4 halolligini buzmaydi).

### P3 — Control channel ishonchsiz — xavfsizlik unga bog'liq emas
Telegram lag/drop/unavailable bo'lishi mumkin. Shuning uchun:
- Xavfsizlik Core-enforced (auto-halt, kill-switch state — Telegram delivery'ga bog'liq emas).
- Inson alert'ni ko'rmasa ham Core himoya qiladi.
- Control komandalar **idempotent + authorized + replay-protected** (Story 2/5).

---

## Founder noto'g'ri qarorining oldini olish

| Xavf | Truth-model himoyasi |
|------|----------------------|
| Stale status'da qaror | Status doim **stamped** (timestamp + ConnectionState + UNKNOWN count) — eskirgani ko'rinadi (MT-1) |
| UNKNOWN order "muvaffaqiyatli" deb ko'rsatilsa | UNKNOWN **eksplitsit** ko'rsatiladi, aniq holatga collapse YO'Q (MT-2) |
| Disconnect yashirilsa | ConnectionState ≠ CONNECTED **ko'rinadi** (degraded/halt banner) (MT-3) |
| Reconcile mismatch yashirilsa | ANOMALY eksplitsit alert + status (MT-4) |
| Alert kelmadi → "hammasi joyida" deb o'ylash | Heartbeat + "last update" timestamp — sukunat ≠ xavfsizlik (MT-5) |

---

## Truth darajalari (xulosa)

```
┌──────────────────────────────────────────────────────────┐
│ CORE TRUTH (authoritative, broker-reconciled)             │
│   Account · Strategy Instance · OrderIntent · Position     │
│   · Risk State                                             │
└───────────────────────┬──────────────────────────────────┘
            Domain Events │ (audit/integration, ADR-003)
                          ▼
┌──────────────────────────────────────────────────────────┐
│ MONITORING PROJECTION (NOT authoritative, can lag)        │
│   freshness-stamped · uncertainty-explicit · never hides   │
│   UNKNOWN / disconnection / mismatch                       │
└──────────────────────────────────────────────────────────┘
```

---

## Invariantlar (Monitoring Truth)

| # | Invariant | Asos |
|---|-----------|------|
| MT-1 | Har projection/status **freshness-stamped** (timestamp + ConnectionState + UNKNOWN count) | P2 |
| MT-2 | UNKNOWN hech qachon aniq holatga collapse qilinmaydi — eksplitsit ko'rsatiladi | E4 ET4-3, P2 |
| MT-3 | ConnectionState ≠ CONNECTED monitoring'da ko'rinadi (degraded banner) | E1, P2 |
| MT-4 | Reconcile ANOMALY/mismatch eksplitsit alert + status'da | E1 RC-1, P2 |
| MT-5 | Heartbeat + "last update" — sukunat xavfsizlik deb o'qilmaydi | P2 |
| MT-6 | Monitoring authoritative emas — Core truth'ni o'zgartirmaydi (read-only projection) | P1, ADR-001 |
| MT-7 | Xavfsizlik Core-enforced — monitoring/Telegram delivery'ga bog'liq emas | P3 |
| **MT-8** | **Circuit-state ko'rinadi:** Core circuit-transition Domain Event chiqaradi (DailyLoss/Drawdown CircuitOpened/Closed/Rearmed — cap-crossing event-producing, per-signal RiskHalted emas); /status "halt state"ni mustaqil sabablarga ajratadi (kill-switch \| ConnectionState \| daily-circuit \| drawdown-circuit) + peak_equity freshness | **E5 PT R1 CRITICAL, legacy #7 monitoring qatlamida** |
| **MT-9** | **Per-row freshness:** har Core item reconciliation holati bilan; DEGRADED pozitsiya open/closed'ni **UNVERIFIED**. Hech bir Core state o'z reconciliation holatidan ishonchliroq ko'rsatilmaydi (MT-2 kengaytirildi: UNKNOWN order + stale position) | E5 PT R3 |
| **MT-10** | **Liveness independence:** Founder-facing liveness projection subscriber'dan MUSTAQIL (Core-anchored dead-man's-switch); freshness = Core event time; event-stream sequence gap aniqlash | E5 PT R6 |
| **MT-11** | **Audit ≠ alert:** audit Core-side durable (E2 RR-1 outbox), alert dispatch'dan downstream EMAS; dropped alert ≠ dropped audit | E5 PT R7 |

---
*Keyingi: [E5_HUMAN_OVERRIDE_SPEC](E5_HUMAN_OVERRIDE_SPEC.md).*
