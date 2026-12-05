// Backtest: blend of Sleeper player projections with the team-level model, Sleeper seasons 2024-2025.
// Usage: node scripts/backtest-projection-blend.mjs [cacheDir] [outDir]
//
// Data (all from Sleeper; nothing typed in by hand):
//   /v1/league/{id}                     league settings, scoring_settings, roster_positions, previous_league_id
//   /v1/league/{id}/matchups/{week}     each team's points, starters and full roster ("players") that week
//   /v1/league/{id}/winners_bracket     actual playoff field and champion
//   /projections/nfl/{season}/{week}    player projections (same undocumented endpoint and query as computePlayers.js)
// Rosters: the "players" array of each week's matchup row is the roster Sleeper recorded for that week,
// so the roster at the time is used directly; no rebuild from transactions is needed.
// Projected score: the projected optimal lineup from that roster (predictScores, the site's own code),
// with projections scored by the league's scoring_settings exactly as computePlayers.js does (sum of
// stat x multiplier, rounded to 2 decimals). computePlayers.js cannot be imported in plain Node because
// universalFunctions.js pulls in SvelteKit modules, so that 4-line rule is repeated in scoreProjection below.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { estimateLevels, mulberry32 } from '../src/lib/utils/helperFunctions/playoffOdds.js';
import { predictScores } from '../src/lib/utils/helperFunctions/predictOptimalScore.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const cacheDir = process.argv[2] || path.join(root, 'backtest-output/sleeper-cache');
const outDir = process.argv[3] || path.join(root, 'backtest-output');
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
import { estimateVarianceComponents } from '../src/lib/utils/helperFunctions/playoffOdds.js';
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

// ---------- game-level backtest ----------
const WEIGHTS = Array.from({ length: 21 }, (_, i) => i / 20);
const mu = (season, week, t, wt, which) => {
	const r = rowOf.get(`${season}|${week}|${t}`);
	return wt * r[which] + (1 - wt) * teamLevel.get(`${season}|${week}|${t}`);
};
// Predictive SD of the score difference, fitted on the other season only.
const sdDiff = (trainSeason, wt, which, minWeek) => {
	const gs = games.filter((g) => g.season === trainSeason && g.week >= minWeek);
	const ss = gs.reduce((s, g) => {
		const e = (g.pa - g.pb) - (mu(g.season, g.week, g.a, wt, which) - mu(g.season, g.week, g.b, wt, which));
		return s + e * e;
	}, 0);
	return Math.sqrt(ss / gs.length);
};
const EPS = 1e-6;
const scoreGames = (wt, which, minWeek) => {
	const out = { n: 0, brier: 0, logloss: 0, bySeason: {} };
	for (const season of TARGET_SEASONS) {
		const other = TARGET_SEASONS.find((s) => s !== season);
		const sd = sdDiff(other, wt, which, minWeek);
		const gs = games.filter((g) => g.season === season && g.week >= minWeek && g.pa !== g.pb);
		let b = 0, ll = 0;
		for (const g of gs) {
			const p = Phi((mu(season, g.week, g.a, wt, which) - mu(season, g.week, g.b, wt, which)) / sd);
			const y = g.pa > g.pb ? 1 : 0;
			const q = Math.min(1 - EPS, Math.max(EPS, p));
			b += (p - y) ** 2;
			ll -= y ? Math.log(q) : Math.log(1 - q);
		}
		out.bySeason[season] = { n: gs.length, brier: b / gs.length, logloss: ll / gs.length, sdDiff: sd };
		out.n += gs.length; out.brier += b; out.logloss += ll;
	}
	out.brier /= out.n; out.logloss /= out.n;
	return out;
};
const gameResults = {};
for (const which of ['projOpt', 'projStarters']) for (const minWeek of [1, 2, 4]) {
	gameResults[`${which}|from week ${minWeek}`] = WEIGHTS.map((wt) => ({ weight: wt, ...scoreGames(wt, which, minWeek) }));
}

// ---------- playoff-odds backtest ----------
// At checkpoint c (results through week c known), simulate weeks c+1..regWeeks and the bracket.
// Each team's mean for a future week = wt * projection component + (1 - wt) * team level.
// Projection component, using only what a daily update would have had before week c+1:
//   next week (c+1): that week's projected optimal lineup from the roster entering that week;
//   later weeks: the average projected optimal lineup over weeks max(1, c-1)..c+1 (trailing strength),
//   because Sleeper's stored projections for later weeks are final pre-game numbers that would leak
//   injuries and roster moves not yet known at the checkpoint.
const simulate = ({ season, c, wt, sigma, seed }) => {
	const { regWeeks } = data[season];
	const vc = vcFor(season);
	const teams = [...new Set(games.filter((g) => g.season === season).flatMap((g) => [g.a, g.b]))];
	const played = games.filter((g) => g.season === season && g.week <= c);
	const remaining = games.filter((g) => g.season === season && g.week > c);
	const { levels } = estimateLevels(teams, played, { sigma2: vc.sigma2, tau2: vc.tau2, lambda: 1 });
	const trail = new Map(teams.map((t) => {
		const ws = []; for (let w = Math.max(1, c - 1); w <= Math.min(regWeeks, c + 1); w++) ws.push(rowOf.get(`${season}|${w}|${t}`).projOpt);
		return [t, ws.reduce((a, x) => a + x, 0) / ws.length];
	}));
	const projFor = (t, w) => (w === c + 1 ? rowOf.get(`${season}|${w}|${t}`).projOpt : trail.get(t));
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

// Per-team weekly noise SD for the simulation, by weight, fitted on the other season's team-weeks.
const sigmaFor = (season, wt) => {
	const other = TARGET_SEASONS.find((s) => s !== season);
	const rs = rows.filter((r) => r.season === other && r.week >= 2);
	const ss = rs.reduce((s, r) => s + (r.pts - mu(r.season, r.week, r.team, wt, 'projOpt')) ** 2, 0);
	return Math.sqrt(ss / rs.length);
};

const checkpoints = (season) => { const W = data[season].regWeeks; return [3, 6, 9, W - 1]; };
const PO_WEIGHTS = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1];
const poRecords = [];
for (const season of TARGET_SEASONS) {
	for (const c of checkpoints(season)) for (const wt of PO_WEIGHTS) {
		const res = simulate({ season, c, wt, sigma: sigmaFor(season, wt), seed: 20261201 });
		for (const [t, r] of res) poRecords.push({ season, checkpoint: c, weight: wt, team: t, ...r, yPO: data[season].playoffField.has(t) ? 1 : 0, yTitle: data[season].champion === t ? 1 : 0 });
	}
	process.stderr.write(`playoff sims ${season} done\n`);
}
const eps = 0.5 / SIMS;
const agg = (rs, p, y) => ({
	brier: rs.reduce((a, r) => a + (r[p] - r[y]) ** 2, 0) / rs.length,
	logloss: rs.reduce((a, r) => { const q = Math.min(1 - eps, Math.max(eps, r[p])); return a - (r[y] ? Math.log(q) : Math.log(1 - q)); }, 0) / rs.length,
});
const poSummary = [];
for (const cpIdx of [0, 1, 2, 3]) for (const wt of PO_WEIGHTS) {
	const rs = poRecords.filter((r) => r.weight === wt && checkpoints(r.season)[cpIdx] === r.checkpoint);
	poSummary.push({ checkpoint: ['after week 3', 'after week 6', 'after week 9', 'one week left'][cpIdx], weight: wt, n: rs.length, playoffs: agg(rs, 'pPO', 'yPO'), title: agg(rs, 'pTitle', 'yTitle') });
}
const poPooled = PO_WEIGHTS.map((wt) => { const rs = poRecords.filter((r) => r.weight === wt); return { weight: wt, n: rs.length, playoffs: agg(rs, 'pPO', 'yPO'), title: agg(rs, 'pTitle', 'yTitle') }; });

// ---------- projection accuracy diagnostics ----------
const corr = (xs, ys) => {
	const mx = xs.reduce((a, b) => a + b, 0) / xs.length, my = ys.reduce((a, b) => a + b, 0) / ys.length;
	let sxy = 0, sxx = 0, syy = 0;
	xs.forEach((x, i) => { sxy += (x - mx) * (ys[i] - my); sxx += (x - mx) ** 2; syy += (ys[i] - my) ** 2; });
	return sxy / Math.sqrt(sxx * syy);
};
const diag = {};
for (const season of TARGET_SEASONS) {
	const rs = rows.filter((r) => r.season === season);
	diag[season] = {
		leagueId: data[season].L.league_id, regularSeasonWeeks: data[season].regWeeks, teamWeeks: rs.length,
		games: games.filter((g) => g.season === season).length,
		meanActual: rs.reduce((a, r) => a + r.pts, 0) / rs.length,
		meanProjOptimal: rs.reduce((a, r) => a + r.projOpt, 0) / rs.length,
		meanProjStarters: rs.reduce((a, r) => a + r.projStarters, 0) / rs.length,
		corrActualProjOptimal: corr(rs.map((r) => r.pts), rs.map((r) => r.projOpt)),
		corrActualProjStarters: corr(rs.map((r) => r.pts), rs.map((r) => r.projStarters)),
		corrActualTeamLevel: corr(rs.filter((r) => r.week > 1).map((r) => r.pts), rs.filter((r) => r.week > 1).map((r) => teamLevel.get(`${season}|${r.week}|${r.team}`))),
		rosterPlayersWithoutProjection: rs.reduce((a, r) => a + r.missingProj, 0),
		rosterPlayersTotal: rs.reduce((a, r) => a + r.rosterSize, 0),
		zeroProjectionTeamWeeks: rs.filter((r) => r.projOpt === 0).length,
		playoffField: [...data[season].playoffField], champion: data[season].champion,
		varianceComponentsUsed: vcFor(season),
	};
}

const result = { generated: new Date().toISOString(), sims: SIMS, diagnostics: diag, games: gameResults, playoffByCheckpoint: poSummary, playoffPooled: poPooled };
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, 'projection_blend_backtest.json'), JSON.stringify(result, null, 2));
fs.writeFileSync(path.join(outDir, 'projection_blend_team_weeks.json'), JSON.stringify(rows.map((r) => ({ ...r, teamLevel: teamLevel.get(`${r.season}|${r.week}|${r.team}`) }))));
const best = (arr, k) => arr.reduce((b, x) => (x[k] < b[k] ? x : b));
for (const [k, arr] of Object.entries(gameResults)) {
	const b = best(arr, 'brier'), l = best(arr, 'logloss');
	console.log(k, 'team-only', arr[0].brier.toFixed(4), arr[0].logloss.toFixed(4), '| best brier w', b.weight, b.brier.toFixed(4), '| best ll w', l.weight, l.logloss.toFixed(4), '| w=1', arr[20].brier.toFixed(4), arr[20].logloss.toFixed(4));
}
console.log(JSON.stringify(diag, null, 1));
for (const r of poPooled) console.log('pooled', r.weight, r.playoffs.brier.toFixed(4), r.playoffs.logloss.toFixed(4), r.title.brier.toFixed(4), r.title.logloss.toFixed(4));
