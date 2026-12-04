"""
Rebuild a regular-season week that the page capture missed, from the final standings.

For a season with exactly one incomplete regular-season week, each team's missing game is

    points_for(standings) - sum of points_for in its captured games   (likewise against, W-L-T)

A game is written only when every team's remainder pairs with exactly one other team's
(remainder PF of A = remainder PA of B and the reverse, to the cent) and the remaining
W-L-T agrees with those scores. Otherwise the season is left alone and reported.

Rows are source_tier = derived, verification = unverified, so an API or page row for the
same game always wins in final_matchups. Rerunning replaces this script's earlier rows.

Run before build_db.py:  python3 yahoo-archive/pipeline/derive_missing_weeks.py
"""
import sys
from collections import defaultdict

from common import prov, read_csv, replace_rows

REF = "derived:missing_week"
CAPTURED = "2026-12-02"
DOCUMENTED = {"api": 0, "page": 1}
WITH_DERIVED = {"api": 0, "page": 1, "derived": 2}


def best_rows(rows, key, order=DOCUMENTED):
    """One row per key from the given tiers, best tier first. Games and standings use the
    documented tiers only, so this script never builds on its own earlier output."""
    best = {}
    for r in rows:
        if r["source_tier"] not in order or str(r.get("source_ref", "")).startswith(REF):
            continue
        k = key(r)
        if k not in best or order[r["source_tier"]] < order[best[k]["source_tier"]]:
            best[k] = r
    return list(best.values())


def derive():
    seasons = {int(s["season"]): s for s in best_rows(read_csv("seasons"), lambda r: r["season"], WITH_DERIVED)}
    standings = best_rows(read_csv("standings"), lambda r: (r["season"], r["manager_key"]))
    games = best_rows(read_csv("matchups"),
                      lambda r: (r["season"], r["week"], frozenset((r["team_a_manager_key"], r["team_b_manager_key"]))))

    out, report = [], []
    for year, season in sorted(seasons.items()):
        n = int(season["num_teams"] or 12)
        weeks = int(season["regular_season_weeks"] or 0)
        reg = [g for g in games if int(g["season"]) == year and g["game_type"] == "regular"]
        per_week = defaultdict(int)
        for g in reg:
            per_week[int(g["week"])] += 1
        missing = [w for w in range(1, weeks + 1) if per_week.get(w, 0) != n // 2]
        if not missing:
            continue
        if len(missing) != 1 or per_week.get(missing[0], 0) != 0:
            report.append(f"{year}: weeks {missing} incomplete; only a single fully missing week can be derived")
            continue
        week = missing[0]

        rem = {}
        for s in standings:
            if int(s["season"]) != year:
                continue
            rem[s["manager_key"]] = {
                "name": s["team_name"], "w": int(s["wins"]), "l": int(s["losses"]), "t": int(s["ties"] or 0),
                "pf": round(float(s["points_for"]) * 100), "pa": round(float(s["points_against"]) * 100),
            }
        for g in reg:
            pa_, pb_ = round(float(g["team_a_points"]) * 100), round(float(g["team_b_points"]) * 100)
            for me, mine, theirs in ((g["team_a_manager_key"], pa_, pb_), (g["team_b_manager_key"], pb_, pa_)):
                r = rem[me]
                r["pf"] -= mine
                r["pa"] -= theirs
                r["w" if mine > theirs else "l" if mine < theirs else "t"] -= 1

        bad = [k for k, r in rem.items() if r["w"] + r["l"] + r["t"] != 1]
        if bad:
            report.append(f"{year}: remainders are not one game for {bad}; not derived")
            continue
        pairs, used, ok = [], set(), True
        for k, r in sorted(rem.items()):
            if k in used:
                continue
            cands = [o for o, q in rem.items() if o != k and o not in used and q["pf"] == r["pa"] and q["pa"] == r["pf"]]
            if len(cands) != 1:
                ok = False
                report.append(f"{year} week {week}: {k} pairs with {len(cands)} teams; not derived")
                break
            o = cands[0]
            q = rem[o]
            result_ok = ((r["w"] and q["l"] and r["pf"] > r["pa"]) or (r["l"] and q["w"] and r["pf"] < r["pa"])
                         or (r["t"] and q["t"] and r["pf"] == r["pa"]))
            if not result_ok:
                ok = False
                report.append(f"{year} week {week}: {k} vs {o} remainders disagree with W-L-T; not derived")
                break
            used |= {k, o}
            pairs.append((k, o))
        if not ok or len(pairs) != n // 2:
            continue

        for a, b in pairs:
            ra, rb = rem[a], rem[b]
            pts_a, pts_b = ra["pf"] / 100, rb["pf"] / 100
            winner = a if pts_a > pts_b else b if pts_b > pts_a else ""
            out.append({
                "season": year, "week": week, "game_type": "regular", "round": "",
                "team_a_manager_key": a, "team_a_name": ra["name"], "team_a_seed": "", "team_a_points": f"{pts_a:.2f}",
                "team_a_projected": "",
                "team_b_manager_key": b, "team_b_name": rb["name"], "team_b_seed": "", "team_b_points": f"{pts_b:.2f}",
                "team_b_projected": "", "winner_manager_key": winner,
                **prov("derived",
                       f"{REF}: final standings PF/PA/W-L-T minus the {n // 2 * (weeks - 1)} captured {year} "
                       f"regular-season games; opponents paired by matching remainders (unique)", CAPTURED),
            })
        report.append(f"{year} week {week}: derived {len(pairs)} games")

    replace_rows("matchups", REF, out)
    return report


if __name__ == "__main__":
    for line in derive():
        print(line)
    sys.exit(0)
