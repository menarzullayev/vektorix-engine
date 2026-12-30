# ADR-007 — Duplicate-fill resolution (OrderIntent 1→N execution facts; FILLED_DEDUPED)

**Status:** ✅ Accepted · **Sana:** 2026-06-21 · **Bog'liq:** ADR-004 (OrderIntent identity = key), ADR-005, E1 RC-7, E1 3b (exit), E4 Pressure Test (#1)
**Manba:** E4 Architectural Pressure Test — red-team #1 (DDD architect).

---

## Context

ADR-004: OrderIntent = durable Account-owned Entity, **identity = idempotency key**. E4 ER4-4: non-idempotent broker (MT5) residual → bir intent key → **2 real fill / 2 position** bo'lishi mumkin (F4 in-flight window).

**Muammo:** "Identity = key" + "bir key → 2 reality" = data-model ziddiyat. Bitta OrderIntent Entity ikkita FILLED position'ga map bo'la olmaydi. ER4-4 faqat **detection** beradi ("dedup + alert"), lekin: (a) qaysi position'ni saqlash, qaysisini flatten; (b) OrderIntent qaysi terminal holatga o'tadi; (c) dedup-flatten qaytarib bo'lmas broker side-effect, lekin RC-7 "interim discard" deydi — qanday muvofiqlashtiriladi.

## Decision

**OrderIntent 1→N execution-fact modeli (duplicate uchun):**

1. **DiscoveredTickets VO** — OrderIntent reconcile'da o'z key'i bilan topilgan **barcha** broker ticket(lar)ni saqlaydi (odatda 1; duplicate'da N>1). Value Object, OrderIntent ichida (Account aggregat).
2. **FILLED_DEDUPED** — OrderIntent yangi terminal holat: duplicate aniqlandi va remediatsiya boshlandi.
3. **Selection rule (deterministik):** N position'dan **bittasi saqlanadi** — eng erta deal timestamp (yoki reserved exposure'ga eng mos); ortig'i **flatten**.
4. **Remediation-exit RC-7'dan tashqarida:** dedup-flatten = E1 3b exit (ticket-bound, reversal-guarded). Uning write-ahead (CLOSE_APPROVED/SUBMIT_ATTEMPTED) **RC-7 all-or-nothing'dan tashqari** durable yoziladi (yuborilgan close = qaytarib bo'lmas side-effect, interim work emas). Flatten CLOSE_UNKNOWN bo'lsa → session outcome = **ANOMALY → keyingi RECONCILING'da 2-pass re-resolve** (E1 3b + F7 pattern).

```
reconcile: OrderIntent[K] key-lookup → DiscoveredTickets = {T1, T2}  (duplicate!)
   → selection: keep T1 (earliest), flatten T2 (E1 3b exit)
   → OrderIntent[K] → FILLED_DEDUPED (bound to T1)
   → flatten T2 write-ahead (RC-7'dan tashqari) → CLOSE_UNKNOWN bo'lsa ANOMALY → 2-pass
```

## Consequences

- ✅ **Yangi aggregate/BC EMAS** — DiscoveredTickets VO + FILLED_DEDUPED state mavjud OrderIntent Entity'da (ADR-004 precedent).
- ✅ **ADR-004 saqlanadi + refined** — identity baribir key; lekin bir key potentsial N execution-fact'ga map bo'lishi mumkinligini eksplitsit qiladi (duplicate = anomaly, normal emas).
- ✅ **Reversal himoyasi** — dedup-flatten E1 3b exit semantikasi (ticket-bound, CLOSE_UNKNOWN guard).
- ✅ **RC-7 atomicity buzilmaydi** — remediation-exit eksplitsit carve-out (ADR-004 in-flight intent carve-out kabi).
- ⚠️ Duplicate = CRITICAL alert; selection deterministik (operator audit qiladi).

## Alternatives

- **Faqat detect+alert (selection'siz):** rad etildi — "qaysi position?" javobsiz qoladi (#1 gap).
- **OrderIntent'ni ikkita qilish (key bo'yicha emas):** rad etildi — ADR-004 identity buziladi.
- **Dedup-flatten'ni RC-7 ichida atomik qilish:** imkonsiz — yuborilgan close qaytarib bo'lmaydi.
