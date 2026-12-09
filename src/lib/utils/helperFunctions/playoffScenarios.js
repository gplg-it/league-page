/*
 * Exact standings scenarios for next week, from known facts only.
 *
 * Every combination of win/loss results for next week's scheduled games is enumerated (2^games).
 * For each combination, a team's place in the top `cut` is classed by record alone:
 *   in  - fewer than `cut` teams can finish ahead of or level with it (any points-for order),
 *   out - at least `cut` teams finish with a strictly better winning percentage,
 *   pf  - its place depends on the points-for tiebreak, which next week's scores will decide.
 * Nothing here is estimated: no projections, no simulation. A scheduled tie (equal scores) is not
 * enumerated; it is vanishingly rare in this league's decimal scoring and would be shown once it happened.
 */

const MAX_GAMES = 12; // 4,096 combinations; above this the enumeration is skipped

/**
 * records: Map team -> { w, l, t, g, pf } (games already played)
 * games:   [{ a, b }] next week's matchups
 * cut:     number of places that count (playoff spots)
 * Returns null if there are too many games, else
 *   { combos, perTeam: Map team -> { opponent, win: {in,out,pf}, loss: {in,out,pf}, status } }
 */
export const enumerateNextWeekScenarios = (records, games, cut) => {
	if (!games.length || games.length > MAX_GAMES || !cut) return null;
	const teams = [...records.keys()];
	const opponent = new Map();
	for (const g of games) { opponent.set(g.a, g.b); opponent.set(g.b, g.a); }

	const tally = new Map(teams.map((t) => [t, { win: { in: 0, out: 0, pf: 0 }, loss: { in: 0, out: 0, pf: 0 }, idle: { in: 0, out: 0, pf: 0 } }]));
	const combos = 1 << games.length;
	for (let mask = 0; mask < combos; mask++) {
		const wins = new Map(teams.map((t) => [t, 0]));
		const result = new Map();
		games.forEach((g, i) => {
			const aWins = (mask >> i) & 1;
			const winner = aWins ? g.a : g.b;
			wins.set(winner, wins.get(winner) + 1);
			result.set(g.a, aWins ? 'win' : 'loss');
			result.set(g.b, aWins ? 'loss' : 'win');
		});
		const pct = new Map(teams.map((t) => {
			const r = records.get(t);
			const played = r.g + (opponent.has(t) ? 1 : 0);
			return [t, played ? (r.w + wins.get(t) + 0.5 * r.t) / played : 0];
		}));
		for (const t of teams) {
			const mine = pct.get(t);
			let better = 0, level = 0;
			for (const u of teams) {
				if (u === t) continue;
				const theirs = pct.get(u);
				if (theirs > mine + 1e-12) better++;
				else if (Math.abs(theirs - mine) <= 1e-12) level++;
			}
			const cls = better >= cut ? 'out' : better + level + 1 <= cut ? 'in' : 'pf';
			tally.get(t)[result.get(t) || 'idle'][cls]++;
		}
	}

	const perTeam = new Map();
	for (const t of teams) {
		const x = tally.get(t);
		const all = ['win', 'loss', 'idle'].reduce((s, k) => ({ in: s.in + x[k].in, out: s.out + x[k].out, pf: s.pf + x[k].pf }), { in: 0, out: 0, pf: 0 });
		let status;
		if (all.out === 0 && all.pf === 0) status = 'clinched';
		else if (all.in === 0 && all.pf === 0) status = 'eliminated';
		else if (opponent.has(t) && x.win.out === 0 && x.win.pf === 0) status = 'in-with-win';
		else status = 'alive';
		perTeam.set(t, { opponent: opponent.get(t) ?? null, win: x.win, loss: x.loss, idle: x.idle, status });
	}
	return { combos, games: games.length, perTeam };
};
