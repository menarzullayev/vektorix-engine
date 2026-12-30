# E1 / Story 1 — ConnectionState State Machine

**Loyiha:** VektoriX · **Epic:** E1 — Broker Truth Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** ADR-003 (broker = source of truth, local = reconciled projection), D-5, I-010/I-011, AC-7
**Cheklov:** Kod yo'q — faqat state machine, semantika, invariant.

> ConnectionState — **Account Aggregate ichidagi** holat (ADR-002, O-4). U bitta Account ↔ uning brokeri (MT5) o'rtasidagi ishonch chegarasini modellashtiradi. Markaziy savol: *"Broker truth hozir ishonchlimi, va lokal projection'ga ishonish mumkinmi?"*

---

## Asosiy printsip — "Connected ≠ Reconciled"

Legacy'ning #1 CRITICAL xatosi (phantom closure) shundan kelib chiqdi: u brokerga **ulanishni** "lokal holat ishonchli" deb hisobladi. Aslida:

```
Ulangan (transport ishlaydi)   ≠   Reconciled (lokal projection broker bilan mos)
```

Shuning uchun state machine'da **RECONCILING** alohida holat — ulanish tiklangach, lekin reconciliation tugamaguncha, **lokal projection ISHONCHSIZ va trading HALTED**.

---

## State diagram

```
                    ┌──────────────────────────────────────────────┐
                    ▼                                                │
   (startup) ─► DISCONNECTED ──[retry boshlandi]──► RECONNECTING    │
                    ▲                                    │           │
        [max attempts /│                  [transport tiklandi]       │
         terminal]     │                                ▼           │
                       │                          RECONCILING ──[drop]┘
                       │                                │
                       │                    [reconciliation COMPLETE & CONSISTENT]
                       │                                ▼
                       │                           ┌─────────┐
                       └────[drop, timeout]─────────│CONNECTED│◄───┐
                                                    └─────────┘    │
                                                       │  ▲        │
                                       [heartbeat late]│  │[heartbeat tiklandi,
                                                       ▼  │ session uzilmagan]
                                                    ┌─────────┐    │
                                                    │DEGRADED │────┘
                                                    └─────────┘
                                                       │
                                            [degraded timeout oshdi]
                                                       ▼
                                                 RECONNECTING
```

---

## State definitions

| State | Ma'no | Broker truth ishonchliligi | Trading allowed? | Reconciliation? | Risk engine behavior |
|-------|-------|----------------------------|------------------|-----------------|----------------------|
| **CONNECTED** | Transport sog'lom, heartbeat yangi, **reconciled** | ✅ Authoritative + fresh | ✅ To'liq (yangi entry + manage) | Davriy (background) | Normal |
| **DEGRADED** | Ulangan, lekin heartbeat kechikdi / latency yuqori (session uzilmagan) | ⚠️ Authoritative, lekin **eskiruvchi** (stale) | 🟡 **Reduce-only** — yangi entry YO'Q, mavjudni manage/close | Recovery'da majburiy | Konservativ — yangi exposure bloklanadi |
| **RECONCILING** | Transport tiklandi, lekin lokal projection **hali tekshirilmagan** | ✅ Broker erishiladi, ❌ lokal projection ISHONCHSIZ | ❌ **HALTED** (reconcile tugamaguncha) | **Jarayonda** | Barcha yangi order bloklanadi; lokal projection untrusted |
| **RECONNECTING** | Transport uzildi, faol retry | ❌ Unknown / unreachable | ❌ HALTED | Reconnect'dan keyin majburiy | Barcha bloklanadi; **mavjud pozitsiyalar broker-side SL/TP'ga tayanadi** |
| **DISCONNECTED** | Transport yo'q (startup / retry to'xtagan / terminal) | ❌ Unreachable | ❌ HALTED | Resume'dan oldin majburiy | Barcha bloklanadi |

> **Muhim:** mavjud pozitsiyalar RECONNECTING/DISCONNECTED paytida ham **brokerda server-side SL/TP bilan himoyalangan** (ADR / CLAUDE.md "server-side stops mandatory"). Ya'ni ulanish yo'qolsa ham kapital himoyasi davom etadi — bu legacy'dan meros qolgan to'g'ri qaror.

---

## Allowed transitions

| # | From → To | Trigger |
|---|-----------|---------|
| T1 | DISCONNECTED → RECONNECTING | Retry boshlandi (startup yoki backoff timer) |
| T2 | RECONNECTING → RECONCILING | Transport qayta o'rnatildi (connect + auth OK) |
| T3 | RECONCILING → CONNECTED | Reconciliation COMPLETE va CONSISTENT (Story 2) |
| T4 | CONNECTED → DEGRADED | Heartbeat kechikdi / latency `degraded_threshold`dan oshdi (session uzilmagan) |
| T5 | DEGRADED → CONNECTED | Heartbeat tiklandi, session uzilmagan → **light position-sync** OK |
| T6 | DEGRADED → RECONNECTING | Degraded `disconnect_threshold`dan oshdi (session uzildi deb hisoblanadi) |
| T7 | RECONNECTING → DISCONNECTED | `max_attempts` tugadi / terminal xato (auth fail) |
| T8 | RECONCILING → RECONNECTING | Reconciliation davomida transport yana uzildi |
| T9 | CONNECTED → RECONNECTING | To'satdan transport uzilishi (heartbeat butunlay yo'qoldi) |

---

## Forbidden transitions (kritik — anti-phantom-closure)

| ❌ Taqiqlangan | Sabab |
|----------------|-------|
| RECONNECTING → CONNECTED (to'g'ridan) | RECONCILING'ni **majburan** o'tishi shart. Ulanish ≠ reconciled. **Bu T-rule legacy phantom-closure'ni yopadi.** |
| DISCONNECTED → CONNECTED (to'g'ridan) | Yuqoridagidek — reconcile'siz CONNECTED yo'q |
| RECONCILING → CONNECTED (reconciliation INCOMPLETE bo'lsa) | Lokal projection tekshirilmaguncha CONNECTED e'lon qilinmaydi |
| Har qanday state'da trading (CONNECTED'dan tashqari) | Faqat CONNECTED'da yangi entry; DEGRADED'da reduce-only. RECONCILING/RECONNECTING/DISCONNECTED'da order YO'Q |
| DEGRADED → CONNECTED (session uzilgan bo'lsa) | Agar uzilish bo'lgan bo'lsa → RECONNECTING → RECONCILING majburiy |

---

## Transition triggers (manbalari)

| Trigger | Manba |
|---------|-------|
| Heartbeat tick / kechikish | Davriy broker ping (mas: `account_info` / `terminal_info` so'rovi) |
| Transport error | Broker API exception (connection refused, socket closed) |
| Auth success/fail | Connect natijasi |
| Reconciliation outcome | Story 2 natijasi (CONSISTENT / ANOMALY) |
| Backoff timer | Reconnect rejasi (exponential) |

---

## Timeout semantics

| Parametr | Ma'no | Boshlang'ich (taklif, policy) |
|----------|-------|-------------------------------|
| `heartbeat_interval` | Broker ping davriyligi | ~5s |
| `degraded_threshold` | Heartbeat shu vaqtdan kechiksa → DEGRADED | ~15s |
| `disconnect_threshold` | DEGRADED shu vaqtdan oshsa → RECONNECTING | ~30s |
| `reconnect_backoff` | Retry oralig'i (exponential, cap) | 1→2→5→15→60s |
| `max_attempts` | RECONNECTING → DISCONNECTED | cheksiz yoki katta N (policy) |
| `reconciliation_timeout` | RECONCILING shu vaqtda tugamasa → ANOMALY/alert | ~30s |

> Aniq sonlar — **policy** (RunResult kabi), bu spec faqat semantikani belgilaydi.

---

## Invariant'lar (ConnectionState)

| # | Invariant | Bog'liq |
|---|-----------|---------|
| CS-1 | CONNECTED faqat RECONCILING'dan keyin kirish mumkin (DEGRADED→CONNECTED bundan mustasno: session uzilmagan) | I-010, AC-7, anti-phantom-closure |
| CS-2 | Trading (yangi entry) faqat CONNECTED'da; reduce-only DEGRADED'da | DL-006, PP-005 |
| CS-3 | RECONCILING/RECONNECTING/DISCONNECTED'da **hech qanday yangi order** brokerga ketmaydi | I-013, AC-2 |
| CS-4 | ConnectionState o'zgarishi Domain Event chiqaradi (`ConnectionLost/Restored/Degraded`) — audit trail | PP-007, ADR-003 |
| CS-5 | "broker flat" (bo'sh, lekin ishonchli snapshot) va "broker jim" (unreachable) hech qachon bir xil deb qaralmaydi | I-011 (legacy bug) |

---

## 5 asosiy savolga javob (ConnectionState qismi)

| Savol | ConnectionState javobi |
|-------|------------------------|
| 1. Disconnect bo'lsa? | CONNECTED/DEGRADED → RECONNECTING; trading HALT; mavjud pozitsiyalar broker-side SL/TP'da qoladi |
| 2. Reconnect bo'lsa? | RECONNECTING → **RECONCILING** (CONNECTED EMAS!) → reconcile tugagach CONNECTED |
| 3. Brokerda bor, lokalda yo'q | RECONCILING'da aniqlanadi → Story 2 Case A (adopt) |
| 4. Lokalda bor, brokerda yo'q | RECONCILING'da, **ishonchli** snapshot bilan → Story 2 Case B (faqat tasdiqlangan close) |
| 5. Order ketdi, javob yo'q | Disconnect → RECONNECTING; order UNKNOWN holatda (Story 3) → RECONCILING'da idempotency lookup |

---
*Keyingi: [E1_RECONCILIATION_SPEC](E1_RECONCILIATION_SPEC.md) — RECONCILING holatida nima sodir bo'ladi.*
