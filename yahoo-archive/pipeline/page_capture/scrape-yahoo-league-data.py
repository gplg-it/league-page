#!/usr/bin/env python3
# ---------------------------------------------------------------------------
# Copied into yahoo-archive/ (rel. 1.01) from gplg-it/the-league@7f4ab11 scripts/.
# Only the paths were changed: raw pages and private files now live under
# yahoo-archive/data/raw/ (git-ignored), and the parsed output is written to
# yahoo-archive/data/source/yahooHistory.page-scrape.json. Run from any directory.
# Then: python3 yahoo-archive/pipeline/import_page_scrape.py
# ---------------------------------------------------------------------------
"""
Download the raw pages of every "The League" season on Yahoo (2012-2023) so
the full standings, teams, drafts and playoffs for ALL managers can be parsed
offline (see parse-yahoo-pages.py).

    python3 scripts/scrape-yahoo-league-data.py

Opens a Chromium window. Sign in to Yahoo there if asked (Safari's login does
not carry over). Runs slowly on purpose: Yahoo rate-limits fast scraping and
answers "Request denied" for the rest of the session when it does.

Output (git-ignored):
    scripts/league-data/yahoo-pages/<year>/<page>.html and .txt
    scripts/league-data/yahoo-leagues.json      year -> league id + url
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
LEAGUES_FILE = os.path.join(DATA_DIR, "yahoo-leagues.json")
PROFILE = "https://profiles.sports.yahoo.com/profile/armand4632/fantasy"

LEAGUE_NAME = "The League"
EXCLUDE_YEARS = {2024}          # league had moved to Sleeper
PAUSE = 12                      # seconds between page loads (Yahoo blocks faster scraping)
LOGIN_WAIT_MINUTES = 10

# Pages to save for each season, relative to the season's league URL.
SUBPAGES = {
    "home": "",
    "standings": "?lhst=stand",
    "teams": "/teams",
    "draftresults": "/draftresults",
    "recordbook": "/recordbook",
}

os.makedirs(PAGES_DIR, exist_ok=True)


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


def load(page, url, referer=None):
    """Navigate slowly; on 'Request denied' wait and retry once."""
    for attempt in (1, 2):
        page.goto(url, wait_until="load", timeout=90000, referer=referer)
        page.wait_for_timeout(PAUSE * 1000)
        if not denied(page):
            return True
        say(f"   Yahoo said 'Request denied' for {url} (attempt {attempt}); waiting 90 s...")
        page.wait_for_timeout(90000)
    return False


def save(page, year, name):
    d = os.path.join(PAGES_DIR, str(year))
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, f"{name}.html"), "w").write(page.content())
    open(os.path.join(d, f"{name}.txt"), "w").write(page.inner_text("body"))


leagues = json.load(open(LEAGUES_FILE)) if os.path.exists(LEAGUES_FILE) else {}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    ctx = browser.new_context(
        storage_state=STATE if os.path.exists(STATE) else None,
        viewport={"width": 1400, "height": 1000},
    )
    page = ctx.new_page()
    page.goto(PROFILE, wait_until="load", timeout=90000)
    page.wait_for_timeout(3000)

    if not signed_in(ctx) or denied(page):
        say("\n>>> Sign in to Yahoo in the Chromium window. Waiting up to 10 minutes...")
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
            sys.exit("Timed out waiting for sign-in.")
        ctx.storage_state(path=STATE)
        say(">>> Signed in.")
        page.goto(PROFILE, wait_until="load", timeout=90000)
        page.wait_for_timeout(4000)

    # 1. Season league URLs, by clicking each "The League" row on the History tab
    def open_history():
        page.goto(PROFILE, wait_until="load", timeout=90000)
        page.wait_for_timeout(4000)
        try:
            page.get_by_text("History", exact=True).first.click(timeout=10000)
            page.wait_for_timeout(3000)
        except Exception:
            pass

    if not leagues:
        open_history()
        rows = page.get_by_text(LEAGUE_NAME, exact=True).count()
        say(f"History tab lists {rows} '{LEAGUE_NAME}' rows.")
        for i in range(rows):
            open_history()
            el = page.get_by_text(LEAGUE_NAME, exact=True).nth(i)
            try:
                with page.expect_navigation(timeout=20000):
                    el.click()
            except Exception as e:
                say(f"   row {i}: click failed ({str(e)[:60]})")
                continue
            page.wait_for_timeout(PAUSE * 1000)
            m = re.search(r"/(\d{4})/f1/(\d+)", page.url)
            if not m:
                say(f"   row {i}: unexpected url {page.url}")
                continue
            year, lid = int(m.group(1)), m.group(2)
            leagues[str(year)] = {"year": year, "league_id": lid, "url": page.url.split("?")[0]}
            say(f"   {year}: league {lid}")
            if denied(page):
                say("   (page says Request denied; will retry the pages later)")
            else:
                save(page, year, "home")
            json.dump(leagues, open(LEAGUES_FILE, "w"), indent=1)

    # 2. Sub-pages for each season (skipping any already saved)
    for year in sorted(leagues, reverse=True):
        info = leagues[year]
        if int(year) in EXCLUDE_YEARS:
            continue
        say(f"Season {year} (league {info['league_id']})")
        for name, suffix in SUBPAGES.items():
            target = os.path.join(PAGES_DIR, year, f"{name}.html")
            if os.path.exists(target) and os.path.getsize(target) > 5000:
                continue
            ok = load(page, info["url"] + suffix, referer=info["url"])
            if not ok:
                say("   Giving up for now; run the script again later and it will resume.")
                ctx.storage_state(path=STATE)
                browser.close()
                sys.exit(1)
            save(page, year, name)
            say(f"   saved {name} ({len(page.inner_text('body'))} chars)")

    ctx.storage_state(path=STATE)
    say(f"Done. Raw pages are in {PAGES_DIR}. Next: python3 scripts/parse-yahoo-pages.py")
    browser.close()
