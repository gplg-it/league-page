---
description: Audit every Yahoo-era fact on the site against The League's Yahoo archive, fit in newly captured data, and fix what does not match
---

You are auditing The League's site (this repository) against its Yahoo archive.

1. Read `yahoo-archive/AGENT.md` in full, then `yahoo-archive/mapping/manifest.json`.
2. Rebuild from the CSVs so you audit the current state:
   `python3 yahoo-archive/pipeline/build_db.py && python3 yahoo-archive/pipeline/export_site_data.py`
   Read every failed check and every `A-###` finding it prints.
3. If new API rows exist (`source_tier = api` in any CSV), follow AGENT.md section 4a: resolve
   each `conflict` from the documents only, map unmatched teams, confirm the scoring map.
4. Follow AGENT.md section 5: inventory every place the site shows Yahoo-era or all-time history,
   check each claim against `final_*` tables and the views (`v_champions`, `v_careers`,
   `v_manager_seasons`), and fix the archive or the component. Never enter a value that no
   captured source supports; label unknowns "not yet verified".
5. Log each finding in `yahoo-archive/data/csv/audit_findings.csv` (next `F-###`) with evidence,
   action and status. Leave `needs_commissioner` items for the commissioner.
6. Verify: the three test scripts in `yahoo-archive/pipeline/tests/`, then `npm run build`.
7. Bump the release in `yahoo-archive/pipeline/common.py` (`RELEASE`, e.g. rel. 1.02), add a
   `yahoo-archive/CHANGELOG.md` entry, rebuild, and report: what changed, what is still open,
   and the questions for the commissioner.

$ARGUMENTS
