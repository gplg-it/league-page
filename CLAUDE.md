# The League site (gplg-it/league-page)

SvelteKit site for The League, deployed to Cloudflare Workers (`wrangler.jsonc`).
Sleeper years (2024–) are read live from the Sleeper API (`src/lib/utils/leagueInfo.js`).

**Yahoo years (2012–2023) come only from the Yahoo archive in `yahoo-archive/`.**
Before changing anything that touches Yahoo-era or all-time history, read
`yahoo-archive/AGENT.md`. Do not hand-edit Yahoo facts in site code: correct the archive and
re-export. To audit the site against the archive, run `/yahoo-archive-audit`.
