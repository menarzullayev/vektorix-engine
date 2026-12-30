"""Build CROSS_SOURCE_COMPARISON.md from data/reports/cross_source/*.json.

Usage: python -I make_cross_source_report.py RESULT_DIR OUT.md
"""

from __future__ import annotations

import glob
import json
import sys
from pathlib import Path

HEAD = """# CROSS_SOURCE_COMPARISON — Exness va HistData (Gate 1, D-021)

**Sana:** 2026-11-15 · **Namuna:** 15 instrument-oy (EURUSD, GBPUSD, XAUUSD; 2016-01, 2016-06, 2018-06, 2021-03, 2024-03, 2026-06) · **Vositalar:** `research/tools/histdata_download.py`, `cross_source_compare.py`, `cross_source_daily_offset.py` · **Xom natijalar:** `data/reports/cross_source/*.json`

## 1. Xulosa
- **FACT:** 15 oyning hammasida ikki manbaning mid narxi bir-biriga yaqin: 1 daqiqalik to'rda mutlaq farq medianasi FX'da 0.05–0.15 pip, oltinda 0.15–1.36 birlik (1 birlik = 0.10 USD). 1 daqiqalik daromadlar korrelyatsiyasi 0.961–0.995. 1 soniyalik to'rda vaqt siljishi 0 soniya.
- **FACT:** Exness soati haqiqiy UTC: AQSh NFP chiqishi 4 ta sinov kunida kutilgan daqiqada ko'rinadi (qishda 13:30, yozda 12:30 UTC).
- **FACT:** HistData soati sayt FAQ'ida yozilganidek "DST'siz EST" emas. O'lchov bo'yicha: Yevropa qish vaqtida UTC−5, Yevropa yoz vaqtida UTC−4; o'tish mart oyining oxirgi yakshanbasida (2021-03-28 va 2024-03-31 kunlik o'lchovda ko'rindi).
- **FACT:** Exness'dagi 24 soatdan uzun uchala SOURCE_GAP hodisasi (2016-01, 2016-06, 2021-03) ichida HistData'da yuz minglab tick bor. Demak ular bozor yopilishi emas, **Exness arxividagi bo'shliq**.
- **FACT:** Spread manbalar orasida farq qiladi (turli likvidlik manbalari). Bu xarajat modeliga ta'sir qiladi, narx yo'nalishiga emas.
- **Cheklov:** HistData ham kafolatsiz (o'z FAQ'i) va uning asl manbasi UNKNOWN. Ikki manba mosligi ikkalasi bir xil xatoga ega emasligini ko'rsatadi, "haqiqiy bozor narxi"ni isbotlamaydi. Namuna 390 instrument-oydan 15 tasi (3.8%).

## 2. Narx, spread va vaqt

| Instrument | Oy | Tick Exness / HistData | Umumiy daqiqa | Mid farq med / p99 / max | Daromad korr. | Median spread E / H | Vaqt siljishi |
|---|---|---|---|---|---|---|---|"""

MID = """
Birlik: FX uchun pip = 0.0001; oltin uchun 0.10 USD. Farq faqat ikkala manbada ham tick bo'lgan daqiqalarda, daqiqaning oxirgi kotirovkasi bo'yicha hisoblangan (hech narsa to'ldirilmagan).

Kuzatuvlar:
- Mid farqining ishorali medianasi −0.10 … +0.02: tizimli siljish yo'q.
- Oltin spreadi: 2016 da Exness kengroq (4.45 va 3.50), 2018 dan Exness torroq (1.25–1.82 va 3.4–6.3). FX'da Exness spreadi HistData'dan teng yoki kengroq.
- Maksimal farqlar qisqa lahzalarda uchraydi; sababi tekshirilmagan (UNKNOWN).

## 3. Exness teshiklari HistData'da bormi?

| Instrument | Oy | Exness teshigi (UTC) | Soat | Tur | HistData tick'lari ichida |
|---|---|---|---|---|---|"""

REV = """
Tekshirilgan teshik yozuvlarining hammasida HistData'da tick bor. Bu oylarda Exness `SOURCE_GAP` = arxiv bo'shlig'i degan talqin tasdiqlandi. Qolgan oylardagi teshiklar tekshirilmagan.

## 4. Teskari tekshiruv: HistData bo'shliqlari

| Instrument | Oy | Faqat Exness'da bor daqiqalar | Faqat HistData'da bor daqiqalar | HistData teshigi (>30 daq) ichida Exness tick'i bor holatlar | HistData'da orqaga ketgan timestamp |
|---|---|---|---|---|---|"""

TAIL = """
- Oltinda HistData kunlik ~1 soatlik tanaffusni Exness'dan boshqa vaqtda ko'rsatadi (2016 va 2018 da 11–16 holat): ikki manbaning savdo jadvali bir xil emas.
- 2021-03-28 22:59 UTC da uchala instrumentda HistData ~1 soat kech ochilgan (DST o'tish kuni).
- **HistData XAUUSD 2026-06 nuqsonli:** 06-28 dan boshlab 1,402 ta timestamp 1 soniya orqaga ketadi. Taqqoslash uchun barqaror saralash qo'llandi; asl fayl o'zgartirilmagan.

## 5. D-021 uchun ahamiyati
- Tekshirilgan 15 oyda Exness narxlari mustaqil manbaga mos. `unverified_source` yorlig'ini `cross_checked_sample` ga ko'tarish mumkin (qaror foydalanuvchida). To'liq `source_checked` uchun barcha 390 oy yoki rasmiy provenance kerak.
- HistData **asosiy manba sifatida yaroqsiz**: hujjatlashtirilmagan DST, tartibsiz qatorlar, volume yo'q. Faqat solishtirish uchun.
- Exness arxiv bo'shliqlarini HistData bilan to'ldirish **tavsiya etilmaydi**: spread va jadval farq qiladi, aralash manba backtestni buzadi. `DATA_ACCEPTANCE_POLICY.md` §4 o'zgarmaydi.
- Exness foydalanish shartlari hali o'qilmagan (UNKNOWN).
"""


def main() -> None:
    results = [json.loads(Path(f).read_text(encoding="utf-8")) for f in sorted(glob.glob(sys.argv[1] + "/*.json"))]
    lines = [HEAD]
    for j in results:
        m, s = j["mid_abs_diff_pips"], j["spread_pips"]
        lines.append(
            f"| {j['symbol']} | {j['month']} | {j['rows']['exness']:,} / {j['rows']['histdata']:,} | {j['minutes']['both']:,} "
            f"| {m['median']:.2f} / {m['p99']:.2f} / {m['max']:.1f} | {j['minute_return_correlation']:.3f} "
            f"| {s['exness']['median']:.2f} / {s['histdata']['median']:.2f} | {j['best_lag_seconds']} s |"
        )
    lines.append(MID)
    for j in results:
        for g in j["exness_unexplained_gaps"]:
            lines.append(f"| {j['symbol']} | {j['month']} | {g['start']} → {g['end']} | {g['hours']} | {g['kind']} | {g['histdata_ticks_inside']:,} |")
    lines.append(REV)
    for j in results:
        mn = j["minutes"]
        lines.append(f"| {j['symbol']} | {j['month']} | {mn['exness_only']:,} | {mn['histdata_only']:,} | {j['histdata_holes_with_exness_ticks_count']} | {j['histdata_backward_timestamp_steps']:,} |")
    lines.append(TAIL)
    Path(sys.argv[2]).write_text("\n".join(lines), encoding="utf-8")
    print(f"written {sys.argv[2]} ({len(results)} months)")


if __name__ == "__main__":
    main()
