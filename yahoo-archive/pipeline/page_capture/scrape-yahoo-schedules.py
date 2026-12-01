#!/usr/bin/env python3
# ---------------------------------------------------------------------------
# Copied into yahoo-archive/ (rel. 1.01) from gplg-it/the-league@7f4ab11 scripts/.
# Only the paths were changed: raw pages and private files now live under
# yahoo-archive/data/raw/ (git-ignored), and the parsed output is written to
# yahoo-archive/data/source/yahooHistory.page-scrape.json. Run from any directory.
# Then: python3 yahoo-archive/pipeline/import_page_scrape.py
# ---------------------------------------------------------------------------
"""
Download every team's regular-season schedule (weekly scores) for each Yahoo
season, so the weekly analytics (luck, all-play, scoring trends, consistency,
single-week records, head-to-head) can cover 2012-2023 as well as Sleeper.

    python3 scripts/scrape-yahoo-schedules.py

One page per team per season (12 x 12 = 144 pages), throttled: 12 s between
pages and a 3-minute rest every 30 pages, because Yahoo answers "Request
denied" when scraped faster. Resumes where it left off; run again if it stops.
Needs the saved Yahoo session from scrape-yahoo-league-data.py (it will ask
you to sign in otherwise).

Output (git-ignored): scripts/league-data/yahoo-pages/<year>/sched_<team>.txt
Then: python3 scripts/parse-yahoo-pages.py
"""
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # yahoo-archive/
DATA_DIR = os.path.join(ROOT, "data", "raw", "league-data")
PAGES_DIR = os.path.join(DATA_DIR, "yahoo-pages")
STATE = os.path.join(DATA_DIR, "yahoo-auth-state.json")
LEAGUES_FILE = os.path.join(DATA_DIR, "yahoo-leagues.json")
PROFILE = "https://profiles.sports.yahoo.com/profile/armand4632/fantasy"

EXCLUDE_YEARS = {2024}
PAUSE = 12
REST_EVERY = 30
REST_SECONDS = 180
TEAM_IDS = range(1, 13)


def say(msg):
    print(msg, flush=True)


def signed_in(ctx):
    names = {c["name"] for c in ctx.cookies() if c.get("domain", "").endswith("yahoo.com")}
    return "T" in names and "Y" in names


def denied(page):
    try:
        return "Request denied" in page.inner_text("body")[:200]
    except Exception:
        return False


leagues = json.load(open(LEAGUES_FILE))
todo = []
for year in sorted(leagues, reverse=True):
    if int(year) in EXCLUDE_YEARS:
        continue
    for tid in TEAM_IDS:
        target = os.path.join(PAGES_DIR, year, f"sched_{tid}.txt")
        if os.path.exists(target) and os.path.getsize(target) > 3000:
            continue
        todo.append((year, tid, target))
say(f"{len(todo)} schedule pages to fetch")
if not todo:
    sys.exit(0)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    ctx = browser.new_context(storage_state=STATE if os.path.exists(STATE) else None, viewport={"width": 1400, "height": 1000})
    page = ctx.new_page()
    page.goto(PROFILE, wait_until="load", timeout=90000)
    page.wait_for_timeout(3000)
    if not signed_in(ctx):
        say(">>> Sign in to Yahoo in the Chromium window (waiting up to 10 minutes)...")
        page.goto("https://login.yahoo.com/?.done=" + PROFILE, wait_until="load", timeout=90000)
        deadline = time.time() + 600
        while time.time() < deadline and not signed_in(ctx):
            page.wait_for_timeout(3000)
        if not signed_in(ctx):
            sys.exit("Timed out waiting for sign-in.")
        ctx.storage_state(path=STATE)
        say(">>> Signed in.")

    done = 0
    for year, tid, target in todo:
        url = f"{leagues[year]['url']}/?module=standings&lhst=sched&sctype=team&scmid={tid}"
        ok = False
        for attempt in (1, 2):
            page.goto(url, wait_until="load", timeout=90000, referer=leagues[year]["url"])
            page.wait_for_timeout(PAUSE * 1000)
            if not denied(page):
                ok = True
                break
            say(f"   Request denied ({year} team {tid}, attempt {attempt}); resting 90 s")
            page.wait_for_timeout(90000)
        if not ok:
            ctx.storage_state(path=STATE)
            say("Giving up for now; run again later to resume.")
            browser.close()
            sys.exit(1)
        text = page.inner_text("body")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        open(target, "w").write(text)
        done += 1
        say(f"   {year} team {tid}: {len(text)} chars ({done}/{len(todo)})")
        if done % REST_EVERY == 0 and done < len(todo):
            say(f"   resting {REST_SECONDS} s to stay under Yahoo's rate limit")
            page.wait_for_timeout(REST_SECONDS * 1000)
            ctx.storage_state(path=STATE)

    ctx.storage_state(path=STATE)
    say("Done. Next: python3 scripts/parse-yahoo-pages.py")
    browser.close()
