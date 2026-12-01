#!/usr/bin/env python3
# ---------------------------------------------------------------------------
# Copied into yahoo-archive/ (rel. 1.01) from gplg-it/the-league@7f4ab11 scripts/.
# Only the paths were changed: raw pages and private files now live under
# yahoo-archive/data/raw/ (git-ignored), and the parsed output is written to
# yahoo-archive/data/source/yahooHistory.page-scrape.json. Run from any directory.
# Then: python3 yahoo-archive/pipeline/import_page_scrape.py
# ---------------------------------------------------------------------------
"""
Scrape "The League" history (the Yahoo years) from your Yahoo Fantasy profile.

Yahoo shows every league as "Private League" unless you're signed in, so this
opens its own Chromium window (it can't reuse Safari's session). Sign in there
once; the script waits for you, then reads the History tab of
https://profiles.sports.yahoo.com/profile/armand4632/fantasy and visits each
matching league page. Your sign-in is remembered in scripts/league-data/
(git-ignored) so later runs don't need it.

Usage:
    python3 scripts/scrape-yahoo-history.py
    python3 scripts/scrape-yahoo-history.py --all      # keep every football league, not just "The League"

Output:
    src/lib/data/yahooHistory.json            what the /history page renders (commit this)
    scripts/league-data/yahoo-history.json    everything found, including ignored rows
    scripts/league-data/yahoo-pages/*.html    raw league pages for later passes

Requires: pip install playwright && python3 -m playwright install chromium
"""
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # yahoo-archive/
DATA_DIR = os.path.join(ROOT, "data", "raw", "league-data")
PAGES_DIR = os.path.join(DATA_DIR, "yahoo-pages")
STATE = os.path.join(DATA_DIR, "yahoo-auth-state.json")
SITE_DATA = os.path.join(ROOT, "data", "source", "yahooHistory.page-scrape.json")
PROFILE = "https://profiles.sports.yahoo.com/profile/armand4632/fantasy"

LEAGUE_NAME = "the league"
IGNORE = ["the esquires", "gods of the arena", "elr 2017", "overall leaders", "private league"]
KEEP_ALL = "--all" in sys.argv
LOGIN_WAIT_MINUTES = 10
# Seasons to leave out even if Yahoo lists them (2024 was the move to Sleeper).
EXCLUDE_YEARS = {2024}

ROW_RE = re.compile(
    r"(ACTIVE|\d+(?:ST|ND|RD|TH))\s+(.+?)\s+(Football|Baseball|Basketball|Hockey)(?:\s+·?\s*H2H)?\s+(\d+) teams\s+(\d{4})",
    re.I,
)

os.makedirs(PAGES_DIR, exist_ok=True)


def wanted(name):
    n = (name or "").strip().lower()
    if not n or any(x in n for x in IGNORE):
        return False
    return KEEP_ALL or LEAGUE_NAME in n


def signed_in(ctx):
    # Yahoo sets the Y and T cookies on .yahoo.com once you're really signed in.
    names = {c["name"] for c in ctx.cookies() if c.get("domain", "").endswith("yahoo.com")}
    return "T" in names and "Y" in names


def say(msg):
    print(msg, flush=True)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    ctx = browser.new_context(
        storage_state=STATE if os.path.exists(STATE) else None,
        viewport={"width": 1400, "height": 1000},
    )
    page = ctx.new_page()
    page.goto(PROFILE, wait_until="load", timeout=90000)
    page.wait_for_timeout(3000)

    if not signed_in(ctx):
        say("\n>>> A Chromium window is open. Sign in to Yahoo there (Safari's login doesn't carry over).")
        say(f">>> Waiting up to {LOGIN_WAIT_MINUTES} minutes for the sign-in to finish...")
        try:
            page.goto("https://login.yahoo.com/?.done=" + PROFILE, wait_until="load", timeout=90000)
        except Exception:
            pass
        deadline = time.time() + LOGIN_WAIT_MINUTES * 60
        while time.time() < deadline:
            page.wait_for_timeout(3000)
            if signed_in(ctx):
                break
        else:
            sys.exit("Timed out waiting for sign-in. Run the script again.")
        ctx.storage_state(path=STATE)
        say(">>> Signed in. Session saved for next time.")
        page.goto(PROFILE, wait_until="load", timeout=90000)
        page.wait_for_timeout(4000)

    # Open the History tab and load everything
    try:
        page.get_by_text("History", exact=True).first.click(timeout=5000)
        page.wait_for_timeout(4000)
    except Exception:
        pass
    for _ in range(12):
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(400)

    body = page.inner_text("body")
    open(os.path.join(DATA_DIR, "yahoo-profile-text.txt"), "w").write(body)
    flat = re.sub(r"\s+", " ", body)

    links = page.evaluate("""() => [...document.querySelectorAll('a[href]')]
        .map(a => ({href: a.href, text: (a.innerText || '').replace(/\\s+/g, ' ').trim()}))
        .filter(l => /fantasysports\\.yahoo\\.com\\/(f1|league|archive)/.test(l.href))""")

    seasons = []
    for m in ROW_RE.finditer(flat):
        finish, name, sport, teams, year = m.groups()
        rank = None if finish.upper() == "ACTIVE" else int(re.sub(r"\D", "", finish))
        row = {"year": int(year), "league": name.strip(), "sport": sport.title(), "rank": rank, "teams": int(teams), "url": None}
        for l in links:
            if row["league"].lower() in l["text"].lower() and year in l["text"]:
                row["url"] = l["href"]
                break
        seasons.append(row)

    if not seasons:
        sys.exit("No history rows found. Saved the page text to scripts/league-data/yahoo-profile-text.txt for inspection.")

    football = [s for s in seasons if s["sport"] == "Football"]
    keep = [s for s in football if wanted(s["league"]) and s["year"] not in EXCLUDE_YEARS]
    if not keep and not KEEP_ALL:
        say("No rows named like 'The League'. League names seen:")
        for n in sorted({s["league"] for s in football}):
            say(f"   - {n}")
        say("Re-run with --all to keep every football league, or adjust LEAGUE_NAME in this script.")

    say(f"Found {len(seasons)} history rows; keeping {len(keep)} football seasons.")
    for s in sorted(keep, key=lambda s: s["year"]):
        say(f"  {s['year']}  {('#' + str(s['rank'])) if s['rank'] else 'active':>7}  {s['league']}  ({s['teams']} teams)")

    # Save each league page for a later pass (standings, champions, rosters)
    for s in keep:
        if not s["url"]:
            continue
        try:
            page.goto(s["url"], wait_until="load", timeout=90000)
            page.wait_for_timeout(3000)
            fn = f"{s['year']}-{re.sub(r'[^a-z0-9]+', '-', s['league'].lower()).strip('-')}.html"
            open(os.path.join(PAGES_DIR, fn), "w").write(page.content())
            s["page"] = fn
            s["title"] = page.title()
        except Exception as e:
            s["error"] = str(e)[:200]

    json.dump({"scraped": int(time.time()), "profile": PROFILE, "seasons": keep, "all_rows": seasons},
              open(os.path.join(DATA_DIR, "yahoo-history.json"), "w"), indent=2)
    json.dump({
        "scraped": int(time.time()),
        "seasons": [{k: s.get(k) for k in ("year", "league", "rank", "teams", "url")} for s in keep],
    }, open(SITE_DATA, "w"), indent=2)
    say(f"Saved {SITE_DATA}")
    say("Next: npm run build && npx wrangler deploy   (or commit and push)")
    browser.close()
