/*
 * Playoff and title odds by Monte Carlo season simulation.
 *
 * Pure functions, no network and no framework imports, so the same code runs on the site and in
 * the backtest (scripts/backtest-playoff-odds.mjs).
 *
 * Method (see /mnt/project-files/playoff-odds/01-methodology-outline.md, approved 2026-12-01):
 *   1. Each team's weekly score = true level + noise (SD sigma).
 *   2. True level is estimated by empirical-Bayes shrinkage toward the league mean
 *      (Efron & Morris, 70 J. Am. Stat. Ass'n 311 (1975)); optional exponential down-weighting of
 *      older weeks (discount `lambda`) lets strength drift (Glickman & Stern, 93 J. Am. Stat. Ass'n 25 (1998)).
 *   3. Every remaining game and playoff round is played by drawing both teams' scores, so
 *      wins and points-for (the tiebreaker) both come out of the simulation.
 *   4. Seeding: winning percentage, then points-for (confirmed by the commissioner on 2026-12-01 and
 *      matching every archived Yahoo seed 2012-2023).
 *   5. Bracket: only the format observed in all 12 archived seasons is modelled: 6 teams, seeds 1-2
 *      bye, quarterfinals 3v6 and 4v5, semifinals 1 v (4/5 winner) and 2 v (3/6 winner), final, no
 *      reseeding. For any other playoff size, title and bye odds are returned as null.
 */

// Small, fast, seedable PRNG so a run is reproducible.
export const mulberry32 = (seed) => {
	let a = seed >>> 0;
	return () => {
		a = (a + 0x6d2b79f5) >>> 0;
		let t = a;
		t = Math.imul(t ^ (t >>> 15), t | 1);
		t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
		return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
	};
};

const makeNormal = (rand) => {
	let spare = null;
	return () => {
		if (spare !== null) {
			const s = spare;
			spare = null;
			return s;
		}
		let u = 0;
		while (u === 0) u = rand();
		const v = rand();
		const r = Math.sqrt(-2 * Math.log(u));
		spare = r * Math.sin(2 * Math.PI * v);
		return r * Math.cos(2 * Math.PI * v);
	};
};

/**
 * Variance components from completed games: sigma2 = pooled within-team weekly variance,
 * tau2 = variance of true team levels (between-team variance of means minus sampling noise).
 * games: [{ season, a, b, pa, pb }]
 */
export const estimateVarianceComponents = (games) => {
	const byTeam = new Map();
	for (const g of games) {
		for (const [t, p] of [[g.a, g.pa], [g.b, g.pb]]) {
			const k = `${g.season ?? ''}|${t}`;
			if (!byTeam.has(k)) byTeam.set(k, []);
			byTeam.get(k).push(p);
		}
	}
	let ssWithin = 0, dfWithin = 0;
	const means = [], ns = [];
	const seasonOf = [];
	for (const [k, arr] of byTeam) {
		const m = arr.reduce((s, x) => s + x, 0) / arr.length;
		ssWithin += arr.reduce((s, x) => s + (x - m) ** 2, 0);
		dfWithin += arr.length - 1;
		means.push(m);
		ns.push(arr.length);
		seasonOf.push(k.split('|')[0]);
	}
	const sigma2 = ssWithin / Math.max(1, dfWithin);
	// Between-team variance is measured around each season's own mean (scoring rules change by year).
	const seasonMean = new Map();
	seasonOf.forEach((s, i) => {
		const e = seasonMean.get(s) || [0, 0];
		seasonMean.set(s, [e[0] + means[i], e[1] + 1]);
	});
	let ssB = 0, dfB = 0, noise = 0;
	means.forEach((m, i) => {
		const [sum, cnt] = seasonMean.get(seasonOf[i]);
		ssB += (m - sum / cnt) ** 2;
		noise += sigma2 / ns[i];
	});
	dfB = means.length - seasonMean.size;
	const between = ssB / Math.max(1, dfB);
	const tau2 = Math.max(0, between - noise / means.length);
	return { sigma2, tau2, sigma: Math.sqrt(sigma2), tau: Math.sqrt(tau2) };
};

/**
 * Shrinkage estimate of each team's level from this season's games.
 * Returns Map team -> { level, postVar, n, rawMean }.
 */
export const estimateLevels = (teams, played, { sigma2, tau2, lambda = 1 }) => {
	const maxWeek = played.reduce((m, g) => Math.max(m, g.week), 0);
	const all = [];
	const per = new Map(teams.map((t) => [t, { wsum: 0, wx: 0, w2: 0, n: 0, raw: 0 }]));
	for (const g of played) {
		const w = Math.pow(lambda, maxWeek - g.week);
		for (const [t, p] of [[g.a, g.pa], [g.b, g.pb]]) {
			const e = per.get(t);
			if (!e) continue;
			e.wsum += w; e.wx += w * p; e.w2 += w * w; e.n += 1; e.raw += p;
			all.push(p);
		}
	}
	const leagueMean = all.length ? all.reduce((s, x) => s + x, 0) / all.length : 0;
	const out = new Map();
	for (const t of teams) {
		const e = per.get(t);
		if (!e.n) {
			out.set(t, { level: leagueMean, postVar: tau2, n: 0, rawMean: null });
			continue;
		}
		const wMean = e.wx / e.wsum;
		// Effective sample size of a weighted mean (Kish): (sum w)^2 / sum w^2.
		const nEff = (e.wsum * e.wsum) / e.w2;
		const k = tau2 > 0 ? (nEff * tau2) / (nEff * tau2 + sigma2) : 0;
		const level = leagueMean + k * (wMean - leagueMean);
		const postVar = tau2 > 0 ? (tau2 * sigma2) / (nEff * tau2 + sigma2) : 0;
		out.set(t, { level, postVar, n: e.n, rawMean: e.raw / e.n });
	}
	return { levels: out, leagueMean };
};

const seedOrder = (teams, rec) =>
	[...teams].sort((x, y) => {
		const a = rec.get(x), b = rec.get(y);
		const pa = (a.w + 0.5 * a.t) / Math.max(1, a.g), pb = (b.w + 0.5 * b.t) / Math.max(1, b.g);
		if (pb !== pa) return pb - pa;
		return b.pf - a.pf;
	});

/**
 * The games on the path to the title from Sleeper's winners bracket, in playing order, or null when the
 * bracket is missing or incomplete. Placement games (third, fifth) are left out.
 * Returns { games: [{ m, r, t1, t2, w }], teams, alive, lostRound }: t1/t2 are team ids, or { from: m }
 * for the winner of an undecided game; w is the winner's id or null; lostRound maps a beaten team to its round.
 */
export const titleBracket = (rows) => {
	const byId = new Map((rows || []).map((g) => [g.m, g]));
	const last = (rows || []).find((g) => g.p === 1);
	if (!last) return null;
	const games = new Map();
	let complete = true;
	const visit = (g) => {
		if (games.has(g.m)) return;
		const side = (team, from) => {
			const source = from?.w != null ? byId.get(from.w) : null;
			if (source) visit(source);
			if (team != null) return String(team);
			if (source) return source.w != null ? String(source.w) : { from: source.m };
			complete = false;
			return null;
		};
		const t1 = side(g.t1, g.t1_from), t2 = side(g.t2, g.t2_from);
		games.set(g.m, { m: g.m, r: g.r, t1, t2, w: g.w != null ? String(g.w) : null });
	};
	visit(last);
	if (!complete) return null;
	const list = [...games.values()].sort((a, b) => a.r - b.r);
	const teams = new Set(), lostRound = new Map();
	for (const g of list) {
		for (const t of [g.t1, g.t2]) if (typeof t === 'string') teams.add(t);
		if (g.w) lostRound.set(g.w === g.t1 ? g.t2 : g.t1, g.r);
	}
	return { games: list, teams: [...teams], alive: [...teams].filter((t) => !lostRound.has(t)), lostRound };
};

/** Share of an NFL game still to play. game: { phase, quarter, clock } as built by titleGame.js. */
export const gameLeft = (game) => {
	if (game?.phase === 'pre') return 1;
	if (game?.phase !== 'live') return 0;
	const quarter = String(game.quarter ?? '').toUpperCase();
	const [min, sec] = String(game.clock || 'none').split(':').map(Number);
	const minutes = Number.isFinite(min) ? min + (sec || 0) / 60 : null;
	// Overtime is extra time, so points can still be scored until the game is over.
	if (quarter.includes('OT')) return Math.min(10, minutes ?? 5) / 60;
	const q = Number(quarter.match(/[1-4]/)?.[0]);
	if (!q) return 0.5; // halftime, or in progress with no clock yet
	return ((4 - q) * 15 + Math.min(15, minutes ?? 7.5)) / 60;
};

/**
 * What a lineup can still add this week.
 * starters: [{ game, projection }]. Returns { points, share, toCome }: share is the part of the lineup's
 * projection not yet played (1 before the first kickoff, 0 when every starter is done), toCome the
 * projected points in it. Without projections share counts players and toCome is null.
 */
export const liveLineup = (points, starters) => {
	const left = starters.map((s) => gameLeft(s.game));
	const proj = starters.map((s) => Math.max(0, Number(s.projection) || 0));
	const total = proj.reduce((a, b) => a + b, 0);
	// A starter with a game left but no projection would otherwise count as finished.
	if (!total || starters.some((s, i) => left[i] > 0 && s.projection == null)) {
		return { points, toCome: null, share: starters.length ? left.reduce((a, b) => a + b, 0) / starters.length : 0 };
	}
	const toCome = proj.reduce((a, p, i) => a + p * left[i], 0);
	return { points, toCome, share: toCome / total };
};

/** Mean and spread of a team's final score in a week that has started. */
export const liveScore = ({ points, toCome, share }, level, pw, sigma) => ({
	mean: points + (toCome == null ? level * share : pw * toCome + (1 - pw) * level * share),
	sd: sigma * Math.sqrt(share),
});

/**
 * Simulate the rest of the season and the playoffs.
 * opts: {
 *   teams: [id], played: [{week,a,b,pa,pb}], remaining: [{week,a,b}],
 *   playoffTeams, sigma2, tau2, lambda, sims, seed,
 *   projections:      optional Map team -> { [week]: projected points } (e.g. Sleeper projections of the
 *                     team's optimal lineup, scored with the league's scoring settings),
 *   projectionWeight: 0..1 weight on the projection when one exists for that team and week
 *                     (0 = team model only; the weight must come from a backtest),
 *   playoffWeeks:     optional [quarterfinalWeek, semifinalWeek, finalWeek] so playoff rounds can use projections
 *   bracket:          optional result of titleBracket() once the real bracket is set. Its pairings are used as they
 *                     are and its decided games are never replayed, so an eliminated team has no title odds.
 *   live:             optional { week, teams: Map team -> liveLineup() } for a playoff week under way: points
 *                     already scored are kept and only the rest of each lineup is drawn.
 * }
 * Returns Map team -> { pPlayoffs, pBye, pTitle, pFinal, level, avgSeed, pSeed[], pMiss, record,
 *   pNextWin, pTopNext, pTopNextIfWin, pTopNextIfLoss, pPlayoffsIfWin, pPlayoffsIfLoss },
 * with .nextWeek and .finalPairs ([{ teams: [a, b], p }]) attached to the Map.
 * record is the team's actual record from the games already played (before any simulation).
 */
export const simulatePlayoffOdds = (opts) => {
	const { teams, played, remaining, playoffTeams = 6, sigma2, tau2, lambda = 1, sims = 10000, seed = 12345,
		projections = null, projectionWeight = 0, playoffWeeks = [], bracket = null, live = null } = opts;
	const pw = Math.min(1, Math.max(0, projectionWeight || 0));
	const projFor = (t, week) => {
		if (!projections || !pw || week == null) return null;
		const v = projections.get(t)?.[week];
		return Number.isFinite(v) && v > 0 ? v : null;
	};
	const { levels } = estimateLevels(teams, played, { sigma2, tau2, lambda });
	const rand = mulberry32(seed);
	const normal = makeNormal(rand);
	const sigma = Math.sqrt(sigma2);
	const bracketKnown = playoffTeams === 6;

	const base = new Map(teams.map((t) => [t, { w: 0, l: 0, t: 0, g: 0, pf: 0 }]));
	for (const g of played) {
		const A = base.get(g.a), B = base.get(g.b);
		if (!A || !B) continue;
		A.g++; B.g++; A.pf += g.pa; B.pf += g.pb;
		if (g.pa > g.pb) { A.w++; B.l++; } else if (g.pb > g.pa) { B.w++; A.l++; } else { A.t++; B.t++; }
	}

	const cnt = new Map(teams.map((t) => [t, {
		po: 0, bye: 0, title: 0, final: 0, seedSum: 0, seeds: new Array(playoffTeams).fill(0),
		// Next week (the first week still to play): own result, top-`playoffTeams` standing right after
		// it, and playoff qualification, each split by that result.
		nextGames: 0, nextWins: 0, topNext: 0, topNextW: 0, topNextL: 0, poW: 0, poL: 0,
	}]));
	// Remaining games in week order, so the standings can be read right after next week.
	const ordered = [...remaining].sort((x, y) => x.week - y.week);
	const nextWeek = ordered.length ? ordered[0].week : null;
	const finalPairs = new Map(); // "a|b" (sorted) -> times that pair met in the championship game
	const lv = new Map();
	for (let s = 0; s < sims; s++) {
		// Parameter uncertainty: draw each team's true level from its posterior.
		for (const t of teams) {
			const e = levels.get(t);
			lv.set(t, e.level + Math.sqrt(e.postVar) * normal());
		}
		const draw = (t, week) => {
			const now = live && live.week === week ? live.teams.get(t) : null;
			if (now) {
				const { mean, sd } = liveScore(now, lv.get(t), pw, sigma);
				return mean + sd * normal();
			}
			const p = projFor(t, week);
			const mean = p === null ? lv.get(t) : pw * p + (1 - pw) * lv.get(t);
			return mean + sigma * normal();
		};
		const rec = new Map();
		for (const [t, r] of base) rec.set(t, { ...r });
		const nextResult = new Map(); // team -> true (won) / false (lost) in next week's game
		let snapped = false;
		const snapshot = () => {
			snapped = true;
			seedOrder(teams, rec).slice(0, playoffTeams).forEach((t) => {
				const c = cnt.get(t);
				c.topNext++;
				if (nextResult.get(t) === true) c.topNextW++;
				else if (nextResult.get(t) === false) c.topNextL++;
			});
		};
		for (const g of ordered) {
			if (!snapped && g.week !== nextWeek) snapshot();
			const A = rec.get(g.a), B = rec.get(g.b);
			if (!A || !B) continue;
			const pa = draw(g.a, g.week), pb = draw(g.b, g.week);
			A.g++; B.g++; A.pf += pa; B.pf += pb;
			if (pa > pb) A.w++; else B.w++;
			if (g.week === nextWeek) { nextResult.set(g.a, pa > pb); nextResult.set(g.b, pb >= pa); }
		}
		if (!snapped) snapshot();
		for (const [t, won] of nextResult) { const c = cnt.get(t); c.nextGames++; if (won) c.nextWins++; }
		const order = seedOrder(teams, rec);
		const field = order.slice(0, playoffTeams);
		field.forEach((t, i) => {
			const c = cnt.get(t);
			c.po++;
			c.seedSum += i + 1;
			c.seeds[i]++;
			if (nextResult.get(t) === true) c.poW++;
			else if (nextResult.get(t) === false) c.poL++;
		});
		if (!bracketKnown) continue;
		const [s1, s2, s3, s4, s5, s6] = field;
		cnt.get(s1).bye++; cnt.get(s2).bye++;
		const [wQ, wS, wF] = playoffWeeks;
		const play = (x, y, wk) => (draw(x, wk) > draw(y, wk) ? x : y);
		let f1, f2, champion = null;
		if (bracket) {
			const won = new Map();
			const team = (t) => (typeof t === 'string' ? t : won.get(t.from));
			for (const g of bracket.games) {
				const x = team(g.t1), y = team(g.t2);
				const w = g.w ?? play(x, y, playoffWeeks[g.r - 1]);
				won.set(g.m, w);
				if (g === bracket.games[bracket.games.length - 1]) { f1 = x; f2 = y; champion = w; }
			}
		} else {
			const q45 = play(s4, s5, wQ), q36 = play(s3, s6, wQ);
			f1 = play(s1, q45, wS); f2 = play(s2, q36, wS);
		}
		cnt.get(f1).final++; cnt.get(f2).final++;
		const pairKey = [f1, f2].sort().join('|');
		finalPairs.set(pairKey, (finalPairs.get(pairKey) || 0) + 1);
		cnt.get(champion ?? play(f1, f2, wF)).title++;
	}
	const res = new Map();
	for (const t of teams) {
		const c = cnt.get(t);
		res.set(t, {
			pPlayoffs: c.po / sims,
			pBye: bracketKnown ? c.bye / sims : null,
			pTitle: bracketKnown ? c.title / sims : null,
			avgSeed: c.po ? c.seedSum / c.po : null,
			// pSeed[k] = share of simulations in which the team finished as seed k + 1.
			// Together with pMiss these sum to 1 for every team.
			pSeed: c.seeds.map((n) => n / sims),
			pMiss: 1 - c.po / sims,
			record: { ...base.get(t) },
			pFinal: bracketKnown ? c.final / sims : null,
			// Next week. Conditional odds are null when the team has no game that week.
			pNextWin: c.nextGames ? c.nextWins / sims : null,
			pTopNext: c.topNext / sims,
			pTopNextIfWin: c.nextWins ? c.topNextW / c.nextWins : null,
			pTopNextIfLoss: c.nextGames - c.nextWins > 0 ? c.topNextL / (c.nextGames - c.nextWins) : null,
			pPlayoffsIfWin: c.nextWins ? c.poW / c.nextWins : null,
			pPlayoffsIfLoss: c.nextGames - c.nextWins > 0 ? c.poL / (c.nextGames - c.nextWins) : null,
			level: levels.get(t).level,
			rawMean: levels.get(t).rawMean,
		});
	}
	// Championship-game pairings, most likely first (attached to the Map so existing callers are unaffected).
	res.nextWeek = nextWeek;
	res.finalPairs = bracketKnown
		? [...finalPairs].map(([k, n]) => ({ teams: k.split('|'), p: n / sims })).sort((x, y) => y.p - x.p)
		: [];
	return res;
};

/**
 * Probability that x beats y in one week, under the same model (for display / sanity checks).
 */
export const winProbability = (levelX, levelY, sigma) => {
	const z = (levelX - levelY) / (sigma * Math.SQRT2);
	// Normal CDF via erf approximation (Abramowitz & Stegun 7.1.26).
	const t = 1 / (1 + 0.3275911 * Math.abs(z / Math.SQRT2));
	const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-(z * z) / 2);
	return z >= 0 ? 0.5 * (1 + y) : 0.5 * (1 - y);
};
