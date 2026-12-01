"""Reconciliation test: an API row that agrees confirms the page row; one that disagrees is a conflict.
Runs build_db on a temporary copy of data/csv. Run: python3 yahoo-archive/pipeline/tests/test_reconcile.py"""
import csv, os, shutil, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import common, build_db
tmp = tempfile.mkdtemp()
shutil.copytree(common.CSV_DIR, os.path.join(tmp, "csv"))
common.CSV_DIR = os.path.join(tmp, "csv")
build_db.DB_PATH = os.path.join(tmp, "t.sqlite"); build_db.SCHEMA_PATH = os.path.join(tmp, "schema.sql"); build_db.D1_PATH = os.path.join(tmp, "seed.sql")
rows = common.read_csv("standings")
page = {r["manager_key"]: r for r in rows if r["season"] == "2012"}
api = []
for mk, wins in (("m10", page["m10"]["wins"]), ("m06", str(int(page["m06"]["wins"]) + 1))):
    r = dict(page[mk]); r.update({"wins": wins, "source_tier": "api", "source_ref": "yahoo_api:league/273.l.102402/standings",
                                  "verification": "unverified", "playoff_seed": "", "team_name": "renamed"})
    api.append(r)
common.write_csv("standings", rows + api)
build_db.main()
after = {(r["manager_key"], r["source_tier"]): r for r in common.read_csv("standings") if r["season"] == "2012"}
assert after[("m10", "page")]["verification"] == "api_confirmed", after[("m10", "page")]
assert after[("m06", "page")]["verification"] == "conflict"
f = [x for x in common.read_csv("audit_findings") if "2012" in x["subject"] and "wins" in x["subject"]]
assert f and "API" in f[0]["observed"], f
import sqlite3
db = sqlite3.connect(build_db.DB_PATH)
w, tiers, v = db.execute("select wins, source_tiers, verification from final_standings where season=2012 and manager_key='m06'").fetchone()
assert w == int(page["m06"]["wins"]) + 1 and tiers == "api,page" and v == "conflict", (w, tiers, v)
seed = db.execute("select playoff_seed from final_standings where season=2012 and manager_key='m10'").fetchone()[0]
assert seed == int(page["m10"]["playoff_seed"]), seed   # falls back to the page value when the API row is blank
print("reconcile test passed")
