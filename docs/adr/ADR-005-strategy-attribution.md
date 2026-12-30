# ADR-005 — Position & OrderIntent carry strategy_instance_id (per-instance flat predicate)

**Status:** ✅ Accepted · **Sana:** 2026-06-20 · **Bog'liq:** ADR-002, ADR-004, O-2 (N→1), D-2, I-012, L-5, E2 Pressure Test (#1, #3)
**Manba:** E2 Architectural Pressure Test — red-team #1 (DDD critic) + #3 (reliability engineer) majburan chiqardi.

---

## Context

VektoriX N Strategy → 1 Account (O-2, DL-016). Bir Account'da S1 va S2 strategiyalari LIVE bo'lishi mumkin. Operator faqat S1'ni retire qiladi (LIVE→RETIRING).

**Muammo:** RETIRING S1 **faqat S1'ning** pozitsiyalarini yopishi kerak. S2'ning pozitsiyasini yopish = catastrophic wrong-strategy close. Lekin:
- Position = Account-owned projection (D-2), broker **ticket** bilan kalitlangan.
- Broker'da Strategy Instance tushunchasi **yo'q**.
- Hech bir spec (09, E1, ADR-004) Position yoki OrderIntent'ni uni ochgan Strategy Instance'ga **bog'lamaydi**.

Natija: T22'ning "barcha pozitsiya flat" predikati (L-5, LF6) multi-strategy holatda **javobsiz**. LF6/LF9 (naked position himoyasi) shu mavjud bo'lmagan mapping'ga jim tayanadi.

## Decision

**Har OrderIntent (ADR-004) va Position (D-2) `strategy_instance_id` atributini oladi.**

```
Account (AR)
 ├─ Position[]      → har biri strategy_instance_id tag (qaysi strategiya ochgan)
 └─ OrderIntent[]   → har biri strategy_instance_id tag
```

- **Qachon o'rnatiladi:** Execution paytida (Application Layer allaqachon seam'ni kesadi: Signal [Strategy'dan] + Account snapshot → RiskDecision → OrderRequest). strategy_instance_id signal bilan keladi va OrderIntent → Position'ga ko'chiriladi.
- **Flat-check (per-instance):** Strategy module Account'dan **published snapshot** orqali so'raydi: "strategy_instance_id=S1 tagli ochiq pozitsiya bormi?" — reach-in EMAS (ADR-002 seam saqlanadi).
- **T22/L-5/RETIRING exit qayta yoziladi:** "barcha pozitsiya flat" → "**bu Strategy Instance'ning** barcha pozitsiyalari flat".

## Consequences

- ✅ **Yangi aggregate/BC EMAS** — atribut mavjud Entity (OrderIntent) va projection (Position) ga qo'shiladi.
- ✅ **ADR-002 seam saqlanadi** — flat-check published Account snapshot orqali, cross-module reach-in emas.
- ✅ **Wrong-strategy close oldini oladi** (CRITICAL) — RETIRING/FAILED-cleanup faqat o'z instance'ining pozitsiyalarini yopadi.
- ✅ **I-012 (per-Account exposure) saqlanadi** — exposure baribir Account darajasida summalanadi; attribution faqat "kim ochgan"ni qo'shadi.
- ✅ **ADR-004 kengaytiriladi** — OrderIntent endi strategy_instance_id ham saqlaydi.

**Yangi invariant:**
| L-11 | RETIRING/FAILED-cleanup faqat **o'z** Strategy Instance'ining (strategy_instance_id mos) pozitsiyalarini yopadi; co-hosted strategiyalarning pozitsiyalari tegilmaydi | ADR-005, #1/#3 |

## Alternatives

- **Position'ni Strategy module'ga ko'chirish:** rad etildi — D-2 (broker-authoritative, Account-owned) buziladi, cross-aggregate.
- **Account-global flat predicate:** rad etildi — multi-strategy'da wrong-close (CRITICAL).
- **Strategy Instance o'z ticket ro'yxatini saqlaydi (reach-in):** rad etildi — seam buziladi; snapshot/projection ADR-003'ga mos emas (broker = truth). Attribution tag + snapshot filter to'g'ri yo'l.
