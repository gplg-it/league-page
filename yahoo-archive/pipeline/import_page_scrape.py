#!/usr/bin/env python3
"""
Import the Yahoo page scrape (data/source/yahooHistory.page-scrape.json) into
the archive's CSV tables, tagged source_tier=page.

    python3 yahoo-archive/pipeline/import_page_scrape.py

The snapshot was produced by pipeline/page_capture/parse-yahoo-pages.py from
pages saved with the commissioner's signed-in Yahoo session (first produced in
gplg-it/the-league@7f4ab11). This script only reshapes it: every value keeps a
source_ref pointing at its JSON path, and any value computed here is a
separate column or row tagged as derived.

Writes: sources, seasons, managers, teams, standings, matchups, draft_picks,
record_book. Leaves the curated tables (attested_facts, coverage,
audit_findings) and the API tables alone.
"""
import datetime
import hashlib
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import REPO, SOURCE_DIR, prov, read_csv, replace_rows, write_csv  # noqa: E402

SNAPSHOT = os.path.join(SOURCE_DIR, "yahooHistory.page-scrape.json")
LEAGUE_INFO = os.path.join(REPO, "src", "lib", "utils", "leagueInfo.js")

# Former Yahoo managers keep the ids the site already uses for them
# (src/lib/utils/leagueInfo.js formerYahooManagers). m13's teams were
# "Big Dog Hersh" (2012-2013) and his nickname "Adam"; m15 is "Chico".
SITE_ID_OVERRIDES = {"m13": "yahoo_adam_hersh", "m15": "yahoo_chico"}


def norm(name):
    name = unicodedata.normalize("NFC", name or "")
    name = re.sub(r"[-]", "", name).replace("️", "").replace("‍", "")
    name = name.replace("’", "'")
    return re.sub(r"\s+", " ", name).strip().lower()


def sleeper_usernames():
    """managerID -> Sleeper username, read from the site's leagueInfo.js."""
    if not os.path.exists(LEAGUE_INFO):
        return {}
    text = open(LEAGUE_INFO, encoding="utf-8").read()
    pairs = re.findall(r'"managerID":\s*"(\d+)",\s*"name":\s*"([^"]+)"', text)
    return dict(pairs)


def main():
    raw = open(SNAPSHOT, "rb").read()
    data = json.loads(raw)
    sha = hashlib.sha256(raw).hexdigest()[:16]
    captured = datetime.datetime.fromtimestamp(data["scraped"], datetime.timezone.utc).date().isoformat()
    P = lambda ref, supplemental=0, verification="unverified": prov("page", f"pagescrape:{ref}", captured, supplemental, verification)  # noqa: E731
    D = lambda ref, verification="unverified": prov("derived", ref, captured, 0, verification)  # noqa: E731

    sources = [s for s in read_csv("sources") if s["source_id"] not in ("pagescrape", "sleeper_ids")]
    sources += [
        {"source_id": "pagescrape", "tier": "page",
         "description": "Yahoo league pages (home, standings, teams, draft results, record book, 12 team schedules per season) "
                        "saved with the commissioner's signed-in session and parsed by pipeline/page_capture/parse-yahoo-pages.py",
         "location": "yahoo-archive/data/source/yahooHistory.page-scrape.json (from gplg-it/the-league@7f4ab11 src/lib/data/yahooHistory.json)",
         "snapshot": f"sha256:{sha} scraped {captured}"},
        {"source_id": "sleeper_ids", "tier": "page",
         "description": "Sleeper usernames for current managers, as configured on the site",
         "location": "src/lib/utils/leagueInfo.js (managers)", "snapshot": "branch base 636f7fb"},
    ]
    if not any(s["source_id"] == "yahoo_api" for s in sources):
        sources.append({"source_id": "yahoo_api", "tier": "api",
                        "description": "Yahoo Fantasy Sports API v2, captured by pipeline/yahoo_api_extract.py (raw responses in data/raw/api, git-ignored)",
                        "location": "https://fantasysports.yahooapis.com/fantasy/v2/", "snapshot": "not yet captured"})
    write_csv("sources", sorted(sources, key=lambda s: s["source_id"]))

    usernames = sleeper_usernames()
    seasons, teams, standings, matchups, picks, records = [], [], [], [], [], []
    nick_seen = defaultdict(list)
    unresolved = []

    for si, s in enumerate(data["seasons"]):
        y = s["year"]
        base = f"seasons[{si}]"
        by_team = {}
        for i, r in enumerate(s["standings"]):
            by_team[norm(r["team"])] = r["key"]
            nick_seen[r["key"]].append(r["manager"])

        def key_of(team, where):
            k = by_team.get(norm(team))
            if not k:
                unresolved.append((y, where, team))
            return k

        # Season-level facts recomputed from the weekly games, used to grade standings
        games = defaultdict(lambda: [0, 0, 0, 0.0, 0.0])
        for m in s["matchups"]:
            for me, ms, ts in ((m["home"], m["homeScore"], m["awayScore"]), (m["away"], m["awayScore"], m["homeScore"])):
                g = games[norm(me)]
                g[0 if ms > ts else 1 if ms < ts else 2] += 1
                g[3] += ms
                g[4] += ts

        seeds = {}
        for b in s["bracket"]:
            for side in ("a", "b"):
                seeds[norm(b[side]["team"])] = b[side]["seed"]

        for i, r in enumerate(s["standings"]):
            g = games.get(norm(r["team"]))
            ok = bool(g) and (g[0], g[1], g[2]) == (r["w"], r["l"], r["t"]) and abs(g[3] - r["pf"]) < 0.05 and abs(g[4] - r["pa"]) < 0.05
            standings.append({
                "season": y, "manager_key": r["key"], "team_name": r["team"], "final_rank": r["rank"],
                "playoff_seed": seeds.get(norm(r["team"])) if r["playoffs"] else None,
                "wins": r["w"], "losses": r["l"], "ties": r["t"], "points_for": r["pf"], "points_against": r["pa"],
                "streak": r["streak"], "made_playoffs": 1 if r["playoffs"] else 0,
                **P(f"{base}.standings[{i}]; playoff_seed from {base}.bracket", verification="reconciled" if ok else "unverified"),
            })
            teams.append({
                "season": y, "manager_key": r["key"], "team_name": r["team"], "yahoo_nickname": r["manager"],
                "moves": r.get("moves"), "trades": r.get("trades"),
                **P(f"{base}.standings[{i}] (moves, trades from the Teams page)"),
            })

        season_ok = all(
            (lambda g, r: bool(g) and (g[0], g[1], g[2]) == (r["w"], r["l"], r["t"]) and abs(g[3] - r["pf"]) < 0.05 and abs(g[4] - r["pa"]) < 0.05)
            (games.get(norm(r["team"])), r) for r in s["standings"])
        for i, m in enumerate(s["matchups"]):
            a, b = key_of(m["home"], "matchups"), key_of(m["away"], "matchups")
            winner = a if m["homeScore"] > m["awayScore"] else b if m["awayScore"] > m["homeScore"] else None
            matchups.append({
                "season": y, "week": m["week"], "game_type": "regular", "round": "",
                "team_a_manager_key": a, "team_a_name": m["home"], "team_a_points": m["homeScore"],
                "team_b_manager_key": b, "team_b_name": m["away"], "team_b_points": m["awayScore"],
                "winner_manager_key": winner,
                **P(f"{base}.matchups[{i}] (team schedule pages)", verification="reconciled" if season_ok else "unverified"),
            })
        for i, bk in enumerate(s["bracket"]):
            if not isinstance(bk["a"]["score"], (int, float)) or not isinstance(bk["b"]["score"], (int, float)):
                continue
            a, b = key_of(bk["a"]["team"], "bracket"), key_of(bk["b"]["team"], "bracket")
            sa, sb = bk["a"]["score"], bk["b"]["score"]
            matchups.append({
                "season": y, "week": bk["week"],
                "game_type": "playoff" if bk["round"] in ("Quarterfinal", "Semifinal", "Final", "Championship") else "placement",
                "round": bk["round"],
                "team_a_manager_key": a, "team_a_name": bk["a"]["team"], "team_a_seed": bk["a"]["seed"], "team_a_points": sa,
                "team_b_manager_key": b, "team_b_name": bk["b"]["team"], "team_b_seed": bk["b"]["seed"], "team_b_points": sb,
                "winner_manager_key": a if sa > sb else b if sb > sa else None,
                **P(f"{base}.bracket[{i}]"),
            })

        n = s.get("teams") or len(s["standings"])
        for i, p in enumerate(s["draft"]):
            picks.append({
                "season": y, "round": p["round"], "pick_in_round": p["pick"], "overall_pick": (p["round"] - 1) * n + p["pick"],
                "manager_key": key_of(p["team"], "draft"), "team_name": p["team"], "player_name": p["player"],
                **P(f"{base}.draft[{i}]; overall_pick derived"),
            })

        team_names = {norm(t) for t in by_team}
        for i, rec in enumerate(s["records"]):
            flag = ""
            if norm(rec["category"]) in team_names:
                flag = "category is a team name: section heading likely misparsed"
            holder_key = by_team.get(norm(rec["holder"]))
            records.append({
                "season": y, "row_no": i + 1, "category": rec["category"], "record": rec["record"],
                "holder": rec["holder"], "holder_manager_key": holder_key, "value": rec["value"], "parse_flag": flag,
                **P(f"{base}.records[{i}]", supplemental=1),
            })

        pod = s.get("podium") or {}
        weeks_played = {r["w"] + r["l"] + r["t"] for r in s["standings"]}
        playoff_weeks = [b["week"] for b in s["bracket"] if b.get("week")]
        seasons.append({
            "season": y, "yahoo_league_id": s.get("leagueId"), "league_url": s.get("url"), "league_name": "The League",
            "num_teams": n,
            "regular_season_weeks": weeks_played.pop() if len(weeks_played) == 1 else None,
            "playoff_start_week": min(playoff_weeks) if playoff_weeks else None,
            "playoff_teams": sum(1 for r in s["standings"] if r["playoffs"]),
            "champion_manager_key": by_team.get(norm(pod.get("first", ""))),
            "runner_up_manager_key": by_team.get(norm(pod.get("second", ""))),
            "third_place_manager_key": by_team.get(norm(pod.get("third", ""))),
            **D(f"pagescrape:{base} (league id/url from page list; weeks = W+L+T of every team; playoff start = first bracket week; "
                f"playoff teams = standings rows flagged playoffs; podium names resolved to manager_key; league_name from the Yahoo history list filter)"),
        })

    managers = []
    sid_by_key = {k: v.get("sleeperID") for k, v in data["managers"].items()}
    for k, v in sorted(data["managers"].items()):
        sid = v.get("sleeperID")
        seen = list(dict.fromkeys(nick_seen.get(k, [])))
        managers.append({
            "manager_key": k, "display_name": v["name"], "yahoo_nicknames": "|".join(seen),
            "sleeper_user_id": sid, "sleeper_username": usernames.get(sid) if sid else None,
            "site_manager_id": sid or SITE_ID_OVERRIDES.get(k) or f"yahoo_{k}",
            "first_season": min(v["seasons"]), "last_season": max(v["seasons"]), "seasons_played": len(v["seasons"]),
            **P(f"managers.{k} (email-matched key; display name and Sleeper link from the parser's private alias file); "
                f"sleeper_username from src/lib/utils/leagueInfo.js; site_manager_id derived"),
        })

    replace_rows("seasons", "pagescrape:", seasons)
    replace_rows("managers", "pagescrape:", managers)
    replace_rows("teams", "pagescrape:", teams)
    replace_rows("standings", "pagescrape:", standings)
    replace_rows("matchups", "pagescrape:", matchups)
    replace_rows("draft_picks", "pagescrape:", picks)
    replace_rows("record_book", "pagescrape:", records)

    print(f"seasons {len(seasons)}, managers {len(managers)}, team-seasons {len(teams)}, standings {len(standings)}, "
          f"games {len(matchups)}, picks {len(picks)}, record-book rows {len(records)}")
    if unresolved:
        print(f"UNRESOLVED team names: {len(unresolved)}")
        for u in unresolved[:30]:
            print("  ", u)
    missing_sleeper = [m["manager_key"] for m in managers if not sid_by_key.get(m["manager_key"])]
    print("managers without a Sleeper id:", missing_sleeper)


if __name__ == "__main__":
    main()
