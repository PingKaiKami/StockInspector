"""從臺灣證券交易所「基本市況報導網站」(MIS) 公開 API 取得報價。

同一個 API 同時涵蓋上市 (tse) 與上櫃 (otc)，不需要登入。
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterable

MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
CHUNK_SIZE = 20  # 每次查詢的股票數（每檔會同時查上市與上櫃）
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) StockInspector"

CODE_RE = re.compile(r"[0-9]{4,6}[A-Z]{0,2}")
MARKETS = {"tse": "上市", "otc": "上櫃"}


class QuoteError(Exception):
    """抓取報價失敗，訊息可以直接顯示給使用者。"""


@dataclass
class Quote:
    date: str
    code: str
    name: str
    market: str
    price: float | None
    change: float | None
    change_pct: float | None
    bid: float | None
    ask: float | None
    open: float | None
    prev_close: float | None
    high: float | None
    low: float | None
    volume: int | None
    time: str


def normalize_code(raw: str) -> str | None:
    """'2330'、'2330.TW'、'6488.two' 都轉成 '2330' / '6488'；格式不對回傳 None。"""
    code = raw.strip().upper()
    code = re.sub(r"\.(TWO|TW)$", "", code)
    return code if CODE_RE.fullmatch(code) else None


def split_codes(text: str) -> tuple[list[str], list[str]]:
    """把使用者貼上的一串代號拆開，回傳 (合法代號, 無法辨識的字串)。"""
    valid: list[str] = []
    invalid: list[str] = []
    for token in re.split(r"[\s,，、;；]+", text):
        if not token:
            continue
        code = normalize_code(token)
        if code is None:
            invalid.append(token)
        elif code not in valid:
            valid.append(code)
    return valid, invalid


def fetch_quotes(codes: Iterable[str], timeout: float = 15) -> tuple[list[Quote], list[str]]:
    """查詢報價，回傳 (依輸入順序排列的報價, 查不到的代號)。"""
    codes = [c for c in dict.fromkeys(codes)]
    found: dict[str, Quote] = {}

    for start in range(0, len(codes), CHUNK_SIZE):
        chunk = codes[start : start + CHUNK_SIZE]
        for message in _request(chunk, timeout):
            quote = parse_message(message)
            if quote is not None:
                found[quote.code] = quote
        if start + CHUNK_SIZE < len(codes):
            time.sleep(0.5)  # 對公開 API 客氣一點

    quotes = [found[c] for c in codes if c in found]
    missing = [c for c in codes if c not in found]
    return quotes, missing


def _request(codes: list[str], timeout: float) -> list[dict[str, Any]]:
    ex_ch = "|".join(f"{market}_{code}.tw" for code in codes for market in MARKETS)
    query = urllib.parse.urlencode(
        {"ex_ch": ex_ch, "json": "1", "delay": "0", "_": str(int(time.time() * 1000))}
    )
    request = urllib.request.Request(f"{MIS_URL}?{query}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise QuoteError(f"無法連線到證交所報價服務，請確認網路連線。（{exc.reason}）") from exc
    except (TimeoutError, OSError) as exc:
        raise QuoteError("連線證交所報價服務逾時，請稍後再試。") from exc
    except json.JSONDecodeError as exc:
        raise QuoteError("證交所回傳的資料格式不正確，請稍後再試。") from exc

    if payload.get("rtcode") not in (None, "0000"):
        raise QuoteError(f"證交所回應錯誤：{payload.get('rtmessage') or payload.get('rtcode')}")
    return payload.get("msgArray") or []


def parse_message(m: dict[str, Any]) -> Quote | None:
    code = (m.get("c") or "").strip()
    if not code:
        return None  # 這個代號不屬於查詢的市場

    prev_close = _num(m.get("y"))
    trade = m.get("trade") if isinstance(m.get("trade"), dict) else {}
    # 盤中某些時刻 z 會是 "-"（該次揭示沒有成交），改用最近一筆成交價
    price = _num(m.get("z")) or _num(trade.get("z")) or _num(m.get("pz"))

    change = change_pct = None
    if price is not None and prev_close:
        change = round(price - prev_close, 4)
        change_pct = round(change / prev_close * 100, 2)

    raw_date = str(m.get("d") or "")
    date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}" if len(raw_date) == 8 else raw_date

    return Quote(
        date=date,
        code=code,
        name=(m.get("n") or "").strip(),
        market=MARKETS.get(m.get("ex", ""), m.get("ex", "")),
        price=price,
        change=change,
        change_pct=change_pct,
        bid=_first(m.get("b")),
        ask=_first(m.get("a")),
        open=_num(m.get("o")),
        prev_close=prev_close,
        high=_num(m.get("h")),
        low=_num(m.get("l")),
        volume=_int(m.get("v")),
        time=str(m.get("t") or ""),
    )


def _num(value: Any) -> float | None:
    try:
        number = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _int(value: Any) -> int | None:
    try:
        return int(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _first(levels: Any) -> float | None:
    """五檔字串 '2015.0000_2020.0000_..._' 取第一檔。"""
    if not levels:
        return None
    return _num(str(levels).split("_")[0])
