/*
 * Builds the inputs for simulatePlayoffOdds from live Sleeper data already loaded by the site.
 * Nothing here is hard-coded about the league: playoff start, playoff size and round type all come
 * from leagueData.settings. Where the model does not cover a setting, the value is reported as null.
 */
import archive from '$lib/data/yahooArchive.json';
import { simulatePlayoffOdds, estimateVarianceComponents, titleBracket, liveLineup } from './playoffOdds';
import { predictScores } from './predictOptimalScore';
import { enumerateNextWeekScenarios } from './playoffScenarios';
import { adjustWeeklyProjections } from './injuryAdjustment';

// Weight on Sleeper's projected optimal lineup for a team-week; the rest goes to the team's
// shrunk scoring average. The 2024-2025 Sleeper backtest (/mnt/project-files/playoff-odds/
// 03-projection-blend-report.md) scored w = 1 best (game Brier 0.2197) and w = 0.75 close behind
// (0.2221); the commissioner chose 0.75 on 2026-12-01 as a hedge, because Sleeper does not document
// whether its stored past-week projections are the original pre-game numbers.
export const PROJECTION_WEIGHT = 0.75;
export const SIMS = 10000;

// Ratio of true-talent spread to weekly noise, from the Yahoo archive (scale-free, so it carries over
// to Sleeper's scoring). The noise itself is measured on the current season.
let talentRatio2 = null;
const getTalentRatio2 = () => {
	if (talentRatio2 !== null) return talentRatio2;
	const cols = archive.gameColumns;
	const ix = (k) => cols.indexOf(k);
	const games = archive.games
		.filter((g) => g[ix('type')] === 'regular')
		.map((g) => ({ season: g[ix('season')], week: g[ix('week')], a: g[ix('managerA')], b: g[ix('managerB')], pa: g[ix('pointsA')], pb: g[ix('pointsB')] }));
	const { sigma2, tau2 } = estimateVarianceComponents(games);
	talentRatio2 = sigma2 > 0 ? tau2 / sigma2 : 0;
	return talentRatio2;
};

const sum = (arr) => (arr || []).reduce((s, x) => s + (Number(x) || 0), 0);

/**
 * matchupsData: result of getLeagueMatchups(); leagueData: Sleeper league object;
 * nflState: Sleeper state; rosters: rostersData.rosters; players: playersInfo.players (optional);
 * injuryReport: response of /api/injury_report (optional; null when unavailable);
 * winnersBracket: Sleeper's winners_bracket, needed once the regular season is over;
 * liveView: the scoreboard's view of the playoff week under way (titleGameLive.js), so the odds follow the same scores.
 */
export const computeLivePlayoffOdds = ({ matchupsData, leagueData, nflState, rosters, players, injuryReport = null, winnersBracket = null, liveView = null }) => {
	const settings = leagueData.settings || {};
	const playoffStart = Number(settings.playoff_week_start);
	const playoffTeams = Number(settings.playoff_teams);
	const roundType = Number(settings.playoff_round_type || 0);
	const regularWeeks = playoffStart - 1;

	// Weeks before the current NFL week are complete. A regular-season week under way is simulated in full;
	// in a playoff week the points already scored count (see liveView below).
	let currentWeek = Number(nflState.week) || 1;
	if (nflState.season_type === 'post' || leagueData.status === 'complete') currentWeek = regularWeeks + 1;

	const teams = new Set();
	const played = [];
	const remaining = [];
	for (const { week, matchups } of matchupsData.matchupWeeks) {
		if (week > regularWeeks) continue;
		for (const pair of Object.values(matchups)) {
			if (pair.length !== 2) continue;
			const [A, B] = pair;
			const a = String(A.roster_id), b = String(B.roster_id);
			teams.add(a); teams.add(b);
			if (week < currentWeek) played.push({ week, a, b, pa: sum(A.points), pb: sum(B.points) });
			else remaining.push({ week, a, b });
		}
	}
	const teamList = [...teams];
	// Every regular-season week still to come must have its schedule, or the odds would be wrong.
	const scheduled = new Set([...played, ...remaining].map((g) => g.week));
	for (let w = 1; w <= regularWeeks; w++) {
		if (!scheduled.has(w)) return { ready: false, reason: `The week ${w} schedule is not available from Sleeper.` };
	}
	const playedWeeks = new Set(played.map((g) => g.week)).size;
	if (playedWeeks < 2 || !playoffStart || !playoffTeams) {
		return { ready: false, reason: 'Odds appear once two weeks of results are in.' };
	}

	// Weekly noise from this season; talent spread from the archive ratio.
	const { sigma2 } = estimateVarianceComponents(played.map((g) => ({ ...g, season: 'current' })));
	const tau2 = getTalentRatio2() * sigma2;

	// Projected optimal lineup per team and week, from Sleeper projections (only used if weight > 0).
	let projections = null;
	if (PROJECTION_WEIGHT > 0 && players && rosters) {
		projections = new Map();
		// Same rule as the backtest: the next week uses its own projected optimal lineup; every later
		// week (including the playoffs) uses the average of the projected lineups for the three weeks
		// up to and including the next one, so far-off weeks lean on near-term projections only.
		const next = currentWeek;
		const recent = [next - 2, next - 1, next].filter((w) => w >= 1);
		for (const t of teamList) {
			const roster = rosters[t];
			if (!roster?.players) continue;
			// Injury-report adjustment (commissioner's choice, 2026-12-04): each week with an official report
				// shifts the player's projection; gsis_id from Sleeper first, then the ID table, as in the backtest.
				const rp = roster.players.filter((id) => players[id]).map((id) => {
					const pl = players[id];
					const gsis = pl.gs || injuryReport?.sleeperToGsis?.[id];
					return { pos: pl.pos, wi: injuryReport ? adjustWeeklyProjections(pl.wi, pl.pos, gsis, injuryReport) : pl.wi };
				});
			const nextProj = predictScores(rp, next, leagueData);
			const recentVals = recent.map((w) => predictScores(rp, w, leagueData)).filter((v) => v > 0);
			const later = recentVals.length ? recentVals.reduce((a, b) => a + b, 0) / recentVals.length : null;
			const byWeek = {};
			if (nextProj > 0) byWeek[next] = nextProj;
			if (later) for (let w = next + 1; w <= playoffStart + 3; w++) byWeek[w] = later;
			projections.set(t, byWeek);
		}
	}

	// Only single-week rounds are modelled (round type 0). Other formats: playoff odds only.
	const modelledPlayoffs = playoffTeams === 6 && roundType === 0;
	// Once the regular season is over the real bracket decides who can still win. Without it the odds
	// would replay finished playoff games, so show nothing instead.
	const bracket = modelledPlayoffs && !remaining.length ? titleBracket(winnersBracket) : null;
	if (modelledPlayoffs && !remaining.length && !bracket) {
		return { ready: false, reason: 'The playoff bracket is not available from Sleeper right now.' };
	}
	if (bracket?.alive.length === 1) return { ready: false, reason: 'The champion has been decided, so there is nothing left to project.' };
	// Undecided playoff games keep the points on the scoreboard; only what each lineup has left is drawn.
	// Checked on 2024-2025 by scripts/backtest-live-playoff-odds.mjs.
	const open = bracket ? (liveView?.games ?? []).filter((g) => g.winner == null && g.a.starters.length && g.b.starters.length) : [];
	const live = open.length ? {
		week: liveView.week,
		teams: new Map(open.flatMap((g) => [g.a, g.b]).map((s) => [String(s.rosterID), liveLineup(s.points, s.starters.map((p) => ({
			game: p.game,
			projection: injuryReport && p.projection != null
				? adjustWeeklyProjections({ [liveView.week]: { p: p.projection } }, p.pos, players?.[p.id]?.gs || injuryReport.sleeperToGsis?.[p.id], injuryReport)[liveView.week].p
				: p.projection,
		})))])),
	} : null;
	const res = simulatePlayoffOdds({
		teams: teamList, played, remaining,
		playoffTeams: modelledPlayoffs ? 6 : playoffTeams,
		sigma2, tau2, sims: SIMS, seed: 20261201 + currentWeek,
		projections, projectionWeight: PROJECTION_WEIGHT,
		playoffWeeks: [playoffStart, playoffStart + 1, playoffStart + 2],
		bracket, live,
	});

	// Exact next-week scenarios from known facts: current records and next week's actual schedule.
	const nextWeek = res.nextWeek;
	const records = new Map(teamList.map((t) => [t, { ...res.get(t).record }]));
	const scenarios = nextWeek == null ? null : enumerateNextWeekScenarios(
		records,
		remaining.filter((g) => g.week === nextWeek).map(({ a, b }) => ({ a, b })),
		modelledPlayoffs ? 6 : playoffTeams,
	);

	// In the playoffs: 'alive', 'lost' (with the week it lost) or 'missed', straight from the bracket.
	const playoff = (t) => !bracket ? null
		: bracket.lostRound.has(t) ? { status: 'lost', week: playoffStart + bracket.lostRound.get(t) - 1 }
		: { status: bracket.teams.includes(t) ? 'alive' : 'missed' };
	const rows = teamList.map((t) => ({ rosterID: t, ...res.get(t), scenario: scenarios?.perTeam.get(t) ?? null, playoff: playoff(t) }));
	rows.sort((x, y) => (y.pTitle ?? 0) - (x.pTitle ?? 0) || y.pPlayoffs - x.pPlayoffs);
	return {
		ready: true,
		rows,
		currentWeek,
		regularWeeks,
		playoffStart,
		championshipWeek: modelledPlayoffs ? playoffStart + 2 : null,
		playoffTeams,
		titleModelled: modelledPlayoffs,
		projectionWeight: PROJECTION_WEIGHT,
		injuryAdjusted: Boolean(projections && injuryReport),
		gamesPlayed: played.length,
		nextWeek,
		// When next week is the last regular-season week, "top 6 after next week" is the playoff field.
		nextIsFinalRegularWeek: nextWeek === regularWeeks,
		scenarioCombos: scenarios?.combos ?? null,
		scenarioGames: scenarios?.games ?? null,
		finalPairs: res.finalPairs,
		inPlayoffs: Boolean(bracket),
		liveWeek: live?.week ?? null,
		finalSet: bracket?.alive.length === 2,
	};
};
