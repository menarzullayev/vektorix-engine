# Legacy-Trade — Forensic System Audit

**Auditor:** Senior Trading System Forensic Auditor (read-only)
**Manba:** `/home/<USER>/Workspace/VektoriX/legacy-trade`
**Sana:** 2026-06-20
**Metod:** 28-agentli forensic workflow (`w91xp3gr0`). Har xulosa `file:line` / `class.function` darajasida koddan isbotlangan. Har candidate xavf manbaga qayta o'qib **adversarial verifikatsiya** qilindi (CONFIRMED / DOWNGRADED / UPGRADED / REFUTED).
**Cheklov:** Bug fix yo'q. Refactor yo'q. Feature yo'q. Faqat diagnostika. Hech qanday fayl o'zgartirilmadi.

> ⚠️ Bu hisobotning eng muhim natijasi: **xavfsizlik va fault-tolerance qatlami asosan o'lik config yoki ulanmagan kod.** Live yo'lda haqiqatan ishlaydigan tormoz — faqat margin floor + manual kill switch.

---

# 1. PROJECT MAP

```
                        python -m scalp connect
                                 │
                    ┌────────────▼─────────────┐
                    │  __main__.py:_run_async   │  ◄── LIVE async polling loop (0.5s)
                    │  (THE real entry point)   │      core/engine.py = DEAD parallel loop
                    └────────────┬─────────────┘
          ┌──────────────────────┼───────────────────────┐
          │ BarCloseScheduler     │ PeriodicScheduler      │
          │ (M15 close → strategy)│ (evaluate_taps 2s,     │
          │ scheduler.py:9        │  manage_positions 5s)  │
          └──────────┬───────────┴───────────┬────────────┘
                     ▼                        ▼
        ┌────────────────────────┐   ┌───────────────────────────┐
        │   STRATEGY LAYER        │   │   POSITION MGMT (on_tick)  │
        │   ScalpRunner.evaluate  │   │   _apply_adaptive_exits    │
        │   _taps → ICTScalper    │   │   friday_flatten           │
        │   strategy/ict_scalper  │   │   detect_closures          │
        └────────────┬───────────┘   └───────────┬───────────────┘
                     │ Signal                     │ exit orders (no risk gate)
                     ▼                            │
        ┌────────────────────────┐                │
        │   RISK LAYER            │                │
        │   RiskPolicy.evaluate   │ ◄── SINGLE choke point (entry orders)
        │   risk/policy.py:68     │                │
        │   + AdaptiveRisk + Sizer│                │
        └────────────┬───────────┘                │
                     │ RiskDecision(approved)      │
                     ▼                            ▼
        ┌────────────────────────────────────────────────┐
        │   EXECUTION LAYER                                │
        │   Executor.execute → MT5Broker.send_order       │
        │   modify_position / close_position              │
        │   execution/*, brokers/mt5_broker.py            │
        └────────────┬───────────────────────────────────┘
                     ▼
        ┌────────────────────────┐   ┌───────────────────────────┐
        │   STORAGE LAYER         │   │   MONITORING LAYER         │
        │   Repository (SQLite)   │   │   Telegram bot + logger    │
        │   Reconciler            │   │   /halt /resume = control  │
        │   MultiTimeframeStore   │   │   rest = read-only         │
        │   state/*, data/store   │   │   monitoring/telegram/*    │
        └────────────────────────┘   └───────────────────────────┘
```

| Layer | Entry / fayl | Holat |
|-------|-------------|-------|
| **Entry point** | `__main__.py:_run_async` (async loop, `:180-291`) | ✅ WORKING. `core/engine.py` Engine — **DEAD** (hech qachon import/instantiate qilinmaydi) |
| **Strategy** | `strategy/ict_scalper.py` ICTScalper.evaluate_all_taps `:135` | ✅ WORKING (lekin bir nechta detektor o'lik — §5) |
| **Risk** | `risk/policy.py` RiskPolicy.evaluate `:68` | ✅ yagona choke point, lekin spread filtri ulanmagan, news filtri **BROKEN** |
| **Execution** | `execution/executor.py` Executor.execute `:46` | 🟡 PARTIAL (single order, 5-tier config fiction) |
| **Monitoring** | `monitoring/telegram/bot.py` | 🟡 PARTIAL (admin gate ishlamaydi) |
| **Storage** | `state/repository.py` (SQLite) | 🟡 PARTIAL (equity/events jadvallar yozilib, o'qilmaydi) |

---

# 2. REAL TRADING PIPELINE

Haqiqiy runtime zanjir (`file :: function :line`):

| # | Bosqich | Manba |
|---|---------|-------|
| 0 | Loop driver — periodic `evaluate_taps` (har 2s), `broker.last_tick` mid narx | `__main__.py :: _run_async:206-213` |
| 1 | Killzone gate + trigger | `live.py :: ScalpRunner.evaluate_taps:124-142` |
| 2 | **Signal tug'iladi** (yagona `Signal(...)` qurilish joyi) | `ict_scalper.py :: _evaluate_for_poi:385-410` |
| 3 | Dead-slot pre-filter (risk'dan oldin, faqat **bloklaydi**) | `live.py :: _handle_signal:145-168` |
| 4 | **RISK GATE — yagona choke point** | `risk/policy.py :: RiskPolicy.evaluate:68-172` |
| 5 | **Position sizing** (gate'lar o'tgach, evaluate ICHIDA) | `risk/sizer.py :: PositionSizer.size:20-47` (chaqiruv `policy.py:155`) |
| 6 | Approval re-check | `live.py :: _handle_signal:201-208` (`if not approved: return`) |
| 7 | **Execution** (yagona OrderRequest, yagona send_order) | `executor.py :: Executor.execute:46-116` (chaqiruv `live.py:210`) |
| 8 | Broker order send (server-side SL/TP) | `mt5_broker.py :: MT5Broker.send_order:257-303` |
| 9 | Position persistence (SQLite) | `live.py :: _handle_signal:211-235` |
| 10 | **Position management** (on_tick, har 5s) | `live.py :: on_tick → _apply_adaptive_exits:260-302` |
| 11 | Exit order placement (SL move / close — **risk gate'siz**) | `live.py :: _apply_exit_decision:304-332` |
| 12 | Time-based flatten (exit) | `manager.py :: friday_flatten_if_needed:42-55` |
| 13 | Closure handling → adaptive WR yangilanadi | `live.py :: _handle_closed:388-438` |

**Risk-bypass tahlili (isbotlangan):**
- ✅ **Entry orderlari hech qachon RiskPolicy'ni bypass qila olmaydi.** `OrderRequest` faqat bitta joyda quriladi (`executor.py:63`), `send_order` faqat bitta joyda chaqiriladi (`executor.py:77`), `Executor.execute` faqat `live.py:210`'da, ikkita approval guard ortida. **Uniqueness koddan isbotlangan.** SimBroker yo'q, backtest moduli yo'q.
- 🟡 Exit-side orderlar (modify/close) ataylab risk gate'siz — faqat riskni kamaytiradi (LOW, dizayn bo'yicha to'g'ri).

---

# 3. STRATEGY INVENTORY

**Tizimda 1 (bitta) strategiya bor.** ("setup_type" satrlari bir engine yorliqlari, alohida strategiya emas.)

### ICT Scalper
| Atribut | Qiymat (koddan) |
|---------|------------------|
| **Nomi** | ICTScalper (`ict_scalper.py:53`, magic id `ict_scalper=1`) |
| **Timeframe** | W1/D1/H4/H1/M15/M5/M1 (config `strategy.yaml`). Bias: H4/H1/M15. Trigger/entry: M15 POI tap, M5/M1 refine |
| **Asset** | XAUUSD (faqat oltin); round-number 2000-2500 hardcoded |
| **Entry logic** | Bias gate (M15/H4) → POI tap (`poi_tracker.check_taps`) → killzone gate (hard reject) → inducement reject → confluence scoring (8 qatlam, **max 25 ball** — config `strategy.yaml`, models.py default 25/22/19 **stale**) → tier gate ≥SILVER(11). Market entry tap'da (`use_limit_entry=False`) |
| **Exit logic** | **SL qat'iy $5** (`target=floor=ceiling=5.0`, `ict_scalper.py:376`). TP struktura-aware (`_compute_dynamic_tp:498`), fallback `[10]` → ~1:2 R. Downstream: adaptive exit (BE@0.5R, profit-lock ladder→+1.7R, ATR trail@2.5R), per-TF time exit |
| **Risk logic** | Adaptive rolling-20 WR → risk% tier (0.5%–**20%**). Tier scale: DIAMOND 1.0 / GOLD 0.7 / SILVER 0.4 / BRONZE 0. Yagona gate `RiskPolicy.evaluate` |
| **Uslub** | Scalping (M1-M15, qisqa hold, $5-25 target) |

> ⚠️ Confluence ball: **effektiv max 25** (`strategy.yaml` confluence.layers), DIAMOND≥20/GOLD≥15/SILVER≥11. `models.py:108-110` default (diamond 25/gold 22/silver 19) — stale va erishib bo'lmas, YAML qiymatlari live.

---

# 4. STATE OF IMPLEMENTATION

| Komponent | Holat | Sabab (koddan) |
|-----------|-------|----------------|
| Async main loop (`__main__.py`) | ✅ WORKING | Yagona live loop, `asyncio.run(_run_async)` `:313` |
| Sync `Engine` (`core/engine.py`) | ❌ DEAD | Grep: 0 ta import/instantiate (faqat `AdaptiveExitEngine` mos keladi) |
| `ScalpRunner` (`live.py:44`) | ✅ WORKING | `__main__.py:109`'da quriladi, barcha callback'lar haydaladi |
| Schedulers, Clock | ✅ WORKING | Har loop iteratsiyada chaqiriladi |
| `events.py` Event/EventType/NewBarEvent | 🟡 PARTIAL | Timeframe enum load-bearing; Event-bus mashinasi **ulanmagan** |
| `--paper` flag | ❌ BROKEN | Faqat warning log; orderlar baribir LIVE ketadi (`__main__.py:173`) |
| ICTScalper signal path | ✅ WORKING | evaluate_all_taps live |
| premium_discount / OTE moduli | ❌ DEAD | Import qilingan, **hech qachon chaqirilmaydi** (`ict_scalper.py:27-31`) → OTE filtri yo'q |
| adr moduli | ❌ DEAD | Hech qaerda import qilinmaydi |
| IFVG / Breaker detektorlari | 🟡 PARTIAL | POI sifatida ishlaydi, lekin `setup_type` tag 'FVG'ga collapse bo'ladi (`ict_scalper.py:384`) |
| RiskPolicy.evaluate | ✅ WORKING | Yagona choke point |
| `check_spread` filtri | ❌ DEAD | Faqat `__init__.py:4` re-export; **0 ta chaqiruvchi** |
| `NewsCalendar.check` | ❌ BROKEN | `impact_levels_blocked` (['high']) event-name sifatida uzatiladi (`policy.py:101-105`) — semantik nomuvofiqlik |
| AdaptiveRisk | 🟡 PARTIAL | Ishlaydi, lekin `ml_confidence` hech qachon uzatilmaydi (`current_risk_pct` damper o'lik) |
| Executor.execute | 🟡 PARTIAL | Yagona order, 5-tier TP config fiction |
| `ReconnectPolicy` | ❌ DEAD | `mt5_broker.py:59`'da quriladi, `.execute()` **0 ta chaqiruv** |
| Storage: equity / events jadvallar | ❌ DEAD | Yoziladi, hech qachon o'qilmaydi |
| Reconciler | ✅ WORKING | Lekin bitta snapshot'ga ishonadi (§8) |
| Telegram /halt /resume | ✅ WORKING | Kill-switch flag yozadi/o'chiradi |
| Telegram admin gate | ❌ BROKEN | `TelegramAuth.requires_admin` — **0 ta chaqiruvchi** (`auth.py:16`); har allowed chat /halt qila oladi |
| Telegram /today /last /stats /ml | 🟡 PARTIAL | Phase 3/4 placeholder stub |
| `analytics/metrics.py` | ❌ DEAD | Butun modul — 0 ta consumer (max_drawdown ham) |

---

# 5. DEAD CODE REPORT

Grep-isbotli o'lik kod (har biri uchun "0 ta chaqiruvchi" tasdiqlangan):

### Butun modullar / klasslar
| Element | Manba | Isbot |
|---------|-------|-------|
| `Engine` + barcha metodlari (run/tick_once/warmup/register_on_*/_kill_switch_active/_refresh_timeframe/_log_status) | `core/engine.py:26` | Grep `core.engine`/`Engine(` → 0 (faqat AdaptiveExitEngine) |
| `KillSwitchActiveError` | `core/exceptions.py:59` | `raise` hech qaerda yo'q; faqat o'lik Engine'da `except` |
| `analytics/metrics.py` (compute_trade_stats/compute_equity_stats/per_setup_stats/TradeStats/EquityStats) | `metrics.py:42` | 0 ta import; `__init__.py` bo'sh |
| `ParquetCache` | `data/cache.py:14` | 0 ta import |
| `MT5DataSource` | `data/mt5_source.py:9` | 0 ta production import |
| `data/integrity.py` (detect_gaps/non_weekend_gaps) | `integrity.py:1` | Faqat test import qiladi |
| `utils/retry.py` retry dekorator | `retry.py:14` | 0 ta chaqiruvchi |
| `utils/decimals.py` (round_to_step/clamp/safe_div/usd_to_points...) | `decimals.py:6` | Yagona importer — o'lik metrics.py |
| `EventType` / `Event` / `NewBarEvent` / `NewTickEvent` | `core/events.py:66-102` | 0 ta tashqi referens |
| premium_discount (Zone/classify_price_zone/latest_dealing_range/in_ote) | `ict/premium_discount.py:9` | Import qilingan, chaqirilmagan |
| adr (compute_adr/evaluate_adr/ADRStatus) | `ict/adr.py:8` | 0 ta importer (orphan) |

### O'lik funksiya / metod / enum
`ExitAction.PARTIAL_CLOSE`, `ExitAction.MOVE_SL_TO_BE` (decide() hech qachon emit qilmaydi), `ExitDecision.close_volume_pct`, `_sl_at_or_better_than_be` (`adaptive_exit.py:240`), `_compute_be_sl` (`:247`), `AdaptiveRisk.consecutive_losses()` (faqat test), `base_magic()` (`magic.py:11` — "to'g'ri" 1015, lekin o'lik), `TelegramBot.run_in_background`, `TelegramChannel.send_sync`, `_m1_close` (`ict_scalper.py:550`), FVG/OB helperlar (unfilled/latest_for_kind/price_in_zone/unmitigated/near_htf_level).

### O'lik config klass
`AntiLossConfig` (`models.py:257`) — **butun anti-loss qatlami**: `drawdown_circuit`, `black_swan`, `pattern_saturation`, `adversarial_stress_test` — 0 ta consumer.

---

# 6. CONFIG VS CODE REPORT

Audit har config maydonini consumer call-site bo'yicha tekshirdi. **Taxminan 40% config o'lik** (yozilgan, hech qachon o'qilmaydi):

### 🔴 O'lik xavfsizlik / risk config (eng muhim)
| Config | Holat | Isbot |
|--------|-------|-------|
| `risk.yaml anti_loss.*` (drawdown_circuit 5%, black_swan, pattern_saturation, stress_test) | ❌ DEAD | `grep drawdown_circuit\|anti_loss` → faqat models.py. **Drawdown circuit breaker mavjud emas** |
| `risk.yaml ml_confidence_scaling` | 🟡 PARTIAL | `.enabled` o'qiladi, lekin ikkala chaqiruvchi `current_risk_pct()`'ni argumentsiz chaqiradi (`policy.py:143`, `live.py:493`) → risk down-scaling **hech qachon ishlamaydi** |
| `risk.yaml cold_start` (demo_min_trades/demo_min_wr) | ❌ DEAD | 0 ta consumer |
| `risk.yaml filters.spread` | ❌ DEAD | `check_spread` 0 ta chaqiruvchi |
| `risk.yaml filters.ml_gates` | ❌ DEAD | 0 ta consumer |
| `risk.yaml take_profit.tier_close_pcts / sl_ladder_after_tier_hit / breakeven_offset_points` | ❌ DEAD | 5-tier scale-out **amalga oshirilmagan**; faqat tp_targets[0] |
| `risk.yaml time_exit.max_hold_minutes / abandon_if_no_progress` | ❌ DEAD | adaptive_exit o'z hold_minutes_by_tf'ini ishlatadi |
| `risk.yaml position.per_poi_cooldown_minutes` (30) | ❌ DEAD | `ict_scalper.py:76` hardcode `10` → config 30 e'tiborsiz |
| `ml.yaml` (butun fayl: models/conformal/drift/ollama) | ❌ DEAD | `cfg.ml` AppConfig'ga yuklanadi, hech qachon o'qilmaydi |
| `inter_market.yaml` (butun: dxy/us10y/gold_silver/cot) | ❌ DEAD | 0 ta reader |
| `news_filter.yaml llm_sentiment / blocked_impact_levels / pause_minutes / cpi_nfp` | ❌ DEAD | 0 ta consumer; news_fetcher `impact!='high'` hardcode |
| `telegram channel_alerts.* toggles + consecutive_loss_threshold` | ❌ DEAD | Alertlar shartsiz yuboriladi |

### ✅ Haqiqatan ishlatilayotgan config
symbol, store_capacity, swing_detection (qisman), killzones, confluence, `position.max_concurrent`/`total_exposure_cap`, `adaptive_risk_table` (tiers), `stop_loss` floor/ceiling/target, `take_profit.tier_targets_usd[0]`, `adaptive_exit`, `filters.news/session/margin`, `safety.kill_switch_file`, logging.

> **Xulosa:** Operator `risk.yaml`'da drawdown circuit breaker, ML gates, stress test, spread limit, daily/consecutive limitlarni ko'radi va xavfsiz deb o'ylaydi — **lekin ularning hech biri ishlamaydi.** Bu eng xavfli config-vs-code nomuvofiqligi.

---

# 7. TEST COVERAGE ANALYSIS

**17 unit test fayl** (`tests/unit/`). Integration testlar **yo'q** (`live` marker bor, lekin live test yo'q). SimBroker/fake broker yo'q.

### ✅ Test qilingan (deterministik, broker-free — ~60-70%)
ICT detektorlar (fvg, structure, poi_tracker, htf_liquidity, asian_range, inducement, poi_stacking, sweep_reclaim), config/secrets loader, clock, scheduler, store, symbol resolver, **adaptive risk + sizer** (`test_risk_layer.py` — 20 win→20% / 20 loss→0.5% tasdiqlangan), SQLite repository, adaptive_exit (BE/profit-lock/hold-limit).

### ❌ Test qilinMAGAN (execution + risk + safety spine ≈ 0%)
| Sohа | Manba | Buzilsa xavf |
|------|-------|-------------|
| **Executor order placement** | `executor.py:46` | Noto'g'ri lot, teskari side, missing SL → malformed live order |
| **RiskPolicy.evaluate gate kompozitsiyasi** | `policy.py:68` | Gate fail-open → news/kill-switch/over-exposure paytida trade o'tadi |
| **PositionMonitor.detect_closures** | `monitor.py:40` | Missed closure → noto'g'ri WR → noto'g'ri sizing |
| **Reconciler** | `reconciler.py:18` | Restart'da pozitsiya resurrect/drop → DB desync |
| **ReconnectPolicy** | `reconnect.py:18` | (o'lik kod, baribir test yo'q) |
| **MT5Broker boundary** (390 satr) | `mt5_broker.py` | Retcode/symbol/time conversion xatosi → mis-execute |
| **Telegram auth + /halt** | `bot.py`, `auth.py` | Auth bug → ruxsatsiz kill-switch |
| **Confluence scoring / tier** | `confluence.py`, `ict_scalper.py` | Smoke test threshold=100 → signal emit qilinmaydi; tier→risk mapping testsiz |

> **Eng katta gap:** Butun order/risk/safety spine testsiz. Strategiya-matematika test qilingan, lekin **pul ishlatilanadigan qatlam** emas.

---

# 8. TOP 20 CRITICAL RISKS

Production trading nuqtai nazaridan, adversarial verifikatsiyadan o'tgan (severity manbaga qayta o'qib tasdiqlangan):

| # | Severity | Kategoriya | Xavf | Manba |
|---|----------|-----------|------|-------|
| 1 | 🔴 CRITICAL | reconnect / capital-loss | **ReconnectPolicy o'lik** — MT5 uzilsa hech narsa qayta ulanmaydi. `positions()→[]` → bot o'zini "flat" deb biladi, yangi orderlar ochaveradi, max_concurrent buziladi | `mt5_broker.py:59`; `positions:229-232` |
| 2 | 🔴 CRITICAL | capital-loss | **`--paper` inert** — "paper" rejimi REAL orderlar joylaydi. Faqat warning log, `args.paper` hech qachon execution'dan oldin tekshirilmaydi | `__main__.py:45-47,173-174` |
| 3 | 🟠 HIGH | state-corruption | **Phantom closures** — vaqtinchalik disconnect'da `positions()→[]` → `detect_closures` HAMMA ticketni "closed" deb e'lon qiladi → adaptive WR **qaytarib bo'lmas** buziladi, DB desync, soxta Telegram | `monitor.py:40-49`; `live.py:388` |
| 4 | 🟠 HIGH | order-duplication | **POI cooldown faqat xotirada** — restart POI'larni qayta arm qiladi → bir zonada ikkinchi pozitsiya. (max_concurrent=1 bilan cheklangan, lekin DB/WR buziladi) | `poi_tracker.py:36-37,167-177` |
| 5 | 🟠 HIGH | capital-loss / risk-bypass | **Spread filtri hech qachon chaqirilmaydi** — news spike/rollover'da spread kengaysa, market order blown-out ask'da to'ldiriladi → to'g'ridan-to'g'ri zarar | `policy.py:68`; `spread.py:6` (0 caller) |
| 6 | 🟠 HIGH | race / risk-bypass | **Batched signallar stale snapshot'ga sized** — bir evaluate_taps siklida 2 POI tap qilsa, signal 1 fill MT5'da ko'rinmasdan signal 2 max_concurrent/exposure cap'dan o'tadi → max_concurrent=1 invariant buziladi | `live.py:124,170-171` |
| 7 | 🟠 HIGH | risk-control gap | **Drawdown circuit breaker o'lik config** — `anti_loss.drawdown_circuit` (5%) reklama qilingan, `src/`da 0 ta consumer. Avtomatik equity-drawdown tormozi YO'Q | `risk.yaml:94-95`; `models.py:265` (dead) |
| 8 | 🟠 HIGH | capital-loss | **Pro-cyclical 20% per-trade risk** — yutuq seriyasi WR≥80% → bitta trade'da 20% kapital. `max_risk_cap==exposure_cap==top_tier==0.20` → xavfsizlik chegarasi yo'q | `risk.yaml:11,20`; `sizer.py:29` |
| 9 | 🟠 HIGH | risk-bypass (BROKEN) | **News filtri buzilgan** — `impact_levels_blocked` (['high']) event-name parametriga uzatiladi → impact string event nomi bilan solishtiriladi, hech qachon mos kelmaydi → news blackout aslida bloklamasligi mumkin | `policy.py:101-105`; `news.py:22` |
| 10 | 🟠 HIGH | security / risk-bypass | **Telegram admin gate ishlamaydi** — `requires_admin` 0 ta chaqiruvchi; `_wrap` faqat `is_allowed_chat` tekshiradi → har allowed chat /halt (kill switch) ishga tushira oladi | `auth.py:16`; `bot.py:103-119` |
| 11 | 🟡 MEDIUM | impl-gap | **5-tier TP ladder fiction** — config 5 target+5 close_pct, lekin executor yagona order yuboradi (`tp_prices[0]`, full volume) | `executor.py:61-74`; `models.py:169-175` |
| 12 | 🟡 MEDIUM | capital-loss | **Daily-loss / consecutive-loss limit yo'q** — `consecutive_losses` hisoblanadi, hech qachon gate sifatida o'qilmaydi. CLAUDE.md tan oladi: "faqat margin + manual kill switch" | `adaptive_risk.py:91` (0 caller); `policy.py:68-172` |
| 13 | 🟡 MEDIUM | risk damper o'lik | **ML confidence scaling o'lik** — past-ishonch setup'larda riskni kamaytirishi kerak edi, lekin hech qachon chaqirilmaydi | `policy.py:143`; `adaptive_risk.py:83-88` |
| 14 | 🟡 MEDIUM | validation gap | **Backtest / SimBroker yo'q** — CLAUDE.md "backtest=live code" da'vo qiladi, lekin SimBroker va backtest moduli **mavjud emas**. Strategiya hech qachon validatsiyadan o'tmagan | butun tree (yagona Broker = MT5Broker) |
| 15 | 🟡 MEDIUM | test gap | **Order/risk/safety spine ≈ 0% test** — executor, RiskPolicy.evaluate, monitor, reconciler, mt5_broker testsiz | `tests/unit/` (§7) |
| 16 | 🟢 LOW | state-corruption | **Reconciler bitta snapshot'ga ishonadi** — startup'da disconnect bo'lsa DB orphan (lekin pozitsiyalar baribir boshqariladi — "unmanaged" da'vosi REFUTED) | `reconciler.py:18-24` |
| 17 | 🟢 LOW | state-corruption | **MFE/MAE tracker prune qilinmaydi** — close'da o'chirilmaydi; MT5 ticket reuse'da eski peak MFE noto'g'ri SL move qildirishi mumkin (ehtimoli past) | `live.py:106-107,349` |
| 18 | 🟢 LOW | config-impl-gap | **Magic convention drift** — kod 1150-based (`magic_for_tier=BASE+150+tier`), CLAUDE.md hujjatlangan 1015; `base_magic()` (to'g'ri 1015) o'lik. Self-consistent, detection ishlaydi | `magic.py:7-11` |
| 19 | 🟢 LOW | over-trading | **per_poi_cooldown 30→10** — config 30 min e'tiborsiz, kod 10 min hardcode → POI 3× tezroq qayta otadi (himoyani bo'shashtiradi) | `risk.yaml:4` vs `ict_scalper.py:76` |
| 20 | 🟢 LOW | config-drift | **Friday cutoff dormant + SL config drift** — `enforce_friday_cutoff=false` (faqat weekend flatten); `StopLossConfig` default (3.5/2.0/5.0) ≠ yaml (5.0/5.0/5.0) — yaml g'olib, lekin fragile | `manager.py:42`; `models.py:162` vs `risk.yaml:26` |

### Adversarial verifikatsiya — tuzatilgan da'volar
Auditning halolligi uchun, candidate xavflarning bir nechtasi manbaga qayta o'qilganda **pasaytirildi yoki rad etildi**:
- **Telegram /halt race** → REFUTED/LOW: `evaluate→execute→send_order` zanjiri to'liq **sync** (await nuqtasi yo'q), shuning uchun halt in-flight orderni ilib qola olmaydi. Dastlabki "race" mexanizmi noto'g'ri edi.
- **Adaptive exit / Friday flatten bypass** → LOW: dizayn bo'yicha to'g'ri (faqat riskni kamaytiradi, pozitsiya ocha olmaydi).
- **Reconciler "unmanaged positions"** → LOW: DB orphan bo'ladi, lekin pozitsiyalar `on_tick`'da baribir boshqariladi — "unmanaged" oqibati noto'g'ri edi.

---

# 9. DIAGNOSTIKA — XULOSA

Bug fix qilinmadi. Kod yozilmadi. Refactor qilinmadi. Quyidagilar **faqat diagnostika**:

### Asosiy meta-naqsh
Legacy-trade — **texnik jihatdan boy, lekin xavfsizlik-illuziyali** tizim. Eng xavfli naqsh: **reklama qilingan xavfsizlik mexanizmlari o'lik kod yoki o'lik config.**

```
Operator ko'radi (config/CLAUDE.md):          Live yo'lda HAQIQAT (koddan):
  drawdown circuit breaker 5%          →        ❌ 0 ta consumer
  black-swan halt                      →        ❌ 0 ta consumer
  ML confidence risk down-scaling      →        ❌ hech qachon chaqirilmaydi
  spread filter                        →        ❌ 0 ta chaqiruvchi
  news blackout                        →        ❌ BROKEN (semantik nomuvofiqlik)
  paper mode (--paper)                 →        ❌ REAL order joylaydi
  reconnect / backoff                  →        ❌ o'lik (disconnect = ko'r)
  admin-only kill switch               →        ❌ har allowed chat ishlatadi
  5-tier TP ladder                     →        ❌ yagona order
  ─────────────────────────────────────────────────────────────────
  Haqiqatan ishlaydigan tormoz:        ✅ margin floor 500% + manual kill switch
                                       ✅ max_concurrent=1 + exposure cap (race'da buziladi)
                                       ✅ fixed $5 SL (server-side)
```

### Eng kritik uchta tizim-darajasidagi xulosa
1. **Fault-tolerance yo'q.** MT5 disconnect (hujjatda "normal" deyilgan) → phantom closure (WR buziladi), max_concurrent buziladi, reconnect yo'q. Bu #1, #3, #4 xavflarning ildizi.
2. **Xavfsizlik qatlami illuziya.** anti_loss, ML gates, spread, news — config'da bor, kodda yo'q. Operator soxta xavfsizlik hissida ishlaydi.
3. **Validatsiya yo'q.** Backtest moduli, SimBroker, integration test — hech biri mavjud emas. Strategiya hech qachon ishonchli sinovdan o'tmagan (R-006 bilan to'g'ridan-to'g'ri bog'liq).

### VektoriX uchun ta'sir (diagnostika, tavsiya emas)
Bu audit VektoriX'ning quyidagi qarorlarini **real dalil bilan** tasdiqlaydi:

| VektoriX tamoyili | Legacy isboti |
|-------------------|--------------|
| **DL-006** Capital Preservation First | anti_loss butunlay o'lik, 20% pro-cyclical risk |
| **PP-005** Risk Before Execution | Entry gate ishlaydi (yaxshi), lekin spread/news filtrlari teshik |
| **PP-006 / DL-011** Human Override | Admin gate ishlamaydi, "flatten-now" yo'q, kill switch faqat entry bloklaydi |
| **DL-008** Paper Trading majburiy | `--paper` REAL order joylaydi, backtest moduli yo'q |
| **DL-012 / PP-007** Observability | equity/events yoziladi-yu o'qilmaydi; audit trail to'liq emas |
| **A-006** yagona domen modeli | Legacy God Object (Engine) o'lik, event-bus ulanmagan → "glue" xavfi real |
| **DL-014** Strategy Instance lifecycle | Legacy'da lifecycle state machine yo'q; restart POI'ni re-arm qiladi (duplikatsiya) |

> **Forensic xulosa:** Legacy-trade ishlaydigan rule-based scalper, lekin **production-grade ishonchlilik, fault-tolerance va validatsiya qatlamlari yarim qurilgan yoki o'lik.** VektoriX'ning "capital-preservation-first, paper-mandatory, observability-by-default, fault-tolerant" falsafasi — aynan shu kamchiliklarga muhandislik javobi.

---
*Manba: forensic workflow `w91xp3gr0` (28 agent, 571 tool-use, 481s). Har xavf `legacy-trade/src/scalp/` manba kodiga adversarial qayta-o'qish bilan tasdiqlandi. Read-only — hech qanday fayl o'zgartirilmadi.*
*Oxirgi yangilanish: 2026-06-20*
