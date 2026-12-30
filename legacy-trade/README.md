# Scalp — XAUUSD ICT High-Precision Trading Bot

Avtomatlashgan Gold (XAUUSD) savdo tizimi. ICT/SMC pattern detection + Telegram bot interface + adaptive risk.

**Trade spec (Variant B)**: SL $5, 5-tier TP ladder ($5/$10/$15/$20/$25), 10-20% adaptive risk per trade, 1 concurrent position, kunlik trade limit yo'q.

---

## Tezkor o'rnatish (5 daqiqa)

### 1. Python 3.11 o'rnatish

https://www.python.org/downloads/release/python-3119/ — `python-3.11.9-amd64.exe`

O'rnatishda **"Add Python to PATH"** chekboksini belgilang.

Tekshiruv:
```cmd
python --version
```
`Python 3.11.9` chiqishi kerak.

### 2. MetaTrader 5 terminal

- Exness demo: https://my.exness.com/ → Trading → Open Demo Account → MT5
- yoki XM demo: https://my.xm.com/ → Open Demo
- MT5 terminal'ni install qiling va demo account'ga login qiling
- **Login**, **Password**, **Server** (e.g. `Exness-MT5Trial`) ma'lumotlarini saqlang
- Terminal yo'lini ham eslab qoling (odatda `C:\Program Files\MetaTrader 5\terminal64.exe`)

### 3. Telegram bot yaratish

a) `@BotFather` bilan suhbat oching → `/newbot` → bot nomini bering → **Bot token** keladi (e.g. `7234567890:AAExxxxxxx`)

b) Telegram'da private channel yarating → bot'ni admin sifatida qo'shing

c) Channel ID olish: `@username_to_id_bot` botiga channel'ni forward qiling, **Channel ID** keladi (e.g. `-100XXXXXXXXXX`)

d) Sizning chat ID'ingiz: `@userinfobot` bilan suhbat oching, ID keladi (e.g. `123456789`)

### 4. Scalp install

CMD yoki PowerShell'ni administrator sifatida oching, `D:\scalp` papkasiga o'ting:

```cmd
cd D:\scalp
install.bat
```

Bu hammasini install qiladi (MetaTrader5, telegram, pydantic, loguru, va boshqalar). 3-5 daqiqa vaqt oladi.

### 5. .env to'ldirish

```cmd
copy .env.example .env
notepad .env
```

Quyidagi qatorlarni to'ldiring:

```
MT5_LOGIN=<MT5_ACCOUNT>
MT5_PASSWORD=sizning_parolingiz
MT5_SERVER=Exness-MT5Trial
MT5_PATH=C:\Program Files\MetaTrader 5\terminal64.exe

TELEGRAM_BOT_TOKEN=7234567890:AAExxxxxxx
TELEGRAM_CHANNEL_ID=-100XXXXXXXXXX
TELEGRAM_ALLOWED_CHAT_IDS=123456789
```

Saqlang va yoping.

### 6. MT5 terminal'ni oching va demo'ga login qiling

Bot ishlashi uchun MT5 terminal ochiq turishi kerak.

### 7. Bot'ni ishga tushiring

```cmd
run.bat
```

Yoki to'g'ridan-to'g'ri:

```cmd
python -m scalp connect --broker exness_demo
```

Bot ishga tushadi va Telegram channel'ga "🟢 Scalp bot online" xabari keladi.

---

## Telegram komandalar

Bot'ga DM yuboring (channel emas, bot'ning private chat'i):

- `/help` — komandalar ro'yxati
- `/status` — bot holati (connected, kill switch, balance, equity)
- `/today` — bugungi P&L summary (trade journal Phase 3'da to'liq)
- `/equity` — joriy account state
- `/positions` — ochiq positionlar
- `/last 10` — oxirgi 10 trade
- `/stats month` — oylik statistika
- `/halt` — yangi entry'larni to'xtatish (admin)
- `/resume` — qayta boshlash (admin)
- `/ml` — ML model status (Phase 4'da to'ldiriladi)

---

## Tizim qanday ishlaydi

```
Har M15 bar yopilganda:
  ↓
1. 7-TF cascade: W1, D1, H4, H1 bias check
  ↓
2. M15 da Order Block + FVG topish
  ↓
3. Liquidity sweep (BSL/SSL) check
  ↓
4. Killzone aktiv'mi (London/NY)
  ↓
5. ADR < 80% ishlatilgan'mi
  ↓
6. Confluence score >= Silver tier (19+/28)
  ↓
7. Risk policy: spread, news, session, margin OK
  ↓
8. Adaptive risk: rolling WR -> risk %
  ↓
9. Lot size = (equity × risk%) / SL_points × $1
  ↓
10. 5 ta market order (har 20% lot, har xil TP)
  ↓
11. Telegram'ga signal_opened alert (full confluence breakdown)
  ↓
Har 5 sekundda:
  - Open position'larni manage qilish (SL ladder, time exit, Friday flatten)
  - Closed position'larni detect → trade_record DB → adaptive risk update
  - Telegram'ga position_closed alert
```

---

## Loyiha tuzilishi

```
D:\scalp\
├── config\          # YAML configs (strategy, risk, symbols, telegram, ml, ...)
├── src\scalp\
│   ├── core\        # Engine, clock, scheduler, events
│   ├── config\      # Pydantic loaders
│   ├── data\        # MT5 source, 7-TF store, parquet cache, integrity
│   ├── brokers\     # Broker ABC, MT5Broker, SymbolResolver, reconnect
│   ├── strategy\    # ICT detectors, confluence, signal generator
│   │   └── ict\     # structure, OB, FVG, liquidity, killzones, ADR, premium/discount
│   ├── risk\        # adaptive_risk, sizer, policy, filters
│   ├── execution\   # executor, manager (5-tier ladder), monitor, magic
│   ├── state\       # SQLite repository, reconciler
│   ├── monitoring\  # logger, telegram (bot, channel, commands)
│   └── modes\       # live.py orchestrator
├── data\            # state.sqlite, risk_state.json, kill_switch.flag (runtime)
├── logs\            # rotating loguru sinks
├── tests\           # 68 unit tests
├── requirements.txt
├── install.bat
└── run.bat
```

---

## Diqqat — risk haqida

Bu tizim **10-20% risk per trade** ishlatadi. Bu juda agressiv:
- 50% WR bilan = matematik ruin
- 70% WR bilan = tushunarli
- 80%+ WR bilan = mukammal

**Avval Exness demo'da 100+ trade tekshirib chiqing**. WR < 60% bo'lsa, live'ga chiqmang yoki risk%'ni kamaytiring (`config/risk.yaml`'da `adaptive_risk_table.tiers`'ni o'zgartiring).

Adaptive risk system rolling 20-trade WR asosida avtomatik adjust qiladi:
- WR ≥ 80%: 20% risk
- WR 70-80%: 15% risk
- WR 60-70%: 10% risk
- WR 50-60%: 5% risk
- WR 40-50%: 2% risk
- WR < 40%: 0.5% risk (system review needed)

---

## ML layer (Phase 4 — kelajakda)

V1 da **rule-based ICT** ishlaydi (ML siz). ML komponentlar Phase 4'da train qilinadi:

- Setup classifier (XGBoost) — `P(win|features)` aniq aniqlik
- Direction forecaster (LightGBM/TFT) — keyingi 4 soat yo'nalish
- Conformal Prediction — uncertainty quantification
- OOD Detection — yangi market regime'da NO TRADE
- Ollama Qwen 2.5 14B — yangiliklar tahlili (FOMC, NFP)
- HMM regime, GARCH vol — smart filterlar

ML uchun **backtest data va validation** kerak — bu mavjud rule-based tizim 50-100 trade ko'rgandan keyin train qilamiz.

ML setup uchun:
```cmd
pip install xgboost lightgbm catboost hmmlearn arch pyod mapie scipy
ollama pull qwen2.5:14b
```

---

## Loglar va diagnostika

- **App logs**: `logs/app/scalp_YYYY-MM-DD.log` — INFO+ events, 30 kun retention
- **Trade logs**: `logs/trades/trades_YYYY-MM-DD.jsonl` — har order JSON formatda
- **Signal logs**: `logs/signals/signals_YYYY-MM-DD.jsonl` — har signal (rejected ham)
- **Error logs**: `logs/errors/errors_YYYY-MM-DD.log` — ERROR+ only, 90 kun

SQLite database: `data/state.sqlite` — har trade record + signals + equity history. SQLite browser ([https://sqlitebrowser.org/](https://sqlitebrowser.org/)) bilan ochib ko'rsa bo'ladi.

Risk state: `data/risk_state.json` — rolling 20-trade outcomes + total stats.

---

## Bot'ni to'xtatish

- **Vaqtinchalik** (yangi entry'larni to'xtatadi, open position'lar o'z SL/TP'da ishlaydi): Telegram'da `/halt`
- **Qayta boshlash**: `/resume`
- **To'liq stop**: terminal'da `Ctrl+C`

Bot 24/7 ishlashi uchun NSSM (Non-Sucking Service Manager) bilan Windows service qilish mumkin (Phase 5).

---

## Testing

```cmd
pip install pytest
set PYTHONPATH=D:\scalp\src
pytest tests/unit -v
```

68 ta unit test bor — clock, scheduler, config, store, integrity, symbol_resolver, secrets, ICT structure, ICT FVG, risk layer, state repository.

---

## Yo'l xaritasi

- ✅ **Phase 1** (tayyor): Foundation, 7-TF data, Telegram, MT5 connect
- ✅ **Phase 2** (tayyor): ICT detectorlar (BOS, OB, FVG, Liquidity, Killzones, ADR, PD/OTE)
- ✅ **Phase 3** (tayyor): Risk policy, adaptive risk, 5-tier execution, position manager, SQLite state
- ⬜ **Phase 4** (keyingi): Backtest framework, ML training (XGBoost stacking, Conformal, OOD)
- ⬜ **Phase 5** (kelajak): Forward demo validation, drift detection, Streamlit dashboard
- ⬜ **Phase 6** (kelajak): Live VPS deployment, full ML inference in live

---

## License

Proprietary. menarzullayev.

To'liq strategiya rejasi: `<USER_HOME>\.claude\plans\trading-uchun-avtomatik-savdo-iterative-micali.md`
