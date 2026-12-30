"""
market_finder.py
-----------------
Polymarket'ning HOZIRGI ochiq "BTC up/down" qisqa muddatli bozorini topadi va
uning YES/NO token ID'larini (clobTokenIds) qaytaradi.

Polymarket bu bozorlarni `btc-updown-5m-<unix>` ko'rinishdagi slug bilan nomlaydi,
bu yerda <unix> — oyna boshlanish vaqti (300 yoki 900 ga bo'linadi).
Slug start/end vaqtiga bog'liqligi har doim aniq bo'lmagani uchun bir nechta
nomzod vaqtni sinab ko'ramiz va `closed=false` bo'lganini olamiz.

Hech qanday autentifikatsiya talab qilinmaydi — bu faqat o'qish (read-only).
"""

import json
import time
from dataclasses import dataclass

import aiohttp

GAMMA = "https://gamma-api.polymarket.com"

# MUHIM: brotli (br) javobini chetlab o'tamiz — ba'zi muhitlardagi brotli
# kutubxonasi aiohttp bilan mos kelmay xato beradi. gzip har doim ishlaydi.
HEADERS = {"Accept-Encoding": "gzip"}

# Polymarket hozir faqat 5m va 15m BTC up/down bozorlarini taklif qiladi.
INTERVAL_SECONDS = {"5m": 300, "15m": 900, "1h": 3600}


@dataclass
class Market:
    slug: str
    question: str
    yes_token_id: str
    no_token_id: str
    end_ts: float  # epoch sekund (bozor yopilishi)

    @property
    def seconds_left(self) -> float:
        return self.end_ts - time.time()


def _candidate_slugs(asset: str, interval: str) -> list[str]:
    """Hozirgi vaqtga eng yaqin nomzod slug'larni hosil qiladi."""
    step = INTERVAL_SECONDS[interval]
    now = int(time.time())
    base = (now // step) * step
    # start/end noaniqligi uchun: oldingi, joriy va keyingi oynani sinaymiz
    candidates = [base, base + step, base - step, base + 2 * step]
    return [f"{asset}-updown-{interval}-{ts}" for ts in candidates]


async def _fetch_event(session: aiohttp.ClientSession, slug: str) -> dict | None:
    """Gamma /events endpoint orqali slug bo'yicha eventni oladi."""
    try:
        async with session.get(
            f"{GAMMA}/events", params={"slug": slug, "closed": "false"}, timeout=10
        ) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            if isinstance(data, list) and data:
                return data[0]
    except Exception:
        return None
    return None


def _parse_market(event: dict) -> Market | None:
    markets = event.get("markets") or []
    if not markets:
        return None
    m = markets[0]
    raw = m.get("clobTokenIds")
    if not raw:
        return None
    # clobTokenIds JSON-stringga o'ralgan: '["yesId","noId"]'
    token_ids = json.loads(raw) if isinstance(raw, str) else raw
    if len(token_ids) < 2:
        return None

    end_iso = m.get("endDate") or event.get("endDate")
    end_ts = 0.0
    if end_iso:
        # ISO 8601 (masalan "2026-06-12T01:30:00Z")
        from datetime import datetime, timezone

        end_ts = (
            datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
            .astimezone(timezone.utc)
            .timestamp()
        )

    return Market(
        slug=event.get("slug", "?"),
        question=m.get("question") or event.get("title", "?"),
        yes_token_id=str(token_ids[0]),
        no_token_id=str(token_ids[1]),
        end_ts=end_ts,
    )


async def find_current_market(
    asset: str = "btc", interval: str = "5m", min_seconds_left: float = 25.0
) -> Market | None:
    """
    Hozirgi ochiq BTC up/down bozorini topadi.
    `min_seconds_left` dan kam vaqt qolgan bozorlarni o'tkazib yuboradi
    (chunki ular tez orada yopiladi).
    """
    async with aiohttp.ClientSession(headers=HEADERS) as session:
        best: Market | None = None
        for slug in _candidate_slugs(asset, interval):
            event = await _fetch_event(session, slug)
            if not event:
                continue
            market = _parse_market(event)
            if not market:
                continue
            if market.end_ts and market.seconds_left < min_seconds_left:
                continue
            # Eng kam vaqt qolgan (ya'ni eng "joriy") ochiq bozorni tanlaymiz
            if best is None or (market.end_ts and market.end_ts < best.end_ts):
                best = market
        return best


if __name__ == "__main__":
    import asyncio

    async def _demo():
        for interval in ("5m", "15m"):
            m = await find_current_market(interval=interval)
            if m:
                print(
                    f"[{interval}] {m.slug}\n  savol: {m.question}\n"
                    f"  YES={m.yes_token_id[:12]}...  NO={m.no_token_id[:12]}...\n"
                    f"  qolgan vaqt: {m.seconds_left:.0f}s"
                )
            else:
                print(f"[{interval}] ochiq bozor topilmadi")

    asyncio.run(_demo())
