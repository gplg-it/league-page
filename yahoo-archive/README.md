# The League: Yahoo archive

The preserved record of The League's Yahoo years (2012–2023), and the pipeline that keeps it.
Current release: **rel. 1.01**. Agents: start with [AGENT.md](AGENT.md).

| Want to… | Go to |
|---|---|
| Open the data in a spreadsheet | `data/csv/*.csv` (one table per file; `source_tier` and `supplemental` columns mark where each row came from) |
| Query it | `data/yahoo_archive.sqlite` (views `v_champions`, `v_careers`, `v_manager_seasons`, `v_open_gaps`) |
| Read it from the web | `/yahoo-archive/v1/index.json` on the site |
| See what is still missing | `audit/01_api_vs_pages_coverage.md`, `data/csv/coverage.csv` |
| See what was wrong on the site | `audit/02_site_audit_rel1.01.md`, `data/csv/audit_findings.csv` |
| Capture the rest from Yahoo | `pipeline/yahoo_api_extract.py` (header explains the five commands) |
| Put the database on Cloudflare D1 | `npx wrangler d1 create the-league-archive` then `npx wrangler d1 execute the-league-archive --remote --file=yahoo-archive/data/d1/seed.sql` |

Rebuild after any change:

```sh
python3 yahoo-archive/pipeline/import_page_scrape.py     # only if the page snapshot changed
python3 yahoo-archive/pipeline/build_db.py
python3 yahoo-archive/pipeline/export_site_data.py
```

Python 3.9+ standard library only. `data/raw/` (API token and raw responses) is git-ignored.
