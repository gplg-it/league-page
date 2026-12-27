/*
 * One shared run of the live playoff simulation per page load.
 * The homepage shows the odds twice (the projection board under the hero and the Playoff Race
 * panel), so both read the same promise instead of running 10,000 simulations each.
 */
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

export const loadLivePlayoffOdds = () => {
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
		const odds = leagueData.status === 'pre_draft'
			? { ready: false, reason: 'Odds appear once the season starts.' }
			: computeLivePlayoffOdds({
				matchupsData, leagueData, nflState,
				rosters: rostersData?.rosters, players: playersInfo?.players, injuryReport, winnersBracket,
			});
		return { odds, nflState, leagueData, leagueTeamManagers };
	}).catch((err) => {
		pending = null; // let a later visit retry
		throw err;
	});
	return pending;
};
