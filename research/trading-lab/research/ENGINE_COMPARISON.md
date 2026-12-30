# Backtest dvigatellari solishtirmasi (D-003 uchun)

**Sana:** 2026-11-15 · **Kontekst:** VektoriX backtesteri auditda ishonchsiz chiqdi (`VEKTORIX_AUDIT.md`: 29 topilma, 4 Critical, 8 High).
Bizning talablar: FX + XAUUSD, Dukascopy bid/ask tick (D-004), spread/komissiya/slippage/swap, IS/OOS, walk-forward, Monte Carlo, MT5 demo (D-005), VektoriX portlari bilan integratsiya, ishni asosan AI agentlar yozadi.

## Tekshirilgan faktlar (GitHub API / PyPI, 2026-11-15)

| Dvigatel | Litsenziya | Faollik | Versiya holati | Python / Windows | FX/MT5 |
|---|---|---|---|---|---|
| **NautilusTrader** | LGPL-3.0 | push 2026-11-14, ★31.5k | barqaror **1.231.0** (2026-08-02); **2.0.0rc9** (2026-11-10) — Rust-native qayta yozish, RC | 1.231: Py 3.12–3.14, win_amd64 wheel bor; 2.0rc: Py 3.13–3.15 | rasmiy MT5 adapter **yo'q** (issue #1764 ochiq); jamoa adapteri `mt5connect` 0.1.0 (MIT, yangi); IB adapter bor |
| **QuantConnect LEAN** | Apache-2.0 | push 2026-11-13, ★22.5k | uzluksiz (GitHub release ishlatmaydi); `lean` CLI 1.0.233 | C# yadro + Python 3.11 algoritmlar, Docker orqali lokal | Forex/CFD Quote: Tick…Daily; MT5 brokerage **yo'q**; tick data bulutda pullik reja |
| **vectorbt** | Apache-2.0 + Commons Clause (NOASSERTION) | v1.2.1 (2026-11-11) | barqaror | Python | vektorlashtirilgan; order-level realizm zaif — faqat parametr skrining |
| **hftbacktest** | MIT | oxirgi push 2025-12-23 | Rust 0.9.4 | Python bog'lamasi | L2/L3 order book, kripto HFT uchun — bizning FX bar/tick strategiyalarga ortiqcha |
| **backtrader** | GPL-3.0 | oxirgi push 2024-08-19 | faol emas | Python | oddiy bar strategiyalar; tavsiya etilmaydi |
| **MT5 Strategy Tester** | proprietary (bepul) | MetaQuotes | — | MQL5 | broker real tick + spread + swap; MQL5 kodi talab qiladi |

Manbalar: [nautilus PyPI](https://pypi.org/project/nautilus-trader/), [nautilus releases](https://github.com/nautechsystems/nautilus_trader/releases/tag/v2.0.0rc9), [nautilus integrations](https://docs.nautilustrader.io/integrations), [issue #1764](https://github.com/nautechsystems/nautilus_trader/issues/1764), [mt5connect](https://pypi.org/project/mt5connect/), [nautilus_mt5 (Codeberg)](https://codeberg.org/hitagi/nautilus_mt5), [LEAN](https://github.com/quantconnect), [lean-cli](https://github.com/QuantConnect/lean-cli), [LEAN engine docs](https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/algorithm-engine), [frameworks overview](https://python.financial/guides/python-backtesting-frameworks/).

## Talablar bo'yicha baho

> **REVIEW RV-16:** quyidagi "(FACT)" belgilari har bir katak uchun alohida manba bilan tasdiqlanmagan — ular **dokumentatsiya bo'yicha da'vo (CLAIMED)** deb o'qilsin. F0/F1 da har biri amalda (golden test bilan) tekshiriladi; ayniqsa Nautilus'da **swap/financing modeli** (UNKNOWN) — D-003 uchun majburiy talab, F1 da birinchi tekshiriladi.

| Talab | Nautilus | LEAN | VektoriX (hozir) | MT5 Tester |
|---|---|---|---|---|
| Bid/ask tick, spread | ✅ QuoteTick (FACT) | ✅ Quote tick (FACT) | ❌ (audit F-02) | ✅ |
| Komissiya / slippage modeli | ✅ fill/fee modellari (FACT) | ✅ per-security modellari (FACT) | ❌ lotga bog'liq emas | ✅ |
| Swap/financing | 🟡 UNKNOWN darajada — tekshirish kerak | ✅ margin/financing modeli (ikkilamchi manba) | ❌ | ✅ |
| Backtest = live bir xil kod | ✅ (dizayn printsipi, FACT) | ✅ (FACT) | ❌ (A-006 buzilgan) | ✅ MQL5 ichida |
| Walk-forward / Monte Carlo / overfitting | ❌ ichida yo'q — o'zimiz yozamiz | 🟡 optimizatsiya bor, WF/MC o'zimiz | ❌ | 🟡 forward-test bor |
| MT5 ijro | 🟡 jamoa adapteri (yangi, tekshirilmagan) | ❌ | 🟡 o'z adapteri (audit qilingan) | ✅ |
| Dukascopy data yuklash | ✅ pandas → QuoteTick wrangler (INFERENCE: hujjatda bor) | 🟡 o'z formatiga konvertatsiya | 🟡 | 🟡 custom symbol |
| AI agentlar uchun hujjat/oson | ✅ keng docs, Python API | 🟡 C# yadro, Docker | ❌ | 🟡 MQL5 |
| Litsenziya xavfi (shaxsiy foydalanish) | past (LGPL, kutubxona sifatida) | yo'q (Apache) | — | — |

## Xulosa (INFERENCE)
- "Bundan yuqori" variant bitta dvigatel emas — **ikki mustaqil hakam**: asosiy tadqiqot Nautilus'da, finalistlar MT5 Strategy Tester'da (broker real tick) kross-validatsiya. Natijalar mos kelmasa — strategiya qabul qilinmaydi.
- VektoriX: domen (Strategy Instance, Account), `core/risk`, monitoring va orkestratsiya qatlami bo'lib qoladi; o'z `runner`i nafaqaga chiqadi (audit: REWRITE).
- Nautilus versiyasi: 1.231 barqaror vs 2.0 RC — alohida qaror.
