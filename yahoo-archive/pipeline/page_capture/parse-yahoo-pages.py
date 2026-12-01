#!/usr/bin/env python3
# ---------------------------------------------------------------------------
# Copied into yahoo-archive/ (rel. 1.01) from gplg-it/the-league@7f4ab11 scripts/.
# Only the paths were changed: raw pages and private files now live under
# yahoo-archive/data/raw/ (git-ignored), and the parsed output is written to
# yahoo-archive/data/source/yahooHistory.page-scrape.json. Run from any directory.
# Then: python3 yahoo-archive/pipeline/import_page_scrape.py
# ---------------------------------------------------------------------------
"""
Turn the raw Yahoo league pages saved by scrape-yahoo-league-data.py into
src/lib/data/yahooHistory.json: full standings, playoff brackets, podiums,
drafts and record-book entries for every season, plus a manager index that
links the same person across seasons (team names change every year).

    python3 scripts/parse-yahoo-pages.py

Managers are matched across seasons by the email on Yahoo's Managers page,
but emails are NEVER written to the output. Each manager gets a stable key
(m01, m02, ...) and a display name (their most recent Yahoo nickname), which
you can override in scripts/league-data/manager-aliases.json:

    { "m03": { "name": "Ramez", "sleeperID": "872724112974475264" },
      "m14": { "mergeInto": "m04" } }   # same person under a second email

sleeperID links the Yahoo manager to a Sleeper user so all-time stats can
span both eras.
"""
import glob
import json
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # yahoo-archive/
PAGES_DIR = os.path.join(ROOT, "data", "raw", "league-data", "yahoo-pages")
LEAGUES_FILE = os.path.join(ROOT, "data", "raw", "league-data", "yahoo-leagues.json")
ALIASES_FILE = os.path.join(ROOT, "data", "raw", "league-data", "manager-aliases.json")
KEYS_FILE = os.path.join(ROOT, "data", "raw", "league-data", "manager-keys.json")  # email -> key, private
OUT = os.path.join(ROOT, "data", "source", "yahooHistory.page-scrape.json")
EXCLUDE_YEARS = {2024}

ROLE_SUFFIXES = ["Commissioner", "Co-Cmmissioner", "Co-Commissioner", "League Commissioner"]


def read(year, name):
    p = os.path.join(PAGES_DIR, str(year), f"{name}.txt")
    return open(p).read() if os.path.exists(p) else ""


def lines(text):
    return [l.rstrip() for l in text.splitlines() if l.strip()]


def clean_manager(nick):
    nick = nick.strip()
    for suffix in sorted(ROLE_SUFFIXES, key=len, reverse=True):
        if nick.endswith(suffix) and len(nick) > len(suffix):
            nick = nick[: -len(suffix)].strip()
    return nick


def num(s):
    try:
        return float(s.replace(",", ""))
    except Exception:
        return None


import unicodedata


def norm(name):
    """Normalize a team name for matching across pages (emoji variants, spacing)."""
    name = unicodedata.normalize("NFC", name or "")
    name = strip_pua(name).replace("\ufe0f", "").replace("\u200d", "")
    return re.sub(r"\s+", " ", name).strip().lower()


def strip_pua(name):
    """Yahoo appends private-use glyphs (e.g. a trophy icon) to podium team names."""
    return re.sub(r"[\ue000-\uf8ff]", "", name or "").strip()


def parse_teams(text):
    """Team Name / Manager / Email / [Waiver Budget] / Waiver Priority / Moves / Trades"""
    out = {}
    for l in lines(text):
        cols = [c.strip() for c in l.split("\t")]
        if len(cols) < 5 or not ("@" in cols[2] or cols[2] == "--hidden--"):
            continue
        if cols[0] in ("Co-Manager", "Team Name"):
            continue
        out[norm(cols[0])] = {
            "manager": clean_manager(cols[1]),
            "email": cols[2].lower() if "@" in cols[2] else None,
            "moves": int(cols[-2]) if cols[-2].isdigit() else None,
            "trades": int(cols[-1]) if cols[-1].isdigit() else None,
        }
    return out


def parse_standings(text):
    rows = []
    for l in lines(text):
        m = re.match(r"^\*?(\d+)\t\s*(.+?)\t(\d+)-(\d+)-(\d+)\t([\d.,]+)\t([\d.,]+)\t([WL]-\d+|-)?", l)
        if not m:
            continue
        cols = l.split("\t")
        rows.append({
            "rank": int(m.group(1)),
            "team": strip_pua(m.group(2)),
            "w": int(m.group(3)), "l": int(m.group(4)), "t": int(m.group(5)),
            "pf": num(m.group(6)), "pa": num(m.group(7)),
            "streak": (m.group(8) or "").strip() or None,
            "playoffs": l.startswith("*"),
            "moves": int(cols[-1]) if cols[-1].strip().isdigit() else None,
        })
    return rows


def parse_podium(text):
    ls = lines(text)
    for i, l in enumerate(ls):
        if l.replace(" ", "").startswith("1stPlace\t2ndPlace") and i + 1 < len(ls):
            cols = ls[i + 1].split("\t")
            if len(cols) >= 3:
                return {"first": strip_pua(cols[0]), "second": strip_pua(cols[1]), "third": strip_pua(cols[2])}
    return None


def parse_champion_manager(text):
    m = re.search(r"1ST PLACE\s*(.+?)\nManager:\s*(.+)", text)
    return {"team": strip_pua(m.group(1)), "manager": clean_manager(m.group(2))} if m else None


def parse_bracket(text):
    """Playoff games: round title, then seed/team/score pairs."""
    ls = lines(text)
    games = []
    week = None
    i = 0
    rounds = ("Quarterfinal", "Semifinal", "Final", "3rd Place Game", "5th Place Game", "Championship")
    while i < len(ls):
        l = ls[i]
        wm = re.match(r"^Week (\d+):", l)
        if wm:
            week = int(wm.group(1))
        if l in rounds:
            rnd = l
            sides = []
            j = i + 1
            while j < len(ls) and len(sides) < 2:
                if ls[j] in rounds or re.match(r"^Week \d+:", ls[j]) or ls[j].startswith("Matchups"):
                    break
                if re.fullmatch(r"\d{1,2}", ls[j]) and j + 1 < len(ls):
                    seed = int(ls[j]); team = strip_pua(ls[j + 1]); j += 2
                    score = None
                    if j < len(ls) and re.fullmatch(r"[\d.]+", ls[j]):
                        score = float(ls[j]); j += 1
                    elif j < len(ls) and ls[j] == "Bye":
                        score = "bye"; j += 1
                    sides.append({"seed": seed, "team": team, "score": score})
                else:
                    j += 1
            if len(sides) == 2:
                games.append({"round": rnd, "week": week, "a": sides[0], "b": sides[1]})
            i = j
            continue
        i += 1
    return games


def parse_draft(text):
    picks = []
    rnd = None
    for l in lines(text):
        rm = re.match(r"^Round (\d+)$", l)
        if rm:
            rnd = int(rm.group(1)); continue
        pm = re.match(r"^(\d+)\.\t(.+?)\t(.+)$", l)
        if pm and rnd:
            picks.append({"round": rnd, "pick": int(pm.group(1)), "player": pm.group(2).strip(), "team": strip_pua(pm.group(3))})
    return picks


def parse_schedule(text):
    """Rows of 'Wk<tab>Opponent<tab>Result<tab>Score' for one team: [(week, opponent, my, opp)]"""
    rows = []
    for l in lines(text):
        m = re.match(r"^(\d+)\t\s*(.+?)\t(Win|Loss|Tie)\t([\d.]+) - ([\d.]+)", l)
        if m:
            rows.append((int(m.group(1)), strip_pua(m.group(2)), float(m.group(4)), float(m.group(5))))
    return rows


def parse_matchups(year, standings):
    """Combine every team's schedule page into one list of games with both team names.

    A schedule page doesn't name its own team, so the identity is recovered by
    finding the page whose row for the same week mirrors the scores."""
    pages = {}
    for f in glob.glob(os.path.join(PAGES_DIR, str(year), "sched_*.txt")):
        rows = parse_schedule(open(f).read())
        if rows:
            pages[f] = rows
    if not pages:
        return []
    # A schedule page does not name its own team. For each week, every other page whose row
    # mirrors this page's score names a candidate for "us". The true name is the one that
    # every week agrees on; a page with no single agreed name is left unidentified (and its
    # games dropped) rather than guessed. (rel. 1.01 fix: the earlier test compared the
    # opponent with itself, so a coincidental score pair could mislabel a page.)
    identity = {}
    for f, rows in pages.items():
        agreed = None
        for wk, opp, mine, theirs in rows:
            names = {norm(opp2) for g, other in pages.items() if g != f
                     for w2, opp2, m2, t2 in other
                     if w2 == wk and abs(m2 - theirs) < 0.001 and abs(t2 - mine) < 0.001}
            agreed = names if agreed is None else agreed & names
        if agreed and len(agreed) == 1:
            name = agreed.pop()
            identity[f] = next(o2 for g, other in pages.items() if g != f for _, o2, _, _ in other if norm(o2) == name)
        else:
            print(f"{year}: could not identify schedule page {os.path.basename(f)} ({len(agreed or [])} candidates); skipped")
    games = {}
    for f, rows in pages.items():
        me = identity.get(f)
        if not me:
            continue
        for wk, opp, mine, theirs in rows:
            key = (wk,) + tuple(sorted([norm(me), norm(opp)]))
            if key in games:
                continue
            games[key] = {"week": wk, "home": me, "away": opp, "homeScore": mine, "awayScore": theirs}
    known = {norm(r["team"]) for r in standings}
    out = [g for g in games.values() if norm(g["home"]) in known and norm(g["away"]) in known]
    return sorted(out, key=lambda g: (g["week"], g["home"]))


def parse_records(text):
    out = []
    section = None
    for l in lines(text):
        if "\t" not in l and l not in ("Record Book", "Head-To-Head", "Team Points", "Team Statistics"):
            section = l
            continue
        cols = l.split("\t")
        if len(cols) == 3 and cols[0] != "Record":
            out.append({"category": section, "record": cols[0].strip(), "holder": strip_pua(cols[1]), "value": cols[2].strip()})
    return out


leagues = json.load(open(LEAGUES_FILE)) if os.path.exists(LEAGUES_FILE) else {}
aliases = json.load(open(ALIASES_FILE)) if os.path.exists(ALIASES_FILE) else {}
email_keys = json.load(open(KEYS_FILE)) if os.path.exists(KEYS_FILE) else {}

# Pass 1: nickname -> email across all seasons (Yahoo hides some emails)
nick_to_email = {}
for year_dir in sorted(glob.glob(os.path.join(PAGES_DIR, "[0-9]" * 4))):
    for info in parse_teams(read(int(os.path.basename(year_dir)), "teams")).values():
        if info["email"]:
            nick_to_email.setdefault(info["manager"].lower(), info["email"])

seasons = []
manager_index = {}  # key -> {name, seasons: [...]}
for year_dir in sorted(glob.glob(os.path.join(PAGES_DIR, "[0-9]" * 4))):
    year = int(os.path.basename(year_dir))
    if year in EXCLUDE_YEARS:
        continue
    standings_txt = read(year, "standings") or read(year, "home")
    if not standings_txt:
        continue
    teams = parse_teams(read(year, "teams"))
    standings = parse_standings(standings_txt)
    if not standings:
        print(f"{year}: no standings rows parsed, skipping")
        continue

    # Stable manager keys from email (private); fall back to nickname
    for row in standings:
        info = teams.get(norm(row["team"]), {})
        nick = info.get("manager") or "Unknown"
        email = info.get("email") or (nick_to_email.get(nick.lower()) if info else None)
        if not email and info:
            email = f"hidden:{nick.lower()}"  # no email anywhere; key by nickname
        if email:
            if email not in email_keys:
                email_keys[email] = f"m{len(email_keys) + 1:02d}"
            key = email_keys[email]
        else:
            key = "nick:" + nick.lower()
        row["manager"] = nick
        row["key"] = key
        row["trades"] = info.get("trades")
        entry = manager_index.setdefault(key, {"name": nick, "seasons": []})
        entry["name"] = nick  # latest season wins (sorted ascending)
        entry["seasons"].append(year)

    home = read(year, "home")
    season = {
        "year": year,
        "leagueId": leagues.get(str(year), {}).get("league_id"),
        "url": leagues.get(str(year), {}).get("url"),
        "teams": len(standings),
        "standings": standings,
        "podium": parse_podium(home) or parse_podium(standings_txt),
        "champion": parse_champion_manager(home),
        "bracket": parse_bracket(home) or parse_bracket(read(year, "playoffs")),
        "draft": parse_draft(read(year, "draftresults")),
        "records": parse_records(read(year, "recordbook")),
        "matchups": parse_matchups(year, standings),
    }
    # Final finish from podium + bracket where possible; regular-season rank otherwise
    finish = {}
    if season["podium"]:
        finish[season["podium"]["first"]] = 1
        finish[season["podium"]["second"]] = 2
        finish[season["podium"]["third"]] = 3
    for row in standings:
        row["finish"] = finish.get(row["team"], row["rank"] if row["rank"] > 3 or not finish else None)
    seasons.append(season)
    print(f"{year}: {len(standings)} teams, champion {season['podium']['first'] if season['podium'] else '?'}, "
          f"{len(season['bracket'])} playoff games, {len(season['draft'])} draft picks, {len(season['records'])} records, "
          f"{len(season['matchups'])} weekly games")

# Merge duplicate people (e.g. a manager who used two emails) via {"mXX": {"mergeInto": "mYY"}}
merges = {k: v["mergeInto"] for k, v in aliases.items() if v.get("mergeInto")}
if merges:
    for s in seasons:
        for row in s["standings"]:
            row["key"] = merges.get(row["key"], row["key"])
    for src, dst in merges.items():
        if src in manager_index:
            target = manager_index.setdefault(dst, {"name": manager_index[src]["name"], "seasons": []})
            target["seasons"] = sorted(set(target["seasons"] + manager_index[src]["seasons"]))
            del manager_index[src]

# Apply display-name / Sleeper overrides
managers = {}
for key, entry in manager_index.items():
    override = aliases.get(key, {})
    managers[key] = {
        "name": override.get("name") or entry["name"],
        "sleeperID": override.get("sleeperID"),
        "seasons": sorted(set(entry["seasons"])),
    }

json.dump(email_keys, open(KEYS_FILE, "w"), indent=1)
json.dump({
    "scraped": int(time.time()),
    "source": "Yahoo Fantasy Football league pages, parsed by scripts/parse-yahoo-pages.py",
    "seasons": sorted(seasons, key=lambda s: s["year"]),
    "managers": managers,
}, open(OUT, "w"), indent=1, ensure_ascii=False)

out_text = open(OUT).read()
assert not re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", out_text), "email address leaked into site data"
print(f"Wrote {OUT}: {len(seasons)} seasons, {len(managers)} managers")
print("Manager keys (edit scripts/league-data/manager-aliases.json to rename or link to Sleeper):")
for key, m in sorted(managers.items()):
    print(f"  {key}: {m['name']}  seasons={m['seasons'][0]}-{m['seasons'][-1]} ({len(m['seasons'])})  sleeperID={m['sleeperID']}")
