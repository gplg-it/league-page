/*
 * Live data for the Title Game stadium: the championship, the third-place game, and the semifinals
 * that feed them. Everything comes from Sleeper: who plays from the winners bracket, scores from
 * matchups, stat lines from weekly stats, NFL clocks from the scores feed.
 *
 * The functions in this file are pure. Fetching and polling live in titleGameLive.js.
 */

const BENCH_SLOTS = new Set(['BN', 'IR', 'TAXI']);

export const starterSlots = (rosterPositions = []) => rosterPositions.filter((p) => !BENCH_SLOTS.has(p));

/**
 * The latest playoff round whose teams are known.
 * Returns { stage: 'final' | 'semis' | 'early', round, week, games: [{ key, kind, t1, t2, winner }] },
 * or null before the bracket has teams. The fifth-place game is left out.
 */
export const currentRound = (bracket, playoffStart) => {
	const rows = (bracket || []).filter((m) => m && m.p !== 5);
	if (!rows.length || !playoffStart) return null;
	const lastRound = Math.max(...rows.map((m) => m.r));
	for (let r = lastRound; r >= 1; r--) {
		const games = rows.filter((m) => m.r === r && m.t1 != null && m.t2 != null);
		// The last round counts once the title game itself is set, not only the third-place game.
		if (!games.length || (r === lastRound && !games.some((m) => m.p === 1))) continue;
		const stage = r === lastRound ? 'final' : r === lastRound - 1 ? 'semis' : 'early';
		return {
			stage,
			round: r,
			week: Number(playoffStart) + r - 1,
			games: games
				.sort((a, b) => (a.p ?? 0) - (b.p ?? 0) || a.m - b.m)
				.map((m) => ({
					key: `m${m.m}`,
					kind: m.p === 1 ? 'title' : m.p === 3 ? 'third' : stage === 'semis' ? 'semi' : 'early',
					t1: m.t1,
					t2: m.t2,
					winner: m.w ?? null,
				})),
		};
	}
	return null;
};

/** NFL games of the week keyed by team abbreviation. */
export const gamesByTeam = (scores) => {
	const map = {};
	for (const g of scores || []) {
		const md = g.metadata || {};
		const home = md.home_team ?? g.home;
		const away = md.away_team ?? g.away;
		if (!home || !away) continue;
		const phase = g.status === 'complete' || md.is_over ? 'done'
			: g.status === 'in_game' || md.is_in_progress ? 'live' : 'pre';
		const game = {
			phase, home, away,
			homeScore: md.home_score ?? null,
			awayScore: md.away_score ?? null,
			quarter: md.quarter || null,
			clock: md.time_remaining || null,
			kickoff: g.start_time ?? (md.date_time ? Date.parse(md.date_time) : null),
			possession: phase === 'live' ? md.possession || null : null,
			territory: md.yard_line_territory || null,
			yardLine: md.yard_line ?? null,
		};
		map[home] = game;
		map[away] = game;
	}
	return map;
};

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** One readable stat line. Works on a full line or on the difference between two of them. */
export const statLine = (stats, pos) => {
	if (!stats) return '';
	const s = (k) => Math.round((Number(stats[k]) || 0) * 100) / 100;
	const out = [];
	const add = (n, text) => { if (n) out.push(text); };
	if (pos === 'DEF') {
		if (stats.pts_allow != null) out.push(`${s('pts_allow')} allowed`);
		add(s('sack'), plural(s('sack'), 'sack'));
		add(s('int'), `${s('int')} INT`);
		add(s('fum_rec'), `${s('fum_rec')} FR`);
		add(s('def_td') + s('def_st_td'), `${s('def_td') + s('def_st_td')} TD`);
		add(s('safe'), plural(s('safe'), 'safety', 'safeties'));
		return out.join(', ');
	}
	if (pos === 'K') {
		add(s('fga'), `${s('fgm')}/${s('fga')} FG`);
		add(s('xpa'), `${s('xpm')}/${s('xpa')} XP`);
		return out.join(', ');
	}
	add(s('pass_yd'), `${s('pass_yd')} pass yd`);
	add(s('pass_td'), `${s('pass_td')} pass TD`);
	add(s('pass_int'), `${s('pass_int')} INT`);
	add(s('rush_yd'), `${s('rush_yd')} rush yd`);
	add(s('rush_td'), `${s('rush_td')} rush TD`);
	add(s('rec'), `${s('rec')} rec`);
	add(s('rec_yd'), `${s('rec_yd')} rec yd`);
	add(s('rec_td'), `${s('rec_td')} rec TD`);
	add(s('st_td'), `${s('st_td')} return TD`);
	add(s('fum_lost'), plural(s('fum_lost'), 'fumble') + ' lost');
	return out.join(', ');
};

const TD_KEYS = ['pass_td', 'rush_td', 'rec_td', 'def_td', 'def_st_td', 'st_td', 'fum_rec_td'];

const num = (x) => Number(x) || 0;
const cents = (x) => Math.round(x * 100) / 100;

/** One side of a matchup: total, starters with their NFL game, and how many are done / playing / to come. */
export const buildSide = ({ rosterID, matchups, week, slots, players, stats, nflGames }) => {
	const m = (matchups || []).find((x) => String(x.roster_id) === String(rosterID));
	const starters = (m?.starters || []).map((id, i) => {
		const p = players?.[id];
		const empty = !id || id === '0';
		const team = empty ? null : p?.t ?? (/^[A-Z]{2,3}$/.test(id) ? id : null);
		const game = team ? nflGames[team] ?? null : null;
		const pos = p?.pos ?? (team === id ? 'DEF' : '');
		const inRedZone = game?.phase === 'live' && game.possession === team && game.territory && game.territory !== team && game.yardLine != null && game.yardLine <= 20;
		const proj = p?.wi?.[week]?.p;
		return {
			id, empty, team, pos, game,
			slot: slots[i] ?? pos,
			first: p?.fn ?? '',
			last: pos === 'DEF' && p ? p.ln : p?.ln ?? (empty ? 'Empty slot' : id),
			points: cents(num(m.starters_points?.[i])),
			stats: stats?.[id] ?? null,
			// No NFL game this week (bye or empty slot) means nothing more can be scored.
			phase: game ? game.phase : 'none',
			hasBall: game?.phase === 'live' && game.possession === team,
			inRedZone: Boolean(inRedZone),
			projection: proj != null && !Number.isNaN(Number(proj)) ? Number(proj) : null,
		};
	});
	const count = (ph) => starters.filter((s) => s.phase === ph).length;
	const toCome = starters.filter((s) => s.phase === 'pre');
	return {
		rosterID,
		points: cents(num(m?.custom_points ?? m?.points)),
		starters,
		live: count('live'),
		toPlay: toCome.length,
		done: count('done') + count('none'),
		// Projection for players who have not kicked off. Null if any of them lacks one.
		toComeProjected: toCome.length && toCome.every((s) => s.projection != null)
			? cents(toCome.reduce((t, s) => t + s.projection, 0)) : null,
	};
};

/**
 * pre: nobody has kicked off. live: someone is playing. break: between NFL games.
 * whistle: every starter is done but Sleeper has not closed the week. final: Sleeper names a winner.
 */
export const gameStatus = (a, b, winner) => {
	if (winner != null) return 'final';
	const all = [...a.starters, ...b.starters];
	if (!all.length) return 'pre';
	if (all.some((s) => s.phase === 'live')) return 'live';
	const pre = all.some((s) => s.phase === 'pre');
	const done = all.some((s) => s.phase === 'done');
	if (pre) return done ? 'break' : 'pre';
	return done ? 'whistle' : 'pre';
};

export const nextKickoff = (sides) => {
	const times = sides.flatMap((s) => s.starters).filter((s) => s.phase === 'pre' && s.game?.kickoff).map((s) => s.game.kickoff);
	return times.length ? Math.min(...times) : null;
};

/**
 * Where the ball sits, in yards from the left goal line. Midfield is a tie and each point of lead is
 * one yard toward the other team's end zone; a lead of 50 or more is in the end zone.
 */
export const ballYard = (pointsA, pointsB) => {
	const lead = pointsA - pointsB;
	if (lead >= 50) return 105;
	if (lead <= -50) return -5;
	return 50 + lead;
};

/**
 * Scoring changes since the last snapshot. `memory` maps player id to the points and stats he had when
 * his points last changed, so a stat line that reaches Sleeper before the points is not lost. When the
 * points come first, the play is reported without a description and reported again, with `amends` set to
 * its `play` key, once the stats explain it.
 */
export const scoringEvents = (sides, memory) => {
	const events = [];
	sides.forEach((side) => {
		for (const s of side.starters) {
			if (s.empty) continue;
			const prev = memory.get(s.id);
			if (!prev) { memory.set(s.id, { points: s.points, stats: s.stats }); continue; }
			const change = cents(s.points - prev.points);
			if (!change && !prev.pending) continue;
			const diff = {};
			for (const k of Object.keys(s.stats || {})) {
				const d = num(s.stats[k]) - num(prev.stats?.[k]);
				if (d) diff[k] = d;
			}
			if (s.pos === 'DEF') delete diff.pts_allow;
			const explained = Object.keys(diff).length > 0;
			if (!change && !explained) continue;
			const delta = cents(change + (prev.pending?.delta ?? 0));
			const play = prev.pending?.play ?? Symbol(s.id);
			events.push({
				player: s, rosterID: side.rosterID, delta, play, amends: prev.pending ? play : null,
				touchdown: delta > 0 && TD_KEYS.some((k) => diff[k] > 0),
				detail: statLine(diff, s.pos),
			});
			memory.set(s.id, { points: s.points, stats: explained ? s.stats : prev.stats, pending: explained ? null : { play, delta } });
		}
	});
	return events.sort((a, b) => Number(b.touchdown) - Number(a.touchdown) || Math.abs(b.delta) - Math.abs(a.delta));
};

/** Whole view for one refresh. */
export const buildTitleGame = ({ round, league, matchups, stats, scores, players }) => {
	const slots = starterSlots(league.roster_positions);
	const nflGames = gamesByTeam(scores);
	const games = round.games.map((g) => {
		const [a, b] = [g.t1, g.t2].map((rosterID) => buildSide({ rosterID, matchups, week: round.week, slots, players, stats, nflGames }));
		return { ...g, a, b, status: gameStatus(a, b, g.winner), kickoff: nextKickoff([a, b]), yard: ballYard(a.points, b.points) };
	});
	return { ...round, season: league.season, games };
};
