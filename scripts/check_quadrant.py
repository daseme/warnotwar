#!/usr/bin/env python3
"""Fail if the heuristic's numbers disagree with each other or with their sources.

The front page, the era page, the heuristic and the quadrant all read BNO
against the same two thresholds, and the quadrant places every week from files
this site already keeps. This script asks whether those pieces still agree:

  1. The thresholds, ticker and war start are the same in every file that
     writes them down.
  2. history.json is in order, and its closes match the market file's closes.
  3. Every week in data/quadrant.json follows from its inputs: the BNO close is
     the market file's, the strait reading is a row of the estimates ledger and
     was no more than three weeks old, the deaths are Uppsala's, and the box is
     the one the rules give.
  4. The counts add up to the weeks.
  5. A field this script has no rule for is a failure: add the rule in the
     commit that adds the field.

  python3 scripts/check_quadrant.py          # print what it found; exit 1 on a failure
  python3 scripts/check_quadrant.py --quiet  # print failures only

Run by the pre-commit hook and by the bots after scripts/build_quadrant.py.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

R = Path(__file__).resolve().parent.parent
FAMILY = {"crude", "crude_condensate", "unspecified"}
CELL = {("shut", "war"): "are-think", ("shut", "sweet"): "are-sweet", ("shut", "peace"): "are-not-think",
        ("open", "war"): "think-not-are", ("open", "sweet"): "open-sweet", ("open", "peace"): "neither"}
WEEK_KEYS = {"week", "to", "partial", "bno", "bno_date", "think", "days", "bno_carried", "signals",
             "strait", "strait_against", "strait_last", "are", "deaths", "cell"}
TOP_KEYS = {"schema_version", "generated_at_utc", "war_start", "rules", "thresholds", "sources", "deaths_months",
            "counts", "counts_sweet_as_think", "deaths_moves", "weeks_full", "weeks_unplaced", "lags", "current", "weeks"}

fails = []


def fail(msg):
    fails.append(msg)


def load(rel):
    with open(R / rel, encoding="utf-8") as f:
        return json.load(f)


def day(s):
    return dt.date.fromisoformat(s[:10])


def written(rel, pattern):
    """The one value a file writes for a constant; a failure if it is missing or written twice differently."""
    found = set(re.findall(pattern, (R / rel).read_text(encoding="utf-8")))
    if len(found) != 1:
        fail(f"{rel}: expected one value for /{pattern}/, found {sorted(found) or 'none'}")
        return None
    return found.pop()


def check_constants(q):
    t = q["thresholds"]
    for rel in ("index.html", "era.html", "heuristic.html"):
        low, high = written(rel, r"const LOW_MAX = ([\d.]+);"), written(rel, r"const HIGH_MIN = ([\d.]+);")
        if low is not None and float(low) != t["bno_low"]:
            fail(f"{rel}: peace is under {low}, the quadrant says {t['bno_low']}")
        if high is not None and float(high) != t["bno_high"]:
            fail(f"{rel}: war is over {high}, the quadrant says {t['bno_high']}")
        ticker = written(rel, r'const TICKER = "(\w+)";')
        if ticker is not None and ticker != "BNO":
            fail(f"{rel}: ticker is {ticker}, the record is BNO's")
    m = written("scripts/build_market.py", r"BNO_LOW, BNO_HIGH = ([\d.]+, [\d.]+)")
    if m and [float(x) for x in m.split(",")] != [t["bno_low"], t["bno_high"]]:
        fail(f"scripts/build_market.py: thresholds {m}, the quadrant says {t['bno_low']}, {t['bno_high']}")
    start = written("heuristic.html", r'const START = "(\d{4}-\d\d-\d\d)";')
    if start is not None and start != q["war_start"]:
        fail(f"heuristic.html: the war starts {start}, the quadrant says {q['war_start']}")


def check_history(market):
    h = load("history.json")
    days = [e["d"] for e in h]
    if days != sorted(set(days)):
        fail("history.json: dates out of order or repeated")
    for e in h:
        if not (isinstance(e.get("p"), (int, float)) and 0 < e["p"] < 1000):
            fail(f"history.json {e.get('d')}: price {e.get('p')!r} cannot be true")
        if "h" in e and e["h"] < e["p"]:
            fail(f"history.json {e['d']}: the day's high {e['h']} is under its close {e['p']}")
        if set(e) - {"d", "p", "h"}:
            fail(f"history.json {e.get('d')}: unknown field {sorted(set(e) - {'d', 'p', 'h'})}")
    closes = {r["date"]: r["bno"] for r in market if r.get("bno") is not None}
    by_day = {e["d"]: e["p"] for e in h}
    for d_, c in closes.items():
        if d_ < days[0]:
            continue
        if d_ not in by_day:
            fail(f"history.json: {d_} is missing; the market file has a close of {c}")
        elif abs(by_day[d_] - c) > 0.011:
            fail(f"history.json {d_}: {by_day[d_]}, the market file says {c}")
    return closes


def think_of(bno, t):
    return None if bno is None else "peace" if bno < t["bno_low"] else "war" if bno > t["bno_high"] else "sweet"


def check_reading(w, r, ledger, t, where, weekly_must_be_fresh=True):
    e = ledger.get(r.get("estimate_id"))
    if e is None:
        return fail(f"{where}: reading {r.get('estimate_id')} is not in the estimates ledger")
    if e["value_central"] != r["mbd"] or e["tracker"] != r["tracker"]:
        fail(f"{where}: {r['estimate_id']} reads {r['tracker']} {r['mbd']}, the ledger says {e['tracker']} {e['value_central']}")
    if e.get("scope") != "hormuz_outbound" or e.get("period") == "single_day" or (e.get("commodity") or "unspecified") not in FAMILY:
        fail(f"{where}: {r['estimate_id']} is not a reading the rules allow (scope, single day or commodity)")
    if abs(r["share"] - r["mbd"] / t["prewar_mbd"]) > 0.0006:
        fail(f"{where}: share {r['share']} is not {r['mbd']} over {t['prewar_mbd']}")
    if r["basis"] == "weekly":
        age = (min(day(w["to"]), BUILT) - day(r["date"])).days
        if e.get("date_precision") == "month":
            fail(f"{where}: {r['estimate_id']} is dated to a month and cannot place a week")
        if weekly_must_be_fresh and not 0 <= age <= t["stale_days"]:
            fail(f"{where}: {r['estimate_id']} is {age} days from the week's end; the limit is {t['stale_days']}")
    elif r["basis"] == "monthly":
        if e.get("date_precision") != "month" or r["date"][:7] != w["week"][:7] or r["date"][8:10] != "01":
            fail(f"{where}: {r['estimate_id']} is not the average for the week's month")
    else:
        fail(f"{where}: unknown basis {r['basis']!r}")


def check_weeks(q, closes, ledger, gulf_months):
    t, W = q["thresholds"], q["weeks"]
    start = day(q["war_start"])
    first = start + dt.timedelta(days=(7 - start.weekday()) % 7)
    for i, w in enumerate(W):
        where = f"week of {w['week']}"
        if set(w) - WEEK_KEYS:
            fail(f"{where}: unknown field {sorted(set(w) - WEEK_KEYS)}; add its rule to scripts/check_quadrant.py")
        if day(w["week"]) != first + dt.timedelta(days=7 * i) or day(w["to"]) != day(w["week"]) + dt.timedelta(days=6):
            fail(f"{where}: not the Monday the sequence expects")
        if w["partial"] != (day(w["to"]) > BUILT):
            fail(f"{where}: partial is {w['partial']} but the file was built {BUILT}")
        # think
        if w.get("bno_date") and not w.get("bno_carried"):
            if not day(w["week"]) <= day(w["bno_date"]) <= day(w["to"]):
                fail(f"{where}: its BNO close is dated {w['bno_date']}, outside the week")
            if closes.get(w["bno_date"]) != w["bno"]:
                fail(f"{where}: BNO {w['bno']} on {w['bno_date']}, the market file says {closes.get(w['bno_date'])}")
            later = [d_ for d_ in closes if w["bno_date"] < d_ <= w["to"]]
            if later:
                fail(f"{where}: reads the close of {w['bno_date']} but the market file has {max(later)}")
        if w["think"] != think_of(w.get("bno"), t):
            fail(f"{where}: BNO {w.get('bno')} is called {w['think']}")
        if w.get("days") and sum(w["days"].values()) > 5:
            fail(f"{where}: {sum(w['days'].values())} trading days in one week")
        # are
        s, against, last = w.get("strait"), w.get("strait_against") or [], w.get("strait_last")
        if s and last:
            fail(f"{where}: has a reading and a reading that ran out")
        if s and s["source"] == "ledger":
            check_reading(w, s, ledger, t, where)
        elif s and s["source"] != "portwatch":
            fail(f"{where}: unknown strait source {s['source']!r}")
        elif s and not 0 <= s["share"] <= 3:
            fail(f"{where}: ship-signal share {s['share']} cannot be true")
        for a in against:
            check_reading(w, a, ledger, t, where + " (disputing)")
            if a["tracker"] == s["tracker"]:
                fail(f"{where}: a tracker cannot dispute itself ({a['tracker']})")
            if (a["share"] < t["strait_open_share"]) == (s["share"] < t["strait_open_share"]):
                fail(f"{where}: {a['estimate_id']} is on the same side of the line as the reading it disputes")
        if last:
            check_reading(w, last, ledger, t, where + " (ran out)", weekly_must_be_fresh=False)
            if (min(day(w["to"]), BUILT) - day(last["date"])).days <= t["stale_days"]:
                fail(f"{where}: {last['estimate_id']} is marked as run out but is still inside {t['stale_days']} days")
        want_are = None if not s else "disputed" if against else "shut" if s["share"] < t["strait_open_share"] else "open"
        if w["are"] != want_are:
            fail(f"{where}: the strait is called {w['are']}, the reading says {want_are}")
        # deaths
        dth, m = w["deaths"], w["week"][:7]
        if dth["month"] != m:
            fail(f"{where}: deaths are for {dth['month']}")
        if m in gulf_months:
            n = gulf_months[m]
            state = "war" if n >= t["deaths_war_month"] else "fighting" if n >= t["deaths_conflict_month"] else "quiet"
            if dth["best"] != n or dth["state"] != state:
                fail(f"{where}: deaths {dth['best']} ({dth['state']}), Uppsala's file says {n} ({state})")
        elif dth["best"] is not None or dth["state"] != "unknown":
            fail(f"{where}: has deaths for a month Uppsala has not reached")
        # the box
        want_cell = None if w["think"] is None or w["are"] is None else "disputed" if w["are"] == "disputed" else CELL[(w["are"], w["think"])]
        if w["cell"] != want_cell:
            fail(f"{where}: box {w['cell']}, the rules give {want_cell}")
    if [w["week"] for w in W if w["partial"]] not in ([], [W[-1]["week"]]):
        fail("only the last week can be partial")
    if q["current"] != W[-1]:
        fail("current is not the last week")


def check_counts(q):
    W = q["weeks"]
    full = [w for w in W if not w["partial"] and w["cell"]]
    counts = {}
    for w in full:
        counts[w["cell"]] = counts.get(w["cell"], 0) + 1
    if counts != q["counts"]:
        fail(f"counts {q['counts']} are not the weeks' own {counts}")
    if q["weeks_full"] != len(full) or sum(q["counts"].values()) != q["weeks_full"]:
        fail(f"weeks_full {q['weeks_full']} is not the {len(full)} full weeks placed")
    if q["weeks_unplaced"] != [w["week"] for w in W if not w["partial"] and not w["cell"]]:
        fail("weeks_unplaced is not the full weeks without a box")
    c, c2 = q["counts"], q["counts_sweet_as_think"]
    if sum(c2.values()) != q["weeks_full"] - c.get("disputed", 0):
        fail("the second count does not add up to the placed weeks less the disputed ones")
    if set(q["counts"]) - set(q["rules"]["cells"]):
        fail(f"a box without a name: {sorted(set(q['counts']) - set(q['rules']['cells']))}")
    for l in q["lags"]:
        run = [w for w in W if l["from"] <= w["week"] <= l["to"]]
        if len(run) != l["weeks"] or any(w["are"] != "shut" or w["think"] != "peace" for w in run):
            fail(f"lag from {l['from']}: not {l['weeks']} weeks of shut and peace")


def main():
    global BUILT
    quiet = "--quiet" in sys.argv
    q = load("data/quadrant.json")
    BUILT = day(q["generated_at_utc"])
    if set(q) - TOP_KEYS:
        fail(f"data/quadrant.json: unknown field {sorted(set(q) - TOP_KEYS)}; add its rule to scripts/check_quadrant.py")
    market = load("data/market_daily.json")
    ledger = {e["estimate_id"]: e for e in load("data/hormuz_verification.json")["estimates"]}
    ucdp = load("data/ucdp.json")
    gulf_months = dict(zip(ucdp["months"]["keys"], ucdp["entries"]["gulf"]["months"]["best"]))

    check_constants(q)
    closes = check_history(market)
    check_weeks(q, closes, ledger, gulf_months)
    check_counts(q)

    for f in fails:
        print("FAIL: " + f)
    if not quiet or fails:
        print(f"the quadrant: {len(q['weeks'])} weeks, {q['weeks_full']} placed, {len(fails)} failures")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
