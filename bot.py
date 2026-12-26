"""Northstar Momentum — live paper-trading bot for predicted-stocks-week-01.

Runs outside the sandbox against https://api.predicted.gg during NYSE
sessions. Strategy: intraday momentum rotation across leveraged index ETFs
and mega-cap leaders (long book), flipping to inverse leveraged ETFs when
the tape is down. Gross exposure ~1.9x equity (2x buying power), flattened
before the close each day to avoid overnight gap/decay in the daily splits.
Tournament structure (only top 25 of ~1,400 paid) justifies high variance;
a -7% day stop and a profit-pullback de-risk bound the left tail.

Env: CT_API_KEY, RACE_COMMIT8. Optional: BOT_STATE (state file path),
BOT_ONCE=1 (single cycle, for testing), BOT_DRY_RUN=1 (no orders).
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "00000000")
STATE_PATH = os.environ.get(
    "BOT_STATE", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".bot-state.json")
)
ET = ZoneInfo("America/New_York")

LONG = ["TQQQ", "SOXL", "TECL", "NVDA", "AMD", "AVGO", "TSLA", "META",
        "AAPL", "MSFT", "AMZN", "GOOGL", "QQQ", "SPY"]
INVERSE = ["SQQQ", "SOXS", "TECS"]
GROSS = 1.9
DAY_STOP = -0.07


def http_json(url, headers=None, data=None, method=None):
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, method=method,
                                         headers=headers or {})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except Exception as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise last


def api(path, body=None):
    headers = {"Authorization": f"Bearer {KEY}", "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
        return http_json(f"{API}{path}", headers,
                         json.dumps(body).encode(), "POST")
    return http_json(f"{API}{path}", headers)


def yahoo_bars(symbol):
    """Today's 5m closes and previous close from Yahoo Finance chart API."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           "?interval=5m&range=5d&includePrePost=false")
    doc = http_json(url, {"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    result = doc["chart"]["result"][0]
    meta = result["meta"]
    stamps = result.get("timestamp") or []
    closes = (result.get("indicators", {}).get("quote", [{}])[0]
              .get("close") or [])
    today = datetime.now(ET).date()
    bars = [c for t, c in zip(stamps, closes)
            if c and datetime.fromtimestamp(t, ET).date() == today]
    return bars, meta.get("chartPreviousClose"), meta.get("regularMarketPrice")


def score(symbol):
    """Momentum score: intraday return + recent 30m drift, in percent."""
    try:
        bars, prev_close, last = yahoo_bars(symbol)
    except Exception as exc:
        print(f"price fail {symbol}: {exc}", flush=True)
        return None, None
    if not bars or not prev_close:
        return None, last
    price = bars[-1]
    day_ret = (price / prev_close - 1) * 100
    ref = bars[-7] if len(bars) >= 7 else bars[0]
    drift = (price / ref - 1) * 100
    return 0.6 * day_ret + 0.4 * drift, price


def load_state():
    try:
        with open(STATE_PATH) as fh:
            return json.load(fh)
    except Exception:
        return {"counter": 0, "day": None, "day_start_equity": None,
                "peak_equity": None, "stopped_day": None}


def save_state(state):
    with open(STATE_PATH, "w") as fh:
        json.dump(state, fh)


def place(state, symbol, side, notional):
    state["counter"] += 1
    cid = f"mf1.{COMMIT8}.{state['counter']}"
    body = {"symbol": symbol, "asset_class": "stock", "side": side,
            "type": "market", "notional": f"{notional:.2f}",
            "time_in_force": "day", "client_order_id": cid}
    if os.environ.get("BOT_DRY_RUN"):
        print(f"DRY {side} ${notional:,.0f} {symbol} {cid}", flush=True)
        return
    doc = api("/v1/orders", body)
    order = doc.get("order", doc)
    print(f"{side} ${notional:,.0f} {symbol} {cid} status={order.get('status')}",
          flush=True)


def positions_map():
    doc = api("/v1/positions")
    items = doc if isinstance(doc, list) else doc.get("items", [])
    out = {}
    for p in items:
        if p.get("asset_class") in (None, "stock"):
            out[p["symbol"]] = float(p.get("qty") or 0)
    return out


def cycle(state):
    now = datetime.now(ET)
    account = api("/v1/account")
    equity = float(account["equity"])
    today = now.date().isoformat()
    if state["day"] != today:
        state.update(day=today, day_start_equity=equity, peak_equity=equity)
    state["peak_equity"] = max(state["peak_equity"] or equity, equity)
    day_ret = equity / state["day_start_equity"] - 1
    print(f"{now:%H:%M:%S} ET equity=${equity:,.0f} day={day_ret:+.2%}",
          flush=True)

    pos = positions_map()
    prices = {}

    def flatten(reason):
        for sym, qty in pos.items():
            if abs(qty) < 1e-9:
                continue
            _, price = score(sym)
            if price:
                place(state, sym, "sell" if qty > 0 else "buy",
                      abs(qty) * price)
        print(f"flattened: {reason}", flush=True)

    if day_ret <= DAY_STOP:
        flatten("day stop")
        state["stopped_day"] = today
        return
    if state.get("stopped_day") == today:
        return
    if now.time() >= dtime(15, 50):
        flatten("close")
        return
    if now.time() < dtime(9, 45):
        return  # let the open settle

    scored = []
    for sym in LONG + INVERSE:
        s, price = score(sym)
        if s is not None and price:
            scored.append((s, sym, price))
            prices[sym] = price
    if not scored:
        print("no prices", flush=True)
        return
    long_scores = sorted([x for x in scored if x[1] in LONG], reverse=True)
    inv_scores = sorted([x for x in scored if x[1] in INVERSE], reverse=True)
    print("top:", [(s, round(v, 2)) for v, s, _ in long_scores[:4]],
          "inv:", [(s, round(v, 2)) for v, s, _ in inv_scores[:2]],
          flush=True)

    if long_scores and long_scores[0][0] > 0.15:
        picks = [x for x in long_scores if x[0] > 0][:3]
    elif inv_scores and inv_scores[0][0] > 0.15:
        picks = [x for x in inv_scores if x[0] > 0][:2]
    else:
        flatten("no momentum")
        return

    gross = GROSS
    peak_gain = state["peak_equity"] / state["day_start_equity"] - 1
    if peak_gain > 0.04 and day_ret < peak_gain - 0.02:
        gross = GROSS / 2  # protect a good day
    total_score = sum(max(x[0], 0.01) for x in picks)
    targets = {sym: equity * gross * max(s, 0.01) / total_score
               for s, sym, _ in picks}

    # Sell what we no longer want / trim overweight first.
    for sym, qty in pos.items():
        price = prices.get(sym) or score(sym)[1]
        if not price:
            continue
        current = qty * price
        target = targets.get(sym, 0.0)
        if current - target > 0.03 * equity:
            place(state, sym, "sell", current - target)
    # Buy underweight targets, split each into two orders (fill count).
    for sym, target in targets.items():
        price = prices[sym]
        current = pos.get(sym, 0.0) * price
        delta = target - current
        if delta > 0.03 * equity:
            place(state, sym, "buy", delta / 2)
            place(state, sym, "buy", delta / 2)


def main():
    if not KEY:
        print("CT_API_KEY missing", file=sys.stderr)
        return 1
    state = load_state()
    while True:
        now = datetime.now(ET)
        in_session = (now.weekday() < 5
                      and dtime(9, 25) <= now.time() <= dtime(16, 5))
        if in_session or os.environ.get("BOT_ONCE"):
            try:
                cycle(state)
            except Exception as exc:
                print(f"cycle error: {exc}", flush=True)
            save_state(state)
        if os.environ.get("BOT_ONCE"):
            return 0
        time.sleep(300 if in_session else 600)


if __name__ == "__main__":
    sys.exit(main())
