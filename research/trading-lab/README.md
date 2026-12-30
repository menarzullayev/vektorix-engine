# Binance ↔ Polymarket kechikish laboratoriyasi (1-bosqich)

Bu — **o'lchash va paper-trading** vositasi. Real pul tikmaydi. Maqsadi: viral
"latency-arbitrage" g'oyasida **haqiqiy edge bor-yo'qligini o'z ko'zingiz bilan**,
xavfsiz ko'rish.

U nima qiladi:

1. Binance BTC spot narxini (`bookTicker`) real vaqtda o'qiydi.
2. Polymarket'ning hozirgi "BTC up/down" bozoridagi YES tokeni order book'ini o'qiydi.
3. Ikkalasini bitta CSV'ga **yonma-yon** yozadi.
4. Binance narxi siljiganda Polymarket qancha vaqtdan keyin **qayta narxlanishini**
   (repricing latency) o'lchaydi.
5. Shu "eskirgan kotirovka" oynasida nazariy savdo qilinsa, komissiyadan keyin
   foyda bo'larmidi — **qog'ozda** hisoblaydi.

## O'rnatish

```bash
cd ~/Projects/trading-lab
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Ishga tushirish

```bash
# Avval bozor topilishini tekshiring:
python market_finder.py

# Asosiy o'lchagich (5 daqiqalik bozor, 3 bps impuls chegarasi):
python latency_lab.py --interval 5m --threshold-bps 3 --fee-bps 100
```

`Ctrl+C` bosilsa — jamlangan natija (kechikish median/p25/p75, paper-trade PnL,
yutuq darajasi) chiqadi va to'liq log `feed_log.csv` ga yoziladi.

## Parametrlar

| Flag              | Ma'nosi                                                                  |
| ----------------- | ------------------------------------------------------------------------ |
| `--interval`      | Bozor turi: `5m`, `15m`, `1h`                                            |
| `--threshold-bps` | Binance impuls chegarasi (bps). Kichikroq = ko'proq hodisa               |
| `--fee-bps`       | Paper-trade komissiyasi (bps). Polymarket dinamik fee ~50/50'da ~300 bps |
| `--csv`           | Log fayl nomi                                                            |
| `--hz`            | Logga yozish chastotasi                                                  |

## Natijani qanday o'qish kerak

- **median kechikish katta (masalan >150ms)** va sizning ping'ingiz kichik bo'lsa —
  nazariy oyna bor. **Lekin** buni siz emas, professional botlar ham ko'radi.
- **paper PnL musbat** bo'lsa ham — bu spread, slippage va REAL execution
  kechikishini hisobga olmagan **ideal** son. Haqiqiy natija doim yomonroq.
- **paper PnL manfiy / yutuq < 50%** — bu edge yopilganini ko'rsatadi (Polymarket
  aynan buni o'ldirish uchun dinamik fee joriy qildi).

## Muhim ogohlantirishlar

- Bu **diagnostika**, strategiya emas. Foyda kafolati yo'q (aksincha — ehtimoli kam).
- Hech qachon yo'qotishga tayyor bo'lmagan pulni tikmang.
- Polymarket AQSh'da cheklangan; foydalanish o'z yurisdiksiyangiz qonunlariga bog'liq.
- Binance ba'zi mintaqalarda bloklansa, kodda muqobil endpoint izohi bor
  (`data-stream.binance.vision`).

## Keyingi bosqichlar (agar edge ko'rinsa)

1. Ko'p kun davomida log yig'ib, kechikish va PnL taqsimotini tahlil qilish (pandas).
2. Spread/slippage'ni realroq modellashtirish (faqat mid emas, real ask hajmi).
3. Faqat shundan keyin — kichik real summa bilan, qattiq zarar limiti bilan sinash.

## Research workspace mirror

`docs/`, `research/`, `mt5/` and `reports/` are a mirror of the trading research workspace
(decisions log, validation plan, strategy specifications, broker and data provenance reports, tools).
They are written by `research/tools/sync_to_trading_lab.py`; edit the workspace, not the mirror.

Only text and small JSON files are stored. Raw exports, tick data, archives and third-party files stay
on the workstation and are listed with size and SHA-256 in `WORKSPACE_MANIFEST.json`.
