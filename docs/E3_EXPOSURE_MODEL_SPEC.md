# E3 / Artefact 3 — Exposure Model Spec

**Loyiha:** VektoriX · **Epic:** E3 — Risk Engine Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** I-012/I-013 (per-Account exposure), E1 (Exposure Ledger, reserve/commit), ADR-005 (strategy attribution), D-2 (Position projection)
**Cheklov:** Kod yo'q.

> Markaziy savol: **Exposure truth qayerda yashaydi?** Javob: **Account** (Exposure Ledger = Account aggregat holati, broker truth bilan reconciled). Strategy/Position/Ledger — alohida emas.

---

## Exposure truth = Account (asoslash)

| Nomzod | Nega EMAS / nega HA |
|--------|---------------------|
| Position? | ❌ Position = bitta komponent (D-2 projection). Jami exposure'ni bilmaydi |
| Strategy? | ❌ Strategy bitta ko'rinish (filtered). Account'da N strategiya exposure'ni bo'lishadi (I-012) — strategiya jami account exposure'ni ko'ra olmaydi |
| Alohida Ledger aggregat? | ❌ Exposure positions'dan (Account-owned, broker-reconciled) hosil bo'ladi. Alohida aggregat → exposure-check + position-open cross-aggregate transaction (E1 phantom sinfi) |
| **Account?** | ✅ Exposure = Account positions + in-flight reserved OrderIntents'dan hisoblanadi. Broker truth bilan reconciled (E1). **Exposure Ledger = Account state** |

> **Exposure truth = Account.** Exposure Ledger VO (E1 refinement) Account ichida yashaydi: `reserved` + `committed` budjet. Strategy exposure = ADR-005 filter (ko'rinish), truth emas.

---

## Exposure hisoblash darajalari

**Asosiy birlik = risk-to-stop** (kapital himoyasi nuqtai nazaridan, notional emas):
```
position_exposure = |entry − SL| × volume × contract_size
```
*(Legacy ham shu: abs(entry−sl)×volume×100. Notional emas — "agar SL ursa qancha yo'qotamiz".)*

| Daraja | Formula | Truth | Izoh |
|--------|---------|-------|------|
| **1 position** | \|entry − SL\| × volume × contract | Position (Account ichida) | Reconciled (broker SL/TP) |
| **Multi-position** | Σ position_exposure | Account | Barcha ochiq + reserved |
| **Same-symbol** | Σ o'sha symbol bo'yicha (gross) | Account | MVP: **gross** (long+short netting YO'Q — konservativ; netting = policy choice) |
| **Cross-symbol** | Σ barcha symbol | Account | MVP: korrelyatsiya modeli yo'q (konservativ summa) |
| **Strategy exposure** | Σ strategy_instance_id=S filter | Account (ADR-005 filter) | Per-strategy limit uchun |
| **Account exposure** | Σ barcha (committed + reserved) | **Account (truth)** | I-012, exposure_cap shu yerda |
| **Portfolio** (per-Account) | = Account exposure | Account | Cross-account (Tenant) = post-MVP |

---

## Reserve / Commit / Release (atomik budjet)

E1 Exposure Ledger (RC-7) Account ichida:

```
Signal APPROVED/CONDITIONAL  → RESERVE (budjetdan ajratiladi, atomik)
OrderIntent FILLED           → COMMIT  (reserved → committed) + cap RE-CHECK (actual exposure)
OrderIntent REJECTED/EXPIRED → RELEASE (reserved qaytariladi)
Position CLOSED              → RELEASE (committed qaytariladi)
Reconcile ADOPT (Case A)     → ADOPT→COMMIT (reserve'siz; reconcile session ichida)
Reconcile Case C/D (vol/SL)  → committed qayta hisoblanadi + cap RE-CHECK
```

> **E3 Pressure-Test refinement (R2, CRITICAL):** cap faqat RESERVE'da estimated |entry−SL|'da emas — **COMMIT va reconcile'da actual exposure bilan qayta tekshiriladi** (EM-7/RP-8). Case A adopt reserve'siz commit qiladi → committed > cap bo'lsa → **OVER_CAP/reduce-only** Account holati (yangi entry yo'q, mavjud managed, alert).

| Holat | Budjet ta'siri |
|-------|----------------|
| reserved | Kelajakdagi fill uchun ajratilgan (lekin hali brokerda yo'q) |
| committed | Brokerda real ochiq pozitsiya (reconciled) |

> **Atomiklik (I-013):** N strategiya 1 Account'da bir vaqtda signal bersa, reserve **serialize** qilinadi (Account = single-writer). Stale-snapshot race (audit #6) shu bilan yopiladi. Exposure check + reserve = bitta atomik operatsiya.

---

## Exposure va Broker Truth (E1 bilan)

```
Exposure = reconciled positions (broker truth, E1) + reserved OrderIntents (lokal-authoritative, ADR-004)
```
- **committed** qism = broker truth (reconciled).
- **reserved** qism = lokal-authoritative (E1 in-flight, hali brokerda yo'q).
- ConnectionState ≠ CONNECTED → exposure ishonchsiz → risk HALTED (E1 I-017, RP-5). Stale exposure'da qaror yo'q.

---

## Invariant'lar (Exposure)

| # | Invariant | Asos |
|---|-----------|------|
| EM-1 | Exposure truth = Account (Exposure Ledger state) | I-012, ADR-002 |
| EM-2 | Exposure = committed (broker-reconciled) + reserved (in-flight) | E1, ADR-004 |
| EM-3 | Reserve/commit/release atomik (Account single-writer) | I-013, RP-7 |
| EM-4 | Strategy exposure = strategy_instance_id filter (ko'rinish, truth emas) | ADR-005, EM-1 |
| EM-5 | ConnectionState ≠ CONNECTED → exposure ishonchsiz → risk HALTED | E1 I-017 |
| EM-6 | MVP: gross exposure (netting/korrelyatsiya yo'q — konservativ) | konservativ default |
| **EM-7** | exposure_cap COMMIT-time va reconcile-time qayta tekshiriladi (actual broker-reconciled exposure); committed > cap → OVER_CAP/reduce-only Account holati. Case A adopt → ADOPT→COMMIT (reserve'siz) | E3 Pressure Test R2 (#6/#3), RP-8 |

---
*Keyingi: [E3_DAILY_LOSS_GUARD_SPEC](E3_DAILY_LOSS_GUARD_SPEC.md).*
