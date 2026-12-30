# TRIAL_REGISTRY — birinchi to'lqin sinovlari ro'yxati (oldindan ro'yxatdan o'tkazilgan)

**Yaratilgan:** 2026-11-15 · **Holat:** 60 trial, hammasi `REGISTERED` (birortasi ishga tushirilmagan) · **Manba:** `TRIAL_REGISTRY.json` (mashina o'qiydigan asl nusxa) · **Qarorlar:** D-028, D-029

## Qoidalar
1. Append-only: trials and run records are never deleted or edited; corrections are new records that reference the old one.
2. Every backtest run of any trial is recorded (date, data window, cost view, filter view, capital view, code commit, manifest SHA-256, metrics), including failed, aborted and rejected runs.
3. The trial count N used for DSR/PBO is the number of trials in this file at evaluation time, never fewer.
4. Any new parameter value, instrument, timeframe or rule variant is a NEW trial and must be registered before it is run.
5. OOS (2022-01..2024-12) may be opened once per strategy family after parameters are frozen; every opening is a run record with oos_opened=true.
6. Hold-out (2025-01..2026-10) is never used for selection.
7. Cost, capital and filter views are reporting views of one trial, not separate trials.

## Davrlar
| Davr | Oraliq |
|---|---|
| tier | A (2017-04..2026-10) |
| is | 2017-04..2021-12 |
| oos | 2022-01..2024-12 |
| holdout | 2025-01..2026-10 |
| tier_b_stress | 2016-01..2017-03 (separate table, never used for acceptance) |

## Sinovlar
| # | ID | Strategiya | Instrument | Variant | Hash | Holat |
|---|---|---|---|---|---|---|
| 1 | `T-TURTLE-D1-EURUSD` | TURTLE | EURUSD | tf=D1 | `d597cae45339` | REGISTERED |
| 2 | `T-TURTLE-D1-GBPUSD` | TURTLE | GBPUSD | tf=D1 | `2b2d96109033` | REGISTERED |
| 3 | `T-TURTLE-D1-XAUUSD` | TURTLE | XAUUSD | tf=D1 | `96f8d9f4f09b` | REGISTERED |
| 4 | `T-TURTLE-H4-EURUSD` | TURTLE | EURUSD | tf=H4 | `f8552276cb7d` | REGISTERED |
| 5 | `T-TURTLE-H4-GBPUSD` | TURTLE | GBPUSD | tf=H4 | `51c03d4f33aa` | REGISTERED |
| 6 | `T-TURTLE-H4-XAUUSD` | TURTLE | XAUUSD | tf=H4 | `d36ce51a41c4` | REGISTERED |
| 7 | `T-TROIKA-D1X8-TP1-EURUSD` | TROIKA | EURUSD | adr=D1x8, exit=TP1 (1xADR) | `881702a91442` | REGISTERED |
| 8 | `T-TROIKA-D1X8-TP1-GBPUSD` | TROIKA | GBPUSD | adr=D1x8, exit=TP1 (1xADR) | `2e4bdc7e53ce` | REGISTERED |
| 9 | `T-TROIKA-D1X8-TP1-XAUUSD` | TROIKA | XAUUSD | adr=D1x8, exit=TP1 (1xADR) | `fc85ab85d807` | REGISTERED |
| 10 | `T-TROIKA-D1X8-TP3-EURUSD` | TROIKA | EURUSD | adr=D1x8, exit=TP3 (3xADR) | `be2b085e77a9` | REGISTERED |
| 11 | `T-TROIKA-D1X8-TP3-GBPUSD` | TROIKA | GBPUSD | adr=D1x8, exit=TP3 (3xADR) | `99747f6d3dc7` | REGISTERED |
| 12 | `T-TROIKA-D1X8-TP3-XAUUSD` | TROIKA | XAUUSD | adr=D1x8, exit=TP3 (3xADR) | `9197600d0ba5` | REGISTERED |
| 13 | `T-TROIKA-H1X192X2-TP1-EURUSD` | TROIKA | EURUSD | adr=H1x192x24, exit=TP1 (1xADR) | `f6122dd061be` | REGISTERED |
| 14 | `T-TROIKA-H1X192X2-TP1-GBPUSD` | TROIKA | GBPUSD | adr=H1x192x24, exit=TP1 (1xADR) | `2f430badd57b` | REGISTERED |
| 15 | `T-TROIKA-H1X192X2-TP1-XAUUSD` | TROIKA | XAUUSD | adr=H1x192x24, exit=TP1 (1xADR) | `a706a4534804` | REGISTERED |
| 16 | `T-TROIKA-H1X192X2-TP3-EURUSD` | TROIKA | EURUSD | adr=H1x192x24, exit=TP3 (3xADR) | `46434efe2b64` | REGISTERED |
| 17 | `T-TROIKA-H1X192X2-TP3-GBPUSD` | TROIKA | GBPUSD | adr=H1x192x24, exit=TP3 (3xADR) | `705e87b01b3b` | REGISTERED |
| 18 | `T-TROIKA-H1X192X2-TP3-XAUUSD` | TROIKA | XAUUSD | adr=H1x192x24, exit=TP3 (3xADR) | `31cbdfd461b8` | REGISTERED |
| 19 | `T-BREAKOUT_TARGETS-H1-TP1-EURUSD` | BREAKOUT_TARGETS | EURUSD | tf=H1, exit=TP1 (0.5R) | `ddee63e062d2` | REGISTERED |
| 20 | `T-BREAKOUT_TARGETS-H1-TP1-GBPUSD` | BREAKOUT_TARGETS | GBPUSD | tf=H1, exit=TP1 (0.5R) | `ffc5289015de` | REGISTERED |
| 21 | `T-BREAKOUT_TARGETS-H1-TP1-XAUUSD` | BREAKOUT_TARGETS | XAUUSD | tf=H1, exit=TP1 (0.5R) | `4629e1c58e6c` | REGISTERED |
| 22 | `T-BREAKOUT_TARGETS-H1-TP2-EURUSD` | BREAKOUT_TARGETS | EURUSD | tf=H1, exit=TP2 (1.0R) | `e87b2693b590` | REGISTERED |
| 23 | `T-BREAKOUT_TARGETS-H1-TP2-GBPUSD` | BREAKOUT_TARGETS | GBPUSD | tf=H1, exit=TP2 (1.0R) | `a4798127abfa` | REGISTERED |
| 24 | `T-BREAKOUT_TARGETS-H1-TP2-XAUUSD` | BREAKOUT_TARGETS | XAUUSD | tf=H1, exit=TP2 (1.0R) | `21a32b0482ae` | REGISTERED |
| 25 | `T-BREAKOUT_TARGETS-H1-TP3-EURUSD` | BREAKOUT_TARGETS | EURUSD | tf=H1, exit=TP3 (1.5R) | `914b75c426e0` | REGISTERED |
| 26 | `T-BREAKOUT_TARGETS-H1-TP3-GBPUSD` | BREAKOUT_TARGETS | GBPUSD | tf=H1, exit=TP3 (1.5R) | `c928df2b6e86` | REGISTERED |
| 27 | `T-BREAKOUT_TARGETS-H1-TP3-XAUUSD` | BREAKOUT_TARGETS | XAUUSD | tf=H1, exit=TP3 (1.5R) | `04c446468a6e` | REGISTERED |
| 28 | `T-BREAKOUT_TARGETS-M15-TP1-EURUSD` | BREAKOUT_TARGETS | EURUSD | tf=M15, exit=TP1 (0.5R) | `c036addb83e5` | REGISTERED |
| 29 | `T-BREAKOUT_TARGETS-M15-TP1-GBPUSD` | BREAKOUT_TARGETS | GBPUSD | tf=M15, exit=TP1 (0.5R) | `10637c15125e` | REGISTERED |
| 30 | `T-BREAKOUT_TARGETS-M15-TP1-XAUUSD` | BREAKOUT_TARGETS | XAUUSD | tf=M15, exit=TP1 (0.5R) | `5f3effb9c2c5` | REGISTERED |
| 31 | `T-BREAKOUT_TARGETS-M15-TP2-EURUSD` | BREAKOUT_TARGETS | EURUSD | tf=M15, exit=TP2 (1.0R) | `b98d0a90fcff` | REGISTERED |
| 32 | `T-BREAKOUT_TARGETS-M15-TP2-GBPUSD` | BREAKOUT_TARGETS | GBPUSD | tf=M15, exit=TP2 (1.0R) | `028fac726cba` | REGISTERED |
| 33 | `T-BREAKOUT_TARGETS-M15-TP2-XAUUSD` | BREAKOUT_TARGETS | XAUUSD | tf=M15, exit=TP2 (1.0R) | `10552f830437` | REGISTERED |
| 34 | `T-BREAKOUT_TARGETS-M15-TP3-EURUSD` | BREAKOUT_TARGETS | EURUSD | tf=M15, exit=TP3 (1.5R) | `41be9fd4bf5b` | REGISTERED |
| 35 | `T-BREAKOUT_TARGETS-M15-TP3-GBPUSD` | BREAKOUT_TARGETS | GBPUSD | tf=M15, exit=TP3 (1.5R) | `907da17aa03f` | REGISTERED |
| 36 | `T-BREAKOUT_TARGETS-M15-TP3-XAUUSD` | BREAKOUT_TARGETS | XAUUSD | tf=M15, exit=TP3 (1.5R) | `cc4d8f1e836f` | REGISTERED |
| 37 | `T-NR-H1-20-HARD-EURUSD` | NR | EURUSD | tf=H1, pending_expiry_bars=20, sl=hard intrabar at box edge | `aa45734c00bd` | REGISTERED |
| 38 | `T-NR-H1-20-HARD-GBPUSD` | NR | GBPUSD | tf=H1, pending_expiry_bars=20, sl=hard intrabar at box edge | `0db8bcce4070` | REGISTERED |
| 39 | `T-NR-H1-20-HARD-XAUUSD` | NR | XAUUSD | tf=H1, pending_expiry_bars=20, sl=hard intrabar at box edge | `10aff2e38cf0` | REGISTERED |
| 40 | `T-NR-H1-20-CLOSEBAS-EURUSD` | NR | EURUSD | tf=H1, pending_expiry_bars=20, sl=close-based + emergency SL | `3dfd80fa3ee7` | REGISTERED |
| 41 | `T-NR-H1-20-CLOSEBAS-GBPUSD` | NR | GBPUSD | tf=H1, pending_expiry_bars=20, sl=close-based + emergency SL | `95df2cf6e1da` | REGISTERED |
| 42 | `T-NR-H1-20-CLOSEBAS-XAUUSD` | NR | XAUUSD | tf=H1, pending_expiry_bars=20, sl=close-based + emergency SL | `b6f2b9059305` | REGISTERED |
| 43 | `T-NR-H1-INF-HARD-EURUSD` | NR | EURUSD | tf=H1, pending_expiry_bars=cheksiz, sl=hard intrabar at box edge | `567eb5c8611a` | REGISTERED |
| 44 | `T-NR-H1-INF-HARD-GBPUSD` | NR | GBPUSD | tf=H1, pending_expiry_bars=cheksiz, sl=hard intrabar at box edge | `8907321280ff` | REGISTERED |
| 45 | `T-NR-H1-INF-HARD-XAUUSD` | NR | XAUUSD | tf=H1, pending_expiry_bars=cheksiz, sl=hard intrabar at box edge | `318f648b0a87` | REGISTERED |
| 46 | `T-NR-H1-INF-CLOSEBAS-EURUSD` | NR | EURUSD | tf=H1, pending_expiry_bars=cheksiz, sl=close-based + emergency SL | `5519656e5ca6` | REGISTERED |
| 47 | `T-NR-H1-INF-CLOSEBAS-GBPUSD` | NR | GBPUSD | tf=H1, pending_expiry_bars=cheksiz, sl=close-based + emergency SL | `1c20f98dcfc4` | REGISTERED |
| 48 | `T-NR-H1-INF-CLOSEBAS-XAUUSD` | NR | XAUUSD | tf=H1, pending_expiry_bars=cheksiz, sl=close-based + emergency SL | `b9f382c037d7` | REGISTERED |
| 49 | `T-NR-M15-20-HARD-EURUSD` | NR | EURUSD | tf=M15, pending_expiry_bars=20, sl=hard intrabar at box edge | `5331ee879dc6` | REGISTERED |
| 50 | `T-NR-M15-20-HARD-GBPUSD` | NR | GBPUSD | tf=M15, pending_expiry_bars=20, sl=hard intrabar at box edge | `4221b98a571d` | REGISTERED |
| 51 | `T-NR-M15-20-HARD-XAUUSD` | NR | XAUUSD | tf=M15, pending_expiry_bars=20, sl=hard intrabar at box edge | `481476760cde` | REGISTERED |
| 52 | `T-NR-M15-20-CLOSEBAS-EURUSD` | NR | EURUSD | tf=M15, pending_expiry_bars=20, sl=close-based + emergency SL | `3857eff78e63` | REGISTERED |
| 53 | `T-NR-M15-20-CLOSEBAS-GBPUSD` | NR | GBPUSD | tf=M15, pending_expiry_bars=20, sl=close-based + emergency SL | `ef40133d9a1c` | REGISTERED |
| 54 | `T-NR-M15-20-CLOSEBAS-XAUUSD` | NR | XAUUSD | tf=M15, pending_expiry_bars=20, sl=close-based + emergency SL | `0563b544cc86` | REGISTERED |
| 55 | `T-NR-M15-INF-HARD-EURUSD` | NR | EURUSD | tf=M15, pending_expiry_bars=cheksiz, sl=hard intrabar at box edge | `dbc18811617b` | REGISTERED |
| 56 | `T-NR-M15-INF-HARD-GBPUSD` | NR | GBPUSD | tf=M15, pending_expiry_bars=cheksiz, sl=hard intrabar at box edge | `5ef7acef015c` | REGISTERED |
| 57 | `T-NR-M15-INF-HARD-XAUUSD` | NR | XAUUSD | tf=M15, pending_expiry_bars=cheksiz, sl=hard intrabar at box edge | `ccc4197a83a2` | REGISTERED |
| 58 | `T-NR-M15-INF-CLOSEBAS-EURUSD` | NR | EURUSD | tf=M15, pending_expiry_bars=cheksiz, sl=close-based + emergency SL | `843012bf8024` | REGISTERED |
| 59 | `T-NR-M15-INF-CLOSEBAS-GBPUSD` | NR | GBPUSD | tf=M15, pending_expiry_bars=cheksiz, sl=close-based + emergency SL | `c013671b2b0e` | REGISTERED |
| 60 | `T-NR-M15-INF-CLOSEBAS-XAUUSD` | NR | XAUUSD | tf=M15, pending_expiry_bars=cheksiz, sl=close-based + emergency SL | `361b1938cff5` | REGISTERED |

## Hisobot ko'rinishlari (trial emas)
Har bir trial quyidagi ko'rinishlarda hisobot qilinadi: xarajat {asosiy, stress} × kapital {10 000, 1 000 USD} × filtr {P0…P3} × `DEGRADED` oylar {bilan, ularsiz}. Qabul qarori: 10 000 USD, stress xarajat, daraja A.
