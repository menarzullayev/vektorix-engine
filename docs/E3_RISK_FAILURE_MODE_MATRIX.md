# E3 / Artefact 6 — Risk Failure Mode Matrix

**Loyiha:** VektoriX · **Epic:** E3 — Risk Engine Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** E3 Artefakt 1-5, E1 (broker truth), ADR-005 (attribution)
**Cheklov:** Kod yo'q. Failure-path first.

> Legacy kapitalni aynan Risk Boundary'da yo'qotadi. Har failure: **sabab · oqibat · detection · mitigation · severity.**

---

## Severity

🔴 CRITICAL = risk bypass / kapital yo'qotish / exposure corruption · 🟠 HIGH = duplicate/wrong sizing · 🟡 MEDIUM = stale/delayed

---

## Risk Failure Mode Matrix

| # | Failure | Sabab | Oqibat | Detection | Mitigation | Severity |
|---|---------|-------|--------|-----------|------------|----------|
| RF1 | **Duplicate signal** | Strategy bir signalni 2 marta yuboradi (retry/bug) | 2 OrderIntent → 2× exposure | Signal idempotency key (signal_id) | Duplicate signal_id → bir RiskDecision; 2-chi rad/no-op. OrderIntent idempotency (E1 OL-1') backstop | 🟠 HIGH |
| RF2 | **Stale signal** | Eski market data asosida signal (kechikkan) | Noto'g'ri narx/SL bo'yicha risk baholash | Signal data timestamp / sequence; data freshness gate | Signal data `staleness_threshold`dan eski → **REJECTED**. Freshness signal gate'da (RP ierarxiya 2) | 🟡 MEDIUM |
| RF3 | **Delayed market data** | Feed kechikdi (lekin keladi) | Risk eski narxda baholaydi | Tick age (E1 heartbeat) > threshold → DEGRADED | DEGRADED → reduce-only (E1 CS); freshness gate REJECT | 🟡 MEDIUM |
| RF4 | **Missing market data** | Feed butunlay yo'q | Risk baholay olmaydi (narx yo'q) | Data feed timeout | **HALTED** (data yo'q → yangi entry yo'q, RP-5); ConnectionState DEGRADED/RECONNECTING | 🟠 HIGH |
| RF5 | **Reconnect** | Broker uzilib qayta ulandi | Risk state (exposure/daily) stale | ConnectionState RECONNECTING→RECONCILING (E1) | Risk faqat CONNECTED+reconciled'da (E1 I-017); exposure/daily broker'dan qayta hisoblanadi | 🟠 HIGH |
| RF6 | **Broker mismatch** | Lokal exposure ≠ broker reality | Risk noto'g'ri budjetda qaror | Reconciliation (E1 Case A-E) | Exposure = reconciled positions (EM-2); mismatch → reconcile, ANOMALY → HALT | 🔴 CRITICAL |
| RF7 | **Reconcile lag** | Reconciliation hali tugamagan, signal keldi | Stale snapshot'da risk qaror | ConnectionState RECONCILING | RECONCILING → trading HALTED (E1 CS-3); risk decision yo'q reconcile tugaguncha | 🟠 HIGH |
| RF8 | **Exposure corruption** | Concurrent reserve race / partial commit | Exposure cap buziladi (over-exposure) | Reserve/commit ledger invariant (EM-3) | Reserve atomik, Account single-writer (I-013, RP-7); reserve/commit/release tranzaksion | 🔴 CRITICAL |
| RF9 | **Risk bypass attempt** | Order Risk Policy'siz brokerga (bug/malicious path) | Risk'siz exposure → kapital xavfi | Yagona choke point: OrderIntent faqat APPROVED/CONDITIONAL'dan (RD-1) | Arxitektura darajasida: send_order faqat OrderIntent'dan, OrderIntent faqat RiskDecision'dan. Exit orderlar (E1) faqat risk **kamaytiradi** (bypass to'g'ri) | 🔴 CRITICAL |
| RF10 | **Strategy race condition** | N strategiya 1 Account'da bir vaqtda signal | Ikkalasi stale snapshot'da reserve → cap breach (audit #6) | Reserve serialize (Account single-writer) | Exposure reserve atomik per-Account (I-013, RP-7, EM-3); reserve = serialized op | 🔴 CRITICAL |
| RF11 | **Daily reset boundary race** | Signal aynan reset instant'da | Qaysi kunga sanaladi noaniq | Boundary instant deterministik (DL-3) | Boundary = belgilangan instant; signal close time bo'yicha kunga (DL-5) | 🟡 MEDIUM |
| RF12 | **Drawdown cap stale equity** | Equity broker'dan kechikkan | Drawdown noto'g'ri hisoblanadi | ConnectionState; equity freshness | Drawdown = reconciled equity (broker truth); stale → HALT (RF5 bilan) | 🟠 HIGH |
| **RF13** | **Restart/reconnect Drawdown HWM reset** | peak_equity broker'dan tiklanmaydi (unrealized-driven; broker faqat current equity beradi) → recomputed peak = current equity → **drawdown circuit jim qayta qurollanadi** (legacy #7 bo'shlig'i) | Restart/reconnect; peak vs persisted mismatch | **ADR-006:** Drawdown HWM durable local-authoritative (persisted, monotone, RAISE-only); source-gate (faqat CONNECTED equity) | 🔴 CRITICAL |

---

## CRITICAL'lar — Risk Boundary'da to'planadi

5 ta CRITICAL (RF6, RF8, RF9, RF10) — **exposure truth va risk choke point**:

| CRITICAL | Ildiz | Himoya |
|----------|-------|--------|
| RF6 Broker mismatch | Exposure ≠ reality | Exposure = reconciled (E1) |
| RF8 Exposure corruption | Concurrent reserve | Atomik reserve (I-013) |
| RF9 Risk bypass | Order risk'siz | Yagona choke point (RD-1) |
| RF10 Strategy race | Stale snapshot reserve | Serialized reserve (Account single-writer) |

> **Asosiy kuzatuv:** legacy aynan shu yerda yiqilgan (drawdown dead config, no daily limit, no atomic exposure). E3 ularning hammasini **wired + atomik + reconciled** qiladi. Risk truth = Account (reconciled), risk choke point = arxitektura darajasida.

---
*Keyingi: [E3_ARCHITECTURAL_PRESSURE_TEST](E3_ARCHITECTURAL_PRESSURE_TEST.md) — 7-rol red-team.*
