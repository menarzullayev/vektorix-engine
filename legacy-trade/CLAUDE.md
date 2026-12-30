# CLAUDE.md — Agent guidance for Scalp project

Bu fayl Claude Code agent uchun loyihaning context'ini beradi. User'lar uchun docs emas — `README.md`'ga qarang.

## Loyiha haqida

XAUUSD AI-Augmented ICT High-Precision Trading System. Python 3.11.9, Windows 11, MT5 (Exness/XM), Telegram bot.

To'liq reja: `<USER_HOME>\.claude\plans\trading-uchun-avtomatik-savdo-iterative-micali.md`

## Asosiy prinsiplar

### Single choke points
- Hamma order → `src/scalp/risk/policy.py` (`evaluate(signal) -> Decision`)
- Hamma MT5 chaqiruvi → `src/scalp/brokers/mt5_broker.py`
- Hamma vaqt konversiyasi → `src/scalp/core/clock.py`
- Hamma symbol lookup → `src/scalp/brokers/symbols.py` (`SymbolResolver`)
- Hamma ML inference → `src/scalp/ml/inference/predictor.py`
- Hamma Telegram alert → `src/scalp/monitoring/telegram/channel.py`

### Backtest = Live code
SimBroker va MT5Broker bir xil engine'da ishlaydi. **"Backtest version"** hech qachon yo'q. Strategy, RiskPolicy, Engine — bir xil obyektlar.

### Broker = source of truth
Reconciliation'da MT5 g'olib. Lokal state — journal, autoritet emas.

### Server-side stops mandatory
SL/TP doim broker tomonida. Client-side trailing'ga hech qachon ishonmaymiz.

### Adaptive smart risk
Rolling 20-trade WR → risk%. Manual ramp-up gates yo'q. Hech qanday daily/consecutive limit yo'q (faqat margin call + manual kill switch).

## Koddagi qoidalar

### Comments
Default: NO comments. Identifier name'lar o'zi tushuntiradi. Komment faqat *why* (non-obvious constraint, workaround) uchun. Ko'p qatorli docstrings yo'q — bir qator yetadi.

### Type hints
`mypy --strict` on `strategy/`, `risk/`, `ml/`. Boshqa joylarda relaxed OK.

### Tests
- Unit tests: synthetic fixtures, golden files
- `tests/integration/` faqat `@pytest.mark.live` bilan (MT5 demo kerak)
- Phase 1 exit: clock, symbol_resolver, config_loader unit-tested

### Async vs Sync
Engine sync polling loop (MT5 blocking). Telegram bot async (separate task). Aralashtirmang.

### Numpy hot path
Strategy detectorlar `np.ndarray` slices ishlatadi (pandas DataFrame emas hot path'da). Pandas faqat analytics/backtest output uchun.

### Float precision
Prices `float` numpy'da. Order send oldidan `decimals.py` orqali round qilamiz. `Decimal` ishlatmaymiz — sekin.

## Frequent operations

### MT5 connection test
```powershell
python -m scalp connect --broker exness_demo
```

### Run paper mode
```powershell
python -m scalp paper --broker exness_demo
```

### Backtest
```powershell
python -m scalp.backtest --period 2024-01-01:2024-12-31 --symbol XAUUSD
```

### Train ML models
```powershell
python -m scalp.scripts.train_models --models all
```

### Tests
```powershell
uv run pytest -m "not live"  # offline
uv run pytest -m "live"       # with MT5
```

## Pitfalls

### Timezone
MT5 server time != UTC. Konversiya **faqat** `mt5_source.py`'da boundary'da. Internal hammasi UTC.

### Symbol naming
Exness: `XAUUSDm`. XM: `GOLD`. Hech qachon hard-code qilmang — `SymbolResolver` orqali.

### MT5 reconnect
Disconnect'lar normal. Heartbeat har 5s, exponential backoff (1, 2, 5, 15, 60s).

### Magic number convention
`MAGIC = STRATEGY_ID * 1000 + TIMEFRAME_CODE`
- `ict_scalper = 1`
- Timeframes: M1=1, M5=5, M15=15, M30=30, H1=60, H4=240, D1=1440
- E.g., M15 ICT scalper → `1015`

### Telegram throttling
Max 1 message/sec (Telegram API limit). Low-priority batch qilinadi.

### Ollama
Local LLM at `http://localhost:11434`. Timeout 30s. Down bo'lsa → news sentiment skipped, signal -2 confluence.

### State persistence
- `data/state.sqlite` — positions, trades, signals, equity
- `data/setup_history.sqlite` — ML training data + setup grading
- `data/risk_state.json` — current rolling WR + adaptive risk %
- `data/kill_switch.flag` — manual halt

## Phase 1 acceptance criteria

`python -m scalp connect --broker exness_demo` 24 soat uzliksiz ishlaydi, hamma 7 TF bar streaming clean, Telegram'da har soat heartbeat.

## Out of scope (V2+)

- Reinforcement Learning (PPO/SAC)
- Multi-broker concurrent execution
- Tick-level backtest
- COT report integration
- Multi-asset (XAGUSD silver)
- Cloud optimizer (AWS spot)
- Diffusion models for time series
