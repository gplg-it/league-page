// Shared look and lookups for the Title Game boards.
import { getTeamFromTeamManagers, renderManagerNames } from '$lib/utils/helperFunctions/universalFunctions';

export const SIDE_COLORS = { a: '#d92b3a', b: '#2d6cdf' };
export const DEFAULT_PLAYER = 'https://sleepercdn.com/images/v2/icons/player_default.webp';

export const teamInfo = (teamManagers, rosterID) => {
	try {
		const team = getTeamFromTeamManagers(teamManagers, rosterID);
		return { name: team.name?.trim() || `Team ${rosterID}`, avatar: team.avatar, manager: renderManagerNames(teamManagers, rosterID) };
	} catch (e) {
		return { name: `Team ${rosterID}`, avatar: DEFAULT_PLAYER, manager: '' };
	}
};

export const KIND_TITLES = { title: 'Championship', third: 'Third-place game', semi: 'Semifinal', early: 'First round' };

export const kickoffText = (ms) => ms == null ? null
	: new Date(ms).toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' });

export const statusText = (game) => ({
	pre: game.kickoff ? `Kicks off ${kickoffText(game.kickoff)}` : 'Kickoff time not posted',
	live: 'Live now',
	break: game.kickoff ? `Next kickoff ${kickoffText(game.kickoff)}` : 'Between games',
	whistle: 'All players done. Sleeper makes it official when the week closes.',
	final: 'Final',
}[game.status]);

export const leadText = (game, nameA, nameB) => {
	const lead = game.a.points - game.b.points;
	if (Math.abs(lead) < 0.005) return game.status === 'pre' ? 'Ball at midfield' : 'All square at midfield';
	const verb = game.status === 'final' ? 'won by' : 'by';
	return `${lead > 0 ? nameA : nameB} ${verb} ${Math.abs(lead).toFixed(2)}`;
};
