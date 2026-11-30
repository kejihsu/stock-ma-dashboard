#!/usr/bin/env python3
"""
抓取美股與台股歷史日K收盤價（Yahoo Finance Chart API，無須額外套件），
計算 20日（月線）、60日（季線）、240日（年線）與乖離率，
輸出 docs/data.json 與 docs/data.js 供儀表板直接讀取。
"""

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TICKERS_FILE = ROOT / "tickers.json"
DOCS_DIR = ROOT / "docs"
DATA_JSON = DOCS_DIR / "data.json"
DATA_JS = DOCS_DIR / "data.js"

TW_TZ = timezone(timedelta(hours=8))
MA_WINDOWS = [
    ("ma20", "月線", "20日", 20),
    ("ma60", "季線", "60日", 60),
    ("ma240", "年線", "240日", 240),
]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def fetch_yahoo_chart(symbol: str, retries: int = 3) -> dict:
    encoded = urllib.parse.quote(symbol, safe="")
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}"
        f"?range=2y&interval=1d&includePrePost=false&events=splits"
    )
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
            data = json.loads(raw)
            chart = data.get("chart", {})
            if chart.get("error"):
                raise RuntimeError(f"Yahoo API error: {chart['error']}")
            results = chart.get("result") or []
            if not results:
                raise RuntimeError("Empty result from Yahoo API")
            return results[0]
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.5 * attempt)
    raise RuntimeError(f"Failed to fetch {symbol}: {last_err}")


def extract_daily_closes(result: dict) -> list[tuple[str, float]]:
    """
    從 Yahoo Finance Chart 回傳中取出每日收盤價（已含拆股還原）。
    按交易日去重（若同一天有重複時間戳，保留最後一筆有效收盤價）。
    """
    meta = result.get("meta", {})
    tz_offset = int(meta.get("gmtoffset", 0))
    market_tz = timezone(timedelta(seconds=tz_offset))

    timestamps = result.get("timestamp") or []
    quotes = (result.get("indicators", {}).get("quote") or [{}])[0]
    closes = quotes.get("close") or []

    by_date: dict[str, float] = {}
    for ts, close in zip(timestamps, closes):
        if ts is None or close is None:
            continue
        c = float(close)
        if c <= 0:
            continue
        day_str = datetime.fromtimestamp(ts, tz=market_tz).strftime("%Y-%m-%d")
        by_date[day_str] = c

    return sorted(by_date.items(), key=lambda x: x[0])


def compute_ticker_stats(item: dict, currency: str) -> dict:
    symbol = item["symbol"]
    decimals = int(item.get("decimals", 2))
    result = fetch_yahoo_chart(symbol)
    meta = result.get("meta", {})
    daily = extract_daily_closes(result)

    if not daily:
        raise RuntimeError(f"No valid daily closes for {symbol}")

    latest_date, latest_close = daily[-1]
    prev_close = daily[-2][1] if len(daily) >= 2 else latest_close
    day_change = latest_close - prev_close
    day_change_pct = ((latest_close - prev_close) / prev_close * 100.0) if prev_close else 0.0

    closes_only = [c for _, c in daily]
    total_days = len(closes_only)

    mas = []
    for key, label, days_label, window in MA_WINDOWS:
        if total_days >= window:
            ma_val = sum(closes_only[-window:]) / window
            diff_pct = (latest_close - ma_val) / ma_val * 100.0
            mas.append({
                "key": key,
                "label": label,
                "daysLabel": days_label,
                "window": window,
                "available": True,
                "value": round(ma_val, decimals),
                "diffPct": round(diff_pct, 2),
                "direction": "above" if diff_pct >= 0 else "below",
            })
        else:
            mas.append({
                "key": key,
                "label": label,
                "daysLabel": days_label,
                "window": window,
                "available": False,
                "availableDays": total_days,
                "value": None,
                "diffPct": None,
                "direction": "na",
            })

    return {
        "symbol": symbol,
        "display": item["display"],
        "name": item["name"],
        "currency": item.get("currency", currency),
        "decimals": decimals,
        "price": round(latest_close, decimals),
        "prevClose": round(prev_close, decimals),
        "dayChange": round(day_change, decimals),
        "dayChangePct": round(day_change_pct, 2),
        "tradeDate": latest_date,
        "historyDays": total_days,
        "exchange": meta.get("exchangeName", ""),
        "mas": mas,
        "status": "ok",
    }


def main() -> int:
    config = json.loads(TICKERS_FILE.read_text(encoding="utf-8"))
    now_tw = datetime.now(TW_TZ)

    output_groups = []
    errors = []

    for group in config.get("groups", []):
        g_out = {
            "id": group["id"],
            "title": group["title"],
            "subtitle": group.get("subtitle", ""),
            "items": [],
        }
        for item in group.get("items", []):
            sym = item["symbol"]
            try:
                stats = compute_ticker_stats(item, group.get("currency", ""))
                g_out["items"].append(stats)
                ma_summary = " | ".join(
                    f"{m['label']}:{m['value']}({m['diffPct']:+.2f}%)"
                    if m["available"]
                    else f"{m['label']}:不足({m['availableDays']}日)"
                    for m in stats["mas"]
                )
                print(f"[OK] {stats['display']:8s} ({sym:10s}) {stats['tradeDate']} 收盤={stats['price']} | {ma_summary}")
            except Exception as exc:
                msg = f"{sym}: {exc}"
                errors.append(msg)
                print(f"[ERR] {msg}", file=sys.stderr)
                g_out["items"].append({
                    "symbol": sym,
                    "display": item["display"],
                    "name": item["name"],
                    "currency": item.get("currency", group.get("currency", "")),
                    "decimals": int(item.get("decimals", 2)),
                    "status": "error",
                    "error": str(exc),
                    "mas": [],
                })
            time.sleep(0.35)
        output_groups.append(g_out)

    payload = {
        "updatedAtTw": now_tw.strftime("%Y-%m-%d %H:%M"),
        "updatedAtIso": now_tw.isoformat(timespec="seconds"),
        "groups": output_groups,
        "errorCount": len(errors),
    }

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    json_text = json.dumps(payload, ensure_ascii=False, indent=2)
    DATA_JSON.write_text(json_text + "\n", encoding="utf-8")
    DATA_JS.write_text(f"window.__MA_DATA__ = {json_text};\n", encoding="utf-8")

    print(f"\nWrote {DATA_JSON} and {DATA_JS} (errors={len(errors)})")
    return 1 if errors and errors == [e for e in errors] and len(errors) >= 6 else 0


if __name__ == "__main__":
    raise SystemExit(main())
