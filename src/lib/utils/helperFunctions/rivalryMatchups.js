import { getLeagueData } from "./leagueData"
import { leagueID } from '$lib/utils/leagueInfo';
import { getNflState } from "./nflState"
import { waitForAll } from './multiPromise';
import { getRosterIDFromManagerIDAndYear } from '$lib/utils/helperFunctions/universalFunctions';
import { getLeagueTeamManagers } from "./leagueTeamManagers";
import { getCached, setCached } from './cache';
import { yahooMatchups, yahooPlayoffGames } from './yahooHistoricalData';

// Head-to-head history of two managers, 2012 to the present.
// Regular-season meetings make up the main tally (wins, points, ties). Playoff and placement
// (3rd/5th place) meetings are counted separately in `postseason`. Lower consolation games are
// left out in both eras because the Yahoo archive does not record them.
export const getRivalryMatchups = async (userOneID, userTwoID) => {
    if(!userOneID || !userTwoID) {
        return;
    }

    const cacheKey = `rivalry_v2_${userOneID}_${userTwoID}`;
    const cached = getCached(cacheKey);
    if(cached) {
        return cached;
    }

	const [nflState, teamManagers] = await waitForAll(
		getNflState(),
		getLeagueTeamManagers(),
	).catch((err) => { console.error(err); });

    const tally = () => ({ points: { one: 0, two: 0 }, wins: { one: 0, two: 0 }, ties: 0, games: 0 });
    const regular = tally();
    const postseason = tally();
    const matchups = [];

    const addMeeting = ({ year, week, type, platform, one, two, matchup = null }) => {
        const t = type === 'regular' ? regular : postseason;
        t.games++;
        t.points.one += one;
        t.points.two += two;
        if(one > two) t.wins.one++;
        else if(two > one) t.wins.two++;
        else t.ties++;
        matchups.push({ year: String(year), week, type, platform, scores: { one, two }, matchup });
    };

    // --- Sleeper seasons (2024-) ---
    let curLeagueID = leagueID;
    while(curLeagueID && curLeagueID != 0) {
        const leagueData = await getLeagueData(curLeagueID).catch((err) => { console.error(err); });
        const year = leagueData.season;
        const rosterIDOne = getRosterIDFromManagerIDAndYear(teamManagers, userOneID, year);
        const rosterIDTwo = getRosterIDFromManagerIDAndYear(teamManagers, userTwoID, year);
        const nextID = leagueData.previous_league_id;
        if(!rosterIDOne || !rosterIDTwo || rosterIDOne == rosterIDTwo) {
            curLeagueID = nextID;
            continue;
        }

        const playoffStart = leagueData.settings.playoff_week_start;
        const lastRegular = completedRegularWeeks(leagueData, nflState);
        const complete = leagueData.status == 'complete';

        const weeks = [];
        for(let w = 1; w <= lastRegular; w++) weeks.push(w);
        let winnersBracket = [];
        if(complete) {
            const res = await fetch(`https://api.sleeper.app/v1/league/${curLeagueID}/winners_bracket`, {compress: true});
            winnersBracket = res.ok ? (await res.json()) || [] : [];
            const rounds = Math.max(0, ...winnersBracket.map(m => m.r));
            for(let w = playoffStart; w < playoffStart + rounds; w++) weeks.push(w);
        }

        const matchupsRes = await waitForAll(...weeks.map(w => fetch(`https://api.sleeper.app/v1/league/${curLeagueID}/matchups/${w}`, {compress: true})));
        const matchupsData = await waitForAll(...matchupsRes.map(r => {
            if(!r.ok) throw new Error(`Sleeper matchups request failed (${r.status})`);
            return r.json();
        }));

        weeks.forEach((week, i) => {
            const processed = processRivalryMatchups(matchupsData[i], rosterIDOne, rosterIDTwo);
            if(!processed) return;
            let type = 'regular';
            if(week >= playoffStart) {
                const round = week - playoffStart + 1;
                const game = winnersBracket.find(m => m.r == round
                    && [m.t1, m.t2].map(String).sort().join() == [rosterIDOne, rosterIDTwo].map(String).sort().join());
                if(!game) return; // consolation bracket game
                type = game.p == 3 || game.p == 5 ? 'placement' : 'playoff';
            }
            addMeeting({ year, week, type, platform: 'sleeper', one: processed.one, two: processed.two, matchup: processed.matchup });
        });
        curLeagueID = nextID;
    }

    // --- Yahoo seasons (2012-2023), from the Yahoo archive ---
    const yahooGames = {};
    for(const m of yahooMatchups) {
        const k = `${m.year}-${m.week}-${m.matchup_id}`;
        (yahooGames[k] ||= []).push(m);
    }
    for(const sides of Object.values(yahooGames)) {
        const one = sides.find(s => s.managerID === userOneID);
        const two = sides.find(s => s.managerID === userTwoID);
        if(!one || !two) continue;
        addMeeting({ year: one.year, week: one.week, type: 'regular', platform: 'yahoo', one: one.points, two: two.points });
    }
    for(const g of yahooPlayoffGames) {
        let one, two;
        if(g.managerA === userOneID && g.managerB === userTwoID) { one = g.pointsA; two = g.pointsB; }
        else if(g.managerB === userOneID && g.managerA === userTwoID) { one = g.pointsB; two = g.pointsA; }
        else continue;
        addMeeting({ year: g.year, week: g.week, type: g.type, platform: 'yahoo', one, two });
    }

    matchups.sort((a, b) => (b.year - a.year) || (b.week - a.week));

    const rivalry = { ...regular, matchups, postseason };
    setCached(cacheKey, rivalry);
	return rivalry;
}

// Regular-season weeks whose games are over. The week in progress is never counted.
const completedRegularWeeks = (leagueData, nflState) => {
    const lastRegular = leagueData.settings.playoff_week_start - 1;
    if(leagueData.status == 'complete' || leagueData.status == 'post_season') return lastRegular;
    if(leagueData.status != 'in_season') return 0;
    if(String(nflState?.league_season) != String(leagueData.season)) return 0;
    if(nflState.season_type == 'regular') return Math.min(lastRegular, Math.max(0, nflState.week - 1));
    if(nflState.season_type == 'post') return lastRegular;
    return 0;
}

const processRivalryMatchups = (inputMatchups, rosterIDOne, rosterIDTwo) => {
	if(!inputMatchups || inputMatchups.length == 0) {
		return false;
	}
	const sides = inputMatchups.filter(m => m.roster_id == rosterIDOne || m.roster_id == rosterIDTwo);
    if(sides.length != 2 || sides[0].matchup_id == null || sides[0].matchup_id != sides[1].matchup_id) {
        return false;
    }
    const a = sides.find(m => m.roster_id == rosterIDOne);
    const b = sides.find(m => m.roster_id == rosterIDTwo);
    const toSide = (m) => ({ roster_id: m.roster_id, starters: m.starters, points: m.starters_points });
	return { matchup: [toSide(a), toSide(b)], one: pointsOf(a), two: pointsOf(b) };
}

const pointsOf = (m) => m.custom_points ?? m.points ?? 0;
