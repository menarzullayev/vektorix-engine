# ADR-006 — Two-class risk state; Drawdown HWM = durable local-authoritative Account state

**Status:** ✅ Accepted · **Sana:** 2026-06-20 · **Bog'liq:** ADR-003, ADR-004, RP-3/RA-4/DL-7, E3 Pressure Test (#1, #4, #5)
**Manba:** E3 Architectural Pressure Test — 3 mustaqil agent (DDD/failure/reliability) konvergensiyasi.

---

## Context

E3 dastlab **bir xil qoidani** uchala risk-state qismiga qo'lladi (RP-3/RA-4/DL-7): "exposure/daily-loss/drawdown = Account state, **broker-reconstructible**, restart'da broker truth'dan qayta hisoblanadi, event log yo'q (ADR-003)".

**Muammo (3 agent topdi):** bu uchchovi uchun **bir xil emas**:
- **Exposure** = Σ |entry−SL|×vol — joriy reconciled snapshot'ning sof funksiyasi → tiklanadi ✅
- **Daily-loss** = Σ realized P&L — broker close-deal history'dan → tiklanadi ✅
- **Drawdown HWM** = `peak_equity − equity`, bu yerda `peak_equity` = equity'ning running maksimumi — **unrealized swing'lar bilan boshqariladigan path-dependent high-water mark**. Broker faqat **joriy equity scalar** + realized deal history beradi; **equity time-series YO'Q**. Demak peak (ko'pincha hech qachon yopilmagan unrealized profit bilan o'rnatilgan) **broker truth'da mavjud emas**.

**Oqibat:** restart/reconnect'da recomputed peak = current equity → drawdown = 0 → **drawdown circuit jim qayta qurollanadi**. Bu legacy'ning #7 bo'shlig'i (dead drawdown circuit) — bu safar dead config emas, balki state-model peak'ni ko'ra olmaydi. Aynan E3 yopishi kerak bo'lgan sinf.

## Decision

**Risk state IKKI klassga bo'linadi:**

| Klass | A'zolar | Recovery |
|-------|---------|----------|
| **Broker-RECONCILED** | Exposure, Daily-Loss | Restart'da broker snapshot + deal-history'dan **qayta hisoblanadi** |
| **DURABLE LOCAL-AUTHORITATIVE** | **Drawdown HWM (peak_equity)** | Persisted Account state; restart'da **saqlanadi**, faqat **RAISE** qilinadi, hech qachon current equity'ga reset EMAS |

**Drawdown HWM qoidalari:**
1. `peak_equity` = durable Account attribute (Capital module), co-committed (E2 RR-1 transactional outbox), OrderIntent kabi (ADR-004).
2. **Monotone:** faqat oshadi; restart/reconnect `max(persisted_peak, current_equity)` — hech qachon faqat current_equity emas.
3. **Source gate:** peak faqat **CONNECTED + reconciled** equity'dan oshiriladi (DEGRADED/RECONCILING/stale equity peak'ni ratchet qilmaydi — E1 I-017/EM-5 bilan bir xil).
4. **HWM bazasi:** equity (unrealized-inclusive) yoki balance (realized-only) — bu **eksplitsit policy tanlovi**. Equity-based bo'lsa durability MAJBURIY (bu ADR). Balance-based bo'lsa deal-history'dan tiklanadi (qisman yopiladi), lekin yozilishi shart.

## Consequences

- ✅ **Yangi aggregate/BC EMAS** — `peak_equity` Account ichidagi durable attribute (ADR-004 OrderIntent precedent).
- ✅ **ADR-003 saqlanadi** (event sourcing EMAS) — peak baribir state (persisted scalar), event log emas. Lekin "hamma risk state broker-reconstructible" da'vosi **noto'g'ri edi** → two-class model bilan tuzatiladi.
- ✅ **Legacy drawdown bo'shlig'i yopiladi** — restart drawdown circuit'ni reset qilmaydi.
- ✅ RP-3/RA-4/DL-7 va RISK_AUDIT line 54 tuzatiladi (drawdown recompute ro'yxatidan chiqariladi).
- 🆕 RF13 (failure matrix): "Restart/reconnect Drawdown HWM reset → circuit jim qayta qurollanadi → CRITICAL capital-preservation bypass; mitigation = durable monotone peak".

## Alternatives

- **Bir xil qoida (hammasi broker-reconstructible):** rad etildi — drawdown HWM tiklanmaydi, circuit bypass.
- **Event sourcing (peak'ni event log'dan):** rad etildi (ADR-003) — broker authoritative; lokal event log phantom-truth.
- **Drawdown'ni butunlay tashlash:** rad etildi (DL-006 — kapital himoyasi).
