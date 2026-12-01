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
import { yahooSeasonStandings, yahooMatchups, yahooPlayoffGames, yahooHistoricalSeasons, getYahooRosterID, YAHOO_FIRST_SEASON } from './yahooHistoricalData';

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
		const cached = getCached('records');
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
		const pS = await processPlayoffs({year, curSeason, week, playoffRecords, rosters})

		if(pS) {
			playoffRecords = pS; // update the regular season records
		}

		lastYear = year;

		if(!currentYear && year) {
			currentYear = year;
		}

		curSeason = season;
	}

	// Yahoo years (2012-2023) from the Yahoo archive; see yahoo-archive/AGENT.md.
	const sleeperYears = new Set(regularSeason.seasonWeekRecords.map(r => r.year));
	const yahooYears = processYahooRegularSeason({regularSeason, skipYears: sleeperYears});
	processYahooPlayoffs({playoffRecords, years: yahooYears});
	if(yahooYears.length) {
		lastYear = Math.min(lastYear ?? Infinity, YAHOO_FIRST_SEASON, ...yahooYears);
		currentYear = currentYear ?? Math.max(...yahooYears);
	}

	playoffRecords.currentYear = regularSeason.currentYear;
	playoffRecords.lastYear = regularSeason.lastYear;

	regularSeason.finalizeAllTimeRecords({currentYear, lastYear});
	playoffRecords.finalizeAllTimeRecords({currentYear, lastYear});
	
	const regularSeasonData = regularSeason.returnRecords()
	const playoffData = playoffRecords.returnRecords()

	const recordsData = {regularSeasonData, playoffData};

	records.update(() => recordsData);
	setCached('records', recordsData);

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

const processPlayoffs = async ({curSeason, playoffRecords, year, week, rosters}) => {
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
	const champBracket = digestBracket({bracket: champs.bracket, playoffsStart, matchupDifferentials, postSeasonData, playoffRecords, playoffRounds, consolation: false, seasonPointsRecord, year});

	postSeasonData = champBracket.postSeasonData;
	seasonPointsRecord = champBracket.seasonPointsRecord;
	playoffRecords = champBracket.playoffRecords;
	matchupDifferentials = champBracket.matchupDifferentials;

	// process all the consolation matches
	const consolationBracket = digestBracket({bracket: champs.consolations, playoffsStart, matchupDifferentials, postSeasonData, playoffRecords, playoffRounds, consolation: true, seasonPointsRecord, year});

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

		// add season long points entry
		playoffRecords.addSeasonLongPoints({
			fpts: pSD.fptsFor,
			fptsPerGame,
			year,
			rosterID: rosterID,
		})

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

const digestBracket = ({bracket, playoffRecords, playoffRounds, matchupDifferentials, postSeasonData, consolation, seasonPointsRecord, playoffsStart, year}) => {
	for(let i = 0; i < bracket.length; i++) {
		const startWeek = getStartWeek(i + (playoffRounds - bracket.length), playoffRounds, consolation, playoffsStart);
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

// --- Yahoo years -------------------------------------------------------------------------------
// The Yahoo archive holds final standings and every game score (2018 and 2022 week 10 were not
// captured). It holds no optimal lineups, so potentialPoints stays 0 and Lineup IQ skips these years.

const YAHOO_ROUND_LABELS = {
	'Quarterfinal': 'Quarter-Finals',
	'Semifinal': 'Semi-Finals',
	'Final': 'Finals',
};

const toDifferential = (year, week, a, b) => {
	const [home, away] = a.fpts >= b.fpts ? [a, b] : [b, a];
	return {
		year,
		week,
		home: { rosterID: home.rosterID, fpts: home.fpts },
		away: { rosterID: away.rosterID, fpts: away.fpts },
		differential: home.fpts - away.fpts,
	};
};

export const processYahooRegularSeason = ({regularSeason, skipYears}) => {
	const years = [];
	const gamesByYear = {};
	for(const m of yahooMatchups) {
		(gamesByYear[m.year] ||= []).push(m);
	}
	for(const season of yahooHistoricalSeasons) {
		const year = season.year;
		if(skipYears.has(year)) continue;
		const standings = yahooSeasonStandings[year] || [];
		for(const st of standings) {
			const rosterID = getYahooRosterID(year, st.managerID);
			if(rosterID == null) continue;
			const played = (st.wins || 0) + (st.losses || 0) + (st.ties || 0);
			if(played === 0) continue;
			const fptsFor = st.fpts || 0;
			const fptsPerGame = round(fptsFor / played);
			regularSeason.updateManagerRecord([st.managerID], {
				wins: st.wins || 0,
				losses: st.losses || 0,
				ties: st.ties || 0,
				fptsFor,
				fptsAgainst: st.fptsAgainst || 0,
				fptsPerGame,
				potentialPoints: 0,
				rosterID,
				year,
			});
			regularSeason.addSeasonLongPoints({ rosterID, fpts: fptsFor, fptsPerGame, year });
		}

		// pair the two rows of each game
		const games = {};
		const seasonPointsRecord = [];
		for(const m of gamesByYear[year] || []) {
			if(m.roster_id == null) continue;
			const entry = { rosterID: m.roster_id, fpts: m.points, week: m.week, year };
			regularSeason.addLeagueWeekRecord(entry);
			seasonPointsRecord.push(entry);
			(games[`${m.week}-${m.matchup_id}`] ||= []).push(entry);
		}
		const matchupDifferentials = [];
		for(const pair of Object.values(games)) {
			if(pair.length !== 2) continue;
			matchupDifferentials.push(toDifferential(year, pair[0].week, pair[0], pair[1]));
		}
		regularSeason.addAllTimeMatchupDifferentials(matchupDifferentials);

		if(seasonPointsRecord.length) {
			const [biggestBlowouts, closestMatchups] = sortHighAndLow(matchupDifferentials, 'differential');
			const [seasonPointsHighs, seasonPointsLows] = sortHighAndLow(seasonPointsRecord, 'fpts');
			regularSeason.addSeasonWeekRecord({ year, biggestBlowouts, closestMatchups, seasonPointsLows, seasonPointsHighs });
			years.push(year);
		}
	}
	return years;
};

export const processYahooPlayoffs = ({playoffRecords, years}) => {
	const yearSet = new Set(years);
	const byYear = {};
	for(const g of yahooPlayoffGames) {
		if(!yearSet.has(g.year)) continue;
		(byYear[g.year] ||= []).push(g);
	}
	for(const season of yahooHistoricalSeasons) {
		const year = season.year;
		const games = byYear[year];
		if(!games?.length) continue;

		const seasonPointsRecord = [];
		const matchupDifferentials = [];
		const postSeason = {};
		const ensure = (managerID, rosterID) => (postSeason[managerID] ||= {
			rosterID, wins: 0, losses: 0, ties: 0, fptsFor: 0, fptsAgainst: 0, games: 0,
		});

		for(const g of games) {
			if(g.rosterA == null || g.rosterB == null) continue;
			const label = YAHOO_ROUND_LABELS[g.round] || g.round || `Week ${g.week}`;
			const a = { rosterID: g.rosterA, fpts: g.pointsA, week: label, year };
			const b = { rosterID: g.rosterB, fpts: g.pointsB, week: label, year };
			for(const e of [a, b]) {
				playoffRecords.addLeagueWeekRecord(e);
				seasonPointsRecord.push(e);
			}
			matchupDifferentials.push(toDifferential(year, label, a, b));

			const pa = ensure(g.managerA, g.rosterA);
			const pb = ensure(g.managerB, g.rosterB);
			pa.games++; pb.games++;
			pa.fptsFor += g.pointsA; pa.fptsAgainst += g.pointsB;
			pb.fptsFor += g.pointsB; pb.fptsAgainst += g.pointsA;
			if(g.pointsA > g.pointsB) { pa.wins++; pb.losses++; }
			else if(g.pointsA < g.pointsB) { pb.wins++; pa.losses++; }
			else { pa.ties++; pb.ties++; }
		}

		// A playoff team with no game in the first playoff week had a bye (seeds 1 and 2).
		const firstWeekPlayers = new Set(games.filter(g => g.week === season.playoffStart).flatMap(g => [g.managerA, g.managerB]));
		for(const st of yahooSeasonStandings[year] || []) {
			if(!st.madePlayoffs || !postSeason[st.managerID]) continue;
			postSeason[st.managerID].byes = firstWeekPlayers.has(st.managerID) ? 0 : 1;
		}

		for(const [managerID, p] of Object.entries(postSeason)) {
			const byes = p.byes || 0;
			const fptsPerGame = round(p.fptsFor / p.games);
			playoffRecords.addSeasonLongPoints({ rosterID: p.rosterID, fpts: p.fptsFor, fptsPerGame, year });
			playoffRecords.updateManagerRecord([managerID], {
				rosterID: p.rosterID,
				year,
				wins: p.wins,
				losses: p.losses,
				ties: p.ties,
				fptsFor: p.fptsFor,
				fptsAgainst: p.fptsAgainst,
				fptsPerGame,
				potentialPoints: 0,
				pOGames: p.games + byes,
				byes,
			});
		}

		playoffRecords.addAllTimeMatchupDifferentials(matchupDifferentials);
		const [biggestBlowouts, closestMatchups] = sortHighAndLow(matchupDifferentials, 'differential');
		const [seasonPointsHighs, seasonPointsLows] = sortHighAndLow(seasonPointsRecord, 'fpts');
		playoffRecords.addSeasonWeekRecord({ year, biggestBlowouts, closestMatchups, seasonPointsLows, seasonPointsHighs });
	}
};
