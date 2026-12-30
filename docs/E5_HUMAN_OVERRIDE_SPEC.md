# E5 / Story 2 — Human Override Specification

**Loyiha:** VektoriX · **Epic:** E5 — Monitoring & Control Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** PP-006/DL-011 (Human Override), E1 (kill switch, exit lifecycle), E2 (HALTED/RETIRING), E4 (flatten F7)
**Cheklov:** Kod yo'q.

> Override'lar Core'ga **command** sifatida kiradi va Core invariantlari orqali ishlanadi. **Override hech qachon broker truth'ni buzmaydi** — u to'g'ridan-to'g'ri brokerni mutate qilmaydi, balki execution/reconciliation yo'lidan o'tadi.

---

## Asosiy printsip — override Core orqali, broker'ni bevosita emas

```
Founder command (Telegram) ──► Monitoring & Control ──► CORE command
   HALT    → Account kill-switch state (entry block, E1)
   RESUME  → kill-switch clear
   FLATTEN → controlled EXIT (E1 3b exit lifecycle, ticket-bound, reversal-guarded)
   STATUS  → read projection (MT-1 freshness-stamped)
```
> FLATTEN broker position'larni **o'chirmaydi** — u exit orderlar yuboradi (E1 3b), ular broker truth'ni hurmat qiladi (CLOSE_UNKNOWN guard). Demak override broker/local divergence keltirib chiqarmaydi.

---

## HALT

| | |
|---|---|
| **Maqsad** | Yangi entry'larni to'xtatish (mavjud pozitsiyalar broker-side stops'da) |
| **Preconditions** | Authorized Founder; har holatda ruxsat (CONNECTED bo'lishi shart emas) |
| **Postconditions** | Account kill-switch SET; yangi entry RiskDecision = HALTED (E3 RP-5); strategiyalar LIVE qoladi, lekin entry yo'q |
| **Failure semantics** | Kill-switch = durable Account state (file/state, E1). Telegram drop bo'lsa ham, agar command yetgan bo'lsa SET. Yetmasa → Founder ko'radi (ACK yo'q) |
| **Idempotency** | ✅ Allaqachon halted → no-op |
| **Authorization** | Founder identity (Telegram allowlist + admin gate — legacy buzilgan edi, E5 tuzatadi) |

---

## RESUME

| | |
|---|---|
| **Maqsad** | Kill-switch'ni tozalash — entry'lar qayta ruxsat |
| **Preconditions** | Authorized; **ConnectionState CONNECTED + reconciled** (E1 I-017 — stale holatda resume xavfli) |
| **Postconditions** | Kill-switch CLEAR; entry'lar Risk gate'dan o'tadi |
| **Failure semantics** | ConnectionState ≠ CONNECTED bo'lsa RESUME **rad** (reconcile kerak) |
| **Idempotency** | ✅ Allaqachon resumed → no-op |
| **Authorization** | Founder + admin gate |

> ⚠️ RESUME HALT'dan ko'ra **qattiqroq** — reconciled truth talab qiladi (noto'g'ri resume = stale holatda trading).

---

## FLATTEN  (eng nozik — E4 F7)

| | |
|---|---|
| **Maqsad** | Barcha (yoki strategiya) pozitsiyalarni yopish |
| **Preconditions** | Authorized; FLATTEN avval **HALT** (yangi entry to'xtatadi) |
| **Postconditions** | Barcha (target) pozitsiyalar yopish jarayonida (RETIRING/exit, E1 3b); flat tasdiqlangach RETIRED/flat |
| **Failure semantics** | **In-flight UNKNOWN order (E4 F7):** flatten ko'rmagan pozitsiya keyin materializatsiya bo'lishi mumkin → FLATTEN = HALT + **reconcile** + flatten-discovered + **2-pass** (bounded, E4 ER4-8) bargача flat |
| | ConnectionState ≠ CONNECTED → RETIRING_BLOCKED (E2); pozitsiyalar broker-side stops'da; reconnect'da davom |
| | CLOSE_UNKNOWN (E1 3b) → reversal guard; history tasdig'isiz resend yo'q |
| **Idempotency** | ✅ Allaqachon flat → no-op; ticket-bound exit (E1 EX-1) duplicate close'ni oldini oladi |
| **Authorization** | Founder + admin gate |

> **FLATTEN = HALT + reconcile + bounded 2-pass exit.** Bu E4 F7 (flatten race) yechimini ishlatadi: in-flight UNKNOWN entry'ni flatten'dan keyin reconcile aniqlaydi va re-flatten qiladi.

---

## STATUS

| | |
|---|---|
| **Maqsad** | Joriy holatni ko'rsatish |
| **Preconditions** | Authorized (read) |
| **Postconditions** | Read-only projection — **freshness-stamped** (MT-1): timestamp + ConnectionState + open positions + UNKNOWN count + halt state |
| **Failure semantics** | Projection lag/stale bo'lsa → **eskirgani ko'rsatiladi** (MT-1/MT-5); UNKNOWN count ko'rinadi (MT-2) |
| **Idempotency** | ✅ Read |
| **Authorization** | Founder |

---

## Override va broker truth (kafolat)

| Override | Broker truth'ga ta'sir |
|----------|------------------------|
| HALT | Faqat lokal kill-switch (entry block) — brokerga tegmaydi |
| RESUME | Faqat lokal — reconciled bo'lsagina |
| FLATTEN | Exit orderlar (E1 3b) — broker truth'ni hurmat qiladi (CLOSE_UNKNOWN guard) |
| STATUS | Read-only |

> **Hech bir override brokerni bevosita mutate qilmaydi.** Hammasi Core command yo'lidan (risk/execution/reconciliation). Demak override broker/local divergence yoki phantom/naked position keltirib chiqarmaydi.

---

## Invariantlar (Human Override)

| # | Invariant | Asos |
|---|-----------|------|
| HO-1 | Override = Core command; brokerni bevosita mutate qilmaydi | PP-006, ADR-001 |
| HO-2 | HALT har holatda ruxsat (durable kill-switch); RESUME faqat CONNECTED+reconciled | E1 I-017 |
| HO-3 | FLATTEN = HALT + reconcile + bounded 2-pass exit (E4 F7); CLOSE_UNKNOWN reversal guard | E4 F7, E1 3b |
| HO-4 | Har override idempotent (no-op agar allaqachon o'sha holatda) | idempotency |
| HO-5 | Har override authorized (Founder + admin gate) + audit event | PP-007, legacy fix |
| HO-6 | Override hech qachon UNKNOWN'ni yashirmaydi/collapse qilmaydi | MT-2, E4 |
| **HO-7** | **Decomposed stop:** kill-switch / daily-circuit / drawdown-circuit / ConnectionState — mustaqil sabablar. RESUME faqat manual kill-switch'ni tozalaydi va **qolgan faol stop'larni report qiladi** ("resumed, lekin daily circuit ochiq") — silent no-op yo'q | E5 PT R4 (#2/#4/#5), MT-8 |

---
*Keyingi: [E5_ALERT_LIFECYCLE_SPEC](E5_ALERT_LIFECYCLE_SPEC.md).*
