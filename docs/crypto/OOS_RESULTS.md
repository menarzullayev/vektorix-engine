# OOS natijasi: CRY8-h1-aggressive va CRY4-h1-l40 (2023-07-01 … 2026-11-30)

Kod: toza checkout, commit `baafc67`; IS papkasi o'zgarmagan (xeshlar `IS_HASHES.json` bilan mos); standart natija papkasi; bir marta ochildi (`oos_opened.json`).
Darvoza: bitta uzluksiz hisob, xarajat ×1.0 / ×1.25, DSR (N=141, 9 Sharpe, 1/√T chegarasi), 20% to'xtash. To'liq majburiy jadvallar: `OOS_REPORT.md`.

## Xulosa: ikkala sinov va barcha 8 hisob yiqildi (gipoteza rad etiladi)

Hisoblar: sinov × symbol, $50 va $100, ko'rinish (a) flagged va (b) capped. Darvoza (b) bo'yicha. (a) va (b) bitimlari deyarli bir xil: faqat CRY8-BTC $50 da farq ×1.25 natijada (a −12.0%, b +3.9%).

| Sinov | Symbol | Depozit | Bitim | Sof foyda % | PF | Max DD % | 20% to'xtash sanasi | DSR | ×1.25 sof foyda % |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: |
| CRY4 | BTC | $50 | 27 | −19.2 | 0.28 | 20.3 | 2023-10-11 | 0.000 | −20.8 |
| CRY4 | BTC | $100 | 34 | −19.9 | 0.35 | 20.1 | 2023-11-05 | 0.000 | −20.4 |
| CRY4 | ETH | $50 | 26 | −8.9 | 0.69 | 20.4 | 2023-09-14 | 0.001 | −9.9 |
| CRY4 | ETH | $100 | 26 | −8.8 | 0.70 | 20.3 | 2023-09-16 | 0.001 | −9.8 |
| CRY8 | BTC | $50 | 85 | +3.4 | 1.03 | 20.4 | 2024-02-26 | 0.007 | +3.9 |
| CRY8 | BTC | $100 | 37 | −10.4 | 0.80 | 20.6 | 2023-10-11 | 0.001 | −12.4 |
| CRY8 | ETH | $50 | 20 | −12.5 | 0.65 | 21.0 | 2023-08-07 | 0.000 | −13.8 |
| CRY8 | ETH | $100 | 20 | −12.5 | 0.65 | 21.0 | 2023-08-07 | 0.000 | −13.9 |

Har bir hisobda sinov: PF ≥ 1.1 yiqildi (CRY8-BTC $50 PF 1.03), bitim ≥ 100 yiqildi (to'xtash sababli), DSR ≥ 90% yiqildi (≤ 0.007), ×1.25 foyda faqat CRY8-BTC $50 da o'tdi, DD ≤ 20% yiqildi (barchasi 20.1–21.0%), `not_halted` yiqildi. Barcha hisoblar OOS ning birinchi 1–8 oyida 20% DD'ga yetib to'xtagan; 2024-02-26 dan keyin hech bir hisobda savdo yo'q.

## Yiqilish sababi (diagnostika, darvozaga ta'sir qilmaydi)

* **Signal zaifligi asosiy sabab, BTC da.** Xarajatdan oldingi PF (slippage narxdan qaytarilgan): CRY4-BTC 0.39–0.50, CRY8-BTC $100 1.13 (lekin xarajatdan keyin 0.80). BTC da signal xarajatsiz ham yo'q yoki juda zaif.
* **Xarajat ikkinchi sabab.** Komissiya + slippage + funding xarajatdan oldingi mutlaq foyda/zarar yig'indisining ~14–25% ini oladi (masalan CRY8-BTC $100: 15.9 dan 92.5 gacha, ~17%); marginal signal (PF 1.13) xarajatdan keyin 0.80 ga tushadi. ×1.25 holat faqat salbiy tomonga siljitadi.
* **Kichik depozit (min lot) emas.** (a) va (b) ko'rinishlari deyarli bir xil; 3% dan oshgan bitimlar soni taxminan 0–5 ta (jurnaldagi `risk_pct_equity`, kirishdan oldingi equity bo'yicha). $50 da natija $100 dan yaxshiroq bo'lgani kichik depozit afzalligi emas, tasodifiy yo'l farqi (CRY8-BTC $50 da 85 bitim vs $100 da 37, chunki to'xtash sanalari har xil).
* **Diagnostika yurishi (har blok yangi hisobdan, faqat ma'lumot):** ETH da ikkala sinov 7 blokning ko'pida PF 1.0–1.37 (jami PF 1.09–1.14), BTC da 0.79–0.84. Ya'ni ETH da zaif, rejimga bog'liq signal bor, lekin u uzluksiz hisobda 20% to'xtashdan oldin yetarlicha uzoq yashamaydi; bu qoidaga ko'ra foydalanib bo'lmaydi (qayta urinish yo'q).

## Qaror

Muzlatilgan qoida bo'yicha gipoteza (kripto 15m–1h volatility breakout, to'qqiz sinov) rad etiladi. Parametr o'zgartirib qayta urinish yo'q. Demo/dry-run bosqichiga o'tilmaydi.
