# VektoriX (public core)

Broker-agnostic trading platform core: ports and adapters, risk, capital and execution lifecycle, and a bar-replay backtest engine with an explicit cost model (commission, spread, slippage, swap).

This repository contains **no strategies, research results, market data or credentials**. Those live in a separate private repository that depends on this one at a pinned commit.

## Layout
- `vektorix/core`: domain (risk, capital, execution, strategy lifecycle)
- `vektorix/backtest`: replay engine, costs, metrics, gap stress, evaluation
- `vektorix/adapters`, `vektorix/ports`: broker and storage boundaries
- `docs`: architecture and specifications
- `tests`, `ci`: test suite and checks

## Develop
```
python -m pip install -e ".[dev,nautilus]"
python -m pytest -q
git config core.hooksPath .githooks   # secret scan before every commit
```

## Status
Early development. Not financial advice; nothing here is a trading recommendation. Live trading requires explicit owner approval and is not enabled by this repository.

## Licence
All rights reserved. No licence is granted: the code is public to read, not to reuse, copy or redistribute.
