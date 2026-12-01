import { getLeagueData } from "./leagueData"
import { leagueID } from '$lib/utils/leagueInfo';
import { getNflState } from "./nflState"
import { waitForAll } from './multiPromise';
import { getRosterIDFromManagerIDAndYear } from '$lib/utils/helperFunctions/universalFunctions';
import { getLeagueTeamManagers } from "./leagueTeamManagers";
import { getCached, setCached } from './cache';
import { yahooMatchups } from './yahooHistoricalData';

export const getRivalryMatchups = async (userOneID, userTwoID) => {
    if(!userOneID || !userTwoID) {
        return;
    }

    const cacheKey = `rivalry_${[userOneID, userTwoID].sort().join('_')}`;
    const cached = getCached(cacheKey);
    if(cached) {
        return cached;
    }

    let curLeagueID = leagueID;

	const [nflState, teamManagers] = await waitForAll(
		getNflState(),
		getLeagueTeamManagers(),
	).catch((err) => { console.error(err); });

	let week = 1;
	if(nflState.season_type == 'regular') {
		week = nflState.display_week;
	} else if(nflState.season_type == 'post') {
		week = 18;
	}

    const rivalry = {
        points: {
            one: 0,
            two: 0,
        },
        wins: {
            one: 0,
            two: 0,
        },
        ties: 0,
        matchups: []
    }

    while(curLeagueID && curLeagueID != 0) {
        const leagueData = await getLeagueData(curLeagueID).catch((err) => { console.error(err); });
        const year = leagueData.season;
        const rosterIDOne = getRosterIDFromManagerIDAndYear(teamManagers, userOneID, year);
        const rosterIDTwo = getRosterIDFromManagerIDAndYear(teamManagers, userTwoID, year);
        if(!rosterIDOne || !rosterIDTwo || rosterIDOne == rosterIDTwo) {
            curLeagueID = leagueData.previous_league_id;
            week = 18;
            continue;
        }

        // pull in all matchup data for the season
        const matchupsPromises = [];
        for(let i = 1; i < leagueData.settings.playoff_week_start; i++) {
            matchupsPromises.push(fetch(`https://api.sleeper.app/v1/league/${curLeagueID}/matchups/${i}`, {compress: true}))
        }
        const matchupsRes = await waitForAll(...matchupsPromises);

        // convert the json matchup responses
        const matchupsJsonPromises = [];
        for(const matchupRes of matchupsRes) {
            const data = matchupRes.json();
            matchupsJsonPromises.push(data)
            if (!matchupRes.ok) {
                throw new Error(data);
            }
        }
        const matchupsData = await waitForAll(...matchupsJsonPromises).catch((err) => { console.error(err); }).catch((err) => { console.error(err); });

        // process all the matchups
        for(let i = 1; i < matchupsData.length + 1; i++) {
            const processed = processRivalryMatchups(matchupsData[i - 1], i, rosterIDOne, rosterIDTwo);
            if(processed) {
                const {matchup, week} = processed;
                const sideA = matchup[0];
                const sideB = matchup[1];
                let sideAPoints = sideA.points.reduce((t, nV) => t + nV, 0);
                let sideBPoints = sideB.points.reduce((t, nV) => t + nV, 0);
                rivalry.points.one += sideAPoints;
                rivalry.points.two += sideBPoints;
                if(sideAPoints > sideBPoints) {
                    rivalry.wins.one++;
                } else if(sideAPoints < sideBPoints) {
                    rivalry.wins.two++;
                } else {
                    rivalry.ties++;
                }
                rivalry.matchups.push({
                    week,
                    year,
                    matchup,
                })
            }
        }
        curLeagueID = leagueData.previous_league_id;
        week = 18;
    }

    addYahooRivalryGames(rivalry, userOneID, userTwoID);

    rivalry.matchups.sort((a, b) => {
        var yearOrder = b.year - a.year;
        var weekOrder = b.week - a.week;
        return yearOrder || weekOrder;
    });

    setCached(cacheKey, rivalry);

	return rivalry;
}

const processRivalryMatchups = (inputMatchups, week, rosterIDOne, rosterIDTwo) => {
	if(!inputMatchups || inputMatchups.length == 0) {
		return false;
	}
	const matchups = {};
	for(const match of inputMatchups) {
        if(match.roster_id == rosterIDOne || match.roster_id == rosterIDTwo) {
            if(!matchups[match.matchup_id]) {
                matchups[match.matchup_id] = [];
            }
            matchups[match.matchup_id].push({
                roster_id: match.roster_id,
                starters: match.starters,
                points: match.starters_points,
            })
        }
	}
    const keys = Object.keys(matchups);
    const matchup = matchups[keys[0]];
    // if the two teams played each other, there will only be one matchup, or if
    // there is one matchup that only has half the matchup, then one of the teams wasn't in the league yet
    if(keys.length > 1 || matchup.length == 1) {
        return;
    }
    // make sure that the order matches
    if(matchup[0].roster_id == rosterIDTwo) {
        const two = matchup.shift();
        matchup.push(two);
    }
	return {matchup, week};
}

// Yahoo years (2012-2023): regular-season games from the Yahoo archive, matching the Sleeper part
// above (regular season only). Lineups were not captured, so a Yahoo game carries its score only.
export const addYahooRivalryGames = (rivalry, userOneID, userTwoID) => {
    const games = {};
    for(const m of yahooMatchups) {
        if(m.managerID != userOneID && m.managerID != userTwoID) continue;
        (games[`${m.year}-${m.week}-${m.matchup_id}`] ||= []).push(m);
    }
    for(const pair of Object.values(games)) {
        if(pair.length !== 2) continue;
        const one = pair.find(m => m.managerID == userOneID);
        const two = pair.find(m => m.managerID == userTwoID);
        if(!one || !two) continue;
        rivalry.points.one += one.points;
        rivalry.points.two += two.points;
        if(one.points > two.points) {
            rivalry.wins.one++;
        } else if(one.points < two.points) {
            rivalry.wins.two++;
        } else {
            rivalry.ties++;
        }
        rivalry.matchups.push({
            week: one.week,
            year: one.year,
            platform: 'yahoo',
            matchup: null,
            score: {
                one: { rosterID: one.roster_id, points: one.points },
                two: { rosterID: two.roster_id, points: two.points },
            },
        });
    }
}
