# BT-3 Failure Matrix

## Scope

Failure modes introduced or newly observable in BT-3 (real data + performance metrics).
BT-1 and BT-2 failure modes are documented separately.

---

## F1 — fetch_multi_tf returns 0 bars for some TFs

**Severity**: LOW  
**Trigger**: MT5 terminal has incomplete symbol history for a given timeframe.  
**Behaviour**: `fetch_multi_tf` skips TFs with 0 bars (logs nothing). `ICTScalperAdapter`
receives a dict missing that TF; multi-TF confluence requiring the missing TF evaluates
as False — signal count reduced, not crashed.  
**Detection**: Print per-TF bar counts in `scripts/bt3_replay.py` before running.  
**Mitigation**: Download full history in MT5 terminal (Right-click → Download) before replay.

---

## F2 — H1 driver TF missing

**Severity**: CRITICAL  
**Trigger**: MT5 returns 0 H1 bars (symbol name mismatch, history not downloaded).  
**Behaviour**: `scripts/bt3_replay.py` exits with `ERROR: H1 bars required as driver timeframe.`
BacktestRunner is never called.  
**Detection**: Explicit guard in `main()` after `fetch_multi_tf`.  
**Mitigation**: Verify symbol name and download H1 history before replay.

---

## F3 — profit_factor = Inf (no losing trades)

**Severity**: INFORMATIONAL  
**Trigger**: ICTScalperAdapter emits only winning signals on this dataset.  
**Behaviour**: `profit_factor` returns `Decimal("Inf")`. `summary()` prints `Inf`.
`scripts/bt3_replay.py` handles gracefully.  
**Detection**: Expected mathematical result, not a defect.  
**Mitigation**: Report alongside trade_count to distinguish "truly infinite edge" from
"only 1 trade taken" — N=1 Inf PF is not statistically meaningful.

---

## F4 — profit_factor = 0 (no trades at all)

**Severity**: INFORMATIONAL  
**Trigger**: ICT warmup period exceeds data window, OR all signals HALTED/REJECTED.  
**Behaviour**: `profit_factor == Decimal(0)`, `trade_count == 0`. All metrics return
neutral values (equity_curve=[], yearly_returns={}).  
**Detection**: `result.trade_count == 0` check in scripts/reporting layer.  
**Mitigation**: Extend date window (2020–2025 gives 1300+ H1 bars) or reduce drawdown_limit
if circuit is tripping too early.

---

## F5 — yearly_returns sum drift (floating-point accumulation)

**Severity**: LOW  
**Trigger**: Would occur if using float arithmetic across many trades.  
**Behaviour**: Not applicable — all P&L arithmetic uses `Decimal`. Sum of yearly P&L ==
`total_raw_pnl` exactly (no rounding).  
**Detection**: `test_yearly_returns_multi_year` verifies sum equality with `==`.  
**Mitigation**: `Decimal` arithmetic throughout (BT-1-01 contract).

---

## F6 — equity_curve timestamp ordering

**Severity**: LOW  
**Trigger**: Hypothetical out-of-order signal processing.  
**Behaviour**: `equity_curve()` returns timestamps in the order trades were appended
to `self._trades` (bar-by-bar sequential). Bar replay is strictly monotonic, so timestamps
are always ascending.  
**Detection**: `test_equity_curve_timestamps_ascending` asserts `t1 <= t2` for all pairs.  
**Mitigation**: `BarReplayEngine` sorts bars by timestamp before replay.

---

## F7 — max_drawdown_pct exceeds drawdown_limit

**Severity**: INFORMATIONAL  
**Trigger**: ICT strategy suffers a deep losing streak before the ADR-006 circuit fires.  
**Behaviour**: `max_drawdown_pct` reports the actual experienced drawdown. If larger than
`drawdown_limit`, it indicates the circuit fired but not before a larger intra-sequence
drawdown accumulated (circuit fires at signal submission, not at every tick).  
**Detection**: Compare `max_drawdown_pct` to `risk_halts` in summary.  
**Mitigation**: BT-4 scope — tick-level stop-loss evaluation (S2 simplification removal).

---

## F8 — contract_size = 1 (default) for XAUUSD

**Severity**: HIGH  
**Trigger**: Caller forgets `--contract-size 100` in `scripts/bt3_replay.py`.  
**Behaviour**: P&L is 100x smaller than reality. $10 XAUUSD move on 0.01 lot shows as
$0.001 instead of $0.10. Strategy appears to earn/lose almost nothing.  
**Detection**: Summary prints `contract_size` param in the header block.  
**Mitigation**: `scripts/bt3_replay.py` defaults to `--contract-size 100`. BacktestRunner
default is `Decimal("1")` to remain symbol-agnostic (non-XAUUSD callers need no override).
