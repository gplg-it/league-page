#!/usr/bin/env python3
"""
Yahoo Fantasy Sports API v2 extractor for The League (rel. 1.01).

Fetches every season of The League from the Yahoo API into a raw response
cache, then parses the cache offline into the archive's CSV tables with
source_tier=api. Fetching and parsing are separate on purpose: Yahoo's JSON is
irregular, and keeping the raw responses means a parsing fix never needs a
second round of requests.

Run it on your own computer (Yahoo's API is not reachable from Claude's cloud
workspace, and it needs your Yahoo sign-in). Python 3.9+, standard library only.

  1. Create a Yahoo app at https://developer.yahoo.com/apps/create/
     - Application type: Installed Application; redirect URI: oob
     - API permissions: Fantasy Sports, Read
  2. export YAHOO_CLIENT_ID=...  YAHOO_CLIENT_SECRET=...
  3. python3 yahoo-archive/pipeline/yahoo_api_extract.py auth       # open URL, paste code once
  4. python3 yahoo-archive/pipeline/yahoo_api_extract.py discover   # finds every season's league key
  5. python3 yahoo-archive/pipeline/yahoo_api_extract.py fetch      # resumable; ~2,700 requests in all
  6. python3 yahoo-archive/pipeline/yahoo_api_extract.py parse      # writes source_tier=api rows
  7. python3 yahoo-archive/pipeline/build_db.py                     # reconcile, validate, build the database

Useful options: fetch --season 2018 ; fetch --only scoreboard ; dump <cache-file> (prints the
normalized structure of one cached response, for debugging the parser).

Raw cache and token: yahoo-archive/data/raw/api/ (git-ignored; holds your token).

What the API does not give (see audit/01_api_vs_pages_coverage.md): the record book,
Yahoo-written matchup recaps, any league message board, and trade offers that were
never executed (Yahoo exposes pending trades only for the signed-in team, while pending).
"""
import base64
import datetime
import glob
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import FIRST_YAHOO_SEASON, LAST_YAHOO_SEASON, RAW_DIR, prov, read_csv, replace_rows  # noqa: E402

API = "https://fantasysports.yahooapis.com/fantasy/v2/"
AUTH_URL = "https://api.login.yahoo.com/oauth2/request_auth"
TOKEN_URL = "https://api.login.yahoo.com/oauth2/get_token"
CACHE = os.path.join(RAW_DIR, "api")
TOKEN_FILE = os.path.join(CACHE, "token.json")
LEAGUES_FILE = os.path.join(CACHE, "leagues.json")
PAUSE = float(os.environ.get("YAHOO_PAUSE", "1.0"))   # seconds between requests
REF = "yahoo_api:"


# ---------------------------------------------------------------- auth / http

def _client():
    cid, sec = os.environ.get("YAHOO_CLIENT_ID"), os.environ.get("YAHOO_CLIENT_SECRET")
    if not cid or not sec:
        sys.exit("Set YAHOO_CLIENT_ID and YAHOO_CLIENT_SECRET (see the header of this file).")
    return cid, sec


def _token_request(fields):
    cid, sec = _client()
    body = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST", headers={
        "Authorization": "Basic " + base64.b64encode(f"{cid}:{sec}".encode()).decode(),
        "Content-Type": "application/x-www-form-urlencoded",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        tok = json.loads(r.read())
    tok["obtained_at"] = int(time.time())
    os.makedirs(CACHE, exist_ok=True)
    with open(TOKEN_FILE, "w") as fh:
        json.dump(tok, fh)
    os.chmod(TOKEN_FILE, 0o600)
    return tok


def cmd_auth(_args):
    cid, _ = _client()
    url = AUTH_URL + "?" + urllib.parse.urlencode({"client_id": cid, "redirect_uri": "oob", "response_type": "code", "language": "en-us"})
    print("Open this URL, sign in with the Yahoo account that played in The League, and approve:\n\n" + url + "\n")
    code = input("Paste the code Yahoo shows you: ").strip()
    _token_request({"grant_type": "authorization_code", "redirect_uri": "oob", "code": code})
    print("Saved token to", TOKEN_FILE)


def _access_token():
    if not os.path.exists(TOKEN_FILE):
        sys.exit("No token yet. Run: yahoo_api_extract.py auth")
    tok = json.load(open(TOKEN_FILE))
    if time.time() > tok["obtained_at"] + int(tok.get("expires_in", 3600)) - 120:
        tok = _token_request({"grant_type": "refresh_token", "redirect_uri": "oob", "refresh_token": tok["refresh_token"]})
    return tok["access_token"]


def get(path):
    """GET an API path (JSON). Retries on throttling (Yahoo answers 999 or 429) and refreshes on 401."""
    url = API + path + ("&" if "?" in path else "?") + "format=json"
    for attempt in range(6):
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + _access_token()})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 0:
                tok = json.load(open(TOKEN_FILE))
                tok["obtained_at"] = 0
                json.dump(tok, open(TOKEN_FILE, "w"))
                continue
            if e.code in (429, 999, 500, 502, 503):
                wait = 60 * (attempt + 1)
                print(f"  HTTP {e.code}; waiting {wait}s", flush=True)
                time.sleep(wait)
                continue
            body = e.read().decode(errors="replace")[:300]
            raise RuntimeError(f"HTTP {e.code} for {path}: {body}")
        except urllib.error.URLError as e:
            time.sleep(10 * (attempt + 1))
            last = e
    raise RuntimeError(f"gave up on {path}")


def cache_path(season, name):
    return os.path.join(CACHE, str(season), re.sub(r"[^A-Za-z0-9_.=-]+", "_", name) + ".json")


def fetch_cached(season, name, path, force=False):
    p = cache_path(season, name)
    if os.path.exists(p) and not force:
        return json.load(open(p))
    data = get(path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as fh:
        json.dump({"_path": path, "_fetched": datetime.date.today().isoformat(), "data": data}, fh)
    time.sleep(PAUSE)
    return {"_path": path, "data": data}


# ---------------------------------------------------------------- normalizer

def _is_digit_key(k):
    return isinstance(k, str) and k.isdigit()


def y(x):
    """Turn Yahoo's JSON into plain dicts and lists.

    Yahoo wraps collections as {"0": {...}, "1": {...}, "count": n}, splits a
    resource's fields into a list of one-key dicts, and wraps sub-resources in
    numbered keys. Rules: a dict of digit keys plus "count" becomes a list; any
    other digit-keyed wrapper is merged into its parent; a list of dicts whose
    keys never repeat is merged into one dict; a list of dicts sharing one key
    (e.g. [{"stat": ...}, {"stat": ...}]) becomes the list of their values."""
    if isinstance(x, dict):
        keys = list(x.keys())
        if "count" in keys and all(_is_digit_key(k) or k == "count" for k in keys):
            return [y(x[k]) for k in sorted((k for k in keys if _is_digit_key(k)), key=int)]
        out = {}
        for k, v in x.items():
            if _is_digit_key(k) and isinstance(v, dict):
                merged = y(v)
                if isinstance(merged, dict):
                    out.update(merged)
                    continue
            out[k] = y(v)
        return out
    if isinstance(x, list):
        items = []
        for el in x:
            el = y(el)
            if el in ([], {}, None):
                continue
            if isinstance(el, list) and all(isinstance(e, dict) for e in el):
                items.extend(el)
            else:
                items.append(el)
        if items and all(isinstance(e, dict) for e in items):
            allkeys = [k for e in items for k in e]
            if len(allkeys) == len(set(allkeys)):
                merged = {}
                for e in items:
                    merged.update(e)
                return merged
            if all(len(e) == 1 for e in items) and len({next(iter(e)) for e in items}) == 1:
                return [next(iter(e.values())) for e in items]
        return items
    return x


def as_list(v, item=None):
    """A collection that may have collapsed to one element: always return a list of the items."""
    if v is None:
        return []
    if isinstance(v, dict):
        if item and item in v and len(v) == 1:
            v = v[item]
            return v if isinstance(v, list) else [v]
        return [v]
    return [e[item] if item and isinstance(e, dict) and set(e) == {item} else e for e in v]


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def norm(name):
    name = unicodedata.normalize("NFC", name or "")
    name = re.sub(r"[-]", "", name).replace("️", "").replace("‍", "").replace("’", "'")
    return re.sub(r"\s+", " ", name).strip().lower()


# ---------------------------------------------------------------- discover / fetch

def cmd_discover(_args):
    """Find every NFL league the signed-in user belonged to and match The League's seasons by league id."""
    raw = get("users;use_login=1/games;game_codes=nfl/leagues")
    os.makedirs(CACHE, exist_ok=True)
    json.dump(raw, open(os.path.join(CACHE, "users_games_leagues.json"), "w"))
    doc = y(raw)["fantasy_content"]
    users = as_list(doc.get("users"), "user")
    found = []
    for u in users:
        for g in as_list(u.get("games"), "game"):
            for lg in as_list(g.get("leagues"), "league"):
                found.append({"season": int(g.get("season") or lg.get("season")), "game_key": str(g.get("game_key")),
                              "league_key": lg.get("league_key"), "league_id": str(lg.get("league_id")), "name": lg.get("name"),
                              "renew": lg.get("renew"), "renewed": lg.get("renewed")})
    page_ids = {r["season"]: r["yahoo_league_id"] for r in read_csv("seasons") if r["source_tier"] in ("page", "derived")}
    leagues = {}
    for f in found:
        if page_ids.get(str(f["season"])) == f["league_id"]:
            leagues[f["season"]] = f
    missing = [s for s in range(FIRST_YAHOO_SEASON, LAST_YAHOO_SEASON + 1) if s not in leagues]
    json.dump({str(k): v for k, v in sorted(leagues.items())}, open(LEAGUES_FILE, "w"), indent=1)
    print(f"Matched {len(leagues)} seasons of The League by league id. Saved {LEAGUES_FILE}.")
    if missing:
        print("Not matched (league id not in your Yahoo account's list):", missing)
        print("All NFL leagues found:", [(f['season'], f['league_id'], f['name']) for f in found])


def _leagues():
    if not os.path.exists(LEAGUES_FILE):
        sys.exit("Run: yahoo_api_extract.py discover")
    return {int(k): v for k, v in json.load(open(LEAGUES_FILE)).items()}


def cmd_fetch(args):
    only = args.get("only")
    force = args.get("force", False)
    for season, lg in sorted(_leagues().items()):
        if args.get("season") and season != int(args["season"]):
            continue
        lk = lg["league_key"]
        print(f"{season} {lk}", flush=True)
        want = lambda part: not only or only == part  # noqa: E731
        meta = y(fetch_cached(season, "league_settings", f"league/{lk}/settings", force)["data"])["fantasy_content"]["league"]
        start_week, end_week = int(meta.get("start_week", 1)), int(meta.get("end_week", 17))
        if want("standings"):
            fetch_cached(season, "league_standings", f"league/{lk}/standings", force)
        if want("teams"):
            fetch_cached(season, "league_teams", f"league/{lk}/teams", force)
        if want("draft"):
            fetch_cached(season, "league_draftresults", f"league/{lk}/draftresults", force)
        if want("transactions"):
            seen, start = set(), 0
            while True:
                d = fetch_cached(season, f"league_transactions_start={start}", f"league/{lk}/transactions;start={start};count=25", force)
                tx = as_list(y(d["data"])["fantasy_content"]["league"].get("transactions"), "transaction")
                keys = {t.get("transaction_key") for t in tx if isinstance(t, dict)}
                if not tx or keys <= seen:
                    break
                seen |= keys
                if len(tx) < 25:
                    break
                start += 25
        for w in range(start_week, end_week + 1):
            if want("scoreboard"):
                fetch_cached(season, f"scoreboard_week={w}", f"league/{lk}/scoreboard;week={w}", force)
        if want("rosters"):
            teams = as_list(y(fetch_cached(season, "league_teams", f"league/{lk}/teams")["data"])["fantasy_content"]["league"].get("teams"), "team")
            for t in teams:
                tk = t["team_key"]
                for w in range(start_week, end_week + 1):
                    fetch_cached(season, f"roster_{tk}_week={w}", f"team/{tk}/roster;week={w}/players/stats;type=week;week={w}", force)
    print("Fetch complete. Next: yahoo_api_extract.py parse")


# ---------------------------------------------------------------- parse

def _guid_hash(guid):
    return "g:" + hashlib.sha256((guid or "").encode()).hexdigest()[:12] if guid else None


def cmd_parse(_args):
    page_teams = {}  # (season, normalized team name) -> manager_key
    for r in read_csv("teams"):
        if r["source_tier"] == "page":
            page_teams[(int(r["season"]), norm(r["team_name"]))] = r["manager_key"]
    out = {t: [] for t in ("seasons", "teams", "standings", "matchups", "draft_picks", "league_settings",
                           "scoring_rules", "roster_positions", "weekly_lineups", "transactions", "transaction_players")}
    unmatched = []

    for season, lg in sorted(_leagues().items()):
        def load(name):
            p = cache_path(season, name)
            if not os.path.exists(p):
                return None, None
            c = json.load(open(p))
            return y(c["data"])["fantasy_content"], c
        A = lambda c, extra="": prov("api", REF + c["_path"] + extra, c.get("_fetched", ""), 0)  # noqa: E731

        doc, c = load("league_settings")
        if not doc:
            continue
        league = doc["league"]
        settings = league.get("settings") or {}
        out["seasons"].append({
            "season": season, "yahoo_league_id": league.get("league_id"), "league_url": league.get("url"),
            "game_key": lg["game_key"], "league_key": league.get("league_key"), "league_name": league.get("name"),
            "num_teams": league.get("num_teams"), "playoff_start_week": settings.get("playoff_start_week"),
            "playoff_teams": settings.get("num_playoff_teams"),
            "regular_season_weeks": (int(settings["playoff_start_week"]) - int(league.get("start_week", 1)))
            if settings.get("playoff_start_week") else None,
            **A(c, " (regular_season_weeks = playoff_start_week - start_week)"),
        })
        for k, v in settings.items():
            if k in ("roster_positions", "stat_categories", "stat_modifiers"):
                continue
            out["league_settings"].append({"season": season, "setting_key": k,
                                           "setting_value": json.dumps(v) if isinstance(v, (dict, list)) else v, **A(c)})
        for rp in as_list(settings.get("roster_positions"), "roster_position"):
            out["roster_positions"].append({"season": season, "position": rp.get("position"), "count": rp.get("count"),
                                            "is_starting": rp.get("is_starting_position"), **A(c)})
        names = {}
        for st in as_list((settings.get("stat_categories") or {}).get("stats"), "stat"):
            names[str(st.get("stat_id"))] = (st.get("name"), st.get("display_name"))
        for st in as_list((settings.get("stat_modifiers") or {}).get("stats"), "stat"):
            sid = str(st.get("stat_id"))
            out["scoring_rules"].append({"season": season, "stat_id": sid, "stat_name": names.get(sid, (None,))[0],
                                         "display_name": names.get(sid, (None, None))[1], "points": num(st.get("value")),
                                         "bonuses": json.dumps(st["bonuses"]) if st.get("bonuses") else None, **A(c)})

        # teams: map Yahoo team_key -> manager_key via the page team names for that season
        key_of = {}
        doc, c = load("league_teams")
        for t in as_list((doc or {}).get("league", {}).get("teams"), "team"):
            mk = page_teams.get((season, norm(t.get("name"))))
            if not mk:
                unmatched.append((season, t.get("name")))
            key_of[t["team_key"]] = mk
            mgrs = as_list(t.get("managers"), "manager")
            m0 = mgrs[0] if mgrs else {}
            logo = as_list(t.get("team_logos"), "team_logo")
            out["teams"].append({
                "season": season, "manager_key": mk, "yahoo_team_id": t.get("team_id"), "team_key": t["team_key"],
                "team_name": t.get("name"), "yahoo_nickname": m0.get("nickname"), "moves": t.get("number_of_moves"),
                "trades": t.get("number_of_trades"), "waiver_priority": t.get("waiver_priority"),
                "faab_balance": t.get("faab_balance"), "logo_url": logo[0].get("url") if logo else None,
                **A(c, f" team {t['team_key']}; manager guid {_guid_hash(m0.get('guid'))}"
                       f"{'; commissioner' if str(m0.get('is_commissioner')) == '1' else ''}"),
            })
            if str(m0.get("is_commissioner")) == "1":
                out["seasons"][-1]["commissioner_manager_key"] = mk
        mk = lambda tk: key_of.get(tk)  # noqa: E731

        doc, c = load("league_standings")
        for t in as_list((doc or {}).get("league", {}).get("standings", {}).get("teams"), "team"):
            ts = t.get("team_standings") or {}
            ot = ts.get("outcome_totals") or {}
            stk = ts.get("streak") or {}
            out["standings"].append({
                "season": season, "manager_key": mk(t["team_key"]), "team_name": t.get("name"),
                "final_rank": ts.get("rank"), "playoff_seed": ts.get("playoff_seed"),
                "wins": ot.get("wins"), "losses": ot.get("losses"), "ties": ot.get("ties"),
                "points_for": num(ts.get("points_for")), "points_against": num(ts.get("points_against")),
                "streak": f"{'W' if stk.get('type') == 'win' else 'L' if stk.get('type') == 'loss' else 'T'}-{stk.get('value')}" if stk else None,
                "made_playoffs": 1 if ts.get("playoff_seed") else 0, **A(c),
            })

        for p in sorted(glob.glob(os.path.join(CACHE, str(season), "scoreboard_week=*.json"))):
            c = json.load(open(p))
            sb = y(c["data"])["fantasy_content"]["league"].get("scoreboard") or {}
            for m in as_list(sb.get("matchups"), "matchup"):
                sides = as_list(m.get("teams"), "team")
                if len(sides) != 2:
                    continue
                a, b = sides
                pa, pb = num((a.get("team_points") or {}).get("total")), num((b.get("team_points") or {}).get("total"))
                playoff, consolation = str(m.get("is_playoffs")) == "1", str(m.get("is_consolation")) == "1"
                out["matchups"].append({
                    "season": season, "week": int(m.get("week") or sb.get("week")),
                    "game_type": "placement" if consolation else "playoff" if playoff else "regular", "round": "",
                    "team_a_manager_key": mk(a["team_key"]), "team_a_name": a.get("name"), "team_a_points": pa,
                    "team_a_projected": num((a.get("team_projected_points") or {}).get("total")),
                    "team_b_manager_key": mk(b["team_key"]), "team_b_name": b.get("name"), "team_b_points": pb,
                    "team_b_projected": num((b.get("team_projected_points") or {}).get("total")),
                    "winner_manager_key": mk(m.get("winner_team_key")) if m.get("winner_team_key") else None, **A(c),
                })

        doc, c = load("league_draftresults")
        n = int(league.get("num_teams") or 12)
        for d in as_list((doc or {}).get("league", {}).get("draft_results"), "draft_result"):
            rnd, pick = int(d.get("round")), int(d.get("pick"))
            out["draft_picks"].append({
                "season": season, "round": rnd, "pick_in_round": pick - (rnd - 1) * n if pick > n else pick,
                "overall_pick": pick if pick > n or rnd == 1 else (rnd - 1) * n + pick,
                "manager_key": mk(d.get("team_key")), "player_key": d.get("player_key"), "cost": num(d.get("cost")),
                **A(c, " (Yahoo 'pick' is the overall pick number)"),
            })

        for p in sorted(glob.glob(os.path.join(CACHE, str(season), "league_transactions_start=*.json"))):
            c = json.load(open(p))
            for t in as_list(y(c["data"])["fantasy_content"]["league"].get("transactions"), "transaction"):
                tkey = t.get("transaction_key")
                out["transactions"].append({
                    "season": season, "transaction_key": tkey, "transaction_id": t.get("transaction_id"),
                    "type": t.get("type"), "status": t.get("status"), "timestamp": t.get("timestamp"),
                    "trader_manager_key": mk(t.get("trader_team_key")), "tradee_manager_key": mk(t.get("tradee_team_key")),
                    "faab_bid": num(t.get("faab_bid")), "trade_note": t.get("trade_note"), **A(c),
                })
                for pl in as_list(t.get("players"), "player"):
                    for td in as_list(pl.get("transaction_data")):
                        out["transaction_players"].append({
                            "season": season, "transaction_key": tkey, "player_key": pl.get("player_key"),
                            "player_name": (pl.get("name") or {}).get("full"), "action": td.get("type"),
                            "source_type": td.get("source_type"), "source_manager_key": mk(td.get("source_team_key")),
                            "destination_type": td.get("destination_type"),
                            "destination_manager_key": mk(td.get("destination_team_key")), **A(c),
                        })

        for p in sorted(glob.glob(os.path.join(CACHE, str(season), "roster_*_week=*.json"))):
            c = json.load(open(p))
            team = y(c["data"])["fantasy_content"]["team"]
            roster = team.get("roster") or {}
            week = int(re.search(r"week=(\d+)", c["_path"]).group(1))
            for pl in as_list(roster.get("players"), "player"):
                sel = pl.get("selected_position") or {}
                pos = sel.get("position") if isinstance(sel, dict) else None
                elig = as_list(pl.get("eligible_positions"), "position")
                out["weekly_lineups"].append({
                    "season": season, "week": week, "manager_key": mk(team.get("team_key")),
                    "player_key": pl.get("player_key"), "player_name": (pl.get("name") or {}).get("full"),
                    "nfl_team": pl.get("editorial_team_abbr"),
                    "eligible_positions": "|".join(e if isinstance(e, str) else str(e) for e in elig),
                    "selected_position": pos, "is_starter": 0 if pos in ("BN", "IR") else 1 if pos else None,
                    "points": num((pl.get("player_points") or {}).get("total")), **A(c),
                })

    for table, rows in out.items():
        replace_rows(table, REF, rows)
        print(f"{table}: {len(rows)} api rows")
    if unmatched:
        print("API teams whose names did not match a page team name (manager_key left blank):", unmatched)


def cmd_dump(args):
    c = json.load(open(args["file"]))
    print(json.dumps(y(c["data"]), indent=1)[:20000])


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("auth", "discover", "fetch", "parse", "dump"):
        print(__doc__)
        sys.exit(1)
    cmd, rest = sys.argv[1], sys.argv[2:]
    args = {}
    i = 0
    while i < len(rest):
        if rest[i] == "--season":
            args["season"] = rest[i + 1]; i += 2
        elif rest[i] == "--only":
            args["only"] = rest[i + 1]; i += 2
        elif rest[i] == "--force":
            args["force"] = True; i += 1
        else:
            args["file"] = rest[i]; i += 1
    {"auth": cmd_auth, "discover": cmd_discover, "fetch": cmd_fetch, "parse": cmd_parse, "dump": cmd_dump}[cmd](args)


if __name__ == "__main__":
    main()
