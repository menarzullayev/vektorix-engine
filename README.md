# VektoriX

Broker-agnostic trading platform and research workbench: ports and adapters, risk, capital and execution lifecycle, a bar-replay backtest engine with an explicit cost model, pre-registered strategy research with audit trails, and an optional AI news agent.

## Layout
- `vektorix/`: core (risk, capital, execution, strategy lifecycle), adapters, ports, app, monitoring, `backtest` (engine, costs, metrics, strategies, walk-forward, evaluation), `adapters/news` (AI news agent, optional)
- `scripts/`: backtest, parity and trial runners
- `research/`, `docs/`: specifications, pre-registrations, trial registries, audit reports (including rejected hypotheses)
- `legacy-trade/`: earlier standalone gold scalper this platform replaces
- `mql5/`: MetaTrader 5 helper scripts
- `tests/`, `ci/`, `.github/`

## Not included
Market and broker data, third-party robots, vendored third-party material, credentials, server addresses and account numbers. Server names are written as `<SERVER_HOST>`, `<SERVER_USER>`, `<SERVER_IP>`; paths as `<PROJECT_ROOT>`, `<USER_HOME>`; the broker account as `<MT5_ACCOUNT>`. Scripts that read data expect you to supply your own.

## Develop
```
python -m pip install -e ".[dev,nautilus]"
python -m pytest -q
git config core.hooksPath .githooks   # secret scan before every commit
```

## Status
Early development. Not financial advice; no strategy here has been shown to be profitable. Live trading needs explicit owner approval and is not enabled by this repository.

## Licence
All rights reserved. No licence is granted: the code is public to read, not to reuse, copy or redistribute.
