// Backtest: do NFL inputs (betting lines, injury reports, depth charts, opponent defense, weather, byes)
// improve the live playoff odds when added to Sleeper's projections? Sleeper seasons 2024-2025.
// Usage: node scripts/nfl-inputs/backtest-nfl-inputs.mjs <sleeperCacheDir> <adjustments.json> <outDir>
// Loading, lineup building and the team-level model are copied unchanged from
// scripts/backtest-projection-blend.mjs (PR #16). The only change: each player's projection for a week
// may be shifted by an adjustment fitted on the other season (scripts/nfl-inputs/fit_adjustments.py).
// The live setting is the 75% blend (PROJECTION_WEIGHT = 0.75 in playoffOddsLive.js).
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { estimateLevels, mulberry32 } from '../../src/lib/utils/helperFunctions/playoffOdds.js';
import { predictScores } from '../../src/lib/utils/helperFunctions/predictOptimalScore.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const cacheDir = process.argv[2];
const ADJ = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const outDir = process.argv[4];
const S = 'https://api.sleeper.app';
const CURRENT_LEAGUE = '1399924711089033216';
const TARGET_SEASONS = ['2024', '2025'];
const SIMS = 10000;
const POS = ['DB', 'DEF', 'DL', 'FLEX', 'IDP_FLEX', 'K', 'LB', 'QB', 'RB', 'REC_FLEX', 'SUPER_FLEX', 'TE', 'WR', 'WRRB_FLEX'].map((p) => `position[]=${p}`).join('&');

fs.mkdirSync(cacheDir, { recursive: true });
const get = async (url, name) => {
	const f = path.join(cacheDir, name);
	if (fs.existsSync(f)) return JSON.parse(fs.readFileSync(f, 'utf8'));
	for (let i = 0; ; i++) {
		try {
			const r = await fetch(url);
			if (!r.ok) throw new Error(`HTTP ${r.status}`);
			const d = await r.json();
			fs.writeFileSync(f, JSON.stringify(d));
			return d;
		} catch (e) {
			if (i >= 3) throw new Error(`${url}: ${e.message}`);
			await new Promise((res) => setTimeout(res, 1000 * 2 ** i));
		}
	}
};

const scoreProjection = (stats, sc) => {
	let score = 0;
	for (const k in stats) score += stats[k] * (sc[k] ? sc[k] : 0);
	return (Math.round((score + Number.EPSILON) * 100) / 100).toFixed(2);
};
const num = (x) => parseFloat(x ?? 0);

// ---------- normal CDF ----------
const erf = (x) => {
	const s = Math.sign(x); x = Math.abs(x);
	const t = 1 / (1 + 0.3275911 * x);
	const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
	return s * y;
};
const Phi = (z) => 0.5 * (1 + erf(z / Math.SQRT2));

// ---------- load ----------
const leagues = {};
let id = CURRENT_LEAGUE;
while (id && id !== '0') {
	const l = await get(`${S}/v1/league/${id}`, `league_${id}.json`);
	leagues[l.season] = l;
	id = l.previous_league_id;
}
const missingSeasons = TARGET_SEASONS.filter((s) => !leagues[s]);
if (missingSeasons.length) throw new Error(`No Sleeper league found for ${missingSeasons}`);

const data = {};
for (const season of TARGET_SEASONS) {
	const L = leagues[season];
	const regWeeks = L.settings.playoff_week_start - 1;
	const wb = await get(`${S}/v1/league/${L.league_id}/winners_bracket`, `wb_${L.league_id}.json`);
	const weeks = {};
	const projections = [];
	for (let w = 1; w <= regWeeks; w++) {
		weeks[w] = await get(`${S}/v1/league/${L.league_id}/matchups/${w}`, `m_${L.league_id}_${w}.json`);
		projections.push(await get(`${S}/projections/nfl/${season}/${w}?season_type=regular&${POS}&order_by=ppr`, `p_${season}_${w}.json`));
	}
	// Positions come from the player block on each projection row (no separate /players/nfl download).
	const playerInfo = {};
	for (const wk of projections) for (const r of wk) if (r.player) playerInfo[r.player_id] = { position: r.player.position };
	const players = {};
	for (const pid in playerInfo) players[pid] = { pos: playerInfo[pid].position, wi: {} };
	projections.forEach((wk, i) => {
		for (const r of wk) if (players[r.player_id]) players[r.player_id].wi[i + 1] = { p: scoreProjection(r.stats, L.scoring_settings) };
	});
	const playoffField = new Set(wb.filter((m) => m.r === 1).flatMap((m) => [m.t1, m.t2]));
	for (const m of wb.filter((m) => m.r === 2)) {
		if (!m.t1_from) playoffField.add(m.t1);
		if (!m.t2_from) playoffField.add(m.t2);
	}
	const champion = wb.find((m) => m.p === 1)?.w;
	data[season] = { L, regWeeks, weeks, players, playoffField, champion };
}

// ---------- per-team-week table ----------
const rows = []; // {season, week, team, matchup, pts, projOpt, projStarters, rosterSize, missingProj}
const games = []; // {season, week, a, b, pa, pb}
for (const season of TARGET_SEASONS) {
	const { L, regWeeks, weeks, players } = data[season];
	for (let w = 1; w <= regWeeks; w++) {
		const byM = new Map();
		for (const r of weeks[w]) {
			const roster = (r.players || []).map((pid) => players[pid] || { pos: null });
			const projOpt = predictScores(roster, w, L);
			const projStarters = (r.starters || []).reduce((s, pid) => s + num(players[pid]?.wi?.[w]?.p), 0);
			const missingProj = (r.players || []).filter((pid) => !players[pid]?.wi?.[w]).length;
			rows.push({ season, week: w, team: r.roster_id, matchup: r.matchup_id, pts: r.points, projOpt, projStarters, rosterSize: (r.players || []).length, missingProj });
			if (r.matchup_id == null) continue;
			if (!byM.has(r.matchup_id)) byM.set(r.matchup_id, []);
			byM.get(r.matchup_id).push(r);
		}
		for (const [, pair] of byM) {
			if (pair.length !== 2) continue;
			games.push({ season, week: w, a: pair[0].roster_id, b: pair[1].roster_id, pa: pair[0].points, pb: pair[1].points });
		}
	}
}
const rowOf = new Map(rows.map((r) => [`${r.season}|${r.week}|${r.team}`, r]));

// ---------- variance components from the other Sleeper season ----------
import { estimateVarianceComponents } from '../../src/lib/utils/helperFunctions/playoffOdds.js';
const vcFor = (season) => estimateVarianceComponents(games.filter((g) => g.season !== season));

// Team-level expected score for each team-week from games before that week.
const teamLevel = new Map();
for (const season of TARGET_SEASONS) {
	const vc = vcFor(season);
	const teams = [...new Set(games.filter((g) => g.season === season).flatMap((g) => [g.a, g.b]))];
	for (let w = 1; w <= data[season].regWeeks; w++) {
		const played = games.filter((g) => g.season === season && g.week < w);
		const { levels, leagueMean } = estimateLevels(teams, played, { sigma2: vc.sigma2, tau2: vc.tau2, lambda: 1 });
		// Week 1: no games yet; use the prior season's league mean so the level is not 0.
		const prior = games.filter((g) => g.season !== season);
		const priorMean = prior.reduce((s, g) => s + g.pa + g.pb, 0) / (2 * prior.length);
		for (const t of teams) teamLevel.set(`${season}|${w}|${t}`, played.length ? levels.get(t).level : priorMean);
		void leagueMean;
	}
}


// ---------- projected optimal lineup under each adjustment ----------
const LIVE_W = 0.75;
// projOptFor(model, mode): Map "season|week|team" -> projected optimal lineup with adjusted player projections.
const projOptFor = (model, mode) => {
	const adj = model ? ADJ[model][mode] : {};
	const out = new Map();
	for (const season of TARGET_SEASONS) {
		const { L, regWeeks, weeks, players } = data[season];
		for (let w = 1; w <= regWeeks; w++) for (const r of weeks[w]) {
			const roster = (r.players || []).map((pid) => {
				const pl = players[pid];
				if (!pl) return { pos: null };
				const base = pl.wi?.[w];
				if (!base) return pl;
				const a = adj[`${season}|${w}|${pid}`] || 0;
				return { pos: pl.pos, wi: { [w]: { p: Math.max(0, num(base.p) + a) } } };
			});
			out.set(`${season}|${w}|${r.roster_id}`, predictScores(roster, w, L));
		}
	}
	return out;
};
const EPS = 1e-6;
const evalModel = (model) => {
	const oos = projOptFor(model, 'oos'), ins = projOptFor(model, 'ins');
	const mu = (P, season, week, t, wt) => wt * P.get(`${season}|${week}|${t}`) + (1 - wt) * teamLevel.get(`${season}|${week}|${t}`);
	const res = { games: {}, playoffs: {} };
	for (const wt of [LIVE_W, 1]) {
		const r = { n: 0, brier: 0, logloss: 0, bySeason: {} };
		for (const season of TARGET_SEASONS) {
			const other = TARGET_SEASONS.find((s) => s !== season);
			const tr = games.filter((g) => g.season === other && g.week >= 2);
			const sd = Math.sqrt(tr.reduce((s, g) => s + ((g.pa - g.pb) - (mu(ins, g.season, g.week, g.a, wt) - mu(ins, g.season, g.week, g.b, wt))) ** 2, 0) / tr.length);
			const gs = games.filter((g) => g.season === season && g.week >= 2 && g.pa !== g.pb);
			let b = 0, ll = 0;
			for (const g of gs) {
				const p = Phi((mu(oos, season, g.week, g.a, wt) - mu(oos, season, g.week, g.b, wt)) / sd);
				const y = g.pa > g.pb ? 1 : 0, q = Math.min(1 - EPS, Math.max(EPS, p));
				b += (p - y) ** 2; ll -= y ? Math.log(q) : Math.log(1 - q);
				(r.perGame ||= []).push({ season, week: g.week, a: g.a, b: g.b, p, y });
			}
			r.bySeason[season] = { n: gs.length, brier: b / gs.length, logloss: ll / gs.length, sdDiff: sd };
			r.n += gs.length; r.brier += b; r.logloss += ll;
		}
		r.brier /= r.n; r.logloss /= r.n;
		res.games[wt] = r;
	}
	// playoff odds at the live weight; noise fitted on the other season (its own in-season fit)
	const recs = [];
	for (const season of TARGET_SEASONS) {
		const other = TARGET_SEASONS.find((s) => s !== season);
		const rs = rows.filter((r) => r.season === other && r.week >= 2);
		const sigma = Math.sqrt(rs.reduce((s, r) => s + (r.pts - mu(ins, r.season, r.week, r.team, LIVE_W)) ** 2, 0) / rs.length);
		for (const c of checkpoints(season)) {
			const out = simulate({ season, c, wt: LIVE_W, sigma, seed: 20261201, P: oos });
			for (const [t, x] of out) recs.push({ season, checkpoint: c, cpIdx: checkpoints(season).indexOf(c), team: t, ...x, yPO: data[season].playoffField.has(t) ? 1 : 0, yTitle: data[season].champion === t ? 1 : 0 });
		}
	}
	const eps = 0.5 / SIMS;
	const agg = (rs, p, y) => ({ n: rs.length, brier: rs.reduce((a, r) => a + (r[p] - r[y]) ** 2, 0) / rs.length,
		logloss: rs.reduce((a, r) => { const q = Math.min(1 - eps, Math.max(eps, r[p])); return a - (r[y] ? Math.log(q) : Math.log(1 - q)); }, 0) / rs.length });
	for (const s of [...TARGET_SEASONS, 'pooled']) {
		const sub = recs.filter((r) => s === 'pooled' || r.season === s);
		res.playoffs[s] = { all: agg(sub, 'pPO', 'yPO'), title: agg(sub, 'pTitle', 'yTitle'), byCheckpoint: [0, 1, 2, 3].map((i) => agg(sub.filter((r) => r.cpIdx === i), 'pPO', 'yPO')) };
	}
	return res;
};
const checkpoints = (season) => { const W = data[season].regWeeks; return [3, 6, 9, W - 1]; };
const simulate = ({ season, c, wt, sigma, seed, P }) => {
	const { regWeeks } = data[season];
	const vc = vcFor(season);
	const teams = [...new Set(games.filter((g) => g.season === season).flatMap((g) => [g.a, g.b]))];
	const played = games.filter((g) => g.season === season && g.week <= c);
	const remaining = games.filter((g) => g.season === season && g.week > c);
	const { levels } = estimateLevels(teams, played, { sigma2: vc.sigma2, tau2: vc.tau2, lambda: 1 });
	const trail = new Map(teams.map((t) => {
		const ws = []; for (let w = Math.max(1, c - 1); w <= Math.min(regWeeks, c + 1); w++) ws.push(P.get(`${season}|${w}|${t}`));
		return [t, ws.reduce((a, x) => a + x, 0) / ws.length];
	}));
	const projFor = (t, w) => (w === c + 1 ? P.get(`${season}|${w}|${t}`) : trail.get(t));
	const meanFor = (t, w, lv) => wt * projFor(t, w) + (1 - wt) * lv;
	const rand = mulberry32(seed);
	let spare = null;
	const normal = () => {
		if (spare !== null) { const s = spare; spare = null; return s; }
		let u = 0; while (u === 0) u = rand();
		const v = rand(), r = Math.sqrt(-2 * Math.log(u));
		spare = r * Math.sin(2 * Math.PI * v); return r * Math.cos(2 * Math.PI * v);
	};
	const base = new Map(teams.map((t) => [t, { w: 0, t: 0, g: 0, pf: 0 }]));
	for (const g of played) {
		const A = base.get(g.a), B = base.get(g.b);
		A.g++; B.g++; A.pf += g.pa; B.pf += g.pb;
		if (g.pa > g.pb) A.w++; else if (g.pb > g.pa) B.w++; else { A.t++; B.t++; }
	}
	const cnt = new Map(teams.map((t) => [t, { po: 0, title: 0 }]));
	for (let s = 0; s < SIMS; s++) {
		const lv = new Map(teams.map((t) => { const e = levels.get(t); return [t, e.level + Math.sqrt(e.postVar) * normal()]; }));
		const rec = new Map([...base].map(([t, r]) => [t, { ...r }]));
		for (const g of remaining) {
			const pa = meanFor(g.a, g.week, lv.get(g.a)) + sigma * normal();
			const pb = meanFor(g.b, g.week, lv.get(g.b)) + sigma * normal();
			const A = rec.get(g.a), B = rec.get(g.b);
			A.g++; B.g++; A.pf += pa; B.pf += pb;
			if (pa > pb) A.w++; else B.w++;
		}
		const order = [...teams].sort((x, y) => {
			const a = rec.get(x), b = rec.get(y);
			const d = (b.w + 0.5 * b.t) / b.g - (a.w + 0.5 * a.t) / a.g;
			return d !== 0 ? d : b.pf - a.pf;
		});
		const [s1, s2, s3, s4, s5, s6] = order;
		for (const t of order.slice(0, 6)) cnt.get(t).po++;
		// Playoff games: trailing projected strength for every playoff week.
		const draw = (t) => wt * trail.get(t) + (1 - wt) * lv.get(t) + sigma * normal();
		const play = (x, y) => (draw(x) > draw(y) ? x : y);
		const f1 = play(s1, play(s4, s5)), f2 = play(s2, play(s3, s6));
		cnt.get(play(f1, f2)).title++;
	}
	return new Map(teams.map((t) => [t, { pPO: cnt.get(t).po / SIMS, pTitle: cnt.get(t).title / SIMS }]));
};


const MODELS = [null, ...Object.keys(ADJ)];
// Paired comparison with the live setting, game by game (same games, same noise fit procedure).
const paired = (live, alt) => {
	const out = {};
	for (const season of [...TARGET_SEASONS, 'pooled']) {
		const L = live.filter((g) => season === 'pooled' || g.season === season), A = alt.filter((g) => season === 'pooled' || g.season === season);
		const d = L.map((g, i) => (A[i].p - A[i].y) ** 2 - (g.p - g.y) ** 2);
		const m = d.reduce((a, x) => a + x, 0) / d.length, sd = Math.sqrt(d.reduce((a, x) => a + (x - m) ** 2, 0) / (d.length - 1));
		out[season] = { n: d.length, meanBrierChange: m, se: sd / Math.sqrt(d.length), z: m / (sd / Math.sqrt(d.length)), gamesBetter: d.filter((x) => x < 0).length, gamesWorse: d.filter((x) => x > 0).length };
	}
	return out;
};
const results = {};
for (const m of MODELS) { results[m ?? 'LIVE'] = evalModel(m); process.stderr.write(`${m ?? 'LIVE'} done\n`); }
for (const [k, r] of Object.entries(results)) r.pairedVsLive = paired(results.LIVE.games[LIVE_W].perGame, r.games[LIVE_W].perGame);
for (const [k, r] of Object.entries(results)) console.log('paired', k.padEnd(26), JSON.stringify(Object.fromEntries(Object.entries(r.pairedVsLive).map(([s, x]) => [s, [x.meanBrierChange.toFixed(4), x.se.toFixed(4), x.z.toFixed(2), x.gamesBetter + '/' + x.gamesWorse]]))));
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, 'nfl_inputs_team_level.json'), JSON.stringify({ generated: new Date().toISOString(), sims: SIMS, liveWeight: LIVE_W, results }, null, 1));
for (const [k, r] of Object.entries(results)) {
	const g = r.games[LIVE_W], g1 = r.games[1];
	console.log(k.padEnd(26), 'gameBrier', g.brier.toFixed(4), '(24', g.bySeason['2024'].brier.toFixed(4), '25', g.bySeason['2025'].brier.toFixed(4), ') ll', g.logloss.toFixed(4),
		'| w1', g1.brier.toFixed(4), '| PO', r.playoffs.pooled.all.brier.toFixed(4), '(', r.playoffs['2024'].all.brier.toFixed(4), r.playoffs['2025'].all.brier.toFixed(4), ') title', r.playoffs.pooled.title.brier.toFixed(4));
}
