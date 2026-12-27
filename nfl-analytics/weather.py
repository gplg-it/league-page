"""Kickoff weather forecasts for upcoming games, from NOAA's National Blend of Models (NBM) station text.

Source: https://noaa-nbm-grib2-pds.s3.amazonaws.com (NOAA Open Data). Products: NBS (3-hourly, to 72 h),
NBE (12-hourly, to 192 h) and NBX (12-hourly, to 264 h). Each forecast row stores the station, the issue
time and the forecast time actually used. A game with no forecast (indoor, overseas, or beyond 264 hours)
gets no row and is reported as such; nothing is filled in.

Usage: python3 weather.py --db DB --season 2026            forecasts for unplayed games
       python3 weather.py --db DB --verify 2023-2024       check stations against gamebook temperatures
"""
import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import statistics
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import build_db
import data

HERE = os.path.dirname(os.path.abspath(__file__))
NBM = "https://noaa-nbm-grib2-pds.s3.amazonaws.com"
ISD = "https://noaa-global-hourly-pds.s3.amazonaws.com"
ISD_STATIONS = "https://noaa-isd-pds.s3.amazonaws.com/isd-history.csv"
KNOTS_TO_MPH = 1.15078
UTC = dt.timezone.utc


def stations():
    return json.load(open(os.path.join(HERE, "stadium_stations.json")))["stations"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "nfl-analytics-research/1.0"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def kickoff_utc(g):
    """The schedule file gives kickoff in US Eastern time."""
    if not g["gametime"]:
        return None
    t = dt.datetime.fromisoformat(f"{g['gameday']}T{g['gametime']}").replace(tzinfo=ZoneInfo("America/New_York"))
    return t.astimezone(UTC)


def latest_cycle(product, now):
    """Newest published file of a product, looking back two days."""
    for back in range(3):
        day = (now - dt.timedelta(days=back)).strftime("%Y%m%d")
        q = urllib.parse.urlencode({"list-type": 2, "prefix": f"blend.{day}/", "delimiter": "/"})
        hours = sorted(re.findall(rf"<Prefix>blend\.{day}/(\d\d)/</Prefix>", get(f"{NBM}/?{q}").decode()), reverse=True)
        for hh in hours:
            key = f"blend.{day}/{hh}/text/blend_{product}tx.t{hh}z"
            q = urllib.parse.urlencode({"list-type": 2, "prefix": key})
            if f"<Key>{key}</Key>" in get(f"{NBM}/?{q}").decode():
                return f"{NBM}/{key}", dt.datetime.strptime(day + hh, "%Y%m%d%H").replace(tzinfo=UTC)
    return None, None


def parse_station(text, station):
    """{forecast hour: {row name: value}}. Values are right-aligned under the FHR row."""
    m = re.search(rf"^ *{station} +NBM .*$", text, re.M)
    if not m:
        return {}
    lines = []
    for ln in text[m.end():].split("\n")[1:60]:
        if re.match(r"^ *K?[A-Z0-9]{3,8} +(NBM|V\d)", ln):
            break
        lines.append(ln.replace("|", " "))
    fhr = next((ln for ln in lines if ln.strip().startswith("FHR")), None)
    if not fhr:
        return {}
    ends = {int(t.group()): t.end() for t in re.finditer(r"\d+", fhr)}
    out = {h: {} for h in ends}
    for ln in lines:
        name = ln[:5].strip()
        for h, e in ends.items():
            v = ln[max(5, e - 3):e].strip()
            if re.fullmatch(r"-?\d+", v) and v != "-99":
                out[h][name] = int(v)
    return out


def forecast_games(con, season, now=None):
    now = now or dt.datetime.now(UTC)
    st = stations()
    games = [dict(r) for r in con.execute(
        "SELECT game_id, gameday, gametime, roof, stadium_id, stadium FROM games WHERE season=? AND result IS NULL", (season,))]
    fetched = build_db.now_utc()
    loaded, skipped, cache = [], [], {}
    for g in games:
        ko = kickoff_utc(g)
        if g["roof"] in ("dome", "closed"):
            skipped.append((g["game_id"], "indoors"))
            continue
        if ko is None or ko <= now:
            skipped.append((g["game_id"], "kickoff time not published" if ko is None else "already kicked off"))
            continue
        if g["stadium_id"] not in st:
            skipped.append((g["game_id"], f"no US station for {g['stadium']}"))
            continue
        lead = (ko - now).total_seconds() / 3600
        done = False
        for product, reach in (("nbs", 72), ("nbe", 192), ("nbx", 264)):
            if lead > reach:
                continue
            if product not in cache:
                url, issued = latest_cycle(product, now)
                if url:
                    raw = get(url)
                    sid = build_db.snapshot(con, f"noaa_{product}", url, hashlib.sha256(raw).hexdigest(), None, fetched)
                    cache[product] = (url, issued, raw.decode("ascii", "replace"), sid)
                else:
                    cache[product] = None
            if not cache[product]:
                continue
            url, issued, text, sid = cache[product]
            f = parse_station(text, st[g["stadium_id"]])
            hrs = [h for h, v in f.items() if "TMP" in v and "WSP" in v]
            if not hrs:
                continue
            want = (ko - issued).total_seconds() / 3600
            h = min(hrs, key=lambda x: (abs(x - want), -x))
            if abs(h - want) > (3 if product == "nbs" else 6.5):
                continue
            v = f[h]
            # Precipitation chance is given per 6 or 12 hours; use the first period ending at or after kickoff.
            pk = "P06" if product == "nbs" else "P12"
            ph = min((x for x in f if x >= want and pk in f[x]), default=None)
            kinds = [n for n, k in (("snow", "PSN"), ("freezing rain", "PZR"), ("sleet", "PPL"), ("rain", "PRA")) if v.get(k, 0) >= 50]
            con.execute(
                "INSERT INTO weather_forecast(game_id,fetched_at,source_url,kickoff_temp_f,wind_mph,precip_prob,conditions,"
                "snapshot_id,station,product,issued_utc,valid_utc) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (g["game_id"], fetched, url, v["TMP"], round(v["WSP"] * KNOTS_TO_MPH, 1), f[ph][pk] if ph else None,
                 ", ".join(kinds) or None, sid, st[g["stadium_id"]], product.upper(), issued.isoformat(),
                 (issued + dt.timedelta(hours=h)).isoformat()))
            loaded.append(g["game_id"])
            done = True
            break
        if not done:
            skipped.append((g["game_id"], "beyond the 264-hour forecast range" if lead > 264 else "no forecast published for the station"))
    con.execute("INSERT INTO update_log VALUES(?,?,?,?)", (
        fetched, "weather_forecast", "OK" if loaded or not any(k[1].startswith("no forecast") for k in skipped) else "NOT_LOADED",
        f"{len(loaded)} games forecast; {len(skipped)} without"))
    con.commit()
    return loaded, skipped


def verify(con, lo, hi):
    """Median gap between each station's hourly temperature at kickoff and the gamebook temperature."""
    rows = {r["ICAO"]: r["USAF"] + r["WBAN"] for r in csv.DictReader(io.StringIO(get(ISD_STATIONS).decode()))
            if r["ICAO"] and r["END"] >= "20240101" and r["WBAN"] != "99999"}
    run_at = build_db.now_utc()

    def one(item):
        sid, icao = item
        obs = {}
        for y in range(lo, hi + 2):
            try:
                txt = get(f"{ISD}/{y}/{rows[icao]}.csv").decode()
            except Exception:
                continue
            for r in csv.DictReader(io.StringIO(txt)):
                t = r["TMP"].split(",")
                if t[0] != "+9999" and t[1] in "0145":
                    obs[dt.datetime.fromisoformat(r["DATE"]).replace(tzinfo=UTC)] = int(t[0]) / 10 * 9 / 5 + 32
        return sid, icao, obs

    with ThreadPoolExecutor(6) as ex:
        for sid, icao, obs in ex.map(one, stations().items()):
            gaps = []
            for g in con.execute("SELECT gameday, gametime, w.text_temp_f t FROM games JOIN game_weather w USING(game_id) WHERE "
                                 "stadium_id=? AND games.season BETWEEN ? AND ? AND roof='outdoors' AND w.text_temp_f IS NOT NULL",
                                 (sid, lo, hi)).fetchall():
                ko = kickoff_utc(g)
                near = min(obs, key=lambda x: abs(x - ko), default=None)
                if near and abs(near - ko) <= dt.timedelta(hours=1):
                    gaps.append(obs[near] - g["t"])
            med = round(statistics.median(gaps), 1) if gaps else None
            mad = round(statistics.median(abs(x) for x in gaps), 1) if gaps else None
            detail = f"{icao}: median difference {med} F, median absolute difference {mad} F" if gaps else \
                f"{icao}: not checked (no outdoor games with a gamebook temperature)"
            con.execute("INSERT INTO data_audit VALUES(?,?,?,?,?,?)", (run_at, f"station {sid}", None, len(gaps),
                        sum(abs(x) > 10 for x in gaps), detail))
            print(sid, len(gaps), sum(abs(x) > 10 for x in gaps), detail, sep="\t")
    con.commit()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--season", type=int)
    ap.add_argument("--verify")
    a = ap.parse_args()
    con = data.connect(a.db)
    if a.verify:
        verify(con, *map(int, a.verify.split("-")))
        return
    loaded, skipped = forecast_games(con, a.season)
    print(len(loaded), "forecasts loaded")
    for s in skipped:
        print(*s, sep="\t")


if __name__ == "__main__":
    main()
