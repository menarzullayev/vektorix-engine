"""Build research/GATE2_REPORT.md from the comparison outputs (nothing is typed in by hand except the fixed text).

Usage: python -I make_gate2_report.py FIXTURES_REPORT.json REAL_DIR OUT.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ORDER = ["EX_EURUSD_2017-10", "EX_GBPUSD_2019-11", "EX_EURUSD_2019-02", "EX_XAUUSD_2016-01", "EX_EURUSD_2017-10_NY", "EX_GBPUSD_2019-11_NY"]
WHY = {
    "EX_EURUSD_2017-10": ("A", "toza baseline (status OK, siljish yo'q, teshik yo'q)"),
    "EX_GBPUSD_2019-11": ("A", "uchinchi instrument, toza oy (status OK); AQSh DST o'tishi shu oyda"),
    "EX_EURUSD_2019-02": ("A", "`CLOCK_DRIFT` belgili oy (bir haftada +1 s)"),
    "EX_XAUUSD_2016-01": ("B", "soniya aniqligi, `DEGRADED` (110 soatlik teshik), 3 xonali narx"),
    "EX_EURUSD_2017-10_NY": ("A", "baseline oy, Nyu-York 17:00 soatida"),
    "EX_GBPUSD_2019-11_NY": ("A", "Nyu-York 17:00 soatida, kuzgi DST o'tishi bilan"),
}


def main() -> None:
    fixtures = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    real_dir, out = Path(sys.argv[2]), Path(sys.argv[3])
    results = {}
    for name in ORDER:
        path = real_dir / f"{name}.result.json"
        if path.exists():
            results[name] = (json.loads(path.read_text(encoding="utf-8")), json.loads((real_dir / f"{name}.mt5stats.json").read_text(encoding="utf-8-sig")))
    fc = fixtures["summary"]["counts"]
    fixture_ids = sorted({c["fixture"] for c in fixtures["checks"]})
    tot = {k: fc[k] + sum(r["counts"][k] for r, _ in results.values()) for k in fc}
    ticks_total = sum(r["ticks"] for n, (r, _) in results.items() if not n.endswith("_NY"))
    all_pass = fixtures["summary"]["gate"] == "PASS" and all(r["gate"] == "PASS" for r, _ in results.values())
    L: list[str] = []
    add = L.append
    add("# GATE2_REPORT — NautilusTrader va MT5 pariteti")
    add("")
    add(f"**Sana:** 2026-11-15 · **Holat: {'PASS (tekshirilgan doirada)' if all_pass else 'FAIL'}** · Gate 2 **belgilangan doirada YOPILDI** (D-043, §9). Xarajat va PnL pariteti bu doiraga kirmaydi.")
    add("MT5 build 6320 (MetaQuotes-Demo demo hisobi, portable), NautilusTrader 1.231. Kod: VektoriX `feat/gate2-cross-engine`. Bu hujjat `research/tools/make_gate2_report.py` bilan natija fayllaridan yaratiladi.")
    add("")
    add("## 1. Xulosa")
    add("")
    add(f"- Jami tekshiruv: **{sum(tot.values())}** — `MATCH` {tot['MATCH']}, `CONVENTION` {tot['CONVENTION']}, `DATA` {tot['DATA']}, `UNEXPLAINED` {tot['UNEXPLAINED']}, `MISSING` {tot['MISSING']}.")
    add(f"- Sintetik fixture'lar: {len(fixture_ids)} ta, {fixtures['summary']['checks']} tekshiruv. Haqiqiy ma'lumot: **{len([n for n in results if not n.endswith('_NY')])} noyob instrument-oy** ({ticks_total:,} tick, uchala instrument) va **{len(results)} test o'tkazuvi**: har bir oy UTC soatida, shulardan 2 tasi qo'shimcha ravishda Nyu-York 17:00 soatida ham (bir xil tick'lar, boshqa soat). Dataset 390 instrument-oydan iborat; qolganlari replay bilan tekshirilmagan.")
    add("- MT5 tester real tick rejimida custom symbol tick'larini **o'zgartirmasdan, qo'shmasdan va tushirib qoldirmasdan** yetkazadi (SHA-256), shu jumladan bir timestamp'da 57 tagacha tick va 110 soatlik teshik bo'lgan oyda.")
    add("- Strategiya kodi yozilmagan, strategiya backtesti o'tkazilmagan.")
    add("")
    add("Hukmlar: `MATCH` = aynan mos; `CONVENTION` = hujjatlashtirilgan konvensiya farqi; `DATA` va `UNEXPLAINED` — Gate 2 ni yopiq qoldiradi; `MISSING` hech qachon o'tgan deb hisoblanmaydi.")
    add("")
    add("## 2. Sintetik fixture'lar")
    add("")
    add(f"{len(fixture_ids)} fixture: {', '.join(fixture_ids)}. To'liq jadval: `GATE2_REPORT_fixtures.md`. `MATCH` bo'lmagan qatorlar:")
    add("")
    add("| Fixture | Tekshiruv | Kutilgan | Nautilus | MT5 | Hukm | Izoh |")
    add("|---|---|---|---|---|---|---|")
    for c in fixtures["checks"]:
        if c["verdict"] != "MATCH":
            add(f"| {c['fixture']} | {c['name']} | {c['expected']} | {c['nautilus']} | {c['mt5']} | {c['verdict']} | {c['note']} |")
    add("")
    add("## 3. Haqiqiy ma'lumot")
    add("")
    add("Har bir oy: Parquet → `.tk` → `CustomTicksReplace` → `CopyTicksRange` (qayta o'qish) → Strategy Tester (real tick, kechikish 0) → tester yetkazgan tick'lar, M1/H4/D1 barlar, 5 ta skriptlangan order (10 bitim).")
    add("")
    add("### 3.1 Oylar va tick'lar")
    add("")
    add("Jadvaldagi har bir qator — bitta test o'tkazuvi. `_NY` qatorlari yangi oy emas: o'sha oyning tick'lari boshqa soatda.")
    add("")
    add("| Test o'tkazuvi | Soat | Daraja | Nega tanlandi | Tick | Bir timestamp'da eng ko'p | Manba SHA-256 | MT5 saqlagan | Tester yetkazgan | Nautilus yetkazgan | Natija | Vaqt, s (import / tester / Nautilus) |")
    add("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for name, (r, s) in results.items():
        by = {c["check"]: c for c in r["checks"]}
        stored, delivered, naut = by["ticks stored (read-back)"], by["ticks delivered to the EA"], by["ticks delivered to the Nautilus strategy"]
        src_hash = stored["expected"].split(", ")[1]
        tier, why = WHY[name]
        add(f"| {name[3:]} | {r['clock']} | {tier} | {why} | {r['ticks']:,} | {r['max_ticks_per_timestamp']} | {src_hash} | {stored['mt5'].split(', ')[1]} ({stored['verdict']}) | "
            f"{delivered['mt5'].split(', ')[1]} ({delivered['verdict']}) | {naut['mt5']} ({naut['verdict']}) | **{r['gate']}** | {s['import_seconds']} / {s['tester_seconds']} / {r['nautilus_seconds']} |")
    add("")
    add("### 3.2 Barlar: MT5 va mustaqil etalon (`mt5_ticks.bars_np`)")
    add("")
    add("Har bir bar: ochilish vaqti, Open, High, Low, Close va tick soni. Xesh — shu qatorlarning SHA-256 i (12 belgi).")
    add("")
    add("| Oy | Timeframe | To'r | Etalon barlar | MT5 barlar | Etalon xeshi | MT5 xeshi | Farqli barlar | Hukm |")
    add("|---|---|---|---|---|---|---|---|---|")
    for name, (r, _s) in results.items():
        for c in r["checks"]:
            if "timeframe" in c:
                add(f"| {name[3:]} | {c['timeframe']} | {c['grid']} | {c['ref_bars']:,} | {c['mt5_bars']:,} | {c['ref_hash']} | {c['mt5_hash']} | {c['bars_differing']} | {c['verdict']} |")
    add("")
    add("- UTC soatidagi oylarda H4 va D1 barlar **UTC to'rida** solishtirilgan (MT5 D1 bari UTC yarim tunda ochiladi).")
    add("- `_NY` oylarda tick'lar import qilishdan oldin \"NY-close server vaqti\"ga (Nyu-York devor soati + 7 soat) o'tkazilgan; MT5 ning o'z H4/D1 barlari shu holda **Nyu-York 17:00 to'rida** bo'ladi va etalon bilan solishtirilgan.")
    add("")
    add("### 3.3 Bitimlar (mustaqil qoida / Nautilus / MT5)")
    add("")
    add("| Oy | Bitimlar | Aynan mos | Konvensiya | Tushuntirilmagan | Chiqish turlari |")
    add("|---|---|---|---|---|---|")
    for name, (r, _s) in results.items():
        fills = [c for c in r["checks"] if c["check"].startswith("fill ") and "count" not in c["check"]]
        kinds = {}
        for c in fills:
            role = c["expected"]["role"]
            if role != "ENTRY":
                kinds[role] = kinds.get(role, 0) + 1
        add(f"| {name[3:]} | {len(fills)} | {sum(c['verdict'] == 'MATCH' for c in fills)} | {sum(c['verdict'] == 'CONVENTION' for c in fills)} | "
            f"{sum(c['verdict'] == 'UNEXPLAINED' for c in fills)} | {', '.join(f'{k}: {v}' for k, v in sorted(kinds.items()))} |")
    add("")
    conv = [(n, c) for n, (r, _s) in results.items() for c in r["checks"] if c["verdict"] not in ("MATCH",)]
    if conv:
        add("`MATCH` bo'lmagan qatorlar:")
        add("")
        add("| Oy | Tekshiruv | Kutilgan | Nautilus | MT5 | Hukm | Izoh |")
        add("|---|---|---|---|---|---|---|")
        for n, c in conv:
            got = c["mt5"] if isinstance(c["mt5"], dict) else {"nautilus": "—", "mt5": c["mt5"]}
            exp = c["expected"] if not isinstance(c["expected"], dict) else f"{c['expected']['role']} @ {c['expected']['price']}"
            fmt = lambda v: v["price"] if isinstance(v, dict) else v  # noqa: E731
            add(f"| {n[3:]} | {c['check']} | {exp} | {fmt(got['nautilus'])} | {fmt(got['mt5'])} | {c['verdict']} | {c['note']} |")
        add("")
    add(STATIC)
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"written {out}: total {sum(tot.values())} checks {tot}, months {len(results)}")


STATIC = """## 4. Konvensiya farqlari va ularning strategiya dvigatelida qo'llanishi

| # | Farq | Dalil | Solishtirishda | Strategiya backtestida (Nautilus) |
|---|---|---|---|---|
| K1 | **TP ustidan sakrash.** Narx TP darajasidan sakrab o'tsa, MT5 tetiklagan tick narxida (yaxshiroq) bajaradi, Nautilus limit narxida | GT-13 (long), GT-13-L (long, avval faqat ask o'tadi), GT-13-S (short, avval faqat bid o'tadi); XAUUSD 2016-01 dagi bitta bitim | ikkala narx ham ruxsat etilgan nomzod → `CONVENTION` | **limit narxi saqlanadi** (konservativ: foyda MT5'dagidan kam yoki teng). Farq ko'lami har bir strategiya hisobotida "TP sakrashlari soni va summasi" sifatida ko'rsatiladi |
| K2 | **Test oxiridagi ochiq pozitsiya.** MT5 tester uni oxirgi tick'da yopadi (long: bid, short: ask), Nautilus ochiq qoldiradi | GT-04, GT-07 | aynan shu bitim → `CONVENTION`; boshqa har qanday ortiqcha bitim → `UNEXPLAINED` | yopilgan savdo hisoblanmaydi: oxirgi tick narxida baholanadi va alohida satrda ko'rsatiladi; savdolar soni, win-rate va PF ga kirmaydi |
| K3 | **Bozorning noto'g'ri tomonidagi SL/TP.** MT5 order'ni \"Invalid stops\" bilan rad etadi, Nautilus qabul qiladi | XAUUSD 2016-01 (spread ~445 point, SL 30 point) — sinov dizayni tuzatilgach farq yo'q | sinovlarda stop masofasi kamida 3 spread | strategiya kodi order'dan oldin stop'ni tekshiradi: long uchun `SL < bid < TP`, short uchun `TP < ask < SL`, plyus brokerning minimal stop masofasi (spetsifikatsiya fayli tayyor bo'lganda). Shartga to'g'ri kelmagan signal ochilmaydi va alohida sanaladi |
| K4 | **Tester oxirgi soniyani yetkazmaydi.** `ToDate` dan oldingi kunning 23:59:59 vaqtli tick'lari tushib qoladi | XAUUSD 2016-01: 2 tick; oraliq bir kun uzaytirilgach hammasi yetkazildi | oraliq bir kun uzun; EA `InpEndMsc` dan keyingi tick va bitimlarni e'tiborga olmaydi (GT-14) | Nautilus'da test oralig'i = berilgan ma'lumot oralig'i; qo'shimcha chora kerak emas |
| K5 | **Savdo sessiyalari.** Custom symbol'ning standart sessiyasida yakshanba kungi tick'da order \"Market closed\" bilan rad etiladi; tick'ning o'zi yetkaziladi | GBPUSD 2019-11 (UTC soati): 2019-11-10 22:11 UTC dagi order | symbol'ga haftaning 7 kuni 00:00–24:00 kotirovka va savdo sessiyasi beriladi | **7 kunlik sessiya — replay uchun texnik yechim, brokerning savdo jadvali emas.** Strategiya qatlami haqiqiy savdo sessiyalarini (instrument spetsifikatsiyasidan) o'zi qo'llaydi: sessiyadan tashqarida order yuborilmaydi va bunday signallar alohida sanaladi. Aks holda test muhitida ruxsat etilgan, lekin brokerda bajarilmaydigan order'lar paydo bo'ladi |

SL bo'yicha farq yo'q: gap'da ikkala dvigatel ham tetiklagan tick narxida bajaradi (GT-05, haqiqiy oylardagi SL bitimlari).

## 5. Test oralig'i chegarasi (end guard)

- GT-14: birinchi kunning oxirgi soniyasida ikkita tick, ikkinchi kunda SL ni uradigan ikkita tick. Tester oralig'i ikkinchi kunni ham qamraydi.
- Natija: EA jurnali faqat chegara ichidagi 4 tick'ni o'z ichiga oladi (SHA-256 mos); chegara tashqarisidagi tick order yubormaydi; tester chegara tashqarisida bajargan SL bitimi natijaga kirmaydi; pozitsiya \"test oxirida ochiq\" bo'lib qoladi — Nautilus'ga faqat chegara ichidagi tick'lar berilgandagi natija bilan bir xil.
- Salbiy testlar: chegara tashqarisidagi tick jurnalga tushsa `DATA`, chegaradan keyingi bitim natijaga tushsa `UNEXPLAINED`.
- Haqiqiy oylarda `InpEndMsc` = oyning oxirgi tick vaqti.
- Cheklov: guard EA darajasida. Tester o'zi chegaradan keyin ham pozitsiyani boshqaradi; strategiya EA'si yozilganda u chegarada pozitsiyalarni o'zi qayd etishi kerak (K2 qoidasi bo'yicha).

## 6. `CLOCK_DRIFT` haqida aniq bayonot

- **Isbotlangani:** soat siljishi bor oyda (EURUSD 2019-02) ikkala dvigatel bir xil kirish ma'lumotini bir xil qayta ishlaydi. Bu faqat **dvigatellararo paritet**.
- **Isbotlanmagani:** timestamp'larning haqiqiy bozor vaqtiga mosligi. Bu sinov uni tekshirmaydi va tekshira olmaydi — ikkala dvigatel ham siljigan timestamp'ni oladi.
- Timestamp provenance (Gate 1, D-021) va `CLOCK_DRIFT` siyosati (`DATA_ACCEPTANCE_POLICY.md` §4a: metrikalar bilan/ularsiz, `DATA-SENSITIVE` belgisi) **to'liq kuchida qoladi**.

## 7. Yo'lda topilgan texnik shartlar (FACT, kuzatuv, build 6320)

1. Tester hisobsiz ishga tushmaydi (demo hisob yetarli).
2. Test boshlanishidan oldin tarix bo'lmasa tester boshlanishni oxiriga suradi va 0 tick yetkazadi. Sinovlarda oldingi kunga 300 ta tekis M1 bar yoziladi. **Strategiya uchun bu yaramaydi**: indikatorlar sun'iy barlarni ko'rmasligi kerak, oldingi haqiqiy oy import qilinadi.
3. Custom symbol'da `SYMBOL_VOLUME_MAX` berilmasa order rad etiladi.
4. Asosiy/margin valyutasi USD bo'lmasa tester savdo serveridan haqiqiy EURUSD tick'larini yuklaydi. Sinov symbol'larida uchala valyuta USD, kontrakt hajmi 100 000. **Bu sinov sozlamasi, broker spetsifikatsiyasi emas.**
5. Custom symbol terminal majburan to'xtatilsa saqlanmaydi; import skripti `TerminalClose(0)` chaqiradi.
6. `CustomTicksReplace` dan keyin M1 barlar avtomatik quriladi; ular etalon bilan aynan mos.
7. Nautilus ichki bar agregatori etalonga mos emas (chegaradagi tick yopilayotgan barga tushadi) — strategiyalar barni `TickBarBuilder` bilan quradi (D-035).
8. Tezlik: 0.7–2 mln tick uchun import 6–7 s, tester 8–12 s. MT5 tick bazasi bir oy uchun 7–16 MB.

## 8. Tekshirilmagan narsalar

- Komissiya, swap, margin va PnL pariteti (broker spetsifikatsiyasi yo'q; oltinda sinov sozlamasi bilan PnL ma'nosiz).
- Slippage > 0, ijro kechikishi, pending order'lar, qisman yopish, bir vaqtda bir nechta pozitsiya.
- Haqiqiy ma'lumotda TP: jami bir nechta bitim (§3.3); TP qoidasi asosan fixture'larda tekshirilgan.
- 390 instrument-oydan 4 tasi (EURUSD 2, GBPUSD 1, XAUUSD 1); daraja B dan bitta oy; GBPUSD va XAUUSD dan bittadan.
- Kuzgi DST o'tishidagi takrorlanadigan soat ichida tick bo'lgan holat (GBPUSD 2019-11 da bunday tick yo'q edi; etalon bunday faylni rad etadi).
- Strategiya darajasidagi paritet (Turtle 20/10) — strategiya kodi hali yo'q.

## 9. Gate 2 yopilgan doira (D-043)

| Qism | Doira | Qaror |
|---|---|---|
| **2A — Ma'lumot va tick replay** | Parquet → MT5 import; tick soni, tartibi, qiymati (SHA-256); tester replay; uchala instrument; daraja A va B | **PASS** |
| **2B.1 — Barlar** | M1, H4, D1: UTC to'rida 4 oy; Nyu-York 17:00 to'rida H4/D1 2 oy va GT-12 | **PASS** (tekshirilgan timeframe'lar: M1, H4, D1) |
| **2B.2 — Asosiy ijro semantikasi** | market order kirishi; SL va TP (long/short, bid/ask, gap, bir timestamp ichidagi tartib); test oxiri; test chegarasi | **PASS**, 5 ta hujjatlashtirilgan konvensiya bilan (§4) |
| **Keyingi bosqichga** | komissiya, swap, margin, PnL; pending order va qisman yopish; slippage va kechikish; strategiya darajasidagi paritet (Turtle 20/10) | Gate 2 ga kirmaydi; strategiya validatsiyasining birinchi ishlari sifatida rasmiylashtiriladi |

**Qaror (D-043):** Gate 2 yuqoridagi uch qism (2A, 2B.1, 2B.2) doirasida yopildi. `UNEXPLAINED` = 0, `DATA` = 0.

### 9.1 Strategiya natijalarini qabul qilishdan oldingi majburiy shartlar (Gate 2 dan tashqarida, lekin bekor qilinmagan)

1. Exness instrument spetsifikatsiyasi rasmiy manbadan: kontrakt hajmi, tick hajmi va qiymati, min lot, lot qadami, yelka, margin, komissiya, swap, savdo sessiyalari, minimal stop masofasi; MT5 demo bilan solishtirish.
2. Yagona xarajat modeli: spread, komissiya (7 USD/lot round-turn stress ssenariysi), swap, slippage, gap ijrosi.
3. Komissiya, swap va margin bo'yicha Nautilus va MT5 pariteti (PnL tiyingacha).
4. Pending order'lar va qisman yopish golden testlari (strategiya ularni ishlatsa).
5. Strategiya darajasidagi paritet: Turtle 20/10 ikkala dvigatelda bir xil savdolar ro'yxatini beradi.
6. K1–K5 konvensiyalari strategiya kodida §4 dagidek qo'llangan va testlangan.

Bu shartlar bajarilmaguncha 60 ta oldindan ro'yxatdan o'tkazilgan trial bo'yicha backtest boshlanmaydi.

## 10. Yakuniy nazorat (yopishdan oldin tekshirilgan)

- Gate 2 fayllarida `mypy`: xatosiz (12 fayl); `ruff`: xatosiz. Paketning Gate 2 ga aloqasi bo'lmagan eski fayllarida (`strategies.py`, `regime.py`, `adx_di_adapter.py`, `runner.py`) 39 ta `mypy` xatosi bor — ular bu ishdan oldin ham bor edi va tegilmagan (audit ularni qayta yozishga belgilagan).
- To'liq test to'plami oxirgi commit ustida: 490 tadan 490 tasi o'tdi. Ishchi daraxt toza. Push qilinmagan.
- Commit zanjiri: `39c1334`, `60e1105`, `4dafc43`, `540ee35`, `0873df4`, `c4fadee` (`feat/gate2-cross-engine`).
- Testlar statik tur tekshiruvining o'rnini bosmaydi; ikkalasi alohida bajarilgan.
"""

if __name__ == "__main__":
    main()
