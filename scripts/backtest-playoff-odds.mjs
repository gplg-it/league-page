// Backtest of src/lib/utils/helperFunctions/playoffOdds.js against the Yahoo archive (2012-2023).
// Usage: node scripts/backtest-playoff-odds.mjs [outDir]
// Reads only yahoo-archive/data/csv/*.csv. Uses only results known at each checkpoint.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { simulatePlayoffOdds, estimateVarianceComponents } from '../src/lib/utils/helperFunctions/playoffOdds.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const csvDir = path.join(root, 'yahoo-archive/data/csv');
const outDir = process.argv[2] || path.join(root, 'backtest-output');
const SIMS = 10000;

const parseCsv = (file) => {
	const text = fs.readFileSync(path.join(csvDir, file), 'utf8').replace(/\r/g, '');
	const rows = [];
	let row = [], cur = '', q = false;
	for (let i = 0; i < text.length; i++) {
		const c = text[i];
		if (q) {
			if (c === '"' && text[i + 1] === '"') { cur += '"'; i++; }
			else if (c === '"') q = false;
			else cur += c;
		} else if (c === '"') q = true;
		else if (c === ',') { row.push(cur); cur = ''; }
		else if (c === '\n') { row.push(cur); rows.push(row); row = []; cur = ''; }
		else cur += c;
	}
	if (cur || row.length) { row.push(cur); rows.push(row); }
	const [h, ...body] = rows;
	return body.filter((r) => r.length === h.length).map((r) => Object.fromEntries(h.map((k, i) => [k, r[i]])));
};

const matchups = parseCsv('matchups.csv');
const standings = parseCsv('standings.csv');
const seasons = parseCsv('seasons.csv');

const regular = matchups
	.filter((m) => m.game_type === 'regular')
	.map((m) => ({ season: m.season, week: +m.week, a: m.team_a_manager_key, b: m.team_b_manager_key, pa: +m.team_a_points, pb: +m.team_b_points }));

const seasonList = seasons.map((s) => s.season).sort();
const info = Object.fromEntries(seasons.map((s) => [s.season, { weeks: +s.regular_season_weeks, playoffTeams: +s.playoff_teams, champ: s.champion_manager_key }]));
const madePO = new Map(standings.map((s) => [`${s.season}|${s.manager_key}`, s.made_playoffs === '1']));

const weeksPresent = (season) => new Set(regular.filter((g) => g.season === season).map((g) => g.week));
const missingWeeks = Object.fromEntries(seasonList.map((s) => {
	const have = weeksPresent(s);
	const miss = [];
	for (let w = 1; w <= info[s].weeks; w++) if (!have.has(w)) miss.push(w);
	return [s, miss];
}));

// Checkpoints: results known through week c. 'final' = all regular-season games known (title odds only).
const checkpointsFor = (s) => {
	const W = info[s].weeks;
	return [
		{ label: 'after week 3', week: 3 },
		{ label: 'after week 6', week: 6 },
		{ label: 'after week 9', week: 9 },
		{ label: 'one week left', week: W - 1 },
		{ label: 'end of regular season', week: W },
	];
};

const variants = {
	'equal odds (baseline)': null,
	'coin flip from current standings (baseline)': { coin: true },
	'raw average, no shrinkage': { noShrink: true, lambda: 1 },
	'shrinkage, static (proposed)': { lambda: 1 },
	'shrinkage, drift 0.9': { lambda: 0.9 },
	'shrinkage, drift 0.8': { lambda: 0.8 },
};

const records = []; // {variant, season, checkpoint, team, pPO, pTitle, yPO, yTitle}
for (const s of seasonList) {
	const games = regular.filter((g) => g.season === s);
	const teams = [...new Set(games.flatMap((g) => [g.a, g.b]))].sort();
	// Leave-one-season-out variance components (no peeking at the season being forecast).
	const vc = estimateVarianceComponents(regular.filter((g) => g.season !== s));
	for (const cp of checkpointsFor(s)) {
		// Any missing week at or before the checkpoint, or still to be played, makes the schedule incomplete.
		const miss = missingWeeks[s];
		const incomplete = miss.length > 0;
		const played = games.filter((g) => g.week <= cp.week);
		const remaining = games.filter((g) => g.week > cp.week);
		for (const [name, v] of Object.entries(variants)) {
			let res;
			if (v === null) {
				res = new Map(teams.map((t) => [t, { pPlayoffs: info[s].playoffTeams / teams.length, pTitle: 1 / teams.length }]));
			} else {
				res = simulatePlayoffOdds({
					teams, played, remaining, playoffTeams: info[s].playoffTeams,
					sigma2: vc.sigma2,
					tau2: v.coin ? 0 : v.noShrink ? 1e9 : vc.tau2,
					lambda: v.lambda ?? 1, sims: SIMS, seed: 20261201,
				});
			}
			for (const t of teams) {
				records.push({
					variant: name, season: s, checkpoint: cp.label, incomplete,
					team: t, pPO: res.get(t).pPlayoffs, pTitle: res.get(t).pTitle,
					yPO: madePO.get(`${s}|${t}`) ? 1 : 0, yTitle: info[s].champ === t ? 1 : 0,
				});
			}
		}
	}
	process.stderr.write(`season ${s} done (sigma ${vc.sigma.toFixed(1)}, tau ${vc.tau.toFixed(1)})\n`);
}

const eps = 0.5 / SIMS;
const brier = (rs, p, y) => rs.reduce((a, r) => a + (r[p] - r[y]) ** 2, 0) / rs.length;
const logloss = (rs, p, y) => rs.reduce((a, r) => {
	const q = Math.min(1 - eps, Math.max(eps, r[p]));
	return a - (r[y] ? Math.log(q) : Math.log(1 - q));
}, 0) / rs.length;

const cps = ['after week 3', 'after week 6', 'after week 9', 'one week left', 'end of regular season'];
const summarize = (filter) => {
	const out = [];
	for (const cp of cps) for (const name of Object.keys(variants)) {
		const rs = records.filter((r) => r.variant === name && r.checkpoint === cp && filter(r));
		if (!rs.length) continue;
		out.push({
			checkpoint: cp, variant: name, n: rs.length, seasons: new Set(rs.map((r) => r.season)).size,
			brierPO: brier(rs, 'pPO', 'yPO'), loglossPO: logloss(rs, 'pPO', 'yPO'),
			brierTitle: brier(rs, 'pTitle', 'yTitle'), loglossTitle: logloss(rs, 'pTitle', 'yTitle'),
		});
	}
	return out;
};

// Main analysis: seasons with a complete schedule. 2018 and 2022 lack week 10, so every checkpoint
// in those seasons would simulate from an incomplete schedule; they are reported separately.
const main = summarize((r) => !r.incomplete);
const all = summarize(() => true);

// Calibration of the proposed model's playoff odds, pooled over the first three checkpoints.
const calib = [];
const prop = records.filter((r) => r.variant === 'shrinkage, static (proposed)' && !r.incomplete && ['after week 3', 'after week 6', 'after week 9'].includes(r.checkpoint));
const bins = [[0, 0.1], [0.1, 0.3], [0.3, 0.5], [0.5, 0.7], [0.7, 0.9], [0.9, 1.0001]];
for (const [lo, hi] of bins) {
	const rs = prop.filter((r) => r.pPO >= lo && r.pPO < hi);
	if (!rs.length) continue;
	calib.push({ bin: `${Math.round(lo * 100)}–${Math.min(100, Math.round(hi * 100))}%`, n: rs.length, meanForecast: rs.reduce((a, r) => a + r.pPO, 0) / rs.length, observed: rs.reduce((a, r) => a + r.yPO, 0) / rs.length });
}

const result = { generated: new Date().toISOString(), sims: SIMS, missingWeeks, main, allSeasons: all, calibration: calib };
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, 'playoff_odds_backtest.json'), JSON.stringify(result, null, 2));
fs.writeFileSync(path.join(outDir, 'playoff_odds_backtest_records.json'), JSON.stringify(records));
console.log(JSON.stringify({ main, calib }, null, 1));
