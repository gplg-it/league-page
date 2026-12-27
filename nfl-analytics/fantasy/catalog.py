"""Fill fantasy_variable from catalog.csv, with coverage measured from the forecast panel itself."""
import csv
import os

import panel

HERE = os.path.dirname(os.path.abspath(__file__))


def load(con, p):
    rows, used = [], set()
    n = p[p.y.notna()]
    where = {"K": "fga_s", "QB": "att_f is_starter_qb cpoe_s bad_throw_s", "RB": "carry_s ryoe_s yac_contact_s",
             "WR": "sep_s cushion_s drop_s"}
    for r in csv.DictReader(open(os.path.join(HERE, "catalog.csv")), delimiter="|"):
        f, first, last, pct = r["panel"], None, None, None
        if f:
            if f not in panel.FEATURES and f != "sleeper":
                raise ValueError(f"catalog names {f}, which the panel does not build")
            used.add(f)
            pos = [k for k, v in where.items() if f in v.split()]      # measured where the variable applies
            d = n[n.position.isin(pos)] if pos else n if f in panel.GROUPS["market"] + panel.GROUPS["venue"] + panel.GROUPS["opponent"] else n[n.position != "DEF"]
            have = d[f].notna().groupby(d.season).mean()
            have = have[have > 0.05]
            if len(have):
                first, last = int(have.index.min()), int(have.index.max())
                pct = round(100 * d[d.season >= first][f].notna().mean(), 1)
        rows.append((r["variable"], r["category"], r["description"], r["status"], r["source"], first, last, pct, r["note"]))
    con.execute("DELETE FROM fantasy_variable")
    con.executemany("INSERT INTO fantasy_variable VALUES(?,?,?,?,?,?,?,?,?)", rows)
    return rows
