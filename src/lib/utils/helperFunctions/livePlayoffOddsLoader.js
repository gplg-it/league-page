/*
 * One shared store for the playoff simulation. The homepage shows the odds twice (the projection board
 * and the Playoff Race panel), so both read the same run. During the playoffs it runs again whenever
 * the live scoreboard changes, so the odds and the scoreboard always agree.
 */
import { readable } from 'svelte/store';
import { titleGame } from './titleGameLive';
import { getLeagueData } from './leagueData';
import { getNflState } from './nflState';
import { getLeagueRosters } from './leagueRosters';
import { getLeagueTeamManagers } from './leagueTeamManagers';
import { getLeagueMatchups } from './leagueMatchups';
import { loadPlayers } from './players';
import { waitForAll } from './multiPromise';
import { computeLivePlayoffOdds } from './playoffOddsLive';

let pending = null;

// Official NFL injury report for the season (see src/routes/api/injury_report). Optional: if it cannot
// be loaded, the odds run without the injury adjustment and the method note says so.
const loadInjuryReport = async (season) => {
	try {
		const res = await fetch(`/api/injury_report?season=${encodeURIComponent(season)}`);
		if (!res.ok) return null;
		return await res.json();
	} catch (e) {
		return null;
	}
};

// The real playoff bracket, needed once the regular season is over.
const loadWinnersBracket = async (id) => {
	try {
		const res = await fetch(`https://api.sleeper.app/v1/league/${id}/winners_bracket`);
		return res.ok ? await res.json() : null;
	} catch (e) {
		return null;
	}
};

const loadInputs = () => {
	if (pending) return pending;
	pending = waitForAll(
		getNflState(),
		getLeagueData(),
		getLeagueMatchups(),
		getLeagueRosters(),
		getLeagueTeamManagers(),
		loadPlayers(null),
	).then(async ([nflState, leagueData, matchupsData, rostersData, leagueTeamManagers, playersInfo]) => {
		const [injuryReport, winnersBracket] = leagueData.status === 'pre_draft' ? [null, null]
			: await Promise.all([loadInjuryReport(leagueData.season), loadWinnersBracket(leagueData.league_id)]);
		return { nflState, leagueData, matchupsData, rosters: rostersData?.rosters, players: playersInfo?.players, leagueTeamManagers, injuryReport, winnersBracket };
	}).catch((err) => {
		pending = null; // let a later visit retry
		throw err;
	});
	return pending;
};

const compute = (inputs, game) => ({
	leagueData: inputs.leagueData,
	leagueTeamManagers: inputs.leagueTeamManagers,
	scoresAt: game.updatedAt ?? null,
	odds: inputs.leagueData.status === 'pre_draft'
		? { ready: false, reason: 'Odds appear once the season starts.' }
		: computeLivePlayoffOdds({ ...inputs, winnersBracket: game.bracket ?? inputs.winnersBracket, liveView: game.view }),
});

// What the odds depend on. The simulation runs again only when one of these changes.
const signature = (game) => JSON.stringify((game.view?.games ?? []).map((g) => [g.key, g.winner,
	...[g.a, g.b].map((s) => [s.points, s.starters.map((p) => [p.id, p.projection, p.game?.phase, p.game?.quarter, p.game?.clock])])]));

/** null while loading, then { odds, leagueData, leagueTeamManagers, scoresAt } or { error }. Follows the live scoreboard. */
export const livePlayoffOdds = readable(null, (set) => {
	let stopped = false;
	let done = null; // signature of the last run
	let value = null;
	const stop = titleGame.subscribe(async (game) => {
		// A failed refresh keeps the last scores, so there is nothing new to work out.
		if (game.state === 'loading' || (value && game.stale)) return;
		try {
			const inputs = await loadInputs();
			if (stopped) return;
			const next = signature(game);
			value = next === done ? { ...value, scoresAt: game.updatedAt ?? null } : compute(inputs, game);
			done = next;
			set(value);
		} catch (error) {
			console.error(error);
			if (!stopped && !value) set({ error });
		}
	});
	return () => { stopped = true; stop(); };
});
