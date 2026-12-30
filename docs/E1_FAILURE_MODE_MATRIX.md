# E1 / Story 4 — Failure Mode Matrix

**Loyiha:** VektoriX · **Epic:** E1 — Broker Truth Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** Story 1 (ConnectionState), Story 2 (Reconciliation), Story 3 (Order Lifecycle)
**Cheklov:** Kod yo'q — failure-path dizayni va severity baholash.

> Har failure: **Detection · Impact · Recovery · Data Loss Risk · Invariant Risk · Severity.** Severity = agar **dizayn bo'yicha hal qilinmasa** qanchalik xavfli (legacy'da aynan shular hal qilinmagan edi).

---

## Severity ta'rifi

| Severity | Ma'no |
|----------|-------|
| 🔴 CRITICAL | Kapital yo'qotish / phantom position / risk bypass — to'g'ridan-to'g'ri |
| 🟠 HIGH | State corruption / duplicate / boshqarilmaydigan exposure |
| 🟡 MEDIUM | Stale data / kechikkan reconciliation / vaqtinchalik noaniqlik |
| 🟢 LOW | Degradatsiya, lekin invariant buzilmaydi |

---

## Failure Mode Matrix

| # | Failure | Detection | Impact | Recovery (dizayn) | Data Loss Risk | Invariant Risk | Severity |
|---|---------|-----------|--------|-------------------|----------------|----------------|----------|
| F1 | **Broker disconnect** | Heartbeat timeout (CS) | Trading to'xtaydi; lokal projection muzlaydi | CONNECTED/DEGRADED → RECONNECTING; mavjud pozitsiyalar broker-side SL/TP'da; yangi order HALT | Yo'q (broker truth saqlanadi) | CS-3 (agar order o'tib ketsa) | 🟠 HIGH |
| F2 | **Broker reconnect** | Transport tiklandi | ⚠️ Eng xavfli moment — phantom closure xavfi shu yerda | RECONNECTING → **RECONCILING** (CONNECTED EMAS) → reconcile → CONNECTED | Reconcile xato bo'lsa: trade record | CS-1, RC-1 (phantom closure) | 🔴 CRITICAL |
| F3 | **Network partition** (qisman/flapping) | Heartbeat oraliq kechikish | Snapshot qisman/eskirgan bo'lishi mumkin | DEGRADED (reduce-only); flapping → RECONNECTING; **snapshot completeness gate** qisman snapshot'ni rad etadi | Yo'q (gate himoyalaydi) | I-011 (qisman snapshot = "flat" deb o'qilishi) | 🔴 CRITICAL |
| F4 | **Order timeout** (javob yo'q) | SUBMITTING'da javob `submit_timeout`dan oshdi | Naked/duplicate/phantom position xavfi | → **UNKNOWN** (Story 3); RECONCILING'da idempotency lookup | Yo'q | OL-2/OL-3 (fail deb taxmin / resubmit) | 🔴 CRITICAL |
| F5 | **Duplicate submit** | Bir intent ikki marta submit urinishi | Ikki position → 2× exposure | Idempotency key + UNKNOWN-blocks-resubmit (OL-1/OL-2) | Yo'q | OL-1, I-013 (exposure 2×) | 🔴 CRITICAL |
| F6 | **MT5 restart** (broker terminal) | Connection drop + reconnect | Disconnect + barcha in-flight noaniq | F1+F2 zanjiri: RECONNECTING → RECONCILING → idempotency lookup (UNKNOWN order'lar) | Yo'q | F2/F4 bilan bir xil | 🟠 HIGH |
| F7 | **VektoriX restart** (bizning process) | Startup'da lokal projection mavjud, broker holati noma'lum | Lokal projection eskirgan; in-flight intent yo'qolishi mumkin | Startup = DISCONNECTED → RECONNECTING → **RECONCILING** (majburiy); persist qilingan idempotency key'lar UNKNOWN sifatida resolve qilinadi (OL-1 pre-persist) | In-flight intent persist qilinmagan bo'lsa: **order intent yo'qoladi** | OL-1 (pre-persist shart), CS-1 | 🔴 CRITICAL |
| F8 | **Clock skew** (lokal vs broker vaqt) | Lokal time ≠ broker server time | Order timeout / SL/TP / killzone noto'g'ri hisoblanishi; "stale" noto'g'ri baholanishi | Vaqt broker server time'ga normalize qilinadi (Clock — legacy'da bor edi); timeout'lar **monotonic** lokal soatda o'lchanadi, wall-clock'da emas | Yo'q | Timeout semantikasi noto'g'ri ishlashi | 🟡 MEDIUM |
| F9 | **Reconciliation failure** (gate o'tmadi / anomaly) | Snapshot ishonchsiz YOKI tushuntirib bo'lmaydigan mismatch | CONNECTED'ga o'tib bo'lmaydi; trading HALTED | Outcome = ANOMALY → halt + **human alert** (PP-006); CONNECTED'ga O'TMA | Yo'q (xavfsiz halt) | RC-1/RC-5 (noto'g'ri yopish) | 🟠 HIGH |
| F10 | **Unknown position state** (broker'da bor, link yo'q) | Reconciliation Case A, lekin Strategy Instance'ga bog'lanmaydi | Boshqarilmaydigan exposure | ADOPT + `UNLINKED/ORPHAN` + human alert; auto-flatten YO'Q; risk engine exposure sifatida sanaydi | Yo'q | I-012 (exposure), RC-4 | 🟠 HIGH |
| F11 | **Stale local snapshot** (DEGRADED'da eski data bilan qaror) | DEGRADED holati; heartbeat eskirgan | Eski narx/holat asosida yangi entry → noto'g'ri qaror | DEGRADED = **reduce-only** (yangi entry YO'Q); recovery'da majburiy reconcile (CS-2) | Yo'q | CS-2 (eski data bilan entry) | 🟠 HIGH |
| F12 | **Partial fill** (qisman bajarildi) | Broker fill volume < so'ralgan | Lokal volume ≠ broker volume | PARTIALLY_FILLED (OL); Reconciliation Case C broker volume'ni qabul qiladi + partial trade_record | Qisman (delta deal topilmasa) | Case C resolution | 🟡 MEDIUM |
| F13 | **Broker-side SL/TP urildi (disconnect paytida)** | Reconnect'da: lokalda position bor, brokerda yo'q + history'da close deal | Position yopildi, biz bilmadik | Reconciliation Case B: history close deal **tasdiqlaydi** → legitim close, trade_record yoz | Yo'q (history tasdiqlaydi) | RC-1 (tasdiqsiz yopish bo'lmasligi) | 🟡 MEDIUM |
| F14 | **Broker-side / qo'lda SL/TP o'zgartirildi** | Reconciliation Case D | Lokal SL/TP eskirgan | Broker yutadi → lokal yangilanadi + alert | Yo'q | RC-2 (broker truth) | 🟢 LOW |

---

## Failure → ConnectionState/Order holat xaritasi

```
Disconnect (F1)  ──► RECONNECTING
Reconnect (F2)   ──► RECONCILING  ◄── eng kritik gate (phantom closure)
Partition (F3)   ──► DEGRADED → (flapping) RECONNECTING; snapshot gate
Order timeout(F4)──► Order UNKNOWN ──► (RECONCILING) idempotency lookup
Restart (F6/F7)  ──► DISCONNECTED → RECONNECTING → RECONCILING
Recon fail (F9)  ──► ANOMALY → halt + human alert
```

---

## Asosiy kuzatuv — CRITICAL'lar qayerga to'planadi

5 ta CRITICAL failure (F2, F3, F4, F5, F7) — **hammasi Broker Truth Boundary'da**. Legacy aynan shularda yiqilgan:

| Legacy xato (forensic audit) | E1 dizayn javobi |
|------------------------------|------------------|
| Phantom closure (#1) | F2/F3 — RECONCILING gate + snapshot completeness (RC-1) |
| Empty snapshot = "closed" (#3) | F3 — snapshot completeness gate (I-011) |
| Order timeout = blind retry | F4 — UNKNOWN holati (OL-3) |
| Duplicate position | F5 — idempotency key (OL-1) |
| Restart re-arms / loses intent | F7 — pre-persist idempotency + RECONCILING |

→ E1'ning butun qiymati: bu 5 CRITICAL'ni **dizayn darajasida** yopish, implementatsiyaga qoldirmasdan.

---
*Keyingi: [E1_ARCHITECTURAL_PRESSURE_TEST](E1_ARCHITECTURAL_PRESSURE_TEST.md) — ADR-001/002/003 shu failure'lar ostida hali ham to'g'rimi?*
