// Backtest: win odds during a week, from the points already scored plus what each lineup has left.
// Usage: node scripts/backtest-live-playoff-odds.mjs [cacheDir]
//
// Replays every league game of the Sleeper seasons 2024 and 2025 (week 4 on, playoffs included). At each
// NFL kickoff time of the week, starters whose games began earlier count as finished and the rest as still
// to play, using the starters, points, projections and kickoff times Sleeper recorded. It then compares
// the live odds with the pre-game odds the site used before. Partly played NFL games cannot be replayed:
// Sleeper keeps no history of the clock. The injury adjustment is left out.
import fs from 'node:fs';
import path from 'node:path';
import { estimateLevels, estimateVarianceComponents, liveLineup, liveScore, winProbability } from '../src/lib/utils/helperFunctions/playoffOdds.js';

const cacheDir = process.argv[2] || 'backtest-output/sleeper-cache';
const S = 'https://api.sleeper.app';
const PW = 0.75; // PROJECTION_WEIGHT in playoffOddsLive.js
const POS = ['QB', 'RB', 'WR', 'TE', 'K', 'DEF'].map((p) => `position[]=${p}`).join('&');
fs.mkdirSync(cacheDir, { recursive: true });
const get = async (url, name) => {
	const f = path.join(cacheDir, name);
	if (fs.existsSync(f)) return JSON.parse(fs.readFileSync(f, 'utf8'));
	const r = await fetch(url);
	if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
	const d = await r.json();
	fs.writeFileSync(f, JSON.stringify(d));
	return d;
};

// Same ratio of talent to noise as the site, from the Yahoo archive.
const archive = JSON.parse(fs.readFileSync(new URL('../src/lib/data/yahooArchive.json', import.meta.url)));
const ix = (k) => archive.gameColumns.indexOf(k);
const old = estimateVarianceComponents(archive.games.filter((g) => g[ix('type')] === 'regular')
	.map((g) => ({ season: g[ix('season')], a: g[ix('managerA')], b: g[ix('managerB')], pa: g[ix('pointsA')], pb: g[ix('pointsB')] })));
const ratio = old.tau2 / old.sigma2;

const leagues = {};
for (let id = '1399924711089033216'; id && id !== '0';) {
	const l = await get(`${S}/v1/league/${id}`, `league_${id}.json`);
	leagues[l.season] = l;
	id = l.previous_league_id;
}

const obs = [];
let skipped = 0;
for (const season of ['2024', '2025']) {
	const L = leagues[season];
	const weeks = await Promise.all(Array.from({ length: L.settings.playoff_week_start + 2 }, (_, i) => i + 1).map(async (w) => ({
		w,
		rows: await get(`${S}/v1/league/${L.league_id}/matchups/${w}`, `m_${L.league_id}_${w}.json`),
		proj: await get(`${S}/projections/nfl/${season}/${w}?season_type=regular&${POS}`, `pl_${season}_${w}.json`),
		nfl: await get(`${S}/scores/nfl/regular/${season}/${w}`, `s_${season}_${w}.json`),
	})));
	const played = [];
	for (const { w, rows, proj, nfl } of weeks) {
		const kickoff = {};
		for (const g of nfl) kickoff[g.metadata.home_team] = kickoff[g.metadata.away_team] = g.start_time ?? Date.parse(g.metadata.date_time);
		const info = {};
		for (const r of proj) {
			let p = 0;
			for (const k in r.stats) p += r.stats[k] * (L.scoring_settings[k] || 0);
			info[r.player_id] = { p, team: r.team };
		}
		const pairs = Object.values(Object.groupBy(rows.filter((r) => r.matchup_id != null), (r) => r.matchup_id)).filter((p) => p.length === 2);
		const now = [];
		if (w >= 4) {
			const { sigma2 } = estimateVarianceComponents(played.map((g) => ({ ...g, season: 'now' })));
			const tau2 = ratio * sigma2, sigma = Math.sqrt(sigma2);
			const { levels } = estimateLevels(rows.map((r) => String(r.roster_id)), played, { sigma2, tau2 });
			for (const [A, B] of pairs) {
				if (A.points === B.points) continue;
				const side = (r) => r.starters.map((id, i) => ({ at: kickoff[info[id]?.team ?? id], projection: info[id]?.p ?? 0, points: r.starters_points[i] || 0 }));
				const sides = [side(A), side(B)];
				if (sides.flat().some((s) => s.at == null && s.points)) { skipped++; continue; }
				const odds = (T) => {
					const [x, y] = sides.map((st, i) => {
						const lineup = liveLineup(st.reduce((t, s) => t + (s.at < T ? s.points : 0), 0),
							st.map((s) => ({ projection: s.projection, game: { phase: s.at != null && s.at >= T ? 'pre' : 'done' } })));
						const e = levels.get(String([A, B][i].roster_id));
						const { mean, sd } = liveScore(lineup, e.level, PW, sigma);
						return { mean, v: sd * sd + e.postVar * ((1 - PW) * lineup.share) ** 2, share: lineup.share };
					});
					const v = x.v + y.v;
					return { p: v ? winProbability(x.mean, y.mean, Math.sqrt(v / 2)) : Number(x.mean > y.mean), left: (x.share + y.share) / 2 };
				};
				const times = [...new Set(sides.flat().map((s) => s.at).filter(Boolean))].sort((a, b) => a - b);
				const before = odds(times[0]).p;
				for (const T of times.slice(1)) {
					const o = odds(T);
					obs.push({ season, game: `${season}-${w}-${A.matchup_id}`, playoff: w >= L.settings.playoff_week_start, before, ...o, won: Number(A.points > B.points) });
				}
			}
		}
		for (const [A, B] of pairs) if (w < L.settings.playoff_week_start) now.push({ week: w, a: String(A.roster_id), b: String(B.roster_id), pa: A.points, pb: B.points });
		played.push(...now);
	}
}

const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
const report = (label, o) => o.length && console.log(label.padEnd(26), String(new Set(o.map((x) => x.game)).size).padStart(4), 'games', String(o.length).padStart(5), 'points in time | Brier live', mean(o.map((x) => (x.p - x.won) ** 2)).toFixed(4), ' pre-game', mean(o.map((x) => (x.before - x.won) ** 2)).toFixed(4));
report('All', obs);
for (const s of ['2024', '2025']) report(s, obs.filter((o) => o.season === s));
report('Playoff weeks', obs.filter((o) => o.playoff));
for (const [lo, hi] of [[0, 0.15], [0.15, 0.4], [0.4, 0.7], [0.7, 1]]) report(`${lo * 100}-${hi * 100}% of lineups left`, obs.filter((o) => o.left > lo && o.left <= hi));
console.log('\nCalibration (favorite\'s odds)');
const fav = obs.map((o) => (o.p >= 0.5 ? o : { ...o, p: 1 - o.p, won: 1 - o.won }));
for (const [lo, hi] of [[0.5, 0.6], [0.6, 0.7], [0.7, 0.8], [0.8, 0.9], [0.9, 0.97], [0.97, 0.995], [0.995, 1.01]]) {
	const b = fav.filter((o) => o.p >= lo && o.p < hi);
	if (b.length) console.log(`  ${lo}-${Math.min(1, hi)}: n ${b.length}, forecast ${mean(b.map((o) => o.p)).toFixed(3)}, actual ${mean(b.map((o) => o.won)).toFixed(3)}`);
}
console.log('Games skipped because a scoring starter had no kickoff time:', skipped);
