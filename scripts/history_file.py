"""Read and write history.json, the heuristic's record of BNO daily closes.

One entry per line, so a day's change is a one-line diff and two bots that
touch different days can both land. scripts/update_price.py appends the day's
close; scripts/build_market.py repairs past days against a second source.
"""
import json
import os

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "history.json")


def load():
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)


def save(history):
    rows = ",\n".join(json.dumps(e, separators=(",", ":")) for e in history)
    with open(PATH, "w", encoding="utf-8") as f:
        f.write("[\n" + rows + "\n]\n")
