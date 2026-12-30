# E2 / Artefact 4 — Restart & Recovery Spec

**Loyiha:** VektoriX · **Epic:** E2 — Strategy Lifecycle Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** ADR-003 (state-based aggregates), ADR-004 (durable, recovery), DL-014 (Strategy Instance = AR), E1 (restart semantics)
**Cheklov:** Kod yo'q.

> Markaziy savol: *"Jarayon crash/restart/duplicate-command/partial-transition/stale-command'da nima qiladi?"* Asos: **state-based recovery** — joriy durable holat = source of truth; restart'da tizim holatdan kelib chiqib nima qilishni qayta hosil qiladi.

---

## Asosiy printsip — "State is the truth, work is re-derived"

ADR-003 (state-based, ES yo'q) E2 recovery'ni soddalashtiradi:

```
Restart'da:
  1. Strategy Instance'ning DURABLE joriy holatini o'qi
  2. Shu holat nimani talab qilsa, qayta hosil qil (re-derive)
     LIVE     → signal generatsiya davom etadi
     RETIRING → ochiq pozitsiyalarni yopishni davom ettiradi (E1 exit)
     HALTED   → pauzada qoladi (origin saqlangan)
     PAPER_TRADING → paper davom etadi
  3. Transition'lar atomik state-write — "partial transition" yo'q
```

> Event log replay KERAK EMAS (ADR-003): holat o'zi to'liq. Recovery = "joriy holat nima va u nimani talab qiladi?"

---

## Transition = atomik state-write (partial transition yo'q)

Lifecycle transition — **bitta atomik holat o'zgarishi** (mas: BACKTEST_COMPLETE → PAPER_TRADING). U **ko'p qadamli emas**, shuning uchun "yarim bajarilgan transition" mavjud emas:

```
Promote(BACKTEST_COMPLETE → PAPER_TRADING):
  crash BEFORE write  →  holat hali BACKTEST_COMPLETE  →  idempotent retry mumkin
  crash AFTER write   →  holat PAPER_TRADING           →  promote muvaffaqiyatli (no-op retry)
  YARIM holat YO'Q    →  state-write atomik
```

**Side-effect'lar holatdan re-derive qilinadi:** mas. LIVE→RETIRING transition'i "pozitsiyalarni yop" degan side-effect'ni boshlaydi. Lekin bu side-effect **RETIRING holati tomonidan haydaladi** (E1 exit lifecycle), transition'ning o'zi tomonidan emas. Shuning uchun crash bo'lsa, restart'da RETIRING holati pozitsiya yopishni **qaytadan haydaydi** (idempotent, E1 exit idempotency bilan).

---

## Command idempotency — optimistic from-state

Har lifecycle command **kutilgan from-state** (yoki aggregate version)ni o'z ichiga oladi:

```
Command: PROMOTE(strategy_id, expected_from = BACKTEST_COMPLETE, idempotency_token)

Apply:
  current == expected_from ?
    HA  → transition bajariladi (atomik), version++
    YO'Q → REJECTED (stale yoki allaqachon bajarilgan)
```

| Holat | Natija |
|-------|--------|
| **duplicate command** | 2-chi command: current == PAPER_TRADING (allaqachon promoted) ≠ expected BACKTEST_COMPLETE → **no-op / rejected** (idempotent) |
| **stale command** | Eski holatga asoslangan command: current ≠ expected_from → **REJECTED** |
| **concurrent command** | Strategy Instance = AR = single-writer; optimistic version; 2-chi command stale version bilan → **REJECTED** |
| **crash mid-command** | Atomik write → yo old state (retry mumkin) yo new state (bajarilgan); yarim holat yo'q |

---

## Crash/restart matritsasi

| Stsenariy | Restart'da holat | Tizim harakati |
|-----------|------------------|----------------|
| Crash BACKTESTING'da | BACKTESTING | Backtest **qayta boshlanadi** (RunResult hali muhrlanmagan; deterministik re-run) |
| Crash promote'dan oldin (BKC) | BACKTEST_COMPLETE | Promote retry mumkin (idempotent) |
| Crash promote'dan keyin (PPT) | PAPER_TRADING | Paper davom etadi (promote bajarilgan) |
| Crash LIVE'da | LIVE | Signal generatsiya davom etadi; **Account reconciliation (E1) avval ishlaydi** (broker truth) |
| Crash RETIRING'da | RETIRING | Pozitsiya yopish **davom etadi** (E1 exit idempotency — CLOSE_UNKNOWN resolve) |
| Crash HALTED'da | HALTED | Pauzada qoladi; origin saqlangan |
| Crash FAILED'da (ochiq pozitsiya) | FAILED | RETIRING'ga o'tib tozalash davom etadi (L-5) |

---

## E1 bilan bog'liqlik — ikki recovery qatlami

```
RESTART
  │
  ├─ 1. CAPITAL recovery (E1): Account ConnectionState → RECONCILING →
  │      broker truth bilan reconcile (positions, OrderIntent, balance)
  │
  └─ 2. LIFECYCLE recovery (E2): Strategy Instance durable holatini o'qi →
         holat nimani talab qilsa davom ettir
```

> **Tartib muhim:** Capital recovery (E1) AVVAL — lifecycle (E2) Account reconciled bo'lgandan keyin davom etadi. Mas. LIVE strategiya restart'da: avval Account reconcile (pozitsiyalar/orderlar broker bilan mos), keyin signal generatsiya. Aks holda strategiya stale Account holatida qaror qabul qiladi (E1 I-017: ConnectionState ≠ CONNECTED bo'lsa snapshot yo'q).

---

## Invariant'lar (Restart & Recovery)

| # | Invariant | Asos |
|---|-----------|------|
| RR-1 | Lifecycle transition = atomik state-write **VA audit-event write bir xil local commit'da** (transactional outbox); keyin at-least-once dispatch Monitoring'ga. Yarim holat yo'q, audit ham yo'qolmaydi | ADR-003, Pressure Test R6 (#6), L-8/PP-007 |
| RR-2 | Recovery = durable holatni o'qi + holat talab qilgan ishni re-derive; event replay yo'q | ADR-003 |
| RR-3 | Har command kutilgan from-state/version oladi; current ≠ expected → REJECTED (duplicate/stale himoyasi) | aggregate concurrency |
| RR-4 | Strategy Instance = single-writer AR; concurrent command optimistic version bilan rad etiladi | DL-014 |
| RR-5 | Restart'da Capital recovery (E1) lifecycle recovery (E2)'dan OLDIN | E1 I-017, broker truth |
| RR-6 | Side-effect (pozitsiya yopish) holat tomonidan haydaladi, transition tomonidan emas → restart-safe | E1 exit idempotency |

---

## 5 asosiy stsenariyga javob

| Stsenariy | Javob |
|-----------|-------|
| crash | Durable holat saqlanadi; restart holatdan re-derive |
| restart | Capital recovery (E1) → Lifecycle recovery (E2) |
| duplicate command | expected_from mos kelmaydi → no-op (idempotent) |
| partial transition | Mavjud emas — atomik state-write |
| stale command | current ≠ expected_from → REJECTED |

---
*Keyingi: [E2_LIFECYCLE_FAILURE_MODE_MATRIX](E2_LIFECYCLE_FAILURE_MODE_MATRIX.md).*
