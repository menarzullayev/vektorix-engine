# 03 — Product Principles

**Loyiha:** VektoriX  ·  **Hujjat holati:** DRAFT — Blok 1 (2026-06-20)

---

## Maqsad

Bu hujjat **qaror qabul qilish qoidalari** ni belgilaydi.

Keyinchalik har qanday feature, integratsiya yoki arxitektura qarorida shu prinsiplar mezon bo'ladi:
*"TradingView integratsiya qilamizmi? Copy trading qo'shamizmi? Manual trading UI kerakmi?"*

Vision bu savolga javob bermaydi. Product Principles beradi.

---

## Prinsiplar

### PP-001 — Trading-first, AI-second

AI qiymat qo'shadi — lekin tizimning ishlashi uchun majburiy emas.

AI o'chirilsa yoki ishlamasa ham VektoriX ishlashi kerak.
Core qiymat: market data, strategiya, risk, execution.
AI — bu ustiga qo'yiladigan optional intelligence layer.

**Qachon qo'llaniladi:** AI feature taklif qilinganda. Savollar:
*"AI bo'lmasa bu flow ishlayaptimi? Ishlasa — qo'shamiz. Ishlamasa — avval core ni tuzating."*

*(DL-005 bilan mos)*

---

### PP-002 — Lifecycle-first

Biz indikator, chart, broker yoki bot emasmiz.
Biz **butun Trading Lifecycle ni boshqaramiz:**

```
Idea → Backtest → Paper Trading → Risk → Execution → Monitoring → Analytics → P&L
```

Har feature shu lifecycle'dagi qaysi bosqichga xizmat qilishi bilan baholanadi.
Lifecycle'dan tashqariga chiqadigan feature — VektoriX emas, boshqa tool.

**Qachon qo'llaniladi:** Yangi feature scope belgilanganida.
*"Bu feature lifecycle'ning qaysi bosqichida? Agar hech qaysisida emas — platforma ichida emas."*

*(DL-010 bilan mos)*

---

### PP-003 — Provider Agnostic

Hech qaysi broker yoki exchange core emas.

Bugun Binance. Ertaga MT5. Keyinroq IBKR, Bybit, Alpaca.
Platforma o'zgarmaydi — adapter o'zgaradi.

Feature yoki arxitektura biror providerga bog'liq bo'lsa — bu red flag.

**Qachon qo'llaniladi:** Integratsiya yoki data model yozilganda.
*"Bu kod faqat Binance da ishlayaptimi? Adapter'ga ko'chirish kerak."*

*(DL-004, DL-010 bilan mos)*

---

### PP-004 — Production-first

Placeholder yo'q. Fake workflow yo'q. Demo arxitektura yo'q.

Har yozilgan komponent production ready bo'lishi kerak:
logging, error handling, retry, observability — default.
"Keyinroq to'g'irlaymiz" — yo'q.

**Qachon qo'llaniladi:** Har bir implementation qarorida.
*"Bu kod production da ishlayaptimi yoki faqat demo uchunmi?"*

---

### PP-005 — Risk Before Execution

Signal kelgani uchun order yuborilmaydi.

```
Signal → Risk Check → [✅ approved] → Execution
                    → [❌ rejected] → Log + Alert
```

Risk Engine'ni bypass qiladigan hech qanday yo'l yo'q.
Bu Trading OS ning fundamental va murosasiz qoidasi.

**Qachon qo'llaniladi:** Execution path yozilganda, signal → order zanjirida.
*"Bu order Risk Engine'dan o'tdimi? Yo'q bo'lsa — yubormaydi."*

*(DL-006 bilan mos)*

---

### PP-006 — Human Override

Tizim avtomatik ishlaydi — lekin oxirgi nazorat odamda.

AI yoki strategiya foydalanuvchini bloklay olmaydi.
Foydalanuvchi istalgan vaqtda:
- Strategiyani to'xtatishi
- Pozitsiyani yopishi
- Tizimni override qilishi mumkin

**Qachon qo'llaniladi:** Automation feature yozilganda.
*"Foydalanuvchi bu jarayonni override qila oladimi? Yo'q bo'lsa — bloker."*

---

### PP-007 — Observability by Default

Har signal, order, risk qarori va provider xatosi **audit trail** da bo'lishi kerak.

*"Nega bu trade yuborildi?"* — bu savolga doim javob topilishi shart.
Trading tizimda ko'rinmaslik = ishonchsizlik = kapital xavfi.

Log, metric, trace — feature emas, **infratuzilma standarti.**

**Qachon qo'llaniladi:** Har yangi komponent yozilganda.
*"Bu komponent nimani loglaydi? Xatosi qanday aniqlash mumkin? Monitoring bor?"*

---

## VektoriX ataylab QILMAYDI

| Yo'nalish | Sabab |
|-----------|-------|
| Manual trading UI (chart, click-to-trade) | Lifecycle scope'dan tashqari — bu TradingView ishi |
| Social trading / copy trading | Asosiy lifecycle'ni murakkablashtiradi; keyinroq, alohida modul sifatida |
| Broker bo'lish / fond boshqarish | Litsenziya va regulatory — boshqa biznes |
| AI-only strategiya (odam yozmagan) | PP-001 va PP-006: AI helper, AI driver emas |

---

## Prinsiplar va Decision Log o'rtasidagi bog'liqlik

| Prinsip | Decision Log |
|---------|-------------|
| PP-001 (Trading-first) | DL-005 |
| PP-002 (Lifecycle-first) | DL-010 |
| PP-003 (Provider Agnostic) | DL-004, DL-010 |
| PP-005 (Risk Before Exec) | DL-006 |
| PP-006 (Human Override) | — (yangi) |
| PP-007 (Observability) | — (yangi) |

---
*Oxirgi yangilanish: 2026-06-20*
