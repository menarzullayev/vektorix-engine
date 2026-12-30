# Exness Standard Cent hisobi: tadqiqot modeli (F9 va F10 uchun umumiy)

- **Sana:** 2026-12-30. Hisob ochilmagan, login qilinmagan.
- **Asosiy xulosa:** spread endi taxmin emas, haqiqiy Cent tick'laridan o'lchandi: Pro spreadidan **ko'pi bilan 1.6 baravar** keng. Oltinda eng kichik lot 0.01 unsiya ekani esa **rasmiy sahifada ochib tasdiqlanmagan**; bu eng muhim ochiq savol.

Belgilar: **RASMIY** = Exness sahifasining o'zi o'qilgan (Internet Archive nusxasi, `research/EXNESS_BROKER_SPEC.md` S1, S7, S8); **RASMIY-PARCHA** = Exness sahifasidan qidiruv tizimi ko'rsatgan parcha, sahifa ochilmagan; **O'LCHANGAN** = tick ma'lumotidan; **IKKILAMCHI** = boshqa sayt; **TASDIQLANMAGAN** = manba topilmadi.

## 1. Faktlar

| Parametr | Qiymat | Daraja |
|---|---|---|
| Belgi nomlari | `XAUUSDc`, `EURUSDc`, `GBPUSDc` | RASMIY (qo'shimcha `c`), O'LCHANGAN (tick kataloglari bor) |
| Narx birligi | USD, Pro bilan bir xil (oltin 3 xona) | O'LCHANGAN |
| 1 Cent lot | 1 000 USD = 0.01 oddiy lot | RASMIY-PARCHA (yordam markazi), IKKILAMCHI (onforex.co, fxsignup.com) |
| Eng kichik hajm | 0.01 Cent lot = 10 USD (marketing.exness.com); yordam markazi "0.01 lots (100,000 cents)" deydi, bu o'z ta'rifiga zid | RASMIY-PARCHA, **ziddiyatli** |
| Oltinda eng kichik hajm | 0.01 unsiya (0.01 × 0.01 × 100 unsiya) | **TASDIQLANMAGAN**, yuqoridagidan hisob |
| Lot qadami | 0.01 Cent lot | **TASDIQLANMAGAN** (Pro'da 0.01) |
| Kontrakt hajmi, `XAUUSDc` | 1 unsiya (Cent lot uchun) | **TASDIQLANMAGAN**; umumiy "Commodities" sahifasida 100 unsiya, u Cent uchun alohida yozilmagan |
| Eng katta hajm | 200 Cent lot | IKKILAMCHI; bizning hajmga ta'siri yo'q |
| Komissiya | yo'q | RASMIY |
| Spread, e'lon qilingan | 0.3 pipdan | RASMIY |
| Spread, haqiqiy | 2-bo'lim | O'LCHANGAN |
| Ijro | Market | RASMIY |
| Margin call / stop out | 60% / 0% (Keniya va Iordaniya bo'limlarida 20%, IKKILAMCHI) | RASMIY |
| Leverage | 1:2000 gacha | IKKILAMCHI |
| Swap | son topilmadi; swap-free holati ham | **TASDIQLANMAGAN** |
| MT5 da bor | ha | RASMIY-PARCHA, IKKILAMCHI (bitta blog faqat MT4 deydi) |
| Demo turi | yo'q | IKKILAMCHI (onforex.co) |
| Hisob valyutasi | USC (5 USD = 500 USC) | RASMIY-PARCHA |

Rasmiy sahifalar bu tarmoqdan ochilmadi: `get.exness.help` 403 qaytardi, `www.exness.com` va `marketing.exness.com` ulanishni uzdi, Internet Archive esa so'rovlarni vaqtincha blokladi. Blokni aylanib o'tishga urinmadim.

## 2. Haqiqiy spread (27 oy namuna)

Manba: Pro tick'larimiz olingan arxivning o'zidagi Cent kataloglari (`ticks.ex2archive.com`, rasmiyligi tasdiqlanmagan). Fayllar: `<PROJECT_ROOT>\data\exness_cent_sample` (SHA256SUMS bilan). Har daqiqaning oxirgi kotirovkasi solishtirildi: `scripts/cent_spread_compare.py`, natija `docs/research/f10/CENT_SPREAD_COMPARE.json`.

| Davr | O'rtacha spread nisbati, Cent / Pro | XAUUSDc median spread | EURUSDc | GBPUSDc |
|---|---|---|---|---|
| 2016-10, 2017-03 | 1.07–1.24 | $0.49, $0.26 | 1.1 pip | 1.0 pip |
| 2018–2024 | 1.55–1.60 | $0.20–0.30 | 1.0–1.2 pip | 1.2–1.5 pip |
| 2025–2026 | 1.35–1.43 | $0.16–0.36 | 0.8 pip | 1.0 pip |

- Oylik o'rtacha nisbatning eng kattasi **1.604**. Hafta va kun ochilishidan keyingi soatda ham eng kattasi 1.614 (oltin, 2020-03).
- O'rta narx Pro bilan deyarli bir xil: medianada farq ko'pi bilan 1 punkt (2018 dan). Istisno 2020-03, oltin: farqning 99-persentili $0.50.
- Shuning uchun signalni Pro tick'ida hisoblab, spreadni kengaytirish to'g'ri model.

## 3. Modelda ishlatiladigan qiymatlar

| Parametr | Qiymat | Sabab |
|---|---|---|
| Kontrakt (1 Cent lot) | EURUSD, GBPUSD 1 000 birlik; XAUUSD 1 unsiya | 1-bo'lim |
| Eng kichik lot, qadam | 0.01 Cent lot | 1-bo'lim, tasdiqlanmagan |
| Spread | o'sha tick'dagi Pro spreadi × **1.6** | o'lchangan nisbatning yuqori chegarasi, 2016–17 va 2025–26 uchun ehtiyotkor. F9 dagi × 2 yanada ehtiyotkor, uni kamaytirish shart emas |
| Stress | yuqoridagi ustiga avvalgidek × 1.5 va slippage | `COST_MODEL_v2.0.md`, o'zgarmagan |
| Swap | Pro uchun W1 modeli (oltin ustamasi yillik 2.19%) | Cent qiymati yo'q; Pro demo'da amalda 0 kuzatilgan, shuning uchun ehtiyotkor |
| Leverage | 1:100 | ruxsat etilganidan ancha past, margin ehtiyotkor |
| Stop out | equity margindan past tushmasligi kerak (`margin_covers_stop`) | 0% dan qattiqroq |

## 4. Model bekor bo'ladigan holat

Agar eng kichik hajm aslida 0.01 **oddiy** lot (1 unsiya, 1 000 EUR) bo'lsa, Cent hisob Pro'dan farq qilmaydi va (b) ko'rinishda F10 yana 0 ta, F9 esa oddiy hisobdagi sonlarga qaytadi.

**Tekshirish yo'li:** Cent hisobning MT5 terminalida `XAUUSDc` va `EURUSDc` ning "Specification" oynasi (contract size, minimal volume, volume step, swap). Demo turi yo'qligi rost bo'lsa, buning uchun haqiqiy Cent hisob kerak, uni faqat egasi ocha oladi. **Bu tekshiruvsiz birorta natija demo yoki real savdoga asos bo'lmaydi.**

## Manbalar

- [Standard Cent account](https://get.exness.help/hc/en-us/articles/17537782786588-Standard-Cent-account), [Commodities](https://get.exness.help/hc/en-us/articles/17854173039388-Commodities), [marketing.exness.com](https://marketing.exness.com/account-types-campaign/cent/) (faqat parcha)
- [onforex.co](https://onforex.co/en/exness/standard-cent/) (2026-11-23 da yangilangan), [fxsignup.com](https://exn.fxsignup.com/en/account-type/standard.html)
