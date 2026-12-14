#!/usr/bin/env python3
"""
Build data/quadrant.json: one row per week since the war began, placing the
week in Adam's quadrant. Two axes:

  think  — the Dean Street Heuristic as written on the front page: BNO's last
           close of the week. Under 49 peace, over 55 war, between them the
           perpetual war sweet spot.
  are    — the strait: an independent tracker's reading of oil leaving through
           Hormuz, from hormuz_verification.json, as a share of the pre-war
           rate. A week is "shut" when the strait is below three quarters of
           normal, the line the oilflows page already uses for the break in
           early March. How a week's reading is chosen is in strait_for():
           the newest dated figure no more than three weeks old (a seven-day
           average before a longer one from the same days), else the month's
           average, else nothing. A week where two trackers' figures from the
           same days fall on opposite sides of the line is "disputed" and goes
           in no box. PortWatch ship signals (oilflows_daily.json, 100 = a
           normal late-2025 week) stand in only before the ledger's first figure.

A second fact row carries Uppsala's deaths for the Gulf dyad by month, from
data/ucdp.json, so the two meanings of "are we at war" can be compared.

Usage: python3 scripts/build_quadrant.py [--prewar-mbd 17]
Reads only files already in data/. Writes data/quadrant.json.
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

WAR_START = dt.date(2026, 2, 28)
BNO_LOW, BNO_HIGH = 49.0, 55.0          # the heuristic, as on index.html
STRAIT_OPEN_SHARE = 0.75                # below this the strait counts as shut
DEATHS_WAR_MONTH = 84                   # 1,000 a year, UCDP's war line, by month
DEATHS_CONFLICT_MONTH = 25              # UCDP's conflict line, 25 a year, applied by month
STALE_DAYS = 21                         # a dated reading speaks for a week for three weeks, no longer
CLUSTER_DAYS = 7                        # readings this close together describe the same days


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def d(s):
    return dt.date.fromisoformat(s[:10])


def monday(day):
    return day - dt.timedelta(days=day.weekday())


def think_state(bno):
    if bno is None:
        return None
    if bno < BNO_LOW:
        return "peace"
    if bno > BNO_HIGH:
        return "war"
    return "sweet"


def side(share):
    return "shut" if share < STRAIT_OPEN_SHARE else "open"


def ledger_reading(e, basis, prewar):
    return {"source": "ledger", "basis": basis, "tracker": e["tracker"], "mbd": e["value_central"],
            "date": e["estimate_date"][:10], "share": round(e["value_central"] / prewar, 3),
            "estimate_id": e["estimate_id"]}


def strait_for(cut, month, est, monthly, signals, prewar):
    """The strait reading for the week ending on `cut`. Returns (reading, against, last).

    reading  the figure the week is read from, or None when there is none
    against  other trackers' figures from the same days that fall on the other
             side of the line; any makes the week disputed
    last     set only when the newest dated figure has run out and no monthly
             average covers the week: that figure, kept so the page can say so
    """
    dated = [(day, e) for day, e in est if day <= cut]
    fresh = [(day, e) for day, e in dated if (cut - day).days <= STALE_DAYS]
    if fresh:
        newest = fresh[-1][0]
        cluster = [(day, e) for day, e in fresh if (newest - day).days <= CLUSTER_DAYS]
        seven = [t for t in cluster if t[1].get("period") == "seven_day_average"]
        _, e = (seven or cluster)[-1]
        main = ledger_reading(e, "weekly", prewar)
        others = {}                             # each other tracker's newest figure in the cluster
        for _, o in cluster:
            if o["tracker"] != e["tracker"]:
                others[o["tracker"]] = ledger_reading(o, "weekly", prewar)
        against = [r for r in others.values() if side(r["share"]) != side(main["share"])]
        return main, against, None
    if month in monthly:
        return ledger_reading(monthly[month][-1], "monthly", prewar), [], None
    if dated:
        return None, [], ledger_reading(dated[-1][1], "weekly", prewar)
    if signals:                                 # before the ledger's first figure
        return ({"source": "portwatch", "basis": "signals", "index": round(signals[1], 1),
                 "date": signals[0].isoformat(), "share": round(signals[1] / 100.0, 3)}, [], None)
    return None, [], None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prewar-mbd", type=float, default=17.0,
                    help="pre-war Hormuz outbound rate the tracker readings are set against")
    ap.add_argument("--today", default=None, help="override today's date, YYYY-MM-DD")
    args = ap.parse_args()
    prewar = args.prewar_mbd
    today = d(args.today) if args.today else dt.datetime.now(dt.timezone.utc).date()   # the bots run in UTC

    market = load("market_daily.json")
    flows = load("oilflows_daily.json")
    verif = load("hormuz_verification.json")
    ucdp = load("ucdp.json")

    bno = [(d(r["date"]), r["bno"]) for r in market if r.get("bno") is not None]
    bno.sort()
    pw = [(d(r["date"]), r["hormuz_tanker_count_index_7d"]) for r in flows
          if r.get("hormuz_tanker_count_index_7d") is not None]
    pw.sort()
    # independent readings: hormuz outbound, a central value, not a single-day print
    # the same family the verification panel uses: all-liquids figures never enter the crude series
    FAMILY = {"crude", "crude_condensate", "unspecified"}
    est_all = [e for e in verif["estimates"]
               if e.get("scope") == "hormuz_outbound" and e.get("value_central") is not None
               and e.get("period") != "single_day" and (e.get("commodity") or "unspecified") in FAMILY]
    est = [(d(e["estimate_date"]), e) for e in est_all if e.get("date_precision") != "month"]
    est.sort(key=lambda t: (t[0], t[1].get("entered_date") or ""))
    # a month-precision reading dated the 1st is the month's average: it covers every week of that month.
    # One dated any other day ("mid-November") is neither an average nor a day, so it places no week.
    monthly = {}
    for e in est_all:
        if e.get("date_precision") == "month" and e["estimate_date"][8:10] == "01":
            monthly.setdefault(e["estimate_date"][:7], []).append(e)
    for m in monthly:
        monthly[m].sort(key=lambda e: (e.get("entered_date") or "", e["estimate_id"]))

    gulf = ucdp["entries"]["gulf"]
    month_keys = ucdp["months"]["keys"]
    gulf_months = dict(zip(month_keys, gulf["months"]["best"]))
    candidate_from = ucdp["months"].get("candidate_from")
    reach = ucdp["reach"]

    def latest(series, upto):
        v = None
        for day, val in series:
            if day <= upto:
                v = (day, val)
            else:
                break
        return v

    weeks = []
    wk = monday(WAR_START)
    if wk < WAR_START:                      # start with the first full week of the war
        wk += dt.timedelta(days=7)
    last_bno_day = bno[-1][0]
    while wk <= today:
        end = wk + dt.timedelta(days=6)
        cut = min(end, today)
        row = {"week": wk.isoformat(), "to": end.isoformat(), "partial": end > today}

        # think: last BNO close in the week
        in_week = [(day, v) for day, v in bno if wk <= day <= end]
        if in_week:
            row["bno"] = in_week[-1][1]
            row["bno_date"] = in_week[-1][0].isoformat()
            row["think"] = think_state(row["bno"])
            row["days"] = {s: sum(1 for _, v in in_week if think_state(v) == s) for s in ("peace", "sweet", "war")}
        else:
            lb = latest(bno, cut)
            row["bno"] = lb[1] if lb else None
            row["bno_date"] = lb[0].isoformat() if lb else None
            row["think"] = think_state(row["bno"])
            row["days"] = None
            row["bno_carried"] = True

        # are: the strait
        lp = latest(pw, cut)
        if lp:
            row["signals"] = {"index": round(lp[1], 1), "date": lp[0].isoformat(), "share": round(lp[1] / 100.0, 3)}
        main, against, last = strait_for(cut, wk.strftime("%Y-%m"), est, monthly, lp, prewar)
        if main:
            row["strait"] = main
        if against:
            row["strait_against"] = against
        if last:
            row["strait_last"] = last          # the reading that ran out; the week has none
        row["are"] = None if not main else "disputed" if against else side(main["share"])

        # deaths: the week's month
        mk = wk.strftime("%Y-%m")
        if mk in gulf_months:
            n = gulf_months[mk]
            row["deaths"] = {"month": mk, "best": n,
                             "state": "war" if n >= DEATHS_WAR_MONTH else ("fighting" if n >= DEATHS_CONFLICT_MONTH else "quiet"),
                             "provisional": bool(candidate_from and mk >= candidate_from)}
        else:
            row["deaths"] = {"month": mk, "best": None, "state": "unknown", "provisional": True}

        # the cell
        t, a = row["think"], row["are"]
        if t is None or a is None:
            cell = None
        elif a == "disputed":
            cell = "disputed"
        elif a == "shut":
            cell = "are-think" if t == "war" else ("are-sweet" if t == "sweet" else "are-not-think")
        else:
            cell = "think-not-are" if t == "war" else ("open-sweet" if t == "sweet" else "neither")
        row["cell"] = cell
        weeks.append(row)
        wk += dt.timedelta(days=7)

    full = [w for w in weeks if not w["partial"] and w["cell"]]
    counts = {}
    for w in full:
        counts[w["cell"]] = counts.get(w["cell"], 0) + 1
    # the same weeks with the sweet spot read as the market thinking we are at war
    counts_sweet_as_think = {
        "are-think": counts.get("are-think", 0) + counts.get("are-sweet", 0),
        "are-not-think": counts.get("are-not-think", 0),
        "think-not-are": counts.get("think-not-are", 0) + counts.get("open-sweet", 0),
        "neither": counts.get("neither", 0),
    }
    # what Uppsala moved between its last two pulls, for the Gulf months
    deaths_moves = None
    hpath = os.path.join(DATA, "ucdp_history.json")
    if os.path.exists(hpath):
        pulls = load("ucdp_history.json")["pulls"]
        pulls = [p for p in pulls if p.get("month_keys") and p["entries"].get("gulf", {}).get("months")]
        if len(pulls) >= 2:
            a, b = pulls[-2], pulls[-1]
            ma = dict(zip(a["month_keys"], a["entries"]["gulf"]["months"]["best"]))
            mb = dict(zip(b["month_keys"], b["entries"]["gulf"]["months"]["best"]))
            moved = [{"month": m, "from": ma[m], "to": mb[m]} for m in mb if m in ma and ma[m] != mb[m]]
            added = [m for m in mb if m not in ma]
            deaths_moves = {"from_pull": a["pulled"], "to_pull": b["pulled"], "moved": moved, "months_added": added}

    # lags: runs of weeks where the strait is shut and the market says peace
    lags, run = [], None
    for w in weeks:
        if w["are"] == "shut" and w["think"] == "peace":
            if run is None:
                run = {"from": w["week"], "to": w["to"], "weeks": 1}
            else:
                run["to"] = w["to"]; run["weeks"] += 1
        else:
            if run:
                run["ended_by"] = w["think"]; lags.append(run); run = None
    if run:
        run["ended_by"] = None; lags.append(run)

    current = weeks[-1]
    out = {
        "schema_version": 2,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "war_start": WAR_START.isoformat(),
        "rules": {
            "think": f"BNO's last close of the week, read the way the front page reads it. Under ${BNO_LOW:.0f} it says peace. Over ${BNO_HIGH:.0f} it says war. Between them is the perpetual war sweet spot.",
            "are": f"Is the oil leaving? Under three quarters of normal, we call the strait shut. Normal is about {prewar:g} million barrels a day, the pre-war rate Kpler's own percentages imply. A week is read from the newest tracker figure, and a seven-day average comes before a longer one from the same days. If another tracker's figure from within a week of it falls on the other side of the line, the week is disputed and goes in no box. A figure counts for three weeks. After that we use a tracker's average for the month if one was published. If none was, the week has no reading and no box. Figures for a single day are left out. So are figures that count refined products with the crude, and figures dated only to the middle of a month. For weeks before any tracker published a figure, we read PortWatch's ship signals near the strait against a normal late-2025 week, and the week says so.",
            "deaths": f"Uppsala's best estimate of deaths in the Iran war, by the month the event began. {DEATHS_WAR_MONTH} or more in a month is the war line, which is 1,000 a year. {DEATHS_CONFLICT_MONTH} or more is the conflict line. This year's months are provisional until Uppsala's yearly release. Months Uppsala has not reached are blank.",
            "cells": {
                "are-think": "we are at war and we think we are",
                "are-not-think": "we are at war and we think we are not",
                "are-sweet": "we are at war and we think it is perpetual war",
                "think-not-are": "we are not at war but we think we are",
                "open-sweet": "we are not at war and we think it is perpetual war",
                "neither": "we are not at war and we think we are not",
                "disputed": "the trackers disagree on the strait",
            },
        },
        "thresholds": {"bno_low": BNO_LOW, "bno_high": BNO_HIGH, "strait_open_share": STRAIT_OPEN_SHARE,
                       "prewar_mbd": prewar, "stale_days": STALE_DAYS, "cluster_days": CLUSTER_DAYS, "deaths_war_month": DEATHS_WAR_MONTH, "deaths_conflict_month": DEATHS_CONFLICT_MONTH},
        "sources": {
            "bno": "daily closes from Yahoo Finance, last " + last_bno_day.isoformat(),
            "portwatch": "IMF PortWatch, seven-day tanker count at the strait, last " + pw[-1][0].isoformat(),
            "ledger": "the tracker figures we keep beside the U.S. statements, newest " + est[-1][0].isoformat(),
            "ucdp": f"Uppsala, {ucdp['versions']}, reaching {reach}, pulled {ucdp['pulled']}",
        },
        "deaths_months": [
            {"month": m, "best": gulf_months[m],
             "state": "war" if gulf_months[m] >= DEATHS_WAR_MONTH else ("fighting" if gulf_months[m] >= DEATHS_CONFLICT_MONTH else "quiet"),
             "provisional": bool(candidate_from and m >= candidate_from)}
            for m in month_keys if m >= WAR_START.strftime("%Y-%m")],
        "counts": counts,
        "counts_sweet_as_think": counts_sweet_as_think,
        "deaths_moves": deaths_moves,
        "weeks_full": len(full),
        "weeks_unplaced": [w["week"] for w in weeks if not w["partial"] and not w["cell"]],
        "lags": lags,
        "current": current,
        "weeks": weeks,
    }
    qpath = os.path.join(DATA, "quadrant.json")
    unchanged = False
    try:
        with open(qpath, encoding="utf-8") as f:
            old = json.load(f)
        new = json.loads(json.dumps(out))
        old.pop("generated_at_utc", None)
        new.pop("generated_at_utc", None)
        unchanged = (old == new)
    except (OSError, json.JSONDecodeError):
        unchanged = False

    if unchanged:
        print("quadrant unchanged; skipping write")
    else:
        with open(qpath, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1, ensure_ascii=False)
            f.write("\n")

    print(f"{len(weeks)} weeks from {weeks[0]['week']}; {len(full)} full weeks placed")
    for k, v in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {v:3d}  {k:16s} {out['rules']['cells'][k]}")
    for l in lags:
        print(f"  lag: {l['from']} to {l['to']}, {l['weeks']} weeks, ended by {l['ended_by']}")
    c = current
    print(f"now: week of {c['week']}: think={c['think']} (BNO {c['bno']}), are={c['are']} "
          f"({c.get('strait', {}).get('share')}), deaths={c['deaths']['state']} → {c['cell']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
