# Strategiya tadqiqoti, B qism (MQL manbalari: EA mantiqini ajratib olish)

Sana: 2026-11-15 · Rejim: faqat o'qish, hech narsa kompilyatsiya/ishga tushirilmadi · Siyosat D-001: mantiq o'z so'zlarimiz va psevdokodda tasvirlanadi, kod nusxalanmaydi.
Belgilar: **FACT** = kodda ko'rilgan; **INFERENCE** = xulosa; **UNKNOWN** = aniq emas. Qator raqamlari asl fayllarga mos. Xavfsizlik tomoni: `SECURITY_AUDIT_sources.md` (xuddi shu papka).

Taxminlar (hisoblar uchun): "lot-pip" = lot x pip; $ ga o'tkazish faqat misol uchun (1 lot x 1 pip = $10, FX majorlar) va **INFERENCE** hisoblanadi. Oltin/indekslarda qiymat boshqacha.

## 1. Xulosa jadvali

Risk klassi: **A** = qattiq SL bor, pozitsiya soni cheklangan; **B** = SL yo'q/zaif yoki hisob-kitob xatosi bor, lekin martingale emas; **C (HIGH-RISK)** = grid/martingale/recovery, cheksiz yoki katta eksponensial ekspozitsiya.
Testability: 1 = yopiq/yetishmayotgan qism, 5 = kichik va deterministik.

| EA | Strategiya turi | Risk klassi | SL bormi | Sizing | Testability (1-5) | Qayta implementatsiyaga arziydimi? |
|---|---|---|---|---|---|---|
| Pirate.mq4 | Mean reversion skalper (RSI + SMA chetlanish), tungi oyna | **A** | Ha: 35 pip (TP 20) | Balans/bo'sh marjaga % (Risk=3); yashirin x1.5 recovery o'chiq | 4 | **HA (1-o'rin).** Qoidalar aniq, SL bor, bir vaqtda 1 buy + 1 sell. Eslatma: formulaning bir qismi UNKNOWN, rollover spredini sinash shart |
| TopBottomEA.mq4 | Mean reversion (Bollinger kengligi + Williams %R), M1 | **A** | Ha: 800 punkt (TP ~300) | Qat'iy 0.1 (ixtiyoriy equity*Risk/1e6) | 4 | **HA (2-o'rin).** Bir pozitsiya, SL bor; lekin SL:TP = 2.7:1 va tester/jonli oyna farqi, simvol override'lar |
| e-Regr.mq4 (i-Regr bilan) | Mean reversion (regressiya kanali) | **B** | Yo'q (default 0) | Qat'iy 0.1 | 4 | **HA (3-o'rin)** kichik tajriba sifatida; SL va o'tgan-kun-diapazon filtri xatosi tuzatilsin |
| Black Rock.mq4 | Tik-tezlik momentum skalper + bir tomonga pozitsiya qo'shish (pyramiding), savat TP | **B** | Nominal (birlik xatosi bilan) | Balansga % (Risk=0.01) | 3 | Faqat tadqiqot (haqiqiy tik ma'lumot bilan). Birlamchi: ochiq matnli oila vakili |
| IL BOSS DEL TRADING.mq4 | Black Rock bilan bir xil + drawdown yopish opsiyalari | **B** | Yo'q (sl=0) | Fixed / % / balans nisbati | 2 | Yo'q (Black Rock ochiq matnli versiyasi yetarli) |
| Javier Gold Scalper.mq4 | IL BOSS ning nusxasi | **B** | Yo'q (sl=0) | IL BOSS bilan bir xil | 2 | Yo'q |
| AK-47 Scalper EA - MT5.mq5 | "Skalper" = doim SELL-STOP (sell-only), SL 3.5/TP 7 pip, trailing | **A** (SL bor) / strategik jihatdan zaif | Ha: 3.5 pip | Risk 3% balans | 4 | Yo'q (yo'nalish qat'iy SELL: dalilsiz tarafkashlik). Faqat risk-kod namunasi sifatida |
| Sodda Robot.mq5 | Mean reversion (narx < EMA50 => BUY) | **A** | Ha: 50 punkt (TP 100) | Qat'iy 0.01 | 5 | Yo'q (o'z namunaviy robotimiz; baseline sifatida foydali) |
| SouthEastEA V3.0.mq5 | Grid + martingale/lineyniy lot + hedge (ikki tomon), oldingi-kun diapazon kengayishini fade | **C** | Virtual SL ixtiyoriy (default o'chiq) | Linier (+0.01/3 buyurtma) yoki x1.6; MaximalLots=0.1 | 3 | Yo'q (strategiya sifatida). **Drawdown-reduction (qisman yopish)** g'oyasi risk-engine tadqiqoti uchun |
| gold_rush_pro_Fixed.mq4 | Martingale + grid + "news" (oltin M1) | **C** | Yo'q (sl=0, tp=0) | AutoLot (0.01/$1000), x1.2^n, 13 gacha | 2 | Yo'q |
| ZoneHedge_i EA @fxsignalspot.mq4 | Hedge-grid + martingale (RSI H1 signali, juft Buy+Sell) | **C** | Yo'q (kiritilgan Stoploss ishlatilmaydi) | 0.01 x 1.1^n, 50 gacha | 4 | Yo'q (faqat "juftni qisqartirish" (DD reduction) g'oyasi) |
| SPFX RECOVERY ZONE EA v1.5.mq5 | Zone-recovery (to'siq/hedge) martingale, RSI MTF signal | **C** | Yo'q | 0.1, x2 har burilishda, cheksiz | 3 | Yo'q (HIGH-RISK) |
| Hedging Martingale.mq4 | Hedge boshlanishi + martingale x2 | **C** | Yo'q | 0.1, x2, MaxTrade=4 | 4 | Yo'q |
| RSI RECOVERY SOURCE CODE.mq5 | RSI "dip" averaging (nomi martingale, aslida lot ko'paymaydi) | **C** | Yo'q, pozitsiya chegarasi yo'q | Qat'iy 0.01 | 5 | Yo'q |
| Arbitrage_EA_.mq4 | Ikki korrelyatsiyalangan juft (EURUSD/GBPUSD) spred savdosi + x3 martingale | **C** | Faqat balansga % (100%) | 0.1, x3, 5 gacha | 1 (yopiq ZigZagMaDiff.ex4 kerak) | Yo'q (kirish qoidasi UNKNOWN) |

Top-3 (qayta implementatsiyaga eng arziydi): **Pirate, TopBottomEA, e-Regr**. HIGH-RISK grid/martingale/recovery: SouthEast, gold_rush, ZoneHedge, SPFX, Hedging Martingale, RSI RECOVERY, Arbitrage.

## 2. Aniq qoidali (A/B klass) EA'lar

### 2.1 Pirate.mq4 (LUKA-FX 2018, v1.20), dekompilyatsiya qilingan MT4

- **Tur:** mean reversion skalper. **Instrument:** tavsifda CHFJPY, EURCHF, EURAUD, USDCHF, USDCAD (3-6 qator, FACT). **TF:** grafikdan mustaqil: indikatorlar qat'iy M1 va M15 (600-602, FACT).
- **Kirish (FACT, 600-602, 649, 748):**
  - BUY: RSI(6) M15 < 30 YOKI RSI(20) M1 < 36, VA M15 SMA(8, median narx, 1-sham) narxdan kamida ~2 pip (juftning 2 "pip" birligi) yuqorida.
  - SELL: ko'zgu: RSI(6) M15 > 70 YOKI RSI(20) M1 > 64 VA SMA(8) narxdan ~2 pip pastda.
  - Takror kirishni "alternatsiya" bayroqlari boshqaradi (53/54-flaglar: buydan keyin keyingi signal sell bo'lguncha buy bloklanadi, 732-733, 831-837; INFERENCE).
- **Chiqish:** SL = 35 pip, TP = 20 pip (kirishlar), qo'shimcha "TAKE_PROFIT_CLOSE" = 5 pip (nolinchi pozitsiyada yopish chizig'i, ~700-720; INFERENCE: qisman foyda).
- **Limitlar:** CountBuy=1, CountSell=1; MaxSpreadOpen=30; savdo oynasi 00:00-01:00 (kirish matnlari "00:00"/"01:00", 28-qatorlar yaqinida; server yoki GMT UNKNOWN).
- **Sizing:** MoneyManagement=true: lot ~ bo'sh marja x Risk% / (konstanta x qiymat) (1197-1262; **UNKNOWN**: 总_40_do ning aniq ma'nosi), min/max lot bilan chegaralangan; qo'lda OriginalLot=0.1. Yashirin "drawdown recovery" x1.5 lot flagi default o'chiq (28-qator).
- **Psevdokod:**
```
har tikda: agar xorijiy vaqt oynasida emas yoki spred>MaxSpread -> chiqish
  rsiFast=RSI(M15,6); rsiSlow=RSI(M1,20); ma=SMA(M15,8,median,shift1)
  agar buyAllowed va (rsiFast<30 yoki rsiSlow<36) va ma >= ask + 2pip va buyCount<1:
       buy(lot, SL=35pip, TP=20pip); buyAllowed=false; sellAllowed=true
  ko'zgu: sell shartlari
```
- **Muvaffaqiyatsizlik ssenariylari:** (1) Tungi oyna = rollover/spred kengayishi (SL 35 pip ichida stop-hunt); (2) trendli tungi harakatda SL ketma-ket; (3) risk formulasi marjaga bog'liq, SL ga emas: haqiqiy zarar/balans nisbati noma'lum (UNKNOWN); (4) dekompilyatsiya: flag mantiqi to'liq tasdiqlanmagan. Bu qoidalarning tarixiy foydaliligi dalilsiz.

### 2.2 TopBottomEA.mq4 (v1.31), dekompilyatsiya qilingan MT4 (IDA uslubi)

- **Tur:** mean reversion. **TF:** M1 indikatorlari (iBands, iWPR M1; 560-570, FACT). **Instrumentlar:** GBPCAD, EURSGD, GBPCHF, CHFSGD, GBPSGD uchun qat'iy parametr to'plamlari (476-535, FACT); qolganlari kirishlardan.
- **Kirish (FACT, 565-700):**
  - Spred filtri: spred <= Pointdifferencelimit (50 punkt), aks holda trade yo'q.
  - Bollinger(20, 2.0) M1 yuqori-quyi kengligi 150 punkt < kenglik < 1000 punkt (siqilish/diapazon rejimi).
  - BUY: Williams %R(Volatility=110, M1) < -95 va shu M1 shamda hali kirilmagan. SELL: %R > -5.
  - Faqat ochiq pozitsiya yo'q bo'lganda (buy+sell soni < 1).
- **Chiqish (FACT, 828-980):** buy: %R > -5 ga yetsa yoki Bid > kirish + Profit(300 punkt) bo'lsa yopiladi; sell ko'zgu (%R < -95). Qo'shimcha: SL kirishda qo'yiladi: 800 punkt.
- **Oyna:** jonli: GMT 18:00-01:59 (700); tester: server Hour() 20-24 va 0-3 (565): **tester va jonli farqli** (security: S-30).
- **Sizing:** Lots=0.1 qat'iy; Compoundinterestswitch yoqilsa lot = equity x Risk(40) / 1e6.
- **Psevdokod:**
```
agar spred>50pt -> chiqish; agar 150pt< BBkenglik <1000pt va vaqt oynasida va pozitsiya yo'q:
   wpr = WPR(M1,110)
   agar wpr < -95: buy(SL=ask-800pt)   agar wpr > -5: sell(SL=bid+800pt)
chiqish: buy -> wpr>-5 yoki foyda>300pt; sell -> wpr<-95 yoki foyda>300pt
```
- **Muvaffaqiyatsizlik:** (1) SL:TP = 800:300 => foyda yig'ish uchun ~73%+ yutuq nisbati kerak; (2) M1 + tungi likvidlik: spred sakrashi; (3) trendda %R uzoq vaqt chetda qoladi; (4) description'dagi "4 yil jonli" va "$20 kapital" da'volari dalilsiz.

### 2.3 e-Regr.mq4 (BJF Trading Group 2008) + i-Regr indikatori

- **Tur:** mean reversion. **Instrument/TF:** har qanday, grafik TF (FACT). Indikator: polinom regressiya kanali (daraja 3, kstd 1.0, 250 bar), i-Regr.mq4 "Destroy! 3.0" to'plamida bor.
- **Kirish (FACT, 50-160-qatorlar):** joriy sham Low <= quyi kanal => BUY (agar buy yo'q); High >= yuqori kanal => SELL (agar sell yo'q). Bir barda ko'pi bilan 1 buyurtma; oyna 03:00-21:20.
- **Chiqish:** Bid >= regressiya o'rta chizig'i => buylarni yopish; Bid <= o'rta chiziq => sell yopish. SL/TP default 0; ixtiyoriy trailing (default o'chiq).
- **Filtr/xato (FACT):** "oldingi kun diapazoni > 150*Point bo'lsa hamma narsa yopiladi va savdo yo'q" (97-qator; e-Regr (1): 115). INFERENCE: 5-xonali brokerda 150 Point = 15 pip, ya'ni deyarli har kuni shart bajariladi => EA amalda savdo qilmasligi mumkin; 4-xonali uchun mo'ljallangan.
- **Sizing:** Lots=0.1 qat'iy.
- **Psevdokod:**
```
kanal = regressiya(daraja3, 250 bar); mid, up, lo
agar oldingi kun diapazon > filtr -> hamma pozitsiya yopilsin, qaytish
agar Low<=lo va buy yo'q: buy;  agar High>=up va sell yo'q: sell
agar Bid>=mid: buylarni yop;  agar Bid<=mid: sellarni yop
```
- **Muvaffaqiyatsizlik:** SL yo'q => trendli breakout'da cheksiz zarar; regressiya kanali qayta chiziladi (repaint xavfi; INFERENCE); kod versiyasi (e-Regr.mq4) kompilyatsiya xatolari bilan.

### 2.4 Black Rock.mq4 / IL BOSS DEL TRADING.mq4 / Javier Gold Scalper.mq4 (bir oila)

- **Tur:** tik-tezlik momentum skalper + bir tomonga pozitsiya qo'shish + savat TP. **Instrument:** oltin (Javier nomi; FACT: SL birlik xatosi tufayli FX majorlarda buyurtma rad etilishi mumkin, INFERENCE). Black Rock = ochiq matn (rus izohlari); IL BOSS/Javier = bir xil mantiqning dekompilyatsiya qilingan nusxalari + drawdown yopish opsiyalari (INFERENCE).
- **Kirish (FACT, Black Rock 95-134):** har OpenTime (=1 s) oynada boshlang'ich narx saqlanadi; shu oyna ichida Bid boshlang'ichdan >= PipsStep (35 punkt) yuqoriga siljisa BUY signal, pastga siljisa SELL. Faqat soat TimeStart=2 ... TimeEnd=23 oralig'ida va spred <= MaxSpread. Pozitsiya yo'q bo'lsa bitta ochiladi; bor bo'lsa har yangi barda (CountBar=0) yo'nalishdagi yana bir xil-lot qo'shiladi (pyramiding, martingale EMAS).
- **Chiqish:** savat: umumiy foyda >= (jami lot x TakeProfit[$]) va pozitsiyalar > 1 bo'lsa hammasi yopiladi. Yagona pozitsiyada trailing: foyda >= Tral+TralStart => SL = kirish + TralStart, keyin Tral (20) punkt masofada ergashadi. TP=0.
- **SL:** Black Rock: StopLoss*MODE_TICKVALUE (birlik xatosi, 139-150, FACT). IL BOSS/Javier: SL=0 (FACT).
- **Sizing:** lot = balans/10 x Risk / (tickvalue x 100 x D) (Risk=0.01) ~ $1000 ga 0.01 (INFERENCE, oltin uchun); IL BOSS/Javier: Fixed 0.01 / % / balans nisbati.
- **Psevdokod:**
```
har 50ms timerda: agar soat oynasida va spred<=max:
   agar 1s ichida narx +35pt: signal=BUY;   agar -35pt: signal=SELL
   agar pozitsiya yo'q va signal: bitta ochish
   agar pozitsiya bor va yangi bar va signal: yana qo'shish
   agar savat foydasi >= jamiLot*TP: hammasini yopish
```
- **Muvaffaqiyatsizlik:** (1) 1 soniyalik tik-tezlik = latensiya/spred/slippage'ga o'ta sezgir, backtest (tik ma'lumotsiz) yaroqsiz; (2) cheksiz pyramiding + SL yo'q (IL BOSS/Javier) => ketma-ket teskari harakatda katta ekspozitsiya; (3) Black Rock SL xatosi.

### 2.5 AK-47 Scalper EA, MT5 (2023)

- **Tur:** "skalper", amalda doim SELL-STOP (FACT, 154-195: yo'nalish qat'iy ORDER_TYPE_SELL; BUY shoxi o'lik). **Qoidalar:** pozitsiya/kutilayotgan buyurtma yo'q bo'lsa Bid dan SL/2 (1.75 pip) pastga SellStop, SL = Ask + 1.75 pip, TP = 7 pip; kutilayotgan stop narx bilan birga siljitiladi; ochiq pozitsiyada SL trailing (3.5 pip).
- **Sizing:** Risk=3% balans (SL=3.5 pip bilan) yoki 0.01. **Oyna:** 02:30-21:00 server. Spred <= 5 punkt.
- **Muvaffaqiyatsizlik:** 3.5 pip SL spred/slippage bilan solishtirma; yo'nalish tarafkashligi (har doim short) bozor yo'nalishiga qaram; qayta-qayta stop-out. Qayta implementatsiya: yo'q.

### 2.6 Sodda Robot.mq5 (Takrorlanmas Robotlar, o'z namunamiz)

- EMA(50) ning yopilgan sham qiymati; Bid < EMA => BUY, Bid > EMA => SELL (mean reversion; izohda ham aytilgan). SL 50 punkt, TP 100 punkt, lot 0.01, magic 12345. Pozitsiya yopilishi bilan darhol qayta kiradi (har tikda). Har tikda yangi iMA handle (resurs oqishi). Faqat baseline sifatida.

## 3. HIGH-RISK: grid / martingale / recovery (C klass)

Umumiy xulosa: hammasida yutuq ehtimolini oshirish emas, "yopilmagan zarar" yig'ish bilan ko'p kichik foyda mexanikasi ishlaydi. Pastdagi "eng yomon holat" raqamlari **INFERENCE** (1 lot-pip = $10, qadamlar default parametrlarda, so'ralmagan slippage/swap hisobga olinmagan).

### 3.1 SouthEastEA V3.0.mq5 (MyFxLab, MT5)

- **Tur:** grid + martingale/lineyniy lot + hedge (Buy va Sell mustaqil to'rlar), "StartWithSnR3" rejimi.
- **Birinchi kirish (FACT, fn_getBuySell 2558-2707; INFERENCE arifmetika):** oldingi savdo kunining High/Low oralig'i R hisoblanadi (yakshanba o'tkaziladi); R ning ~211.5% kengayishi (qat'iy 0.0011 narx offset bilan; FX-ga xos, boshqa instrumentda ma'nosiz) tashqarisida yopilgan shamda: yuqorida bo'lsa SELL, pastda bo'lsa BUY (kengayishni fade qilish). Qo'shimcha: MA(10/20/100) bilan lizong_21 faqat tester tarmog'ida (S-04).
- **To'rni kengaytirish (FACT, 984-992, 3250-3275):** keyingi buyurtma masofasi = Step(30 pip) x PipStepExponent(1.5)^(buyurtmalar soni); Maxtrade=12; ixtiyoriy ChangeStep rejimi.
- **Lot (FACT, 2447-2556):** TypeLot default **Linier** (har 3 buyurtmada +StartLot: 0.01,0.01,0.01,0.02,...); Marty (x1.6 oxirgi lot), fixlot2 (+StartLot har safar), fixlot3 (har 5 ta); MaximalLots=0.1 chegara; MM=false (AutoLot o'chiq).
- **Chiqish:** trailing (Type2: start 25, size 5 pip); virtual SL/TP default o'chiq; **drawdown reduction (UseAutoClosePartial=true, 2 buyurtmadan boshlab, $2 foyda)**: qisman yopish usuli kirish nomlari bo'yicha ("Close Partial All" va h.k.), aniq juftlash mantig'i **UNKNOWN** (to'liq o'qilmadi).
- **Filtrlar:** spred <= 5 pip; "Smart Multi Symbol" (xavfdagi juftlar soni <= Multi_MaxSymbols=1, lizong_47); yangilik filtri (stopbynews=false default, WebRequest, S-01); vaqt oynasi; Xmas/yangi yil to'xtatish.
- **Eng yomon holat (default Linier, 12 buyurtma):** oxirgi buyurtma 5130 pip teskari harakatda ochiladi (qadamlar: 30, 45, 68, 101, 152, 228, 342, 513, 769, 1153, 1730, 2595); jami 0.30 lot, shu paytdagi suzuvchi zarar ~999 lot-pip (~$9,990). Marty x1.6 (0.1 chegara bilan): jami 0.89 lot, ~3112 lot-pip (~$31,100). Real FX'da 5000+ pip kam uchraydi, lekin oltin/kripto'da mumkin; hard-SL yo'q (UseSLTP=false).
- **Muvaffaqiyatsizlik:** ketma-ket trend; ikki tomonli to'r marjani ikki baravar yeydi; hedge hisobida (netting emas) kerak; tester/jonli farqi; news WebRequest'ga bog'liqlik.

### 3.2 gold_rush_pro_Fixed.mq4 (dekompilyatsiya, M1 oltin)

- **Tur:** martingale + grid + news filtri ("Buy & Sell Rotating", sg_1 default). **Kirishlar (FACT 121-146):** Dist=20, Step=20, Layer_Multiplier x1.2 (enum), MaxTrades=13, MinProfit=0.002, MaxSpread=200.
- **Mantiq (INFERENCE, dekompilyatsiyadan):** grafikda "LineBuy/LineSell" gorizontal chiziqlari narxdan ±Dist masofada ergashadi (2076-2125); narx chiziqni kesganda sikl boshlanadi; keyingi buyurtmalar oxirgi kirishdan Step masofa teskari harakatda, oldingi sham yo'nalishi qarama-qarshi (Open>Close) va "o'rtacha sham" filtri (oxirgi 100 shamning o'rtacha diapazoni x ExpBar < joriy sham tanasi) bajarilganda (3585-3680). Lot = bazaviy x 1.2^(shu tomondagi buyurtmalar soni), MaximumInitLot=0.25 chegarasi AutoLot rejimida.
- **Chiqish (FACT 3924-4125):** hamma buyurtmalar SL=0, TP=0 bilan ochiladi; savat foydasi balansning MinProfit%(0.002%) dan oshganda va narx chiziq tomonida bo'lganda hammasi yopiladi.
- **AutoLot:** lot = Lots/BalanceInit x balans (0.01 per $1000); sikl uzunligi = min(MaxTrades, balans/BalanceCycle(200)).
- **Filtrlar:** soat 01-22, haftaning kunlari (juma o'chiq), yangilik (USD, 2+ yulduz, +-2 soat; DLL ruxsati kerak, tester'da ishlamaydi; S-09). "SetMMPlus/Minus" kunlik maqsad/zarar (default o'chiq).
- **Eng yomon holat:** 13 buyurtma, jami 0.485 lot (bazaviy 0.01 uchun x48.5 koeffitsient), oxirgi buyurtma 240 pip (12 x Step) teskari: suzuvchi zarar ~35.5 lot-pip (~$355, ya'ni $1000 hisobning ~35%); AutoLot balansga proporsional, shuning uchun foizdagi xavf balansga bog'liq emas. Pip aniqligi (Id_046F8) UNKNOWN: oltinda $/pip boshqa. SL yo'q => trend davom etsa cheksiz.
- **Muvaffaqiyatsizlik:** tiny TP (0.002%) = yuqori yutuq foizi + katta tail-zarar; yangilik filtri jimgina o'chishi; M1 oltinda spred 200 limiti.

### 3.3 ZoneHedge_i EA @fxsignalspot.mq4 (johnwaels 2022, fxDreema uslubi)

- **Tur:** hedge-grid + martingale. **Instrument/TF:** har qanday juft; ishchi M5, signal H1 RSI(14).
- **Kirish (FACT 1278-1335, 565-650):** H1 RSI so'nggi (LoopBack=2 + shift 2) shamlarda <=30 yoki >=70 va oldingi M5 yopilish > joriy yopilish bo'lsa **ikkala tomonga** (Buy+Sell) bir vaqtda ochadi (StartingLots=0.01). Faqat yo'nalish tanlamaydi: signal faqat vaqtni belgilaydi.
- **To'rni kengaytirish (FACT 590-690):** Buy tomoni: narx oxirgi buy dan PipStep (48 punkt) pastga tushsa yangi buy, lot = 0.01 x Multiplier^N (default 1.1; N = shu tomondagi buyurtmalar soni); Sell tomoni: narx oxirgi sell dan 48 punkt yuqoriga chiqsa. MaxTrades=50 gacha.
- **Chiqish (FACT 705-760):** har tomon uchun o'rtacha narx +/- TakeProfit(58 punkt) darajasiga hamma buyurtmalar uchun TP o'zgartiriladi. **DD reduction (FACT 340-370):** tomonda buyurtmalar > DDMaxOrders(5) bo'lsa va (birinchi + oxirgi buyurtma foydasi) > $0.35 bo'lsa ikkalasi yopiladi.
- **SL:** Stoploss=5000 kiritiladi, lekin hisoblangan StopperBuy/StopperSell hech qayerda qo'llanmaydi (S-35, FACT); UseEquityStop, UseTrailingStop, UseTimeOut, AccountProfitTarget default o'chiq.
- **Eng yomon holat (50 buyurtma, 1.1^n):** bir tomonning jami 11.64 lot; qadam 48 punkt (INFERENCE: 4.8 pip) => oxirgi buyurtma ~235 pip teskarida; suzuvchi zarar ~535 lot-pip (~$5,350) va marja talabi 0.01 lot bazadan 11.6 lotgacha o'sadi (x1164). Qarama-qarshi tomon trend davomida faqat bitta 0.01 pozitsiya bilan qoladi (hedge samarasiz).
- **Muvaffaqiyatsizlik:** hedge "yolg'on xavfsizlik" beradi; trendda zarar eksponensial; yopilish sikli (S-34) qotishi; marja chaqiruvi.

### 3.4 SPFX RECOVERY ZONE EA v1.5.mq5 ("OGT Zone Recovery", MT5)

- **Tur:** zone-recovery martingale. **Instrument:** har qanday; **hisob turi:** hedging (netting emas) kerak (FACT: ACCOUNT_MARGIN_MODE tekshiruvlari 2442, 2585, 2627).
- **Kirish (FACT 281-330, 656-740):** EA_Mode=RSI_MTF: tanlangan TF'lar (default M15 va M30) hammasida RSI(14) oversold (<30) bo'lib, so'ngra bu holat tugagan (now false) bo'lsa BUY (ko'zgu: overbought => SELL). Qo'lda tugmalar (Buy/Sell) ham bor.
- **Zona (FACT 538-600):** boshlang'ich buyurtma (0.1) + qarama-qarshi stop-buyurtma Zone (200 punkt) masofada, lot = oldingi x LotMultiplier (2.0) + LotAdditions. TP = 200 punkt (boshlang'ich), recovery rejimida 50 punkt (yoki ATR ulushi).
- **Zonani boshqarish (FACT 380-520):** stop ishga tushsa, qarama-qarshi yangi stop yaratiladi (har burilishda lot x2); jami foyda >= maqsad + xarajat (spred+komissiya) bo'lsa hamma yopiladi. SL yo'q, MaxTrades=0 (cheksiz), SetMaxLoss=false.
- **Eng yomon holat:** lot 0.1 -> 0.2 -> 0.4 ... n-chi burilishda 0.1x2^(n-1) lot; 8 burilishdan keyin 12.8 lot (jami 25.5), 10 da 51.2 lot (jami 102.3). Zona kengligi 200 punkt bo'lgani uchun diapazonli bozorda har burilish zarar qulflaydi; hal qiluvchi cheklov marja. Hech qanday hard-SL yo'q.
- **Muvaffaqiyatsizlik:** keskin trend zona ichida tebranish tugagach; MaxTrades=0 + 2x = qisqa vaqtda marja chaqiruvi; qayta-qayta "recovery" zarar qulflaydi.

### 3.5 Hedging Martingale.mq4 ("MARTINGALE VI HYBRID")

- **Kirish (FACT 108-141):** yangi barda hisobda ochiq buyurtma yo'q bo'lsa **bir vaqtda** BUY va SELL (0.1 lot, TP 30 pip); MACD hisoblanadi, lekin qarorda ishlatilmaydi (INFERENCE). Hisobdagi BARCHA buyurtmalar soni tekshiriladi (boshqa EA bilan to'qnashadi).
- **Martingale (FACT 171-260):** zararli tomonda narx oxirgi kirishdan PipStep(30 pip) + spred teskarida bo'lsa yangi buyurtma, lot = oldingi maksimal x Multiply(2.0); TP'lar yagona darajaga sinxronlashtirilishi kerak (ModifyTP, lekin xato S-44).
- **Cheklov:** MaxTrade=4; CLOSEMAXORDERS=true bo'lsa chegarada hamma narsa **zararda** yopiladi. SL yo'q.
- **Eng yomon holat:** lotlar 0.1,0.2,0.4,0.8 (jami 1.5 lot), 90 pip teskarida ~33 lot-pip (~$330); 5-chi buyurtma bilan (3.1 lot) 120 pip da ~78 lot-pip (~$780); keyin hammasi yopiladi (zarar realizatsiya).
- **Muvaffaqiyatsizlik:** hedge boshlanishi (buy+sell birga) darhol spredni to'laydi; chegarada majburiy zarar yopish; boshqa EA bilan OrdersTotal to'qnashuvi.

### 3.6 RSI RECOVERY SOURCE CODE.mq5 (Simple Forex Tools)

- **Kirish (FACT 52-100):** M1 RSI(14) yangi barda; massiv seriyasiz: Rsi[1] (yangi) < buyzone(35) va Rsi[0] (eski) > 35 bo'lsa BUY 0.01 (INFERENCE: pastga kesish, ya'ni "tushishda sotib olish"). SELL sharti RSI > sellzone(100) — amalda hech qachon.
- **Chiqish (FACT 113):** hamma buyurtmalar umumiy foydasi >= $20 bo'lsa yopiladi. Zonalar (ZL/ZH...) faqat chiziladi, mantiqda ishlatilmaydi. SL yo'q, pozitsiya chegarasi yo'q, lot ko'paymaydi (nomi "martingale" bo'lsa ham).
- **Eng yomon holat:** M1 da har yangi signalda yana 0.01 lot qo'shiladi (cheksiz soni) => tushayotgan bozorda yig'ilib marja tugaguncha. UNKNOWN: signal chastotasi (tarixiy sinov kerak).

### 3.7 Arbitrage_EA_.mq4 (dekompilyatsiya, "tijoriy nashr")

- **Tur:** ikki korrelyatsiyalangan juft (HBD1=EURUSD, HBD2=GBPUSD) spred/farq savdosi + martingale. **Kirish qoidasi: UNKNOWN**: signallar yopiq ZigZagMaDiff.ex4 indikatoridan (zigzag(12,5,3) + MA(50/20) farqi) iCustom bilan olinadi (909-920); indikator to'plamda yo'q.
- **Sizing (FACT 22-29, 265):** Lots=0.1; har qo'shish x3 (IncLots), max_position=5 => 0.1+0.3+0.9+2.7+8.1 = 12.1 lot; ammo "hisob bo'yicha jami lot > 1 bo'lsa ochmaslik" (check_greater_position_number=1) amalda jamini ~1.3 lot atrofida to'xtatadi (INFERENCE).
- **Chiqish:** fixed foyda $0.3 (GDTP), kichik foyda $0.03 (360 daqiqadan keyin), kunlik "kichik foyda" oynasi 23:00-23:59, TP/LP = balansning 100%/100% (amalda stop yo'q), ixtiyoriy MA bilan yopish, "mins_after_closing" (999999: o'chiq). Minimal qo'shish oralig'i 0.005 (narx).
- **Filtrlar:** spred <= 50 punkt, juma va 23:00 da ochmaslik (default).
- **Muvaffaqiyatsizlik:** x3 martingale; spred savdosi "arbitraj" emas, statistik (korrelyatsiya buzilishi => zarar ochiq qoladi); indikatorsiz ishlamaydi.

## 4. Strategiyaga aloqador indikatorlar (qisqa)

Yuqori qiymatli (EA'ga mos signal manbasi bo'lishi mumkin; faqat g'oya, nusxa emas): i-Regr (regressiya kanali), HalfTrend 2 (trend), ATR HiLo Channel (adaptiv MA + ATR kanali, MTF), FTLM hist arrows (MTF), shved_supply_and_demand (zonalar; GlobalVariable orqali EA'ga uzatadi), ssl-channel, QQE_ADV, Pivots. Ular alert/vizual indikatorlar: savdo qilmaydi va tarmoqqa chiqmaydi (xavfsizlik jadvaliga qarang). Statistik dalil: UNKNOWN (hech biri tarixiy tekshirilmagan).

## 5. Keyingi qadamlar (tavsiya)

1. Top-3 uchun o'z implementatsiyamiz: SL/risk qatlami (0.5-1% balans), spred va rollover filtri, hamma kirish/chiqish qoidalari alohida testlanadigan funksiyalar sifatida.
2. Walk-forward va haqiqiy tik/spred bilan backtest; tester/jonli oyna farqlarini bartaraf etish.
3. C klass EA'lar bilan faqat "risk-engine" g'oyalari (qisman yopish, juftni qisqartirish) o'rganiladi; ular strategiya sifatida ishlatilmaydi.
