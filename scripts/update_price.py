"""Record BNO's close for the day in history.json. Run by update-price.yml.

Needs FINNHUB_KEY. The entry is dated by the last trade, in New York time.
A run that lands while the market is open writes the price so far; the next
run after the close overwrites it, and scripts/build_market.py repairs any
day that was missed against Yahoo's daily closes.
"""
import json, os, sys, datetime, urllib.request
from zoneinfo import ZoneInfo

import history_file

API_KEY = os.environ["FINNHUB_KEY"]
url = f"https://finnhub.io/api/v1/quote?symbol=BNO&token={API_KEY}"

with urllib.request.urlopen(url, timeout=30) as resp:
    data = json.load(resp)

price = data.get("c")
high = data.get("h")
traded_at = data.get("t")
if not price:
    print("No price returned, exiting")
    sys.exit(1)

# Date the entry by the last trade, in New York time. The scheduled run
# often fires hours late, past midnight UTC, so the run-time date would
# label the close with the wrong day (and drop days when two runs collide).
# Also skip writing today's quote while the NYSE session is still open
# (before 16:10 NY time), so delayed runs never record an intraday price
# as the day's close.
NY = ZoneInfo("America/New_York")
now_ny = datetime.datetime.now(NY)
if traded_at:
    day = datetime.datetime.fromtimestamp(traded_at, NY).strftime("%Y-%m-%d")
else:
    day = now_ny.strftime("%Y-%m-%d")

today_ny = now_ny.strftime("%Y-%m-%d")
market_closed = now_ny.weekday() >= 5 or now_ny.hour > 16 or (now_ny.hour == 16 and now_ny.minute >= 10)
if day == today_ny and not market_closed:
    print(f"Market still open for {day} ({now_ny:%H:%M} NY); skipping intraday quote {price}")
    sys.exit(0)

history = history_file.load()

last = history[-1]["d"] if history else ""
if last == day:
    before = dict(history[-1])
    history[-1]["p"] = round(price, 2)
    if high:
        # keep the highest high seen across runs on the same day
        history[-1]["h"] = round(max(high, history[-1].get("h", 0)), 2)
    if history[-1] == before:
        print(f"Unchanged entry: {day} = {history[-1]['p']}")
        sys.exit(0)
    print(f"Updated entry: {day} = {price}")
elif day > last:
    entry = {"d": day, "p": round(price, 2)}
    if high:
        entry["h"] = round(high, 2)
    history.append(entry)
    print(f"Appended new entry: {day} = {price}")
else:
    print(f"Quote is for {day}, older than last entry {last}; nothing to do")
    sys.exit(0)

history_file.save(history)
