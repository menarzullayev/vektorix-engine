# Oltin M1: 6 sinov (CENT MODELI, AUDITGA TAYYOR, MUZLATILMAGAN)

- **Sana:** 2026-12-30. Foyda, win rate va PF **hisoblanmagan**. `scripts/gm_run.py` qulflangan.
- **Egasi qarori:** 6 sinov, stop 5 x ATR. **N = 186 + 6 = 192**, `n_sharpes = 6`.
- **Stop 3 x ATR dan 5 x ATR ga xarajat elagidan keyin o'zgartirilgan.** Foyda ko'rilmagan; elak faqat xarajat va signal sonini sanagan.
- **Eng katta shart:** eng kichik Cent loti (oltin 0.01 unsiya) **faraz**. Egasi hisobni keyin ochib tekshiradi; ungacha natija demo yoki realga asos emas.
- **Reyestr:** `docs/research/gm/TRIAL_REGISTRY_v4_GM.json`.

## 1. Sinovlar

XAUUSD, M1 (Pro tick'idan bid barlar). Har qoida x nishon 1R va 2R = 6 sinov. Parametr tanlash yo'q.

| Qoida | Signal (yopilgan barda) | Yo'nalish |
|---|---|---|
| `momentum` | close oldingi 20 bar high/low idan birinchi marta chiqdi | yorilish tomonga |
| `bollinger` | close Bollinger(20, 2) dan birinchi marta chiqdi | **qarshi** (mean reversion) |
| `ema` | EMA 9 va 21 kesishdi | kesishish tomonga |

Elak yo'nalishni belgilamagan (faqat sanagan). Bollinger uchun "qarshi" natijadan oldin shu yerda tanlandi.

## 2. Kirish va chiqish

- **Xarajat filtri (signal barida):** 9.6 x shu daqiqaning o'rtacha Pro spreadi <= 0.10 x 5 x ATR(14). 9.6 = Cent 1.6 x stress 1.5 x (1 spread + har tomonda 1.5 slippage). Filtr xarajat multiplikatoriga bog'liq emas, stress bitimlar to'plamini o'zgartirmaydi.
- **Vaqt:** dushanba-juma, signal bari 20:45 UTC dan oldin yopiladi. Dastlabki 200 bar isitish.
- **Kirish:** bar yopilgandan keyingi birinchi tick, market.
- **Stop:** to'ldirish narxidan 5 x ATR(14). **TP:** 1R yoki 2R. Bir tick'da ikkalasi: stop.
- **Vaqt bo'yicha chiqish:** 20:45 UTC (kunlik tanaffus va juma yopilishidan oldin), swap deyarli yo'q.
- Bir sinovda bitta pozitsiya; ochiq paytdagi signal o'tkaziladi, teskari signal yopmaydi.

## 3. Ijro, xarajat, risk (Telegram oilasi bilan bir xil kod)

Spread x1.6 (Cent); S2 + W1 + G90; xarajat x1.0, x1.25, x1.5; swap daromadi olinmaydi; 1% risk, yetmasa eng kichik lot, 3% dan oshsa rad; 5% ochiq, 5% kunlik, DD 10/15/20%; leverage 1:100; hisob $50 va $100 alohida.

## 4. Davr va darvoza

- **Qaror davri: 2016-10..2026-10** (butun ruxsat etilgan tarix), bitta uzluksiz hisob.
- **2024-10..2026-10** alohida yangi hisobda (x1.0) hisobot uchun ko'rsatiladi; darvozaga kirmaydi. Sabab: 10 yillik hisob DD 20% da to'xtasa, oxirgi yillar ko'rinmay qoladi.
- **Darvoza (o'zgarmagan):** PF >= 1.1, >= 100 bitim, DSR >= 90% (N=192), x1.25 da foyda > 0, DD <= 20%, to'xtamagan.

## 5. Oldindan ma'lum

- Filtr spread / ATR ga bog'liq: signallar volatil davrlarda to'planadi. Elakda (kirish shami spreadi bilan) og'ir filtrdan o'tganlar kuniga, 2024-10..2026-10: momentum 15, Bollinger 11, EMA 8; 10 yilda 3.2 / 2.3 / 1.7. "Kuniga 10+" 10 yillik davrda bajarilmaydi, EMA da umuman bajarilmaydi.
- Elak bu yillarning signal va spreadini ko'rgan (OOS va hold-out yillari ham); narxning signaldan keyingi harakati ko'rilmagan.
- `scripts/gm_run.py --counts` (haqiqiy ma'lumot, natijasiz; signal bari spreadi): momentum 8185 reja (3.14 / ish kuni), shundan 7881 tasi 2024-10..2026-10 da (14.5 / kun); Bollinger 5924, shundan 5752 (10.6 / kun); EMA 4522, shundan 4393 (8.1 / kun).
- **Rejalarning taxminan 96-97% i oxirgi 2 yilda.** 10 yillik qaror davri amalda shu 2 yilning sinovi; 2016-10..2024-09 da har qoidada atigi 130-300 reja bor. Natija boshqa rejimlarga chidamlilikni ko'rsatmaydi.
- Signal soni bitim sonining yuqori chegarasi.

## 6. Kod va testlar

`vektorix/backtest/gm_runner.py`, `scripts/gm_run.py`, `tests/unit/test_gm.py` (faqat sun'iy ma'lumot). Ijro `tg_runner` dan o'zgarmagan holda olinadi. Qulf F10 dagi: `FREEZE.json` da aynan `{"decision": "APPROVED", "commit": "<40 belgili sha>"}`.
