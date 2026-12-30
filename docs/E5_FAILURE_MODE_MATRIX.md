# E5 / Story 4 — Failure Mode Matrix

**Loyiha:** VektoriX · **Epic:** E5 — Monitoring & Control Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** E5 Story 1-3, E1-E4
**Cheklov:** Kod yo'q. Failure-path first.

> Har failure: **Detection · Mitigation · Residual risk · Severity.** Asosiy savol: failure Founder'ni noto'g'ri qarorga olib keladimi?

---

## Severity

🔴 CRITICAL = Founder noto'g'ri xavfli action / uncertainty yashirilgan · 🟠 HIGH = security/control buzilishi · 🟡 MEDIUM = noise/lag

---

## E5 Failure Mode Matrix

| # | Failure | Detection | Mitigation | Residual risk | Severity |
|---|---------|-----------|------------|---------------|----------|
| MF1 | **Alert storm** | Alert rate threshold | INFO/WARN throttle/dedup; **CRITICAL alohida priority** (AL-4) | Storm davomida INFO yo'qolishi (CRITICAL emas) — 🟡 | 🟠 HIGH |
| MF2 | **Duplicate alert** | dedup_key oynada | Dedup + counter (AL-3) | CRITICAL takror (escalation — ataylab) | 🟡 MEDIUM |
| MF3 | **Missing alert** | Heartbeat + sequence gap | "last update" timestamp (MT-5); sukunat ≠ xavfsizlik | Founder e'tibor bermasligi → heartbeat majburiy | 🟠 HIGH |
| MF4 | **Stale alert** | Alert timestamp vs now | Alert STALE belgilanadi (delivery kechikkanda) | Eski alert yangi deb o'qilishi → timestamp majburiy | 🟡 MEDIUM |
| MF5 | **Stale status** | Projection lag vs Core | Status freshness-stamped (MT-1: timestamp+ConnState+UNKNOWN count) | Founder eski status'da qaror → freshness ko'rsatish | 🔴 CRITICAL |
| MF6 | **Unauthorized command** | Identity check (allowlist + admin gate) | Command rad + audit + alert (legacy admin gate buzilgan edi) | Allowlist credential o'g'irlansa → 2FA/scope (kelajak) | 🟠 HIGH |
| MF7 | **Replayed command** | Nonce/sequence per command | Replay-protected (Story 5); idempotent (HO-4) | Eski /flatten replay → nonce reject + idempotency | 🟠 HIGH |
| MF8 | **Delayed Telegram delivery** | ACK/timestamp | Idempotency; command stale → reject (Story 5 timeout) | Kechikkan command stale holatda → timeout reject | 🟡 MEDIUM |
| MF9 | **Telegram unavailable** | Dispatch fail | Safety Core-enforced (P3/MT-7); alert queue best-effort | Founder ko'rmaydi, lekin Core himoya qiladi | 🟠 HIGH |
| MF10 | **UNKNOWN state hidden** | Monitoring UNKNOWN ko'rsatmasa | MT-2: UNKNOWN eksplitsit, collapse YO'Q; CRITICAL alert (AL-6) | Yo'q (dizayn taqiqlaydi) — bo'lsa CRITICAL bug | 🔴 CRITICAL |
| MF11 | **Reconcile mismatch hidden** | ANOMALY ko'rsatilmasa | MT-4: ANOMALY eksplitsit alert+status (AL-6) | Yo'q (dizayn taqiqlaydi) | 🔴 CRITICAL |
| MF12 | **Override during reconcile** | ConnectionState RECONCILING | HALT ruxsat (durable); RESUME **rad** (reconciled emas, HO-2); FLATTEN → RETIRING_BLOCKED | RESUME stale'da bloklanadi (xavfsiz) | 🟠 HIGH |
| MF13 | **Override during UNKNOWN order** | OrderIntent UNKNOWN | FLATTEN = HALT + reconcile + **2-pass** (E4 F7, HO-3); in-flight entry keyin adopt + re-flatten | In-flight window: pozitsiya flatten'dan keyin materializatsiya → 2-pass aniqlaydi | 🔴 CRITICAL |

---

## CRITICAL'lar — Founder noto'g'ri qarori chegarasida

5 ta CRITICAL (MF5, MF10, MF11, MF13) — **uncertainty yashirish yoki in-flight override**:

| CRITICAL | Ildiz | Himoya |
|----------|-------|--------|
| MF5 Stale status | Eski ma'lumotda qaror | Freshness-stamped (MT-1) |
| MF10 UNKNOWN hidden | E4 halolligi buzilishi | Eksplitsit UNKNOWN (MT-2) |
| MF11 Mismatch hidden | Reconcile yashirilishi | Eksplitsit ANOMALY (MT-4) |
| MF13 Override during UNKNOWN | Flatten race | 2-pass (E4 F7) |

> **Asosiy kuzatuv:** legacy monitoring ham bor edi (Telegram), lekin u **uncertainty'ni yashirar edi** (UNKNOWN yo'q, reconcile mismatch yo'q, freshness yo'q — audit). E5'ning butun qiymati: **monitoring noaniqlikni ko'rsatadi, yashirmaydi.** Founder noto'g'ri qaror noaniqlik **yashirilganda** qabul qilinadi.

---
*Keyingi: [E5_TELEGRAM_CONTROL_SURFACE_SPEC](E5_TELEGRAM_CONTROL_SURFACE_SPEC.md).*
