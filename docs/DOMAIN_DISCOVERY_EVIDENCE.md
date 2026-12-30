# Domain Discovery — Evidence Matrix

**Loyiha:** VektoriX · **Hujjat holati:** DRAFT — Session 2 (2026-06-20)
**Maqsad:** Legacy forensic audit'dan chiqqan **dalillarni** domen chegarasi qarorlariga ko'chirish. Bu hujjat [09_DOMAIN_MODEL.md](09_DOMAIN_MODEL.md) uchun input.

> Zanjir auditlanadigan bo'lishi uchun:
> ```
> Forensic Audit → Evidence Matrix (bu hujjat) → Domain Model → PRD → Roadmap → Architecture
> ```
> Har domen qarori `Evidence ID` orqali [LEGACY_TRADE_FORENSIC_AUDIT.md](LEGACY_TRADE_FORENSIC_AUDIT.md) dagi `file:line` dalilga bog'lanadi.

---

## 🔴 Eng xavfli savol: SOURCE OF TRUTH

Domen chegarasidagi **eng asosiy** qaror. Noto'g'ri tanlansa — Account Aggregate, Position lifecycle, Reconciliation, Recovery, Event sourcing — hammasi noto'g'ri ketadi.

**Legacy nima qildi (dalil E-005):**
- Deklaratsiya: "broker = source of truth" (CLAUDE.md, `reconciler.py`, `mt5_broker.py`)
- Amalda: `MT5Broker.positions()` `None` (disconnect) va `[]` (haqiqatan flat) ni **bir xil** `[]` ga collapse qiladi (`mt5_broker.py:231-232`)
- Oqibat: vaqtinchalik uzilishda phantom closure (#3 CRITICAL), reconciler orphan (#16) — **chunki "broker flat" va "broker jim" ajratilmagan**

**VektoriX uchun domen darsi:**
> Source of Truth = broker (fills/positions uchun **authoritative**), lekin lokal holat — **reconciled projection** bo'lishi kerak, va **connection-state** (broker erishiladimi?) modelning birinchi darajali qismi bo'lishi shart.
> "Broker nima deydi" ≠ "broker javob beryaptimi". Bu ajratish Account Aggregate ichida yashashi kerak.

Ko'p trading platformalar aynan shu chegarani — **broker state vs local state** — noaniq qoldirib qulaydi. VektoriX buni eksplitsit modellashtirishi shart.

---

## Evidence Matrix

| Evidence ID | Legacy kuzatuvi (audit dalili) | Manba `file:line` | Domen ta'siri |
|-------------|-------------------------------|-------------------|---------------|
| **E-001** | Position **brokerda** yashaydi; lokal DB `positions` jadvali — sinxronlangan projection | `mt5_broker.py:229`, `monitor.detect_closures:40`, `reconciler:18` | **Position — Aggregate Root EMAS.** Account ichidagi projection/entity. Uni authoritative deb hisoblash phantom closure'ga olib keldi |
| **E-002** | `RiskPolicy.evaluate` — **stateless** sof funksiya (signal + account snapshot → RiskDecision); mutable state yo'q, faqat config | `policy.py:68-172` | **Risk Policy — Aggregate EMAS.** Domain Service (stateless evaluation). Risk parametrlari (tier, cap, floor) — Value Object |
| **E-003** | Account reconciliation mavjud; `account_info` (margin) RiskPolicy ichida; equity jadvali; exposure pozitsiyalardan hisoblanadi | `reconciler:18`, `policy.py:109`, `live.py:250` | **Account — kuchli Aggregate Root nomzodi.** Kapital/margin/exposure/reconciliation shu yerda birlashadi. Legacy uni modellashtirmagani uchun holat tarqab ketgan |
| **E-004** | `events` jadvali + `EventType`/`Event` dataclasslar **scaffolded, lekin O'LIK** (1 reconciler qatori, event-bus ulanmagan) | `repository:82,320`, `core/events.py:66` (dead) | **Domain Events kerak** (audit trail PP-007 + integratsiya), lekin **ulanishi** shart, scaffold emas. Legacy call-driven, event-driven emas |
| **E-005** | "broker = source of truth", lekin `positions()` `None`/`[]` ni collapse qiladi | `mt5_broker.py:231-232` | **Source of Truth chegarasi connection-state'ni modellashi shart** (yuqorida). Foundational |
| **E-006** | AdaptiveRisk rolling-WR holati **global** (bitta `risk_state.json`), alohida persist | `adaptive_risk.py`, `live.py:65-67` | **Performance/WR holati Strategy Instance'ga tegishli** (per-strategy), global emas. Multi-strategy VektoriX'da Strategy Instance ichiga ko'chishi shart |
| **E-007** | POI cooldown holati **faqat xotirada**, restart'da yo'qoladi → dublikat pozitsiya | `poi_tracker.py:36-37,167-177` | **Strategiya execution holati (nima bajarilgan) persistent bo'lishi va Strategy Instance lifecycle qismi bo'lishi shart**, aks holda restart idempotency'ni buzadi. DL-014 bilan bog'liq |
| **E-008** | SimBroker/backtest **yo'q**; yagona MT5Broker; strategiya SL/TP price emit qiladi, lekin execution MT5-coupled | butun tree, `executor.py`, `mt5_broker.py` | **DL-007 (Strategy/Execution ajratish) va DL-004 (Provider adapter) ni tasdiqlaydi.** Execution — alohida bounded context; Broker = Port ortidagi Adapter |
| **E-009** | Signal `accepted`/`rejection_reason` bilan persist qilinadi | `repository.py:16-35` | `SignalGenerated` / `SignalRejected(reason)` — domain event'lar. Rejection sababi domen-ma'noli (audit trail) |
| **E-010** | Exit orderlar (modify/close) RiskPolicy'ni **ataylab** bypass qiladi — faqat riskni kamaytiradi | `live.py:304-332`, `manager.py:30` | **Domen qoidasi:** "exposure ochish/oshirish" (Risk'dan o'tishi shart) ≠ "exposure kamaytirish/yopish" (shart emas). Risk gate — ENTRY concern |
| **E-011** | Strategiyada lifecycle state machine **yo'q**; restart POI re-arm qiladi; `--paper` live order joylaydi | `__main__.py:173`, `poi_tracker.py:36` | **DL-014 ni tasdiqlaydi:** Strategy Instance eksplitsit lifecycle (IDEA→…→ARCHIVED) + persistent holat talab qiladi. Backtest/paper/live — holatlar, flag emas |
| **E-012** | Kill switch = file flag, **faqat entry** bloklaydi, "flatten-now" yo'q; admin gate buzilgan | `halt.py`, `auth.py:16` (broken) | **Human Override (PP-006/DL-011) domen qobiliyati:** "halt entries" VA "close positions" — alohida komandalar. Authorization — domen concern'i |

---

## Domain Hypothesis — Decision Log

> Audit tugagani uchun dalil ustuni **to'ldirilgan**. "Proposed Decision" — tasdiqlash/rad qilish uchun gipoteza, yakuniy emas.

| # | Savol | Gipoteza | Audit dalili | Proposed Decision |
|---|-------|----------|--------------|-------------------|
| D-1 | **Account — Aggregate Root?** | Ha | E-003, E-005, E-006 | ✅ **EHTIMOLI YUQORI** — Account = kapital/margin/exposure/reconciliation/connection-state konteksti. DL-014 ikkinchi aggregat |
| D-2 | **Position — Aggregate?** | Yo'q, projection | E-001, E-003 | ✅ **TASDIQLANDI projection** — Account ichidagi entity (I-004 invariant) |
| D-3 | **Risk Policy — Aggregate yoki Service/VO?** | Domain Service / VO | E-002 | ✅ **Domain Service** (stateless) + Risk Parameters **Value Object** |
| D-4 | **Domain Events kerakmi?** | Ha | E-004, E-009, E-012 | ✅ **HA** — audit trail (PP-007) + integratsiya. Ulanishi shart (legacy'da o'lik edi) |
| D-5 | **Source of Truth?** | Broker authoritative + reconciled projection | E-005, E-001 | ✅ Broker = fills/positions uchun authoritative; lokal = **connection-state-aware reconciled projection** |
| D-6 | **Performance/WR holati qayerda?** | Strategy Instance | E-006 | ✅ **Strategy Instance** (per-strategy), global emas |
| D-7 | **Portfolio — Aggregate?** | Erta | (legacy dalili yo'q — single position) | ⏸️ **DEFER** — dalil yo'q; multi-strategy bosqichida qayta ko'riladi |

---

## Genuinely OPEN — auditdan kelib chiqmaydi (foydalanuvchi/arxitektura qarori kerak)

Bu savollar koddan **isbotlanmaydi** — ular arxitektura tanlovi:

| ID | Ochiq savol | Nega muhim |
|----|-------------|-----------|
| O-1 | Account = bitta broker-account mi yoki tenant mi? | DL-003 (multi-tenant) bilan kesishadi. Account aggregat chegarasini belgilaydi |
| O-2 | Bitta Strategy Instance ↔ bitta Account, yoki many-to-many? | Aggregat munosabati va execution routing'ni belgilaydi |
| O-3 | **Domain Events — event-sourced (source of truth) yoki audit-log projection?** | Eng katta arxitektura qarori. Event sourcing → Account/Position holati event'lardan qayta tiklanadi. Audit log → faqat kuzatuv |
| O-4 | Connection-state — Account aggregat ichida yoki alohida Session/Connection aggregat? | Source of Truth modelining shakli |

---

## Status (2026-06-20 — tasdiqlangan)

D-1…D-7 **CONFIRMED** va [09_DOMAIN_MODEL.md](09_DOMAIN_MODEL.md) Session 2'ga yozildi ([DL-015]). D-5 Source of Truth: **ConnectionState Account ichida**. O-4 (alohida Session aggregat) — **DEFER** (dalil yo'q).

**O-2 RESOLVED:** Strategy Instance ↔ Account = **N→1** (DL-016). Exposure cap per-Account (I-012/I-013).
**O-1 RESOLVED:** Account = **Broker Account**; Tenant → Accounts[]; Provider binding (DL-017, I-014/I-015).

**BacktestResult RESOLVED:** RunResult VO (Strategy Instance ichida, mode BACKTEST|PAPER) — DL-018, I-016.

✅ **Domain Model tactical qatlam YAKUNLANDI.** Qolgan savollar (O-3 event-sourcing, O-4 Session aggregat, Tenant to'liq modellashuvi, Portfolio) — **arxitektura bosqichi**.

---
*Manba: [LEGACY_TRADE_FORENSIC_AUDIT.md](LEGACY_TRADE_FORENSIC_AUDIT.md) (workflow w91xp3gr0). Read-only — dalillar koddan, qarorlar gipoteza.*
*Oxirgi yangilanish: 2026-06-20*
