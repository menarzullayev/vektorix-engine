# VektoriX backtest/validation auditi

Sana: 2026-11-15. Repo: `<PROJECT_ROOT>\repos\VektoriX` (HEAD `b39c66c`, 48 commit). Auditor: mustaqil, repo'ga yozilmagan (read-only; `git status` toza qoldi).

Belgilar: **FACT** = kodni o'qib yoki ishga tushirib tasdiqlangan. **INFERENCE** = kod/tashqi bilimdan xulosa. **UNKNOWN** = tekshirib bo'lmadi.

---

## 1. Xulosa

**Hozirgi holatda bu backtester xarajatni hisobga oladigan (cost-aware) validatsiya uchun ishonchli EMAS. Qisman ishonchli faqat "strategiya zanjiri ishlaydi" (smoke) darajasida.**

1. Spread (bid/ask) umuman modellanmagan; barcha fill bar close'da, ikki tomonga bir xil narx. Xarajat faqat `cost_per_trade` — lotdan mustaqil, doimiy son, standart qiymati 0 (`runner.py:253`, `bt_tournament.py:57`). Swap yo'q, tick ma'lumot yo'q.
2. Xarajat lot hajmiga ko'paymaydi (`runner.py:367,430`): sizer/aggression eksperimentlarida (bt7, bt11, bt12) xarajat 100x–200x kam hisoblangan. Probe: lot 0.01 ham, lot 5 ham xarajat = 1.40.
3. ICT adapterda haqiqiy look-ahead: yuqori taymfreym barlari ochilish vaqti <= hozirgi vaqt bo'yicha to'liq OHLC bilan kesiladi (`ict_adapter.py:100,295`). Probe: 10:05 dagi M5 barga H1 10:00 bari (11:00 da yopiladi) kiradi.
4. A-006 ("backtest = paper = live") buzilgan: backtest SL/TP'ni runner ichida simulyatsiya qiladi (`runner.py:385-399`), jonli yo'l esa SL/TP'siz MARKET order yuboradi (`core/execution/service.py:100-107`); yopish ExitOrder lifecycle'ni chetlab o'tadi (`runner.py:7-8,419`).
5. Test pass (319/319 — lekin faqat pytz/loguru stub bilan; stubsiz 9 ta collection xatosi), biroq backtest testlarining katta qismi tautologik (`trade_count >= 0`), 19 strategiya adapteri, sizer, regime, runner SL/TP/cost mantig'i uchun test YO'Q.

Aniq yaxshi tomon: engine/clock deterministik, P&L formulasi (USD-quote uchun) to'g'ri, streaming indikatorlar tuzilmasi bo'yicha look-ahead'siz (ICT dan tashqari).

---

## 2. Arxitektura xaritasi

**Oqim (FACT):** `Bar`lar (`ports/market_data.py:46`) -> `BarReplayEngine.step()` MockClock'ni bar vaqtiga siljitadi (`engine.py:46-64`) -> `BacktestRunner._on_bar` (`runner.py:381`):
1. ochiq pozitsiya uchun SL/TP tekshiruvi (bar.low/high; SL birinchi) `:385-399`;
2. `strategy.on_bar(bar)` -> `Signal|None` (`strategy.py` Protocol);
3. fill narxi = bar.close (`set_fill_price`, `:408`);
4. teskari signal bo'lsa pozitsiya SimBroker'da to'g'ridan-to'g'ri yopiladi, narx = bar.close (`:414-444`);
5. sizing: `position_sizer(equity, close, sl)` yoki `signal.requested_size` (`:447-452`);
6. `TradingSystem.submit_signal` -> `RiskPolicy.evaluate` -> `ExecutionService.execute_entry` -> `SimBrokerAdapter.submit` (`app/composition.py:73-127`, `core/risk/policy.py:31-64`);
7. `reconcile()` har signaldan keyin (bar emas) `:485`;
8. yopilganda `TradeRecord` (`:68-86`) -> `BacktestResult` (PF, win rate, DD, yearly returns, equity_curve `:89-229`).

**Modullar:**

| Modul | Vazifa | Qator |
|---|---|---|
| `backtest/runner.py` | orchestrator + fill/SL/TP/PnL/metrikalar (hammasi bir faylda) | 500 |
| `backtest/engine.py`, `clock.py` | bar replay, MockClock (orqaga yurmaydi) | 64 / 30 |
| `backtest/data.py` | sintetik LCG barlar + `Mt5HistoricalFetcher` (MT5 `copy_rates_range`) | 203 |
| `backtest/strategies.py` | 19 ta H1 adapter (`BaseH1Adapter` + 18 ta) | 1012 |
| `backtest/{atr_ema,adx_di,ema_momentum,ict}_adapter.py` | 4 ta alohida adapter | 193/168/162/338 |
| `backtest/position_sizers.py`, `regime.py` | FixedLot/Fractional/VolTarget/Kelly; ADX filtri | 108/108 |
| `adapters/sim_broker/adapter.py` | in-memory BrokerPort (failure injection + narx berish) | 291 |
| `core/risk/*` | RiskPolicy (stateless), parametrlar, kunlik chegara | ~220 |
| `core/execution/*`, `core/capital/*` | order lifecycle, Account, exposure | — |
| `adapters/market_data/` | **bo'sh** (`__init__.py` 56 bayt); `MarketDataPort` implementatsiyasi yo'q | — |
| `scripts/bt*.py` (7068 qator) | haqiqiy tadqiqot: IS/OOS, tournament, Monte Carlo, ruin; MT5/Wine talab qiladi | — |

**Metrikalar `vektorix/` paketida emas, asosan `scripts/` ichida** (har skriptda o'z nusxasi: `_cagr`, `_pf`, `composite_score`, `monte_carlo`, `_risk_of_ruin`).

---

## 3. Topilmalar jadvali

| ID | Severity | Mavzu | Dalil (file:line) | Ta'siri | Tavsiya |
|---|---|---|---|---|---|
| F-01 | **Critical** | ICT adapterda look-ahead (HTF bar to'liq OHLC bilan erta ko'rinadi) | `ict_adapter.py:100,110,295` (`bisect_right(times, now_utc)` bar OCHILISH vaqti bo'yicha); `data.py:154` (MT5 `time` = ochilish). Probe: `['08:00','09:00','10:00']` kesimi 10:05 uchun. Driver bar o'zi ham OHLC bilan kiradi | ICT natijalari (har qanday HTF bias/POI) sun'iy yaxshi; ularga asoslangan qarorlar yaroqsiz (INFERENCE: ta'sir kattaligi o'lchanmagan) | Faqat `bar_open + tf_duration <= now` bo'lgan yopilgan barlarni bering; look-ahead regressiya testi yozing |
| F-02 | **Critical** | Spread/bid-ask modellanmagan, standart xarajat = 0 | `runner.py:253` (`cost_per_trade=0`); `bt_tournament.py:57`; `Bar` da spread maydoni yo'q (`market_data.py:46-72`); fetcher spread'ni tashlaydi (`data.py:242-253`); `SimBroker.get_tick` qat'iy 1899.95/1900.05 (`adapter.py:257-265`) | Buy va sell bir narxda to'lanadi: nol-spread round-trip PnL = 0 (probe E). Tournament natijalari xarajatsiz | Bar'ga spread (MT5 `spread` ustuni) qo'shing; buy=ask, sell=bid; komissiya/slippage alohida |
| F-03 | **Critical** | Doimiy `cost_per_trade` lotga bog'liq emas | `runner.py:367,430` (`transaction_cost=self._cost_per_trade`), `:86`; probe C: lot 0.01 va 5 -> cost 1.40; `bt7_master.py:296-301` (sizer + flat cost); `bt11_small_account.py:109-111` (`_scale_pnl`: `price_pnl*(lot/0.01) - cost`) | Katta lotli ssenariylar (bt7 sizing, bt11, bt12 "aggression" 0.01->2.00 lot) uchun xarajat 100–200x kam; ularning ruin/CAGR xulosalari ishonchsiz | Xarajatni `volume * contract_size * spread + commission_per_lot*volume` qilib hisoblang |
| F-04 | **Critical** | A-006 buzilgan: backtest != live | Jonli entry SL/TP'siz: `core/execution/service.py:100-107` (OrderRequest da stop_loss/take_profit yo'q, garchi `ports/broker.py:349-350` maydoni bor). Backtest SL/TP runner ichida: `runner.py:385-399`. Yopish ExitOrder'ni chetlab o'tadi: `runner.py:7-8,414-419`, `adapter.py:267-285` | Backtest'da SL bilan himoyalangan strategiya jonli yo'lda himoyasiz; "bir xil model" da'vosi noto'g'ri. `STATUS.md:42` "A-006 tasdiqlandi" — `docs/05_ASSUMPTIONS.md:22` "Tekshirilmagan" | SL/TP'ni `OrderRequest` orqali brokerga yuboring; SL/TP trigger'ni SimBroker'ga ko'chiring (runner emas) |
| F-05 | High | Kunlik-yo'qotish circuit'i backtestda abadiy "latch" | `core/capital/account.py:281-296` (latch; reset faqat inson buyrug'i); runner reset chaqirmaydi (grep: `reset_daily_loss_circuit` runner'da yo'q); `_current_day_start` ishlatilmaydi `runner.py:317`. Probe F2: kun 1 da trip -> keyingi kunlarning 2 signali ham HALTED (halts=3) | Bir marta trip bo'lgach butun qolgan davr jim savdosiz; natija (PF/DD/yillik) buzilgan, `risk_halts` esa metrikada yashirin | Runner kun chegarasida `reset_daily_loss_circuit()` chaqirsin yoki Account day-rollover'ni bilsin |
| F-06 | High | SL/TP gap'da aynan daraja narxida to'lanadi | `runner.py:389-398` -> `_close_position_at(bar, close_at)` `:354-357`. Probe A: BUY@100, SL 99, keyingi bar open 95 -> exit 99, PnL -100 (haqiqatda <= 95) | Gap/hafta oxiri/yangilik yo'qotishlari kam hisoblanadi, DD optimistik | Fill = `min(open, SL)` (BUY SL) va `max(open, TP)` mantig'i |
| F-07 | High | Mark-to-market equity yo'q; DD faqat yopilgan savdolardan | `runner.py:371-372` (equity faqat yopilganda), `adapter.py:83-97`, `runner.py:155-177` (running pnl faqat trade close'da). Ochiq pozitsiya float PnL ko'rinmaydi; drawdown circuit (ADR-006) ham faqat yopilgan balansni ko'radi | Intratrade DD, margin call, stop-out yo'q; max DD past ko'rinadi | Har barda unrealized PnL bilan equity; DD'ni equity egri chizig'idan |
| F-08 | High | Broker server vaqti UTC deb qabul qilingan (sessiya filtrlari) | `data.py:154` (`fromtimestamp(r["time"], tz=UTC)`), MT5 adapter esa offset ayiradi `adapter.py:104-105,170-171`. Barcha adapterlarda `hour` filtri (`strategies.py:118`, `atr_ema_adapter.py`, `adx_di_adapter.py`, `ema_momentum_adapter.py`, killzone `ict_adapter.py`) "UTC" deb yozilgan | INFERENCE: odatiy broker UTC+2/+3 (DST) bo'lsa "7–16 UTC" sessiya aslida siljigan, DST sakrashida 1 soatga o'zgaradi. UNKNOWN: manba brokerning haqiqiy offseti | Fetcher offsetni (DST bilan) qo'llasin; testga tz-fixture |
| F-09 | High | Tanlash/ko'p sinov (multiple testing) nazorati yo'q | `bt_tournament.py:217-232` (19 strategiya, xarajat 0), `:62-77` OOS PF<1 -> "OVERFIT" kabi qat'iy chegara; `bt7_master.py:92-107`; IS/OOS sanalari qo'lda `bt8_analysis.py:50-54`; Kelly parametrlari IS dan (`bt7_master.py` `_WIN_RATE/_AVG_RR`) | OOS bir necha marta gate sifatida ishlatilgani uchun u OOS emas; "PLATINUM/GOLD" yorliqlari statistik ma'noga ega emas | Walk-forward/CPCV, Deflated Sharpe yoki Bonferroni; holdout'ni faqat bir marta oching |
| F-10 | High | Sizing/risk matematikasi cheklangan va qisman noto'g'ri | `intended_exposure = close*lot` contract_size'siz `runner.py:460` (XAU 1 lot uchun 100x kam) -> skriptlardagi exposure cap 50 000 (`bt7_master.py:252`) amalda ishlamaydi; `margin_floor=0`; marja modeli yo'q (`adapter.py:89-97`); min-lot override risk'dan oshiradi `position_sizers.py:315-317`, `runner.py:450`; hisob valyutasi qat'iy USD `runner.py:238,274` — USDJPY/USDCHF/cross uchun pip qiymati noto'g'ri | XAUUSD/EURUSD (USD-quote) uchun PnL to'g'ri (FACT, `runner.py:81-86`); boshqa juftliklar yaroqsiz; leverage/stop-out yo'q | Instrument spec'dan quote-currency konversiyasi, marja hisobi, min-lot > risk bo'lsa savdoni rad etish |
| F-11 | High | Asosiy metrikalar yetishmaydi | Faqat PF, win rate, return, max DD, yillik PnL (`runner.py:103-196`). Sharpe/Sortino/expectancy/recovery factor/avg win-loss: grep bo'yicha kodda YO'Q. CAGR/ruin faqat skriptlarda, har birida nusxa | Strategiyani risk-moslashtirilgan solishtirish imkonsiz; formulalar skriptlar orasida ajralib ketishi mumkin | Yagona `metrics` moduli (per-period, annualizatsiya aniq) |
| F-12 | High | Test qamrovi va sifati | Quyida 4-bo'lim: strategiya/sizer/regime/runner SL-TP-cost testi yo'q; ko'p assert tautologik | Regressiyani ushlay olmaydi; yuqoridagi xatolar testlardan o'tib ketgan | Mavjud xatti-harakatni "golden" probe testlari bilan qoplang (men yozgan probe'lar asos) |
| F-13 | Medium | Signal bar close'da, fill ham shu bar close'da (nol latency) | `runner.py:401-408`. t+1 open varianti yo'q | Optimistik (ayniqsa kichik SL/TP, M15 skriptlari); bu standart soddalashtirish, lekin sozlanmaydi | `fill_mode={close,next_open}` + slippage |
| F-14 | Medium | Davr oxirida ochiq pozitsiya jimgina tashlanadi | `runner.py:489-500` (run() oxirida yopish yo'q). Probe D: ochiq +5000 pozitsiya, trade_count=0, equity=5000 | Oxirgi savdo yo'qolsa ham/yutsa ham hisobga kirmaydi | Oxirgi barda majburiy yopish yoki "open" sifatida hisobot |
| F-15 | Medium | Bir tomonli ikkinchi signal -> birinchi pozitsiya "yetim" | `runner.py:473-482` (`positions[-1]` bilan ustiga yozadi). Probe G: 2 BUY + SELL -> faqat 2-pozitsiya yozildi | Hozir strategiyalar `_last_side` bilan bloklaydi, shuning uchun yashirin xavf (latent) | Runner: ochiq pozitsiya bo'lsa bir tomonli signalni rad etsin |
| F-16 | Medium | `_last_side` suppression strategiya xulq-atvorini o'zgartiradi | `strategies.py:125` (signal chiqqanda o'rnatiladi, risk REJECT/HALT yoki SL dan keyin ham); `regime.py:102-108` inner strategiya `_last_side`ni yangilab, signalni filtr bekor qiladi | SL/TP dan keyin trend davom etsa qayta kirish YO'Q; rad etilgan signal "iste'mol qilinadi" — strategiya haqiqiy holatdan ajraladi | Strategiya holatini runner pozitsiyasidan oling (`on_fill/on_flat` callback) |
| F-17 | Medium | SimBroker soddalashtirishlari | Yopuvchi deal narxi = entry narx (`adapter.py:267-285`) -> ikkita "haqiqat manbai"; default narx 1900 (`:125`); `modify`/`cancel` no-op (`:234-243`); `list_orders` doim `[]` (`:177-180`); limit/stop order yo'q; komissiya/swap/margin yo'q | Brokerdagi deal tarixidan PnL hisoblab bo'lmaydi; pending order logikasi sinalmaydi | Broker deal narxlarini runner bilan birlashtirish |
| F-18 | Medium | Ma'lumot bilan ishlash: tekshiruv yo'q | `data.py:267-269` yaroqsiz barni jimgina tashlaydi; dublikat/tartib/gap/hafta oxiri tekshiruvi yo'q (`MockClock` faqat orqaga yurishni rad etadi); tick yo'q; `adapters/market_data` bo'sh, `docs/12_ARCHITECTURE.md:141` "HistoricalMarketDataAdapter" mavjud emas; real data faqat MT5+Wine orqali (`bt8_analysis.py:70-71`), repo'da CSV/parquet YO'Q | Ma'lumot sifati noma'lum; natijani oflayn qayta ishlab chiqarib bo'lmaydi | Data-validator + keshlangan parquet + data manifest (hash) |
| F-19 | Medium | `max_drawdown_pct` boshlang'ich balansga nisbatan | `runner.py:172-177` (peak'ka emas) | Kompaundlovchi sizer'larda DD% noto'g'ri bazada; `composite_score` (`bt8_analysis.py:157-168`) buni ishlatadi | Peak equity bazasida % hisoblang |
| F-20 | Medium | Sizer semantikasi | `VolatilityTarget`: `annual_vol/sqrt(252)` per-trade risk deb ishlatilgan (`position_sizers.py:371`) — vol-targeting emas; `KellyFraction` kirishlari IS natijasidan (in-sample Kelly) | Nom bilan ma'no mos emas, Kelly IS ga overfit | Qayta nomlang yoki to'g'ri vol-target; Kelly parametrlarini rolling/OOS qiling |
| F-21 | Medium | Monte Carlo: i.i.d. bootstrap, trade ketma-ketligi/avtokorrelyatsiya yo'q | `bt8_analysis.py:171-210`, `bt7_master.py:173-203`; ruin darajasi trade-PnL qo'shilishi bilan, lot qayta masshtablanishida xarajat to'g'rilanmaydi (F-03) | Ruin ehtimoli ishonchsiz (odatda past baholanadi) | Block bootstrap; xarajatni lotga masshtablang |
| F-22 | Medium | OOS warm-up prefiksi IS davridagi savdolarni OOS ga qo'shadi | `bt_tournament.py:158-161` (prefix 200 bar, adapter warm-up 60) -> ~140 bar IS davri OOS PF'ga kiradi | OOS biroz ifloslangan (kichik, lekin yo'nalishi optimistik) | Warm-up barlarda signalni bostiring (`trade_start_ts`) |
| F-23 | Low | Sifat belgilari | Wilder ATR 7 nusxada (`strategies.py`, `atr_ema`, `ema_momentum`, `regime.py`); `_current_day_start` o'lik `runner.py:317`; `_lcg` yordamchisi; `ruff` 36 xato (`vektorix/backtest`, `sim_broker`, `tests`); `int(bar.volume)` volume=None bo'lsa yiqiladi `ict_adapter.py:94`; TODO/FIXME grep'da YO'Q | Texnik qarz | Umumiy indikator moduli |
| F-24 | Low | Hujjat–kod nomuvofiqligi | `STATUS.md` sanasi 2026-06-20 ("Documentation Foundation COMPLETE", keyingi "14_EPICS"), kod 2026-09 gacha; `docs/14_EPICS` yo'q; A-006 holati ziddiyatli (F-04); `RunResult PASS/FAIL` chegaralari "ochiq" (`STATUS.md`) ammo skriptlarda qo'lda verdikt | Hujjat ishonchni pasaytiradi | STATUS/ADR yangilash; A-006 ni "kuzatuv ostida" deb belgilash |
| F-25 | Low | Muhit qayta ishlab chiqarilmaydi | `.venv` yo'q; `pyproject.toml` `dependencies=[]` (dev extras ichida pytz/loguru); `legacy-trade/src/scalp/core/clock.py:6` `import pytz`, `monitoring/logger.py:7` `loguru`; `vektorix/backtest/__init__.py:11` ICT adapterni majburan import qiladi -> sodda backtest ham legacy kodga bog'liq | Toza muhitda testlar yiqiladi (3-bo'lim) | `backtest/__init__`da ICT'ni lazy import qiling; deps'ni aniq qiling |
| F-26 | Info | Bir barda SL va TP ikkalasi tegsa — SL birinchi | `runner.py:389-392,395-398` (pessimistik) | NOT PRESENT xatosi: konservativ tanlov; lekin boshqa yo'nalish (TP-first) sozlanmaydi | — |
| F-27 | Info | Determinizm yaxshi | LCG (`data.py:126-138`), `random.Random(seed)` MC da; `uuid4` faqat ID uchun; test `test_replay_deterministic` | Lekin test faqat hisoblarni solishtiradi, PnL'ni emas | PnL va equity curve'ni ham solishtiring |
| F-28 | Info | Streaming adapterlarda look-ahead tuzilma jihatdan imkonsiz | `StrategyProtocol.on_bar(bar)` faqat joriy barni beradi (`strategy.py`); o'qilgan: Donchian, Bollinger, SuperTrend, PSAR, PriceChannel, London, ATR/EMA, ADX/DI, EMA-momentum — hammasi sababiy; Donchian kanali joriy barni qo'shishdan OLDIN hisoblanadi (`strategies.py:150-155`). Qolgan ~9 strategiya (RSI, MACD, Keltner, Chandelier, TripleEMA, ROC, Swing, CCI, SMA, HeikinAshi, Williams, ATR-MR, Pullback) satrma-satr o'qilmadi | NOT PRESENT (INFERENCE qolganlari uchun tuzilma dalili) | — |
| F-29 | Info | Contract-size matematikasi (USD-quote) to'g'ri | `runner.py:81-86`; `test_bt1_contract_size.py` | FACT, lekin faqat USD-quote | — |

**Sanash:** Critical 4 · High 8 · Medium 10 · Low 3 · Info 4 · **jami 29**.

### Talab qilingan tekshiruvlar bo'yicha qisqa javob

| Savol | Holat | Dalil |
|---|---|---|
| Look-ahead: signal bar t, fill t close | CONFIRMED (nol latency, F-13) | `runner.py:408` |
| Look-ahead: ICT HTF kesim | **CONFIRMED** | F-01 |
| Look-ahead: boshqa adapterlar | NOT PRESENT (o'qilganlar) / UNKNOWN (qolgan ~13) | F-28 |
| Indikator warm-up | MAVJUD (60 bar), bir tekis | `strategies.py:48-120` |
| Resampling alignment | NOT APPLICABLE (resampling yo'q; HTF alohida fetch) — ICT da xato (F-01) | — |
| Market fill = close; stop/limit | Stop faqat SL/TP trigger; limit/stop order yo'q | `runner.py:385-399`, `adapter.py:125` |
| Gap | CONFIRMED defekt | F-06 |
| Intrabar SL/TP ikkalasi | SL-first (konservativ) | F-26 |
| Partial fills | NOT PRESENT | `adapter.py:219-232` doim to'liq |
| Spread | NOT PRESENT | F-02 |
| Komissiya/slippage | Faqat yagona doimiy son | F-03 |
| Swap/financing | NOT PRESENT | grep bo'sh |
| Contract size / lot | CONFIRMED to'g'ri USD-quote; boshqasi noto'g'ri | F-10, F-29 |
| Equity vs balance, MTM | MTM NOT PRESENT | F-07 |
| IS/OOS | Skriptlarda qo'lda | F-09, F-22 |
| Walk-forward | NOT PRESENT | — |
| Monte Carlo | Skriptlarda, i.i.d. | F-21 |
| Multiple testing | NOT PRESENT | F-09 |
| Determinizm | MAVJUD | F-27 |
| A-006 | **Buzilgan** | F-04 |

---

## 4. Testlar natijasi

**Ishga tushirilgan buyruqlar** (cwd = repo ildizi, tizim `C:\Python314\python.exe`, Python 3.14.10; `.venv` YO'Q; tarmoq o'chirilgan):

1. `python -m pytest -q -x -p no:cacheprovider` — **FAILED (collection)**:
   `ModuleNotFoundError: No module named 'pytz'` (`legacy-trade\src\scalp\core\clock.py:6`, `vektorix\backtest\ict_adapter.py:47` orqali).
2. Tarmoqsiz `pytz`/`loguru`ni o'rnatib bo'lmadi (`uv pip install --offline` -> "pytz was not found in the cache"). Shuning uchun **audit-only stub** (`scratchpad\shim\pytz.py`, `loguru.py`; `PYTHONPATH` orqali, repo'ga tegmagan) bilan: `python -m pytest -q --no-header -p no:cacheprovider -rfE` — 9 ta fayl `ModuleNotFoundError: loguru` bilan yiqilgan (stubdan oldingi urinish), stub bilan:
   **`319 passed in 11.92s`**, 0 failed, 0 skipped.
3. Probe skriptlari (`scratchpad\probe1.py`, `probe2.py`) — runner/ICT xatti-harakatini tasdiqlash uchun (natijalar F-01, F-03, F-05, F-06, F-14, F-15).
4. `python -m ruff check --no-cache vektorix/backtest vektorix/adapters/sim_broker tests` — **36 xato** (shu jumladan E402 va stil; ular xavfsizlik-kritik emas).

**Eslatma (FACT):** toza muhitda (stubsiz) 9 ta test fayli yiqiladi: `test_backtest_circuits, test_backtest_e2e, test_bt2_replay, test_bt3_offline, test_backtest_strategy, test_bt1_contract_size, test_bt1_equity_drawdown, test_bt3_metrics, test_ict_adapter`. Sabab: `backtest/__init__.py:11` ICT adapterni majburan import qilishi (F-25).

**Backtest bilan bog'liq ~97 test** (clock 5, data 7, engine 7, strategy 6, contract_size 11, equity_drawdown 6, bt3_metrics 19, ict 11, sim_broker 6, e2e 4, bt2 4, bt3_offline 4, circuits 7).

**Test sifati baholash:**
- Tautologik/zaif (FACT): `assert result.trade_count >= 0` (`test_backtest_e2e.py`, `test_bt3_offline.py:76`, `test_bt2_replay.py:93`); `assert result.total_raw_pnl == result.total_raw_pnl` (`test_bt2_replay.py:95`, har doim rost); `assert risk_rejects >= 0`; `test_daily_loss_circuit_trips_with_tiny_limit` va `test_win_rate_between_zero_and_one` `if trade_count > 0:` ichida — savdo bo'lmasa hech narsa tekshirmaydi (`test_backtest_circuits.py:108-170`).
- Foydali: `test_bt1_contract_size` (PnL formulasi), `test_bt3_metrics` (PF/yillik hisob), `test_bt1_equity_drawdown` (drawdown circuit), `test_backtest_clock` (orqaga yurmaslik).
- **Testsiz kritik yo'llar (FACT, grep: testlar import qilmaydi):** `strategies.py` (19 adapter), `atr_ema_adapter`, `adx_di_adapter`, `ema_momentum_adapter`, `position_sizers`, `regime`; runner'dagi SL/TP trigger, gap, reversal-close, cost, open-at-end, daily-loss reset; ICT look-ahead; vaqt zonasi; skriptlar (metrikalar/MC).
- Negativ testlar: yangi validatsiyalar (masalan `contract_size<=0`) uchun bor, backtest xatti-harakati uchun yo'q.

---

## 5. Mavjud vs yetishmayotgan imkoniyatlar

| Imkoniyat | Holat | Joyi / izoh |
|---|---|---|
| Tick ma'lumotlari | YO'Q | faqat bar; `Tick` turi bor, replayda ishlatilmaydi |
| Spread (bid/ask) | YO'Q | F-02 |
| Komissiya | QISMAN | doimiy son `cost_per_trade` (lotga bog'liq emas), standart 0 |
| Slippage | QISMAN | xarajatga aralashtirilgan doimiy son (`bt5_cost.py:6-8` taxminiy $0.35) |
| Swap/financing | YO'Q | — |
| IS/OOS bo'lish | QISMAN | faqat skriptlarda, qo'lda sanalar, MT5 ma'lumotiga bog'liq |
| Walk-forward | YO'Q | — |
| Monte Carlo | QISMAN | skriptlarda i.i.d. bootstrap (F-21) |
| Overfitting baholash | YO'Q (evristik) | PF/DD chegaralari ("PLATINUM/GOLD") statistik tuzatishsiz |
| Expectancy | YO'Q (hosila: PnL/trade) | — |
| Profit factor | BOR | `runner.py:135-140` (to'g'ri) |
| Sharpe | YO'Q | — |
| Sortino | YO'Q | — |
| Max drawdown | QISMAN | faqat yopilgan savdolardan, initial-balans bazasida (F-07, F-19) |
| Recovery factor | YO'Q | — |
| Win rate | BOR | `runner.py:116-119` |
| Avg win / avg loss | YO'Q | — |
| Risk of ruin | QISMAN | faqat skriptlarda (F-21) |
| CAGR/annualizatsiya | QISMAN | skriptlarda (`bt8_analysis.py:143-150`), per-trade yillik; per-period qaytim yo'q |
| Tick/bar o'rtasida intrabar tartib | YO'Q | faqat SL-first qoidasi |
| Marja/leverage/stop-out | YO'Q | F-10 |
| Multi-instrument/FX konversiya | YO'Q | USD hisobi qat'iy |
| Qayta ishlab chiqarish (data manifest) | YO'Q | F-18 |

---

## 6. Saqlash / qayta yozish tavsiyasi

| Modul | Qaror | Sabab |
|---|---|---|
| `backtest/engine.py`, `clock.py` | **KEEP** | kichik, sodda, deterministik, testlangan |
| `backtest/runner.py` (simulyatsiya yadrosi) | **REWRITE** (`BacktestResult` shell'i FIX) | fill, xarajat, SL/TP, MTM, yopish — hammasi bir joyda va ko'p defektli (F-02/03/05/06/07/14/15); metrikalarni alohida modulga chiqarish |
| `adapters/sim_broker` | **FIX** (fill/narx mantig'i REWRITE) | failure-injection ilgaklari qimmatli (KEEP); fill modeli (spread, SL/TP, deal narxlari) qayta yoziladi |
| `backtest/data.py` | **FIX** | tz-offset, spread ustuni, validator, kesh; sintetik generator KEEP |
| `backtest/ict_adapter.py` | **REWRITE** (hozircha karantin) | look-ahead (F-01), SL/TP ulanmagan; natijalarga ishonmang |
| `backtest/strategies.py` (+ atr_ema, adx_di, ema_momentum) | **FIX** | mantiq sababiy va o'qiladigan, lekin testsiz, 7 nusxa ATR, `_last_side` semantikasi (F-16); tadqiqot prototipi sifatida KEEP |
| `backtest/position_sizers.py` | **FIX** | formulalar asosan to'g'ri (FixedFractional), VolTarget/Kelly semantikasi, min-lot qoidasi (F-10/F-20) |
| `backtest/regime.py` | **FIX** | `_last_side` bilan o'zaro ta'sir (F-16) |
| `core/risk/*` | **KEEP** (+ kun-reset) | sodda, stateless; muammo cap qiymatlarida va latch reset'ida |
| `core/execution`, `app/composition.py` | **FIX** | SL/TP uzatilmaydi (F-04) |
| `scripts/bt*.py` | **REWRITE** | 7000 qator takror metrikalar, qat'iy sanalar, MT5/Wine; ularning chiqishlariga ishonmang |
| `tests/` (backtest qismi) | **FIX** | tautologiyalarni olib tashlash, golden-probe testlar qo'shish |

**Tartib tavsiyasi (qisqa):** (1) xarajat/spread/lotga bog'liq fill modeli + SL gap + MTM; (2) ICT look-ahead'ni yopish yoki o'chirish; (3) A-006: SL/TP'ni brokerga uzatish; (4) yagona metrikalar moduli (Sharpe/Sortino/expectancy/recovery); (5) walk-forward + ko'p-sinov tuzatishi; (6) data validator + manifest. Bularsiz hech bir "PF/PLATINUM" natijani qaror uchun ishlatmang.

---

## 7. Cheklovlar

- Real tarixiy ma'lumot repo'da yo'q va tarmoq/MT5 ishlatilmadi: skriptlarning haqiqiy natijalari qayta ishlab chiqarilmadi — UNKNOWN.
- `strategies.py` dagi ~13 adapter satrma-satr o'qilmadi (F-28).
- Probe'lar sintetik, qo'lda yig'ilgan barlarda; ular xatti-harakatni tasdiqlaydi, ta'sir kattaligini emas.
- `pytz`/`loguru` stubi faqat testlarni yurgizish uchun; stub `pytz.timezone`ni `zoneinfo` bilan almashtiradi — ICT killzone testlari haqiqiy pytz bilan boshqacha ishlashi mumkin (UNKNOWN, ehtimol past).


---

## Errata (REVIEW 2026-11-15)

| Joy | Hujjatda | To'g'risi |
|---|---|---|
| F-02 | `runner.py:253` | `runner.py:254` (`cost_per_trade: Decimal = Decimal("0")`) |
| F-02/F-03 | `bt_tournament.py:57` | `bt_tournament.py:54` |
| F-10/F-20 | `position_sizers.py:315-317`, `:371` | fayl 108 qatorli — tegishli kod `position_sizers.py:65`, `:74` (RV-21) |

Qolgan 20+ iqtibos mustaqil tekshiruvda mos chiqdi (REVIEW §3).
