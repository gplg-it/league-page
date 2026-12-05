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

export const loadLivePlayoffOdds = () => {
	if (pending) return pending;
	pending = waitForAll(
		getNflState(),
		getLeagueData(),
		getLeagueMatchups(),
		getLeagueRosters(),
		getLeagueTeamManagers(),
		loadPlayers(null),
	).then(([nflState, leagueData, matchupsData, rostersData, leagueTeamManagers, playersInfo]) => {
		const odds = leagueData.status === 'pre_draft'
			? { ready: false, reason: 'Odds appear once the season starts.' }
			: computeLivePlayoffOdds({
				matchupsData, leagueData, nflState,
				rosters: rostersData?.rosters, players: playersInfo?.players,
			});
		return { odds, nflState, leagueData, leagueTeamManagers };
	}).catch((err) => {
		pending = null; // let a later visit retry
		throw err;
	});
	return pending;
};
