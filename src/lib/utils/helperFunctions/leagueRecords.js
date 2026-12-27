import { getLeagueData } from './leagueData';
import { leagueID } from '$lib/utils/leagueInfo';
import { getNflState } from './nflState';
import { getLeagueRosters } from "./leagueRosters";
import { waitForAll } from './multiPromise';
import { get } from 'svelte/store';
import { records } from '$lib/stores';
import { getManagers, round, sortHighAndLow } from './universalFunctions';
import { Records } from '$lib/utils/dataClasses';
import { getBrackets } from './leagueBrackets';
import { getCached, setCached } from './cache';
import { yahooHistoricalSeasons, yahooManagersByYear, yahooSeasonStandings, yahooMatchups, yahooPlayoffGames } from './yahooHistoricalData';

/**
 * getLeagueRecords obtains all the record for a league since it was first created
 * @param {bool} refresh if set to false, getLeagueRecords returns the records stored in localStorage
 * @returns {Object} { allTimeBiggestBlowouts, allTimeClosestMatchups, leastSeasonLongPoints, mostSeasonLongPoints, leagueWeekLows, leagueWeekHighs, seasonWeekRecords, leagueManagerRecords, currentYear, lastYear}
 */
export const getLeagueRecords = async (refresh = false) => {
	if(get(records).leagueWeekHighs) {
		return get(records);
	}
	if(!refresh) {
		// v2: includes the Yahoo years; older cached copies (Sleeper only) must not be reused
		const cached = getCached('records_v2');
		if(cached) {
			records.update(() => cached);
			return cached;
		}
	}

	// get info about the current NFL season (week and season type)
	const nflState = await getNflState().catch((err) => { console.error(err); });
	let week = 0;
	if(nflState.season_type == 'regular') {
		week = nflState.week - 1;
	} else if(nflState.season_type == 'post') {
		week = 18;
	}

	// initiate current season to be your current
	// league page leagueID
	let curSeason = leagueID;

	// currentYear will eventually be assigned as the most recent year
	// that has record information (current season if past week 1,
	// previous season if not)
	let currentYear;

	// lastYear gets updated as it loops through each season, so that
	// it will eventually be set to the last year that records exist
	let lastYear;

	// regularSeason is a Records class that stores all the data
	// necessary to display regular season records
	let regularSeason = new Records();

	// playoffRecords is a Records class that stores all the data
	// necessary to display playoff records
	let playoffRecords = new Records();

	// loop through each season until the previous_league_id becomes null (or in some cases 0)
	while(curSeason && curSeason != 0) {
		const [rosterRes, leagueData] = await waitForAll(
			getLeagueRosters(curSeason),
			getLeagueData(curSeason),
		).catch((err) => { console.error(err); });

		const rosters = rosterRes.rosters;

		// the last week whose games are over; every week of a finished season is
		const completedWeek = leagueData.status == 'complete' ? 99 : week;

		// on first run, week is provided above from nflState,
		// after that get the final week of regular season from leagueData
		if(leagueData.status == 'complete' || week > leagueData.settings.playoff_week_start - 1) {
			week = 99; // set it high
		}

		// regular season data
		const {
			season,
			year,
		} = await processRegularSeason({leagueData, rosters, curSeason, week, regularSeason})

		// post season data
		const pS = await processPlayoffs({year, curSeason, week, completedWeek, playoffRoundType: parseInt(leagueData.settings.playoff_round_type) || 0, playoffRecords, rosters})

		if(pS) {
			playoffRecords = pS; // update the regular season records
		}

		lastYear = year;

		if(!currentYear && year) {
			currentYear = year;
		}

		curSeason = season;
	}

	// The Yahoo years (2012-2023) come from the Yahoo archive, newest first like the Sleeper loop.
	const firstYahooYear = processYahooSeasons({regularSeason, playoffRecords});
	if(firstYahooYear) {
		lastYear = firstYahooYear;
		if(!currentYear) currentYear = Math.max(...yahooHistoricalSeasons.map(s => s.year));
	}

	playoffRecords.currentYear = regularSeason.currentYear;
	playoffRecords.lastYear = regularSeason.lastYear;

	regularSeason.finalizeAllTimeRecords({currentYear, lastYear});
	playoffRecords.finalizeAllTimeRecords({currentYear, lastYear});
	
	const regularSeasonData = regularSeason.returnRecords()
	const playoffData = playoffRecords.returnRecords()

	const recordsData = {regularSeasonData, playoffData};

	records.update(() => recordsData);
	setCached('records_v2', recordsData);

	return recordsData;
}

/**
 * processes a regular season by calling Sleeper APIs to get the data fro a season and turn
 * it into league records (both season records and all-time records)
 * @param {Object} regularSeasonInfo an object with the function arguments needed to process a regular season
 * @param {Object[]} regularSeasonInfo.rosters the rosters of the league that year
 * @param {Object} regularSeasonInfo.leagueData the basic info for the league that season
 * @param {string} regularSeasonInfo.curSeason the league ID of the current season
 * @param {int} regularSeasonInfo.week the week to start analyzing (most recently completed week)
 * @param {Records} regularSeasonInfo.regularSeason the global regularSeason record object
 * @returns {Object} { season: (curSeason), year}
 */
const processRegularSeason = async ({rosters, leagueData, curSeason, week, regularSeason}) => {
	let year = parseInt(leagueData.season);

	// on first run, week is provided above from nflState,
	// after that get the final week of regular season from leagueData
	if(leagueData.status == 'complete' || week > leagueData.settings.playoff_week_start - 1) {
		week = leagueData.settings.playoff_week_start - 1;
	}

	for(const rosterID in rosters) {
		analyzeRosters({year, roster: rosters[rosterID], regularSeason});
	}

	// loop through each week of the season
	const matchupsPromises = [];
	let startWeek = parseInt(week);
	while(week > 0) {
		matchupsPromises.push(fetch(`https://api.sleeper.app/v1/league/${curSeason}/matchups/${week}`, {compress: true}))
		week--;
	}

	const matchupsRes = await waitForAll(...matchupsPromises).catch((err) => { console.error(err); });

	// convert the json matchup responses
	const matchupsJsonPromises = [];
	for(const matchupRes of matchupsRes) {
		const data = matchupRes.json();
		matchupsJsonPromises.push(data)
		if (!matchupRes.ok) {
			console.error(data);
		}
	}
	const matchupsData = await waitForAll(...matchupsJsonPromises).catch((err) => { console.error(err); });

	// now that we've used the current season ID for everything we need, set it to the previous season
	curSeason = leagueData.previous_league_id;

	let seasonPointsRecord = [];
	let matchupDifferentials = [];
	
	// process all the matchups
	for(const matchupWeek of matchupsData) {
		const {sPR, mD, sW} =  processMatchups({matchupWeek, seasonPointsRecord, record: regularSeason, startWeek, matchupDifferentials, year})
		seasonPointsRecord = sPR;
		matchupDifferentials = mD;
		startWeek = sW;
	}

	// sort matchup differentials
	const [biggestBlowouts, closestMatchups] = sortHighAndLow(matchupDifferentials, 'differential')

	// sort season point records
	const [seasonPointsHighs, seasonPointsLows] = sortHighAndLow(seasonPointsRecord, 'fpts')

	// add matchupDifferentials to tha all time  records
	regularSeason.addAllTimeMatchupDifferentials(matchupDifferentials);


	if(seasonPointsHighs.length > 0) {
		regularSeason.addSeasonWeekRecord({
			year,
			biggestBlowouts,
			closestMatchups,
			seasonPointsLows,
			seasonPointsHighs,
		});
	} else {
		year = null;
	}

	return {
		season: curSeason,
		year,
	}
}


/**
 * Analyzes an individual roster and adds entries for that roster's
 * individual records as well as updating the league season long points.
 * @param {Object} rosterData the roster data to be analyzed
 * @param {int} rosterData.year the year being analyzed
 * @param {Object} rosterData.roster the roster being analyzed
 * @param {Records} rosterData.regularSeason the global regularSeason object that will be updated and returned
 */
const analyzeRosters = ({year, roster, regularSeason}) => {
    // team name and logo are tied to the ownerID
    const rosterID = roster.roster_id;

    const managers = getManagers(roster);

	// season hasn't started, no records to obtain
	if(roster.settings.wins == 0 && roster.settings.ties == 0 && roster.settings.losses == 0) return;

	// fptsFor and fptsPerGame are used for both rosterRecords and seasonLongPoints
	const fptsFor = roster.settings.fpts + (roster.settings.fpts_decimal / 100);
	const fptsPerGame = round(fptsFor / (roster.settings.wins + roster.settings.losses + roster.settings.ties));

	const rosterRecords = {
		wins:  roster.settings.wins,
		losses:  roster.settings.losses,
		ties:  roster.settings.ties,
		fptsFor,
		fptsAgainst:  roster.settings.fpts_against + (roster.settings.fpts_against_decimal / 100),
		fptsPerGame,
		potentialPoints:  roster.settings.ppts + (roster.settings.ppts_decimal / 100),
		rosterID,
		year,
	}

	// update the roster records for this roster ID
	regularSeason.updateManagerRecord(managers, rosterRecords);
	addLineupIQScope(regularSeason, managers, fptsFor, rosterRecords.potentialPoints);

	// add season long points entry
	regularSeason.addSeasonLongPoints({
		rosterID,
		fpts: fptsFor,
		fptsPerGame,
		year,
	});
}

/**
 * Processes the matchups for a given week of a season. Calculates weekly points,
 * differentials, and adds the points to the season-long points
 * @param {Object} matchupData the data needed to process a matchup
 * @param {Object[]} matchupData.matchupWeek the week being analyzed
 * @param {Object[]} matchupData.seasonPointsRecord
 * @param {Records} matchupData.record
 * @param {int} matchupData.startWeek
 * @param {Object[]} matchupData.matchupDifferentials
 * @param {int} matchupData.year
 * @returns {any}
 */
const processMatchups = ({matchupWeek, seasonPointsRecord, record, startWeek, matchupDifferentials, year}) => {
	let matchups = {};

	// only used when building post season record
	let pSD = {};

	for(const matchup of matchupWeek) {
        // exit if there's no roster ID
        const rosterID = matchup.roster_id;
        if(!rosterID) continue;

        let mID = matchup.matchup_id;

        if(!mID) {
            if(!pSD[rosterID]) {
                pSD[rosterID] = {
                    wins: 0,
                    losses: 0,
                    ties: 0,
                    fptsFor: 0,
                    fptsAgainst: 0,
                    potentialPoints: 0,
                    fptspg: 0,
                    pOGames: 0,
                    byes: 0,
                }
            }
            pSD[rosterID].pOGames = 1;
            const m = matchup.m;
            if(!m) {
                pSD[rosterID].byes = 1;
                continue;
            }
            mID = `PS:${m}`
        }
        
        const entry = {
            rosterID,
            fpts: matchup.points,
            week: startWeek,
            year,
        }

        // add each entry to the matchup object
        if(!matchups[mID]) {
            matchups[mID] = [];
        }
        matchups[mID].push(entry);
        record.addLeagueWeekRecord(entry);
        seasonPointsRecord.push(entry);
	}
	startWeek--;

	// create matchup differentials from matchups obj
	for(const matchupKey in matchups) {
		const matchup = matchups[matchupKey];
		let home = matchup[0];
		let away = matchup[1];

        // if there are no teams or only one, continue
        if(!away || !home) continue;
        
		if(home.fpts < away.fpts) {
			home = matchup[1];
			away = matchup[0];
		}
		const matchupDifferential = {
			year: home.year,
			week: home.week,
			home: {
				rosterID: home.rosterID,
				fpts: home.fpts,
			},
			away: {
				rosterID: away.rosterID,
				fpts: away.fpts,
			},
			differential: home.fpts - away.fpts
		}
		matchupDifferentials.push(matchupDifferential);

		// handle post-season data
		if(matchupKey.split(":")[0] == "PS") {
            pSD[home.rosterID].wins = 1;
            pSD[home.rosterID].fptsFor = home.fpts;
            pSD[home.rosterID].fptsAgainst = away.fpts;
            
            pSD[away.rosterID].losses = 1;
            pSD[away.rosterID].fptsFor = away.fpts;
            pSD[away.rosterID].fptsAgainst = home.fpts;
		}
	}

	return {
		sPR: seasonPointsRecord,
		mD: matchupDifferentials,
		sW: startWeek,
		pSD
	}
}

const processPlayoffs = async ({curSeason, playoffRecords, year, week, completedWeek, playoffRoundType, rosters}) => {
	const {
        playoffsStart,
        playoffRounds,
        champs,
    } = await getBrackets(curSeason);

	if(week <= playoffsStart || !year) {
		return null;
	}

	let seasonPointsRecord = [];
	let matchupDifferentials = [];
	let postSeasonData = {};

	// process all the championship matches
	const champBracket = digestBracket({bracket: champs.bracket, playoffsStart, matchupDifferentials, postSeasonData, playoffRecords, playoffRounds, consolation: false, seasonPointsRecord, year, completedWeek, playoffRoundType});

	postSeasonData = champBracket.postSeasonData;
	seasonPointsRecord = champBracket.seasonPointsRecord;
	playoffRecords = champBracket.playoffRecords;
	matchupDifferentials = champBracket.matchupDifferentials;

	// process all the consolation matches
	const consolationBracket = digestBracket({bracket: champs.consolations, playoffsStart, matchupDifferentials, postSeasonData, playoffRecords, playoffRounds, consolation: true, seasonPointsRecord, year, completedWeek, playoffRoundType});

	postSeasonData = consolationBracket.postSeasonData;
	seasonPointsRecord = consolationBracket.seasonPointsRecord;
	playoffRecords = consolationBracket.playoffRecords;
	matchupDifferentials = consolationBracket.matchupDifferentials;

	for(const rosterID in postSeasonData) {
		const pSD = postSeasonData[rosterID];
		const fptsPerGame = round(pSD.fptsFor / (pSD.wins + pSD.losses + pSD.ties));
		pSD.fptsPerGame = fptsPerGame;
		pSD.year = year;
		pSD.rosterID = rosterID;

		// add season long points entry (a team that has only had its bye has no score yet)
		if(pSD.wins + pSD.losses + pSD.ties > 0) {
			playoffRecords.addSeasonLongPoints({
				fpts: pSD.fptsFor,
				fptsPerGame,
				year,
				rosterID: rosterID,
			})
		}

		// update the manager records for this roster ID
        const managers = getManagers(rosters[rosterID]);
		playoffRecords.updateManagerRecord(managers, pSD);
	}

	// sort matchup differentials
	const [biggestBlowouts, closestMatchups] = sortHighAndLow(matchupDifferentials, 'differential')

	// sort season point records
	const [seasonPointsHighs, seasonPointsLows] = sortHighAndLow(seasonPointsRecord, 'fpts')

	// add matchupDifferentials to the all time records
	playoffRecords.addAllTimeMatchupDifferentials(matchupDifferentials);


	if(seasonPointsHighs.length > 0) {
		playoffRecords.addSeasonWeekRecord({
			year,
			biggestBlowouts,
			closestMatchups,
			seasonPointsLows,
			seasonPointsHighs,
		});
	}
	
	return playoffRecords;
}

const digestBracket = ({bracket, playoffRecords, playoffRounds, matchupDifferentials, postSeasonData, consolation, seasonPointsRecord, playoffsStart, year, completedWeek, playoffRoundType}) => {
	for(let i = 0; i < bracket.length; i++) {
		const roundIndex = i + (playoffRounds - bracket.length);
		// live or upcoming games are not results yet, so a round counts only once its last week is over
		if(getRoundLastWeek(roundIndex, playoffRounds, playoffsStart, playoffRoundType) > completedWeek) continue;

		const startWeek = getStartWeek(roundIndex, playoffRounds, consolation, playoffsStart);
		const matchupWeek = [];

		for(let matchups of bracket[i]) {
			if(consolation) {
				// consolation matchups are nested within an additional array, we need to flatten them before proceeding
				matchups.flat();
			}
			for(const matchup of matchups) {
				if(matchup.r) {
					const newMatchup = {...matchup}
					let points = 0;
					for(const k in newMatchup.points) {
						points += newMatchup.points[k].reduce((t, nV) => t + nV, 0);
					}
					newMatchup.points = points;
					matchupWeek.push(newMatchup);
				}
			}
		}
		const {sPR, mD, pSD} =  processMatchups({matchupWeek, seasonPointsRecord, record: playoffRecords, startWeek, matchupDifferentials, year})

		postSeasonData = meshPostSeasonData(postSeasonData, pSD);

		seasonPointsRecord = sPR;
		matchupDifferentials = mD;
	}

	return {postSeasonData, seasonPointsRecord, playoffRecords, matchupDifferentials}
}

const meshPostSeasonData = (postSeasonData, pSD) => {
	for(const key in pSD) {
		if(!postSeasonData[key]) {
			postSeasonData[key] = pSD[key];
			continue;
		}
		for(const k in pSD[key]) {
			if(k == 'manager') continue;
			postSeasonData[key][k] += pSD[key][k];
		}
	}

	return postSeasonData;
}

// playoffRoundType (Sleeper): 0 = one week per round, 1 = one week per round and a two-week final, 2 = two weeks per round
const getRoundLastWeek = (roundIndex, playoffRounds, playoffsStart, playoffRoundType) => {
	if(playoffRoundType == 2) return playoffsStart + roundIndex * 2 + 1;
	const isTwoWeekFinal = playoffRoundType == 1 && roundIndex == playoffRounds - 1;
	return playoffsStart + roundIndex + (isTwoWeekFinal ? 1 : 0);
}

const getStartWeek = (i, playoffRounds, consolation, playoffsStart) => {
	if (consolation) {
		return `(C) Week ${playoffsStart + i}`;
	}

	switch (playoffRounds - i) {
		case 1:
			return "Finals";
		case 2:
			return "Semi-Finals"
		case 3:
			return "Quarter-Finals"
	
		default:
			return "Qualifiers";
	}
}
/**
 * Lineup IQ (points / potential points) is only meaningful where potential points exist,
 * which is the Sleeper seasons: Yahoo did not record them. potentialFptsFor is the points
 * scored in those seasons only, so all-time Lineup IQ never divides all-era points by
 * Sleeper-only potential points.
 */
const addLineupIQScope = (records, managers, fptsFor, potentialPoints) => {
	if(!(potentialPoints > 0)) return;
	for(const managerID of managers) {
		const rec = records.leagueManagerRecords[managerID];
		rec.potentialFptsFor = (rec.potentialFptsFor || 0) + fptsFor;
	}
}

/**
 * Adds the Yahoo years from the Yahoo archive with the definitions used for the Sleeper years:
 *  - regular season: season totals from the official final standings, weekly scores and
 *    matchup margins from the regular-season games;
 *  - playoffs: the championship bracket (quarterfinals, semifinals, final). Placement games
 *    (3rd and 5th place) are not playoff games here, matching the Sleeper years, where only
 *    the winners-bracket games are counted. A team that first plays in the semifinals had a
 *    first-round bye, counted the same way as on Sleeper (one bye and one playoff "game").
 * Yahoo did not record potential points, so they are left out (null), never 0.
 * @returns {number|null} the earliest Yahoo year processed
 */
const processYahooSeasons = ({regularSeason, playoffRecords}) => {
	const seasons = [...(yahooHistoricalSeasons || [])].sort((a, b) => b.year - a.year);
	let firstYear = null;

	for(const season of seasons) {
		const year = season.year;
		const rosterOf = Object.fromEntries((yahooManagersByYear[year] || []).map(m => [m.managerID, m.rosterID]));

		// --- regular season: official season totals
		for(const st of yahooSeasonStandings[year] || []) {
			const rosterID = rosterOf[st.managerID];
			const games = st.wins + st.losses + st.ties;
			if(!rosterID || games == 0) continue;
			const fptsPerGame = round(st.fpts / games);
			regularSeason.updateManagerRecord([st.managerID], {
				wins: st.wins,
				losses: st.losses,
				ties: st.ties,
				fptsFor: st.fpts,
				fptsAgainst: st.fptsAgainst,
				fptsPerGame,
				potentialPoints: null,
				rosterID,
				year,
			});
			regularSeason.addSeasonLongPoints({rosterID, fpts: st.fpts, fptsPerGame, year});
		}

		// --- regular season: weekly scores and margins
		const byWeek = {};
		for(const m of yahooMatchups) {
			if(m.year != year) continue;
			(byWeek[m.week] = byWeek[m.week] || []).push(m);
		}
		let seasonPointsRecord = [];
		let matchupDifferentials = [];
		for(const week of Object.keys(byWeek).map(Number).sort((a, b) => b - a)) {
			const {sPR, mD} = processMatchups({matchupWeek: byWeek[week], seasonPointsRecord, record: regularSeason, startWeek: week, matchupDifferentials, year});
			seasonPointsRecord = sPR;
			matchupDifferentials = mD;
		}
		if(seasonPointsRecord.length) {
			const [biggestBlowouts, closestMatchups] = sortHighAndLow(matchupDifferentials, 'differential');
			const [seasonPointsHighs, seasonPointsLows] = sortHighAndLow(seasonPointsRecord, 'fpts');
			regularSeason.addAllTimeMatchupDifferentials(matchupDifferentials);
			regularSeason.addSeasonWeekRecord({year, biggestBlowouts, closestMatchups, seasonPointsLows, seasonPointsHighs});
			firstYear = year;
		}

		// --- playoffs: championship bracket
		const games = yahooPlayoffGames.filter(g => g.year == year && g.type == 'playoff');
		if(!games.length) continue;
		const rounds = Math.max(...games.map(g => g.week)) - season.playoffStart + 1;
		const pSD = {};
		const confirm = (rosterID) => (pSD[rosterID] = pSD[rosterID] || {wins: 0, losses: 0, ties: 0, fptsFor: 0, fptsAgainst: 0, potentialPoints: 0, pOGames: 0, byes: 0, firstRound: 99});
		let pointsRecord = [];
		let differentials = [];
		for(const g of [...games].sort((a, b) => b.week - a.week)) {
			const roundIndex = g.week - season.playoffStart;
			const week = getStartWeek(roundIndex, rounds, false, season.playoffStart);
			const a = {rosterID: rosterOf[g.managerA], fpts: g.pointsA, week, year};
			const b = {rosterID: rosterOf[g.managerB], fpts: g.pointsB, week, year};
			for(const [me, opp] of [[a, b], [b, a]]) {
				const rec = confirm(me.rosterID);
				rec.fptsFor += me.fpts;
				rec.fptsAgainst += opp.fpts;
				rec.pOGames++;
				rec.firstRound = Math.min(rec.firstRound, roundIndex);
				if(me.fpts > opp.fpts) rec.wins++;
				else if(me.fpts < opp.fpts) rec.losses++;
				else rec.ties++;
				playoffRecords.addLeagueWeekRecord(me);
				pointsRecord.push(me);
			}
			const [home, away] = a.fpts >= b.fpts ? [a, b] : [b, a];
			differentials.push({
				year, week,
				home: {rosterID: home.rosterID, fpts: home.fpts},
				away: {rosterID: away.rosterID, fpts: away.fpts},
				differential: home.fpts - away.fpts,
			});
		}
		const managerOf = Object.fromEntries(Object.entries(rosterOf).map(([mID, rID]) => [rID, mID]));
		for(const rosterID in pSD) {
			const rec = pSD[rosterID];
			if(rec.firstRound > 0) {
				// entered the bracket after round one: a first-round bye
				rec.byes = rec.firstRound;
				rec.pOGames += rec.firstRound;
			}
			delete rec.firstRound;
			const fptsPerGame = round(rec.fptsFor / (rec.wins + rec.losses + rec.ties));
			playoffRecords.addSeasonLongPoints({fpts: rec.fptsFor, fptsPerGame, year, rosterID});
			playoffRecords.updateManagerRecord([managerOf[rosterID]], {...rec, fptsPerGame, year, rosterID});
		}
		const [biggestBlowouts, closestMatchups] = sortHighAndLow(differentials, 'differential');
		const [seasonPointsHighs, seasonPointsLows] = sortHighAndLow(pointsRecord, 'fpts');
		playoffRecords.addAllTimeMatchupDifferentials(differentials);
		playoffRecords.addSeasonWeekRecord({year, biggestBlowouts, closestMatchups, seasonPointsLows, seasonPointsHighs});
	}

	return firstYear;
}
