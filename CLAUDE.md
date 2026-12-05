# The League site (gplg-it/league-page)

SvelteKit site for The League, deployed to Cloudflare Workers (`wrangler.jsonc`).
Sleeper years (2024–) are read live from the Sleeper API (`src/lib/utils/leagueInfo.js`).

**Yahoo years (2012–2023) come only from the Yahoo archive in `yahoo-archive/`.**
Before changing anything that touches Yahoo-era or all-time history, read
`yahoo-archive/AGENT.md`. Do not hand-edit Yahoo facts in site code: correct the archive and
re-export. To audit the site against the archive, run `/yahoo-archive-audit`.

## League facts (from the commissioner)

- The League began in **2012** on Yahoo (2012–2023) and moved to Sleeper in 2024. There is no 2011 season.
- The current buy-in is **$200** (`dues` in `src/lib/utils/leagueInfo.js`).

## Accuracy rule

Every number the site shows must be computed from the source records: the Sleeper API for
2024 onward and the Yahoo archive for 2012–2023. Never show an assumed, typical or estimated
value as fact. "All-time" means 2012 to the present, both eras. If a figure cannot be computed
from the records, show "not yet verified" instead.

