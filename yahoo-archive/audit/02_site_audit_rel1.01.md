# 2. Audit of the published site against the Yahoo archive (rel. 1.01, 2026-11-30)

**Scope.** Every Yahoo-era fact that gplg-it/league-page (base commit `636f7fb`) computes or
displays, compared with the archive built in this release. Findings are logged in
`data/csv/audit_findings.csv`; `F-###` are manual, `A-###` come from `build_db.py` checks.

**Limit.** The live site could not be loaded in this session, so the audit reads the code paths
that produce each page. Confirm the rendered pages after deploy (section D).

## A. Findings and what changed

| ID | Severity | Finding | Evidence | Action in rel. 1.01 | Status |
|---|---|---|---|---|---|
| F-001 | high | Yahoo era treated as 2011–2023; no 2011 season of The League exists in the Yahoo record | `seasons.csv` starts 2012; AF-002, AF-006 | Seasons come from the archive; Roast `FIRST_SEASON` derives from it | fixed |
| F-002 | high | Membership wrong: site had Adam Hersh and Chico in 2011 only, Mina and Mickey from 2012 | `standings.csv`: Adam 2012–2013, Chico 2012, Mina 2013–2023, Michael 2014–2023 | `yahooManagersByYear` built from standings | fixed (who "took whose spot" → AF-004, AF-005) |
| F-003 | high | No Yahoo results on the site ("results not imported yet") though 12 seasons existed in gplg-it/the-league | `yahooHistoricalData.js` placeholders | 144 standings rows, 942 regular-season games now feed analytics and the Roast history grid | fixed |
| F-004 | high | Rules Evolution displayed Yahoo scoring eras, trade deadlines and waiver type with no source | `getYahooScoringSettings` / `getYahooLeagueSettings` at 636f7fb | Withheld and labelled "Not yet verified" until the API run; playoff week, playoff teams, regular-season weeks now from captured brackets and standings; no scoring diff across the platform change | fixed |
| F-005 | medium | 2018 week 10 and 2022 week 10 absent from captured games | A-001, A-003 | API scoreboard fills them | open |
| F-006 | medium | 10 record-book rows have a team name as section heading | `record_book.parse_flag` | Re-parse or correct in browser | open |
| F-007 | low | Commissioner per season not recorded (parser stripped the label) | `parse-yahoo-pages.py` | API `is_commissioner` | open |
| F-008 | info | Historical team names include slurs and profanity; now visible on the public site | `teams.csv` | — | needs_commissioner |
| F-009 | medium | Two repositories deploy a worker named `sleeper-league` (the-league, private; league-page, public) | both `wrangler.jsonc` | — | needs_commissioner |
| F-010 | medium | league-page is public; archive adds first names, nicknames, Sleeper ids | `managers.csv` | — | needs_commissioner |
| F-011 | info | Unexecuted trade offers are expected to be unrecoverable | coverage row 15 | Confirm on API run | open |
| A-001…A-005 | — | Automatic checks: missing weeks (2018, 2022), standings not reconcilable in those two seasons, record-book parse flags | `build_db.py` | — | open |

Checks that pass (62 run, 57 pass): every season has 12 teams and a full 180-pick draft; every
season's champion won its Final; in 10 of 12 seasons every team's W-L-T, points for and points
against equal the sum of its weekly games; every manager's season count matches the standings.

## B. Statements by members, tested against the record (`attested_facts.csv`)

| ID | Statement | Result |
|---|---|---|
| AF-001 | Ramez Khzam was commissioner until the final year, when Armand took over | open: no season's commissioner captured yet |
| AF-002 | Yahoo from 2012 until about 2021 | partly supported: Yahoo seasons run 2012–2023 |
| AF-003 | League named "The League" | supported |
| AF-004 | Chico played one season; Mickey took his spot | one season supported (2012); Michael's first season is 2014, after Adam's last |
| AF-005 | Mina took Adam Hersh's spot | contradicted by timing: Mina joined 2013 while Adam still played |
| AF-006 | Adam and Chico played only 2011 | contradicted: no 2011 season; corrected |

## C. Effect on published numbers (Yahoo era, from `v_careers` and `v_champions`)

Champions: 2012 Ramez · 2013 Bobby · 2014 C. Aquino · 2015 C. Aquino · 2016 Daniel ·
2017 Michael · 2018 Jimmy · 2019 Mina · 2020 Javier · 2021 Armand · 2022 C. Aquino · 2023 C. Aquino.

All-time analytics now include 12 Yahoo seasons. Career tables, luck, head-to-head, streaks and
close-game views will change on deploy; that change is the intended correction.

## D. Post-deploy verification checklist

- [ ] Analytics → Rules Evolution: Yahoo seasons 2012–2023 show playoff week and teams;
      scoring and roster read "Not yet verified"; 2024 shows "Platform: Yahoo → Sleeper".
- [ ] Analytics → All-Time / Manager Profiles: Adam Hersh (2 seasons) and Chico (1 season) appear
      only with "Include former Yahoo participants" on.
- [ ] Roast Report history grid starts at 2012 and shows Yahoo cells with records and ★ titles.
- [ ] `/yahoo-archive/v1/index.json` returns the table list.
