# Backtest dvigatelining mustaqil auditi (2026-12-30)

Asos branch: `feat/f2-intraday-momentum` (aa75341). Ma'lumot fayllari bulutda yo'q: sun'iy tick qatorlari va repodagi fixture'lar ishlatildi. Yangi testlar: `tests/audit/test_engine_audit.py` (20 ta o'tadi, 1 ta xfail-strict).

## Qisqa xulosa

Gipotezalarni shu dvigatelda **boshlash mumkin, shartli**: faqat tick darajasidagi oila dvigatellarida (`f*_reference`, `*_nautilus`, umumiy `costs.py` / `metrics.py`), BT-1 bar runner'da emas. Shartlar:
1. Yangi gipotezalar BT-1 runner'da (`runner.py`, `scripts/bt4..bt12`) hisoblanmasin (F-1).
2. Kunlik zarar, umumiy drawdown va ochiq risk qoidalari alohida qatlamda kodlansin yoki gipoteza faqat bitta bitim/kun bo'lsin (F-2).
3. $50/$100 uchun risk foizi va `cost_mult` filtri oldindan hisoblab belgilansin (F-3).

## Topilmalar (jiddiylik bo'yicha)

| # | Daraja | Topilma | Dalil | Natijaga ta'siri |
|---|---|---|---|---|
| F-1 | YUQORI | BT-1 bar runner gap'da stopni stop narxida yopadi, bar boshqa narxdan ochilgan bo'lsa ham. Bar 90 dan ochilib, stop 95 bo'lsa chiqish 95. | `vektorix/backtest/runner.py:390,395`; test `test_f1_bt1_runner_stop_gap_fills_at_the_open_not_at_the_stop` (xfail-strict; xfail'siz ishga tushirilganda `Decimal('95') == Decimal('90')` xatosi chiqadi). Qo'shimcha: kirish signal shamining close narxida (`runner.py:408`), spread va slippage yo'q, faqat tekis `cost_per_trade`; replay oxirida ochiq pozitsiya baholanmaydi; kunlik zarar va drawdown faqat yopilgan bitimlardan. | BT-1 runner natijalari (bt4..bt12, tournament) optimistik. Gipoteza tanlash uchun yaroqsiz. |
| F-2 | YUQORI | Kunlik zarar 5-6%, umumiy drawdown 10/15/20% va ochiq risk 5% qoidalari tick oila dvigatellarida kodda majburlanmaydi. Faqat 1% sizer bor va post-hoc G4 (day-end drawdown <= 20%). `RiskParameters` (daily_loss_limit, drawdown_limit) faqat BT-1 runner'dagi `TradingSystem` orqali ishlaydi. | `grep -i "daily_loss\|drawdown_limit\|halt\|circuit"` `*_reference.py`, `*_nautilus.py`, `family_trials.py` bo'yicha 0 natija. | F2 da bitta bitim/kun va risk 1% bo'lgani uchun tuzilmaviy jihatdan kunlik chegara oshmaydi (gap bundan mustasno, F-5). Bir kunda bir nechta bitim ochadigan oilalarda (F1/F3/F4/NR, yangi gipotezalar) chegara yo'q. |
| F-3 | O'RTA | L3 filtri (`D >= 15 x s_med`) va minimal lot birga $50/$100 da 1% riskni imkonsiz qiladi. 0.01 lot ning stop masofasidagi zarari: EURUSD 105 pt = 1.05 USD, GBPUSD 135 pt = 1.35 USD, XAUUSD 2445 pt = 2.445 USD. | `test_c1_*`, `test_c3_*`. Motor lotni oshirmaydi, `SKIPPED_SIZE` beradi (to'g'ri). | 1% riskda $50 ham $100 ham EURUSD/GBPUSD/XAUUSD da savdo qilolmaydi. Kerakli risk: EURUSD $50 >= 2.1%, $100 >= 1.05%; GBPUSD $50 >= 2.7%, $100 >= 1.35%; XAUUSD $50 >= 4.9%, $100 >= 2.45% (XAUUSD 3% chegaradan oshadi, $50 uchun yaroqsiz). Backtest'ni `start_balance=50/100` va shu risk bilan alohida o'tkazish kerak. |
| F-4 | O'RTA | Margin kirish tekshiruvi `margin > balance` (balansning 100% gacha margin ruxsat). Margin darajasi <= 100 bo'lsa `RISK_ALERT` yoziladi, lekin pozitsiya yopilmaydi, broker stop-out simulyatsiya qilinmaydi. | `f2_reference.py:316`; `test_c4_*`: $100, risk 3%, tor stoplar: 1016 bitim, 782 ta RISK_ALERT. | Kichik depozit va katta risk/tor stopda real broker pozitsiyani strategiya stopidan oldin yopishi mumkin; backtest buni ko'rmaydi. G0 bunday yugurishni UNEXPLAINED deydi, ya'ni jim o'tib ketmaydi. |
| F-5 | O'RTA | Gap stopdan o'tganda chiqish gap tickida (to'g'ri), lekin zarar rejalashtirilgan riskdan katta: S-08-L stsenariysida zarar 508 pt, reja 200 pt, R = -2.54 (xarajatsiz). | `test_d1_*`. | "Bitim uchun maksimal 3%" qattiq chegara emas. Gap xavfi yuqori vaqtlarda (juma kechasi, yangiliklar) risk 1% bo'lsa ham 2-3% zarar bo'lishi mumkin. |
| F-6 | PAST | Drawdown day-end mark-to-market bilan o'lchanadi, ya'ni intraday maksimumning quyi chegarasi. F2 kun ichida yopiladi, shuning uchun balans drawdown'iga teng (test E-1 tasdiqlaydi). Kechadan o'tadigan oilalarda (turtle, breakout) kam baholanadi. | `metrics.py` docstring; `test_e1_*`. | Faqat ko'p kunli strategiyalarda ahamiyatli. |
| F-7 | PAST | `uv.lock` eskirgan: 14 paket (faqat pytest/mypy/ruff), numpy/pandas/pyarrow/nautilus yo'q. `uv lock --check` yiqiladi, chunki `requires-python = ">=3.11"`, nautilus-trader==1.231.0 esa `>=3.12,<3.15` talab qiladi. CI `pip install -e ".[dev,nautilus]"` ishlatadi, `uv.lock` ni emas; provenance kodi ham unga tegmaydi. | `uv lock --check`; `grep pyproject\|uv.lock` kod va testlarda 0 natija. | Muzlatilgan sinovlarga ta'sir qilmaydi. Tuzatish yo'li pastda. |

## Nima isbotlandi

- Bazaviy to'plam: 2489 test o'tdi, 9 ta o'tkazib yuborildi (ma'lumot fayllari yo'q), 11 daqiqa.
- Salbiy nazorat (A-1): xarajatsiz va spread=0 tasodifiy yurishda F2 ning o'rtacha bitimi 150 seed x 300 kun, 19 734 bitimda +0.46 punkt, t = 0.16. Edge yo'q (kutilgan).
- Xarajatdan keyin (A-2): V2S0 o'rtacha -12.6 pt (kutilgan -12 = 8 x 1.5 spread, bir marta), V2S1 -24.6 pt (kutilgan -24 = 12 + 2 x 6 slippage); 60 seed da 4 standart xato ichida.
- Xarajat ikki marta hisoblanmaydi (B-1): qo'lda hisoblangan bitim bilan `net_usd` teng (1e-9 aniqlikda).
- Swap (B-2): juma bir marta, chorshanba uch marta, chegara qoidasi `open < r <= close` to'g'ri.
- Sizer (C-1, C-2): minimal lot oshirilmaydi; 10 seed, $100, 3% da initial risk hech qachon 3% dan oshmadi.
- Look-ahead (G-1, G-2): t1 dan keyingi barcha tick'lar olib tashlansa signal ustunlari (B(t0), B(t1), oyna, M20, r) o'zgarmaydi; kirish tick'idan keyingi narxlar tasodifiy o'zgartirilsa kirish qarori o'zgarmaydi.
- Metrikalar (E-1): Sharpe, max drawdown % va USD, profit factor, recovery factor, win rate mustaqil numpy hisobiga teng.
- Tick darajasida bitta shamda SL va TP birga tegish muammosi yo'q: stop har tickda tekshiriladi, take-profit F2 da yo'q.

## Nima tekshirilmadi

- Haqiqiy ma'lumotda ishlash (gaps katalogi, `data_policy`, 2022+ davr), Nautilus va reference tengligi real oyda (skip qilingan 9 test shular).
- F1, F3, F4, turtle, troika, NR oilalarining o'z mantiqi (faqat umumiy `costs.py`/`metrics.py` va F2 reference ko'rildi).
- `evaluation.py` darvozalarining ichki mantiqi, `selection_stats.py` (SPA, DSR, PBO) matematikasi: mavjudligi tasdiqlandi, to'g'riligi tekshirilmadi.
- MT5 pariteti, `mql5/` EA, haqiqiy swap stavkalari (`NOMINAL_SWAP` 2026-11-15 terminal eksporti, tarixiy emas).
- Intraday margin va broker stop-out qoidalari (Exness shartlari hujjatdan olinmadi).

## Walk-forward va permutatsiya

- Walk-forward: kodda yo'q (`walk` bo'yicha 0 natija). IS/OOS oynalari reyestr orqali beriladi, lekin yo'naltirilgan (rolling) qayta tanlash yo'q.
- Monte Carlo: bor. `evaluation.py:555 monte_carlo_drawdown` (blokli bootstrap, G8) va `bootstrap_expectancy_ci`. Demak "MC yo'q" degani aniq emas; yo'q narsa permutatsiya.
- Permutatsiya: kod yo'q; `PERMUTATION_PROTOCOL.md` bu branchda ham yo'q (hujjat boshqa repoda yoki faqat dev-pc da). Hajm bahosi (yozilmadi): 
  - narx yo'li generatori (blok-aralashtirish: M1 log-qaytimlar kunlar ichida, spread va vaqt to'rini saqlab, tick'larga qaytarish): ~250 qator + ~200 qator test;
  - runner (har permutatsiya uchun reference yugurish, p-qiymat va natija JSON): ~150 qator + ~100 qator test;
  - walk-forward o'rami (k va filtr bo'yicha rolling tanlash, OOS bitimlarni birlashtirish): ~200 qator + ~150 qator test.
  Hisoblash: 1000 permutatsiya x 4 finalist x 1 yugurish ~ 4000 yugurish; F2 reference bitta yugurish oylar bo'yicha daqiqalar, ya'ni rejalashtirilgan 29-47 CPU-soat bahosiga yana ~ 1.3 GB RAM/yugurish bilan qo'shiladi. Permutatsiyani M1 darajasida (tick emas) qilish xarajatni keskin kamaytiradi.

## uv.lock ni versiyalarni o'zgartirmasdan tuzatish yo'li

Sinab ko'rildi (bulutda nusxada, repoga tegmasdan): 
1. dev-pc da (muzlatilgan muhitda): `uv pip freeze | grep -v '^-e' > frozen.txt`.
2. `pyproject.toml` da `requires-python = ">=3.12,<3.15"` (CI 3.13, dev-pc 3.14, nautilus talabi).
3. `[tool.uv] constraint-dependencies = [...]` ga `frozen.txt` qatorlarini qo'yib `uv lock`: bulutda 41 paket hal bo'ldi, `uv lock --check` o'tdi, versiyalar freeze bilan bir xil.
4. `uv sync --frozen` bilan tekshirish. Birorta paket o'zgarsa lock yozilmaydi, yangilanish alohida branchda (auditdan keyin pandas/numpy/pyarrow qarori bilan).
Men `pyproject.toml` va `uv.lock` ga tegmadim: bu muhit deklaratsiyasi va egasining tasdig'i kerak.

## dev-pc uchun buyruqlar (haqiqiy ma'lumot kerak)

```
cd <PROJECT_ROOT>\repos\VektoriX   # repo yo'lini tekshiring
git fetch origin && git switch claude/project-thread-wv6cg0
python -m pytest -q                              # 9 ta skip endi ishlashi kerak (gaps_catalog.json, policy_rates.csv)
python scripts/exness_integrity.py --zip-dir <zip> --curated <curated> --out INTEGRITY_AUDIT.json
python scripts/f2_engine_compare.py --curated <curated> --catalog <gaps_catalog.json> --symbol EURUSD --months 2016-01:2017-03 --k 0.5 --cost V2S1 --swap SWAP0 --policy P0 --out f2_eur_cmp.json
python scripts/family_engine_compare.py --family f1 --curated <curated> --catalog <gaps_catalog.json> --symbol EURUSD --months 2016-01:2017-03 --variant 1 --cost V2S1 --swap SWAP0 --policy P0 --out f1_cmp.json
```
Qo'shimcha haqiqiy-ma'lumotli salbiy nazorat (hozir skript yo'q, yozilsa ~60 qator): haqiqiy tick'larda kunlarni tasodifiy aralashtirib (signal oynasi va keyingi harakat orasidagi bog'liqlikni buzib) F2 ni yuritish; xarajatsiz o'rtacha nolga, V2S1 da manfiyga yaqin bo'lishi kerak.

## Keyingi qadamlar

1. F-1: BT-1 natijalarini "ishonchsiz" deb belgilash; runner'ga gap tuzatishi (bar open'dan boshlab) alohida PR'da, xfail testi shunda yashilga o'tadi.
2. F-2: umumiy `risk_guard` (kunlik 5-6%, drawdown 10/15/20%, ochiq risk 5%) tick dvigatellarida; birinchi navbatda har kuni bir necha bitim ochadigan gipotezalar uchun.
3. F-3/F-4: $50 va $100 uchun risk foizi bo'yicha alohida yugurishlar; margin darajasi uchun stop-out simulyatsiyasi.
4. uv.lock: yuqoridagi yo'l, egasi tasdiqlagach.
5. Permutatsiya va walk-forward: yuqoridagi hajm bilan, egasi tasdiqlagach.
