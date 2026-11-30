# Yahoo archive changelog

## rel. 1.01 (2026-11-30)
- Archive created: 17 tables with per-row provenance (source tier, supplemental flag, source reference, capture date, verification).
- Imported the Yahoo page capture (2012–2023) from gplg-it/the-league@7f4ab11: 12 seasons, 14 managers,
  144 standings rows, 1,026 games, 2,160 draft picks, 322 record-book rows.
- Yahoo API extractor (OAuth 2.0, cached, resumable) with offline parser and tests; not yet run against the live API.
- SQLite database, Cloudflare D1 seed, generated schema, agent manifest.
- Site now reads Yahoo seasons, membership, standings and games from the archive; unsupported Yahoo settings withheld.
- Audits: API vs pages coverage; published site vs archive (11 manual findings, 5 automatic).
