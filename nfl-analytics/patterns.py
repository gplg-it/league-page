"""Descriptive pattern tables from the games table (no causal claims; not model inputs).

For REG games in a season range, reports home win rate, home cover rate against the closing spread
(pushes excluded) and over rate against the closing total, split by game conditions, each with a
count and a 95% Wilson interval. Also current-season records by head coach.
Usage: python3 patterns.py --db DB --seasons 2006-2025 --current 2026 --out patterns.json
"""
import argparse
import json
import math

import data


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def rate(rows, pred):
    vals = [pred(r) for r in rows]
    vals = [v for v in vals if v is not None]
    k, n = sum(vals), len(vals)
    return {"n": n, "rate": round(k / n, 3) if n else None, "ci95": wilson(k, n)}


def home_win(r):
    return None if r["result"] == 0 else int(r["result"] > 0)


def home_cover(r):
    if r["spread_line"] is None:
        return None
    m = r["result"] - r["spread_line"]
    return None if m == 0 else int(m > 0)


def over(r):
    if r["total_line"] is None or r["total"] is None:
        return None
    m = r["total"] - r["total_line"]
    return None if m == 0 else int(m > 0)


def bucket_temp(t):
    if t is None:
        return "not recorded"
    return "<=32F" if t <= 32 else "33-50F" if t <= 50 else "51-70F" if t <= 70 else ">70F"


def bucket_wind(w):
    if w is None:
        return "not recorded"
    return ">=15 mph" if w >= 15 else "<15 mph"


def bucket_rest(r):
    if r["home_rest"] is None or r["away_rest"] is None:
        return "not recorded"
    d = r["home_rest"] - r["away_rest"]
    return "home +3 days or more" if d >= 3 else "away +3 days or more" if d <= -3 else "within 2 days"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--seasons", default="2006-2025")
    ap.add_argument("--current", type=int, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    lo, hi = map(int, a.seasons.split("-"))
    con = data.connect(a.db)
    q = ("SELECT * FROM games WHERE game_type='REG' AND result IS NOT NULL AND season BETWEEN ? AND ? "
         "AND location='Home'")
    rows = [dict(r) for r in con.execute(q, (lo, hi))]
    for r in rows:
        for k in ("spread_line", "total_line", "temp", "wind", "total"):
            if isinstance(r[k], float) and math.isnan(r[k]):
                r[k] = None

    splits = {
        "all games": lambda r: "all",
        "roof": lambda r: r["roof"] or "not recorded",
        "surface": lambda r: (r["surface"] or "not recorded").strip() or "not recorded",
        "temperature (where recorded)": lambda r: bucket_temp(r["temp"]),
        "wind (where recorded)": lambda r: bucket_wind(r["wind"]),
        "division game": lambda r: "division" if r["div_game"] == 1 else "non-division",
        "rest difference": bucket_rest,
    }
    out = {"seasons": f"{lo}-{hi}", "games": len(rows), "neutral-site games excluded": True, "splits": {}}
    for name, f in splits.items():
        groups = {}
        for r in rows:
            groups.setdefault(f(r), []).append(r)
        out["splits"][name] = {
            g: {"home_win": rate(v, home_win), "home_cover": rate(v, home_cover), "over": rate(v, over)}
            for g, v in sorted(groups.items())}

    cur = [dict(r) for r in con.execute(
        "SELECT * FROM coach_games WHERE season=? AND team_margin IS NOT NULL", (a.current,))]
    coaches = {}
    for r in cur:
        c = coaches.setdefault((r["team"], r["coach"]), [0, 0, 0])
        m = r["team_margin"]
        c[0 if m > 0 else 1 if m < 0 else 2] += 1
    out["current_season_coach_records"] = [
        {"team": t, "coach": c, "wins": v[0], "losses": v[1], "ties": v[2]} for (t, c), v in sorted(coaches.items())]
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out["splits"]["wind (where recorded)"], indent=1))


if __name__ == "__main__":
    main()
