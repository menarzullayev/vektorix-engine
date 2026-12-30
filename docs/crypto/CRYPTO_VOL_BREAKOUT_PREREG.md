# Kripto fyuchers: 15m–1h volatility breakout — spetsifikatsiya va oldindan ro'yxatga olish

Sana: 2026-12-30 (UTC). Holat: **MUZLATILGAN** (shu hujjatni o'z ichiga olgan commit — muzlatish belgisi).
Bozor: Binance USDⓈ-M perpetual, BTCUSDT va ETHUSDT. Faqat tadqiqot va backtest: birja hisobi, API kalit, order yo'q.
Shu bosqichda strategiya natijasi haqiqiy ma'lumotda **hisoblanmagan**. Quyidagi qoidalar natijadan oldin yozilgan; natijadan keyin o'zgartirilsa, o'zgarish sinov sifatida sanaladi (9 dan oshsa, tadqiqot to'xtaydi).

## 1. Ma'lumot (olingan va tekshirilgan)

Manba: `https://data.binance.vision` (`data/futures/um/{monthly,daily}/klines/<SYM>/1m`, `monthly/fundingRate/<SYM>`).
Papka: `<PROJECT_ROOT>\data\crypto_binance_um\` (`raw\` zip + checksum, `parquet\`, `SOURCE.json` — URL, sha256, vaqt; `AUDIT.json`).

| Tekshiruv | BTCUSDT | ETHUSDT |
| :--- | :--- | :--- |
| 1m shamchalar | 3 680 640 | 3 680 640 |
| Birinchi / oxirgi shamcha (UTC) | 2019-12-31 00:00 / 2026-12-29 23:59 | xuddi shunday |
| Checksum (SHA-256, 392 fayl) | 0 xato | 0 xato |
| Uzilish (yo'qolgan daqiqa) | 0 | 0 |
| Dublikat / OHLC buzilishi / daqiqaga mos kelmagan | 0 / 0 / 0 | 0 / 0 / 0 |
| Nol hajmli shamcha | 369 | 302 |
| Funding yozuvlari | 7 578 (2020-01-01 … 2026-11-30 16:00), qadam doim 8 soat | 7 578, xuddi shunday |
| Funding oralig'i | −0.300% … +0.300% | −0.356% … +0.375% |

Vaqt zonasi: hammasi UTC, millisekund (mikrosekundli fayl yo'q). Parquet ustun `ts` — `datetime64[UTC]`, shamcha **ochilish** vaqti.
Cheklov: Binance 2019-12-31 dan oldin fyuchers 1m ma'lumot bermaydi (2019-09…12 oylik fayllar yo'q); dekabr 2026 funding fayli hali yo'q → **backtest oxiri 2026-11-30 23:59 UTC**, undan keyin shamchalar ishlatilmaydi.

## 2. Xarajat parametrlari (2026-12-30 da o'qilgan; manba sahifalarda sana yo'q)

Qiymatlar koordinator tomonidan 2026-12-30 da rasmiy sahifalardan o'qilgan; **butun backtest davriga hozirgi qoidalar qo'llanadi**, chunki savol — "bugungi hisobda bajarilarmikan".

| Parametr | Qiymat | Manba / holat |
| :--- | :--- | :--- |
| Taker / maker komissiya (oddiy foydalanuvchi, BNB chegirmasiz) | 0.05% / 0.02% | binance.com/en/square/post/382805987181023 (saqlangan nusxa, sanasiz) |
| Min miqdor, qadam | 0.001 BTC / 0.001 ETH | binance.com/en-ZA/futures/trading-rules/perpetual (sanasiz) |
| Min notional | BTCUSDT 50 USDT (2026-04-14 gacha 100), ETHUSDT 20 USDT | o'sha sahifa; BTC o'zgarishi longbridge.com/en/news/282143186 |
| Haqiqiy min hajm (BTC) | `max(50 USDT, 0.001 BTC × narx)` | kodda `min_order_qty` |
| Likvidatsiya yig'imi | 1.25% notional | trading-rules sahifasi |
| Maintenance margin (birinchi bracket) | 0.4% | **tasdiqlanmagan taxmin** |
| Slippage (bir tomonga, savdoga qarshi) | **2.0 bps** (breakout'da market kirish harakat paytida; 1 bps optimistik) | koordinator qarori, 2026-12-30 (taxmin) |
| Funding | har 8 soat (00/08/16 UTC), haqiqiy tarixiy stavka, mark ≈ oldingi 1m yopilish | ma'lumotdan tasdiqlangan |

**Sezgirlik jadvallari** (har bir OOS ga o'tgan sinov uchun): komissiya taker 0.04% / 0.05% / 0.06% (maker 0.016/0.02/0.024%); slippage 1 / 2 / 4 bps. Qaror: 0.05% va 2 bps.
Joy: `vektorix/backtest/crypto_costs.py` (`CryptoCosts.for_symbol`).

## 3. Signal (look-ahead'siz)

* Signal TF: 1m dan UTC chegarasiga hizalangan resample; shamcha faqat **yopilgandan keyin** ishlatiladi. Bo'sh/nol hajmli 1m shamcha shundayligicha qoladi.
* ATR: Wilder, n=14, signal TF da, faqat yopilgan shamchalar bo'yicha. `ATR[t]` — t shamcha yopilgandagi qiymat.
* Kanal: `H[t] = max(high[t-L … t-1])`, `Lw[t] = min(low[t-L … t-1])` (t shamchaning o'zi kirmaydi).
* Long signal: `close[t] > H[t] + k·ATR[t-1]`; short: `close[t] < Lw[t] − k·ATR[t-1]`.
* Kirish: signal shamchasi yopilgandan keyingi **1m shamchaning open** narxi, slippage bilan (long yuqoriga, short pastga).
* Bir vaqtda bitta symbolga bitta pozitsiya; BTC va ETH mustaqil, umumiy ochiq SL riski ≤ 5%.

## 4. Chiqish

* SL: `entry ∓ m·ATR[t]` (ATR kirish signali shamchasidagi, kirishdan keyin o'zgarmaydi).
* TP: `entry ± r·m·ATR[t]` (asosiy variantda). Trailing variantda TP yo'q.
* Vaqt chiqishi: `T` signal-shamcha o'tgach, keyingi 1m open da.
* SL/TP tekshiruvi 1m high/low bo'yicha. **Bir 1m shamchada ham SL, ham TP tegsa — SL deb olinadi.** Kirish shamchasining o'zida ham tekshiriladi.
* SL stop-market: taker komissiya + slippage. TP limit deb olinmaydi: ham taker (konservativ).
* SL shamcha gap bilan o'tib ketsa, fill — shamcha open (SL dan yomonroq bo'lishi mumkin) + slippage.

## 5. Pozitsiya hajmi, leverage, likvidatsiya

* `qty = equity · ρ / (entry · stop_frac)`, `stop_frac = m·ATR/entry`; qadamga pastga yaxlitlanadi. `equity` — realizatsiya qilingan balans (compounding).
* Min lot qoidasi: agar `qty` minimaldan kichik bo'lsa, minimal lot olinadi (hajm = `max(min notional/narx, min miqdor)` qadamga yuqoriga). Har bir bitim `loss_at_sl_pct_equity` bilan yoziladi.
* Margin = notional / leverage ≤ equity. Likvidatsiya (izolyatsiyalangan, birlik yo'nalish): long `entry·(1 − 1/lev + mmr)`, short `entry·(1 + 1/lev − mmr)`.
* Xavfsizlik shartlari: SL masofasi likvidatsiyagacha masofaning ≤ 50% bo'lishi shart (`stop_frac ≤ 0.5·(1/lev − mmr)`); buzilsa savdo o'tkazib yuboriladi (`skipped_liq_distance`). Bar ichida likvidatsiya narxiga tegsa — butun margin va 1.25% likvidatsiya yig'imi yo'qoladi (SL dan oldin tegsa).
* Leverage: sinov bo'yicha qat'iy (5x; faqat 8-sinovda 10x). Leverage riskni oshirmaydi: risk `ρ` bilan belgilanadi, leverage faqat marginni belgilaydi.
* $50-mosligi **belgilari** (rad etmaydi): min-lot SL zarari > 2% equity; xarajat (komissiya+slippage) > riskning 15%; margin > equity; SL > xavfsiz likvidatsiya masofasi. Har bir savdo uchun yoziladi, hisobotda ulushi ko'rsatiladi.

**Ikki hisobot ko'rinishi (muzlatilgan, yangi sinov emas):** (a) barcha bitimlar bayroqlar bilan; (b) minimal hajmda SL zarari equity'ning 3% idan oshgan bitimlar tashlab ketilgan (`skipped_min_lot_gt3pct`). **Demo'ga o'tish (b) ko'rinishi bo'yicha baholanadi.** Ikkala ko'rinish $50 va $100 uchun alohida chiqariladi.

## 6. Risk chegaralari (loyiha qoidalari)

Bitim riski ρ: 2% (8-sinovda 3%). Kunlik zarar (UTC kun) 5% ga yetsa — shu kun yangi kirish yo'q. Umumiy drawdown (peak equity dan): 10% da ρ yarmiga; 15% da pauza (keyingi 7 kun yangi kirish yo'q); 20% da strategiya to'xtatiladi va **muvaffaqiyatsiz** deb sanaladi. Martingale, o'rtachalash, grid, SL'siz savdo yo'q.

## 7. To'qqiz sinov (to'liq ro'yxat, boshqasi qo'shilmaydi)

Asos (CRY1): TF=1h, L=20, k=0.25, m=1.5, r=2.0 (TP=3.0·ATR), T=24 shamcha, filtr yo'q, ρ=2%, 5x, BTC+ETH.

| Nom | O'zgarish (asosdan) |
| :--- | :--- |
| CRY1-h1-base-l20 | asos |
| CRY2-m30-l20 | TF=30m |
| CRY3-m15-l20 | TF=15m |
| CRY4-h1-l40 | L=40 |
| CRY5-h1-wide-stop | m=2.5, r=1.5 (TP=3.75·ATR), T=24 |
| CRY6-h1-chandelier | TP yo'q; trailing: eng yaxshi close dan 3·ATR (faqat yopilgan shamcha bo'yicha, signal TF da yangilanadi, SL ni faqat qulayroq tomonga suradi); T=48 |
| CRY7-h1-vol-filter | kirish faqat `ATR[t-1] / median(ATR[t-100 … t-1]) > 1.2` bo'lganda |
| CRY8-h1-aggressive | ρ=3%, leverage 10x |
| CRY9-h1-us-session | kirish faqat 12:00–20:59 UTC signal shamchalarida |

Umumiy hisob: oldingi 96 + Exness 36 + kripto 9 = **141**. DSR shu N bilan hisoblanadi.

## 8. Oynalar va tanlash tartibi

* Isitish: 2019-12-31 … 2020-03-31 (faqat indikatorlar uchun, savdo yo'q). Backtest: **2020-04-01 … 2026-11-30**.
* In-Sample (IS): 2020-04-01 … 2023-06-30. Out-of-Sample (OOS): 2023-07-01 … 2026-11-30.
* **OOS darvozasi bitta uzluksiz hisobda baholanadi:** 2023-07-01 … 2026-11-30 butun davr bo'ylab bitta $50 yoki bitta $100 hisob (bitta risk guard, compounding, bloklar orasida hisob qayta boshlanmaydi). Net Profit, drawdown, PF, DSR va xarajat ×1.25 sinovi shu uzluksiz yurishdan olinadi. Hisob 20% drawdown'da to'xtasa (HALT), sinov **yiqiladi**. Quyidagi 7 blok faqat PF/bitim bo'yicha diagnostika (uzluksiz yurish bitimlari bloklarga chiqish vaqti bo'yicha bo'linadi) va qo'shimcha diagnostika sifatida har blok yangi hisobdan boshlanadigan yurish; ikkalasi ham darvozaga ta'sir qilmaydi.
* OOS 7 ta ketma-ket walk-forward blok: 2023H2, 2024H1, 2024H2, 2025H1, 2025H2, 2026H1, 2026-07…11. Parametr moslashtirilmaydi: 9 sinov qat'iy, shuning uchun walk-forward — qat'iy qoidalar bilan ketma-ket bloklarda baholash.
* Tanlash: IS da barcha 9 sinov hisoblanadi. IS da PF < 1.0 (xarajatdan keyin) bo'lgan sinovlar OOS ga o'tmaydi. Qolganlardan IS Net Profit bo'yicha **eng yaxshi 2 tasi** OOS ga o'tadi. OOS har bir sinov uchun **bir marta** ochiladi; natijaga qarab parametr o'zgartirilmaydi.
* Kapital: $50 va $100 uchun alohida, compounding, bir xil davr va xarajat.

### 8a. Aniqlashtirishlar (2026-12-30, natija ko'rilmasdan oldin; yangi sinov emas)

1. **Alohida hisoblar.** BTCUSDT va ETHUSDT har bir sinovda alohida hisobda ($50 va $100, alohida risk guard) yuradi; birga yurish faqat qo'shimcha hisobot. Demo mezonlari har bir (sinov, symbol) uchun alohida tekshiriladi; "9 sinov" — 9 konfiguratsiya, ular ikkala symbolda sinaladi.
2. **IS reytingi.** Sinov IS da **(b) ko'rinish, $100 hisob** bo'yicha ikkala symbolning sof foyda foizlari o'rtachasi bilan tartiblanadi; jamlangan (ikkala symbol savdolari) PF ≥ 1.0 (xarajatdan keyin) sharti. Eng yaxshi 2 sinov OOS ga o'tadi. OOS har bir sinov uchun bir marta ochiladi (`oos_opened.json` qulfi).
3. **DSR dispersiyasi.** `trial_sharpes` = 9 sinovning IS dagi kunlik Sharpe qiymatlari (xarajat ×1.0, $100, (b), symbol bo'yicha o'rtacha); N=141.
4. **Xarajat ×m.** Komissiya, slippage va funding stavkasi bir xil ko'paytiriladi (funding qabul qilinishi ham ko'paytiriladi — soddalik uchun).
5. **Sezgirlik** faqat OOS ga o'tgan sinovlar uchun: taker 0.04/0.05/0.06% va slippage 1/2/4 bps, har biri alohida o'zgartiriladi.
6. **Hisobot ko'rinishlari.** (a) `flagged`: bitim riski va umumiy risk chegaralari rad etmaydi, faqat bayroq; (b) `capped`: 3% dan oshgan bitimlar tashlanadi. Margin va likvidatsiya qoidalari ikkalasida ham majburiy. Demo (b) bo'yicha.

7. **DSR dispersiyasi pastki chegarasi** (IS dan oldin yozildi, 2026-12-30): to'qqiz sinov Sharpe'lari dispersiyasining standart og'ishi `1/√T` dan past bo'lmaydi (`T` — baholanayotgan uzluksiz yurishdagi kunlik kuzatuvlar soni). Bu umumiy modulda amalga oshiriladi; kam dispersiya DSR'ni sun'iy ko'tarmasligi uchun.
8. **IS dan keyin hech narsa o'zgarmaydi:** parametr, reyting qoidasi va mezonlar IS natijasini ko'rgandan keyin o'zgartirilmaydi. To'qqiz sinovning hammasi IS natijasi (yomonlari ham) yoziladi. Hech bir sinov IS sharti (jamlangan PF ≥ 1.0) dan o'tmasa, OOS ochilmaydi va gipoteza rad etiladi.
9. **OOS qulfi:** (sinov nomi, ma'lumot davri) juftligiga bog'langan, bir marta ochiladi; faqat IS fazasi `is_rank.json` da tanlagan finalistlarni qabul qiladi; Sharpe'lar aynan IS yozgan `is_sharpes.json` dan olinadi va uning sha256 qiymati `is_rank.json` dagi bilan mos kelishi shart.

## 9. Demo'ga o'tish mezonlari (egasi tasdiqlagan)

Hammasi bir vaqtda, OOS bo'yicha:
1. Walk-forward PF ≥ 1.1 (uzluksiz OOS hisobi bo'yicha, xarajatlardan keyin);
2. Kamida 100 bitim;
3. DSR ≥ 90% (N=141, sinovlar Sharpe dispersiyasi 9 sinovdan);
4. Barcha xarajatlar (komissiya, slippage, funding) ×1.25 bo'lganda ham sof foyda > 0;
5. Maksimal drawdown ≤ 20%.
Walk-forward yoki OOS dan yiqilgan strategiya Net Profit qanchalik yuqori bo'lmasin **rad etiladi**. Diagnostika (to'siq emas): PF>1 bo'lgan bloklar soni, $50 belgilari ulushi, ketma-ket zarar stressi, Monte Carlo (bitimlar bootstrap).

## 10. Bekor qilish shartlari

* Dvigatel auditi o'tmaguncha 2-bosqich boshlanmaydi.
* Ma'lumotda buzilish aniqlansa (uzilish, narx anomaliyasi) — shu davr belgilanadi va sinov qayta hisoblanadi, sinovlar soni o'zgarmaydi.
* Biror qoida natijani ko'rgandan keyin o'zgartirilsa — bu yangi sinov; 9 dan oshsa, tadqiqot to'xtaydi.
* Barcha 9 sinov IS yoki OOS dan yiqilsa — gipoteza rad etiladi va sababi raqamlar bilan yoziladi; parametrlar qidiruvi boshlanmaydi.
* Xarajat parametrlari rasmiy hujjatdan tasdiqlanganda taxminlardan sezilarli farq qilsa (komissiya >25% yoki min notional boshqacha) — natijalar yangi qiymatlar bilan qayta hisoblanadi (sinov emas, xarajat tuzatishi).

## 11. Hisobot (2-bosqich)

Har bir (sinov, symbol, ko'rinish) uchun: to'liq bitim jurnali (barcha bitimlar: kirish/chiqish vaqti va narxi, sabab, hajm, xarajatlar, funding, sof natija, bayroqlar), $50 va $100 ustunli majburiy jadval va per-blok PF diagnostikasi. Jadval qiymatlari uzluksiz OOS hisobidan.

Har bir OOS ga o'tgan sinov uchun $50 va $100 ustunli majburiy jadval: Net Profit (USD, %), kunlik/haftalik/oylik daromad, Win Rate, PF, Max DD, Sharpe, Recovery Factor, Expectancy, bitimlar soni, o'rtacha davomiylik, komissiya+slippage (+funding), foydadagi xarajat ulushi.
