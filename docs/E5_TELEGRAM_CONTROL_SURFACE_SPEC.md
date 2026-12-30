# E5 / Story 5 — Telegram Control Surface Spec

**Loyiha:** VektoriX · **Epic:** E5 — Monitoring & Control Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** E5 Human Override, DL-019 (Telegram = monitoring surface), forensic audit (legacy admin gate buzilgan — #10)
**Cheklov:** Kod yo'q. Telegram bot YOZILMAYDI — faqat control surface **semantikasi**.

> Telegram = ishonchsiz kanal ustidagi control surface. Markaziy savol: *komanda authorized, auditable, replay-protected, idempotentmi?*

---

## Komandalar

| Komanda | Tur | Override (Story 2) |
|---------|-----|---------------------|
| `/status` | read | STATUS (freshness-stamped) |
| `/halt` | control | HALT (kill-switch SET) |
| `/resume` | control | RESUME (CONNECTED+reconciled shart) |
| `/flatten` | control | FLATTEN (HALT + reconcile + 2-pass) |

---

## Authorization

```
Telegram message → chat_id allowlist → admin gate (control uchun) → Core command
```

| Qatlam | Qoida |
|--------|-------|
| **Allowlist** | Faqat Founder chat_id (TELEGRAM_ALLOWED_CHAT_IDS) |
| **Admin gate** | Control komandalar (/halt /resume /flatten) admin-only — **legacy'da buzilgan edi** (requires_admin 0 caller, audit #10); E5 buni **wired** qiladi |
| **Read** | /status — allowlist yetarli |

> ⚠️ Legacy forensic audit #10: admin gate ishlamас edi → har allowed chat /halt qila olardi. E5 invariant: control komandalar **authorized + admin-checked**, aks holda rad + audit + alert.

---

## Auditability

| Maydon | Ma'no |
|--------|-------|
| Kim | chat_id + identity |
| Qachon | timestamp |
| Nima | komanda + parametr |
| Natija | accepted/rejected + sabab |

> Har control komanda **Domain Event** (HumanOverride) chiqaradi (PP-007). Audit trail'da "kim /flatten qildi" doim javob bor.

---

## Replay protection

```
Har control komanda: nonce / monotonic sequence
   eski nonce/sequence → REJECTED (replay)
```
| Holat | Himoya |
|-------|--------|
| Eski /flatten message replay (forward/copy) | Nonce/sequence reject (MF7) |
| Telegram duplicate delivery (at-least-once) | Idempotency (HO-4) — bir xil komanda 2 marta = no-op |

---

## Duplicate delivery semantics

Telegram **at-least-once** yetkazishi mumkin (bir xil message 2 marta). Shuning uchun:
- Har komanda **idempotent** (HO-4): /halt 2 marta = halted (no-op 2-chi); /flatten 2 marta = flat (no-op).
- Nonce/sequence: bir xil komanda-instance bir marta ishlanadi.

---

## Timeout semantics

```
Komanda yuborildi → Core ishlamoqda → ACK (accepted/rejected)
   ACK timeout → komanda STALE → keyingi takror yangi nonce talab qiladi
```
| Holat | Qaror |
|-------|-------|
| Komanda Core'ga yetdi, ACK kechikdi | Komanda bajarilgan bo'lishi mumkin (idempotency himoya qiladi) |
| Eski komanda kech kelib bajarilsa | Stale → timeout reject (MF8) |
| /flatten ACK yo'q | Founder /status bilan tekshiradi (UNKNOWN count) — kommand'ni ko'r-ko'rona takrorlamaydi |

> **Muhim:** control komanda ham E4 UNKNOWN falsafasiga bo'ysunadi — ACK kelmasa, "bajarildimi?" savoliga javob = Core holatini (status) tekshirish, ko'r-ko'rona resend emas.

---

## Telegram = ishonchsiz, lekin xavfsizlik bog'liq emas (P3)

| Telegram holati | Control |
|-----------------|---------|
| Available | Komandalar ishlaydi |
| Down/lag | Founder komanda yubora olmaydi — lekin **Core auto-halt on disconnect** (E1) + server-side stops himoya qiladi (MT-7) |
| Kelajak (post-MVP) | Alternativ control path (web/CLI) — Telegram yagona nuqta bo'lmasligi |

> ⚠️ **Residual (MVP):** Telegram = yagona control surface (DL-019). Telegram down bo'lsa, Founder qo'lda override qila olmaydi — lekin Core mustaqil himoya qiladi (auto-halt, stops). Alternativ control = post-MVP. Bu **eksplitsit qabul qilingan MVP cheklov** (yashirilmagan).

---

## Invariantlar (Telegram Control Surface)

| # | Invariant | Asos |
|---|-----------|------|
| TC-1 | Control komandalar authorized + **admin-gated** (legacy fix) | audit #10, MF6 |
| TC-2 | Har control komanda audit Domain Event (kim/qachon/nima/natija) | PP-007 |
| TC-3 | Replay-protected (nonce/sequence); duplicate delivery idempotent | MF7, HO-4 |
| TC-4 | Komanda ACK timeout → STALE; resend yangi nonce (ko'r-ko'rona emas) | E4 UNKNOWN falsafasi |
| TC-5 | Telegram down → safety Core-enforced (alternativ control = post-MVP, eksplitsit) | P3, MT-7, DL-019 |
| **TC-6** | **Hardened auth/replay:** (a) admin gate **sender user-id**'ga (chat_id emas — guruh chatda 2-shaxs himoyasi, legacy #10); (b) **server-minted nonce/challenge** (client message emas — forward/copy replay himoyasi); (c) durable per-Account **command ledger** (seen-command-key + monotonic sequence + admin user-id) — Account-owned state (ADR-004 precedent), cross-transition replay himoyasi | E5 PT R5 (#5), audit #10 |

---
*Keyingi: [E5_ARCHITECTURAL_PRESSURE_TEST](E5_ARCHITECTURAL_PRESSURE_TEST.md) — 7-rol red-team.*
