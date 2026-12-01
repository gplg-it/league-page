import { leagueID, managers } from '$lib/utils/leagueInfo';
import { get } from 'svelte/store';
import { teamManagersStore } from '$lib/stores';
import { waitForAll } from './multiPromise';
import { getManagers, getTeamData } from './universalFunctions';
import { getLeagueData } from './leagueData';
import { getCached, setCached } from './cache';
import { yahooManagersByYear, YAHOO_MANAGER_IDS } from './yahooHistoricalData';

export const getLeagueTeamManagers = async () => {
    if(get(teamManagersStore) && get(teamManagersStore).currentSeason) {
		return get(teamManagersStore);
	}
	const cached = getCached('teamManagers');
	if(cached) {
		teamManagersStore.update(() => cached);
		return cached;
	}
    let currentLeagueID = leagueID;
	let teamManagersMap = {};
    let finalUsers = {};
    let currentSeason = null;

    // loop through all seasons and create a [year][roster_id]: team, managers object
	while(currentLeagueID && currentLeagueID != 0) {
		const [usersRaw, leagueData, rostersRaw] = await waitForAll(
            fetch(`https://api.sleeper.app/v1/league/${currentLeagueID}/users`, {compress: true}),
			getLeagueData(currentLeagueID),
            fetch(`https://api.sleeper.app/v1/league/${currentLeagueID}/rosters`, {compress: true}),
        ).catch((err) => { console.error(err); });

        const [users, rosters] = await waitForAll(
            usersRaw.json(), 
            rostersRaw.json(), 
        ).catch((err) => { console.error(err); });

        const year = parseInt(leagueData.season);
        currentLeagueID = leagueData.previous_league_id;
        if(!currentSeason) {
            currentSeason = year;
        }
        teamManagersMap[year] = {};
        const processedUsers = processUsers(users);

        // in order to not overwrite most recent data, only add new entries to finalUsers
        for(const processedUserKey in processedUsers) {
            if(finalUsers[processedUserKey]) continue;
            finalUsers[processedUserKey] = processedUsers[processedUserKey];
        }
        for(const roster of rosters) {
            teamManagersMap[year][roster.roster_id] = {
                team: getTeamData(processedUsers, roster.owner_id),
                managers: getManagers(roster, processedUsers),
            };
        }
    }

    // Merge Yahoo-era manager data (from the Yahoo archive)
    // Yahoo logos were not captured, so a Yahoo season shows the manager's current Sleeper avatar
    // (or the default question mark). Yahoo team names stay unpublished (finding F-008), so the
    // team is labelled with the manager's name.
    const currentAvatarOf = (managerID) => {
        for (const entry of Object.values(teamManagersMap[currentSeason] || {})) {
            if (entry.managers?.includes(managerID)) return entry.team?.avatar || null;
        }
        return null;
    };
    for (const [yearStr, roster] of Object.entries(yahooManagersByYear)) {
        const year = parseInt(yearStr);
        if (teamManagersMap[year]) continue;
        teamManagersMap[year] = {};
        for (const member of roster) {
            teamManagersMap[year][member.rosterID] = {
                team: {
                    name: member.name,
                    avatar: currentAvatarOf(member.managerID) || 'managers/question.jpg',
                },
                managers: [member.managerID],
            };
            if (!finalUsers[member.managerID]) {
                finalUsers[member.managerID] = {
                    user_id: member.managerID,
                    display_name: member.name,
                    user_name: member.name,
                };
            }
        }
    }

    const response = {
        currentSeason,
        teamManagersMap,
        users: finalUsers,
    }
    teamManagersStore.update(() => response);
    setCached('teamManagers', response);
    return response;
}

const processUsers = (rawUsers) => {
	let finalUsers = {};
	for(const user of rawUsers) {
        user.user_name = user.user_name ?? user.display_name;
		finalUsers[user.user_id] = user;
        const manager = managers.find(m => m.managerID === user.user_id);
        if(manager) {
            finalUsers[user.user_id].display_name = manager.name;
        }
	}
	return finalUsers;
}
