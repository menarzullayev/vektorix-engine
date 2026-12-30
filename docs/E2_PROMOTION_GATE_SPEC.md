# E2 / Artefact 3 — Promotion Gate Specification

**Loyiha:** VektoriX · **Epic:** E2 — Strategy Lifecycle Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** DL-008, DL-018 (RunResult VO), I-002/I-003/I-016, ADR-002 (modular monolith), Risk Policy = Domain Service (D-3)
**Cheklov:** Kod yo'q.

> Promotion gate = lifecycle'ning bir holatdan keyingisiga o'tish **sharti**. Markaziy savol: *"RunResult qanday ishlatiladi, va PASS/FAIL policy qayerda yashaydi?"*

---

## Asosiy printsip — Lifecycle ≠ Policy (chegara)

E1'da Risk Policy stateless Domain Service edi (lifecycle'dan ajratilgan). Promotion uchun **bir xil naqsh**:

```
LIFECYCLE (mexanizm)              PROMOTION POLICY (qaror mezoni)
─────────────────────            ───────────────────────────────
"PASSING RunResult bormi?"        "RunResult PASS mi?" (min WR, max DD,
gate'ni ochadi/yopadi              min trades — aniq sonlar)
                                   = Domain Service / VO, lifecycle'dan TASHQARIDA
```

**Sabab:** policy o'zgaradi (thresholds tuninglanadi), lifecycle o'zgarmaydi. Agar threshold lifecycle ichida bo'lsa, har tuning = state machine o'zgarishi. Ajratish → lifecycle barqaror.

| Element | Kim | Joy |
|---------|-----|-----|
| **Promotion Policy** | RunResult → PASS/FAIL hisoblaydi (min WR, max DD, min trades, ...) | Domain Service / VO (Strategy module), lifecycle'dan tashqarida |
| **Lifecycle gate** | "PASSING RunResult bormi?" tekshiradi | State machine (mexanizm) |
| **RunResult** | Run natijasi + **policy verdict** (PASS/FAIL) — immutable, run tugaganda biriktirilgan | VO (Strategy Instance ichida, DL-018) |

> RunResult **verdict'ni o'z ichida saqlaydi**: run tugaganda Promotion Policy o'sha paytdagi threshold bilan PASS/FAIL hisoblaydi va RunResult'ga **muhrlaydi** (immutable). Gate keyin faqat muhrlangan verdict'ni o'qiydi.

---

## Gate-1 — BACKTEST_COMPLETE → PAPER_TRADING

```
BACKTESTING tugadi
      ↓
Promotion Policy: RunResult(BACKTEST) ni baholaydi → PASS yoki FAIL muhrlanadi
      ↓
  PASS → BACKTEST_COMPLETE (RunResult saqlangan)
  FAIL → FAILED (T5)
      ↓ (BACKTEST_COMPLETE'da, human: promote)
GATE-1 tekshiradi:
  ✓ mavjud PASSING BACKTEST RunResult bormi?  (I-016, L-2)
  ✓ human promote komandasi?
      ↓ ikkalasi ham HA
  → PAPER_TRADING (T7)
```

| Gate-1 sharti | Asos |
|---------------|------|
| PASSING BACKTEST RunResult mavjud | I-003, I-016, L-2 |
| Human promote komandasi | PP-006 (human override / kontrol) |
| ❌ Avtomatik promote yo'q | — |

---

## Gate-2 — PAPER_COMPLETE → LIVE

```
PAPER_TRADING tugadi
      ↓
Promotion Policy: RunResult(PAPER) ni baholaydi → PASS/FAIL muhrlanadi
      ↓
  PASS → PAPER_COMPLETE
      ↓ (human: promote to live)
GATE-2 tekshiradi:
  ✓ mavjud PASSING PAPER RunResult bormi?      (I-002, I-016, L-1)
  ✓ EXPLICIT human approval?                    (PP-006, DL-011)
  ✓ bound Risk Policy bormi?                     (I-005, L-6)
      ↓ uchalasi ham HA
  → LIVE (T14)
```

| Gate-2 sharti | Asos |
|---------------|------|
| PASSING PAPER RunResult mavjud | I-002, I-016, L-1 |
| **Explicit human approval** (avtomatik EMAS) | PP-006, DL-011 |
| Bound Risk Policy (real kapital himoyasi) | I-005, L-6, DL-006 |
| **Account.ConnectionState == CONNECTED** (commit paytida) | **PG-6** (Pressure Test R3), E1 I-017 |

> **E2 Pressure-Test refinement (R3):** Gate-2 4-shart oladi — RECONNECTING/RECONCILING Account'ga promote qilib bo'lmaydi (stale snapshot'da LIVE = E1 I-017 buzilishi). Symmetric: Gate-1 ham agar paper execution live broker feed talab qilsa.

> Gate-2 — eng qattiq gate. Real kapitalga o'tish: passing paper + human + risk policy. Uchtasidan biri yo'q → LIVE'ga o'tib bo'lmaydi.

---

## RunResult qanday ishlatiladi (aniq)

```
1. Run (BACKTEST yoki PAPER) tugaydi
2. Promotion Policy run metrikalarini baholaydi (o'sha paytdagi threshold)
3. PASS/FAIL verdict RunResult'ga MUHRLANADI (immutable, DL-018)
4. RunResult Strategy Instance'ga biriktiriladi (mode + verdict + metrics + params snapshot + timestamp)
5. Gate keyin faqat muhrlangan verdict'ni O'QIYDI — qayta hisoblamaydi
```

**Nega muhrlash?** Agar gate promote paytida qayta hisoblasa va threshold o'zgargan bo'lsa → noaniqlik (promotion ambiguity). Muhrlash → run o'z davridagi policy bilan baholanadi, keyin o'zgarmaydi.

---

## Lifecycle ↔ Policy chegarasi (aniq)

| Savol | Javob |
|-------|-------|
| PASS/FAIL **policy** qayerda? | Promotion Policy — Domain Service/VO, **lifecycle'dan tashqarida** (Strategy module) |
| Aniq **sonlar** (min WR, max DD, min trades)? | Policy konfiguratsiyasi (RunResult kabi — "policy, product emas", 10_PRD) |
| Gate **nima** qiladi? | Faqat "PASSING RunResult bormi?" tekshiradi (mexanizm) |
| RunResult **verdict**'ni kim hisoblaydi? | Promotion Policy, run tugaganda (muhrlash) |
| Threshold o'zgarsa lifecycle o'zgaradimi? | **Yo'q** — policy o'zgaradi, lifecycle barqaror |

---

## Invariant'lar (Promotion Gate)

| # | Invariant | Asos |
|---|-----------|------|
| PG-1 | Promotion verdict run tugaganda muhrlanadi (immutable); gate qayta hisoblamaydi | DL-018, promotion-ambiguity'ni oldini oladi |
| PG-2 | Gate-1: PASSING BACKTEST RunResult + human shart | L-2, I-003 |
| PG-3 | Gate-2: PASSING PAPER RunResult + human approval + bound Risk Policy shart | L-1, L-6, I-002/I-005 |
| PG-4 | Promotion Policy (thresholds) lifecycle'dan tashqarida — Domain Service/VO | ADR-002 seam, D-3 analogiyasi |
| PG-5 | Mode mosligi: Gate-1 faqat BACKTEST RunResult, Gate-2 faqat PAPER RunResult qabul qiladi | I-016 |
| **PG-6** | Gate-2: `Account.ConnectionState == CONNECTED` commit paytida (stale-snapshot promote'ni oldini oladi) | Pressure Test R3, E1 I-017 |

---
*Keyingi: [E2_RESTART_RECOVERY_SPEC](E2_RESTART_RECOVERY_SPEC.md) — crash/restart/idempotency.*
