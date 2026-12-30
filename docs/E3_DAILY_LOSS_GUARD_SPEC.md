# E3 / Artefact 4 — Daily Loss Guard Spec

**Loyiha:** VektoriX · **Epic:** E3 — Risk Engine Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** DL-006, RP-5 (daily cap → HALTED), E1 (broker truth, Clock), forensic audit (legacy = NO daily loss limit, CRITICAL)
**Cheklov:** Kod yo'q.

> Legacy'da daily loss limit **umuman yo'q edi** (audit #12 CRITICAL). E3 uni wired qiladi. Markaziy savollar: **qachon reset? timezone? DST?**

---

## Daily loss = realized within trading-day (truth = Account)

```
daily_loss = Σ realized P&L (broker-confirmed close deals) trading-day oynasida
```

| Tanlov | Qaror | Sabab |
|--------|-------|-------|
| Realized vs unrealized | **Realized** (hard cap) | Realized = broker truth (close deals). Unrealized o'zgaruvchan; alohida monitoring |
| Truth manbai | Account Daily Loss Accumulator (broker close deals'dan) | Broker = truth (D-5); accumulator Account state |
| Attribution | Close **time** (broker deal time) bo'yicha kunga biriktiriladi | Delayed execution → broker time, signal time emas |

---

## Trading-day boundary (reset)

```
Trading-day = konfiguratsiyalangan MARKET timezone'dagi belgilangan boundary
   (mas: forex/gold uchun 17:00 America/New_York = "forex day rollover")
```

| Savol | Javob |
|-------|-------|
| **Qachon reset?** | Boundary instant'da (mas: har kun 17:00 ET). Accumulator nolga; HALT (faqat daily-loss sababli bo'lsa) tozalanadi |
| **Timezone?** | Konfiguratsiyalangan **market timezone** (UTC emas — bozorning tabiiy kun chegarasi). E1 Clock broker↔UTC konversiyani biladi |
| **DST muammosi?** | ✅ **HA, real** — market tz DST kuzatsa, boundary INSTANT UTC'da yiliga 2 marta 1 soatga suriladi (kun 23h/25h bo'ladi) |

### DST yechimi (deterministik)
```
boundary_utc = market_tz'da belgilangan soat (mas 17:00 ET) → UTC'ga konvert (DST-aware)
   → DST o'tish kunlarida boundary_utc 1 soatga suriladi (kutilgan, deterministik)
   → kun uzunligi 23h yoki 25h bo'ladi (qabul qilinadi)
```
- Boundary **market tz'da fikslangan** (17:00 ET doim 17:00 ET), UTC'da emas → DST avtomatik to'g'ri.
- Accumulator window = [oldingi boundary_utc, keyingi boundary_utc) — DST kunida 23h/25h.
- **Muqobil (oddiyroq):** UTC boundary (00:00 UTC) — DST yo'q, lekin bozor kuniga mos kelmaydi. MVP uchun market tz tavsiya etiladi, DST eksplitsit.

---

## Failure-path'lar

| Failure | Daily loss ta'siri | Yechim |
|---------|---------------------|--------|
| **Broker disconnect** | Accumulator yangi close ololmaydi (frozen) | ConnectionState ≠ CONNECTED → risk HALTED (E1 I-017). Reset jadval bo'yicha davom etadi |
| **Reconnect** | Accumulator stale bo'lishi mumkin | Reconnect'da **broker history'dan qayta hisoblanadi** (kun oynasi ichida, broker truth) |
| **Reconnect boundary bo'ylab** | Qaysi kun? | Reconnect'da joriy boundary aniqlanadi; o'sha kun oynasi uchun qayta hisoblanadi |
| **Partial fill** | Qisman realized | Close deal'lar (qisman ham) realized P&L'ga qo'shiladi |
| **Overnight position** | Boundary'da ochiq qoladi | Unrealized **reset bo'lmaydi va cap'ga sanalmaydi**; keyingi kun yopilsa, realized P&L **o'sha kunga** sanaladi |
| **Delayed execution** | P&L qachon? | Broker close **time** bo'yicha kunga biriktiriladi (signal time emas) |

> **Overnight nuance:** daily loss = realized within day. Tunda ochiq pozitsiya unrealized loss'i bugungi cap'ni buzmaydi; u keyingi kun yopilganda o'sha kunning realized'iga qo'shiladi. (Alohida: katta unrealized → drawdown cap, daily emas.)

---

## Cap → HALTED → Reset

```
daily_loss ≥ daily_loss_cap
   → RiskDecision = HALTED (yangi entry yo'q, RP-5)
   → mavjud pozitsiyalar broker-side SL/TP'da (yopilmaydi — bu daily stop, panic emas)
   → boundary reset'da accumulator=0 → HALT tozalanadi (agar yagona sabab bo'lsa)
```

> Daily cap = **yangi entry stop**, mavjud pozitsiyalarni majburan yopmaydi (ular o'z SL'ida). Bu drawdown cap'dan farqli (drawdown og'irroq → review).

---

## Invariant'lar (Daily Loss Guard)

| # | Invariant | Asos |
|---|-----------|------|
| DL-1 | daily_loss = realized P&L (broker close deals) trading-day oynasida | DL-006, D-5 |
| DL-2 | daily_loss ≥ cap → HALTED (yangi entry yo'q); reset'da tozalanadi | RP-5 |
| DL-3 | Trading-day boundary = market tz'da fikslangan soat (DST-aware → UTC) | DST determinizm |
| DL-4 | Reconnect'da daily_loss broker history'dan qayta hisoblanadi (truth) | E1, D-5 |
| DL-5 | P&L close time (broker) bo'yicha kunga biriktiriladi, signal time emas | delayed execution |
| DL-6 | Overnight unrealized daily cap'ga sanalmaydi; yopilganda o'sha kunga | realized-only cap |
| DL-7 | Daily Loss Accumulator = Account state (alohida aggregat emas) | ADR-002 |

---
*Keyingi: [E3_RISK_AUDIT_SPEC](E3_RISK_AUDIT_SPEC.md).*
