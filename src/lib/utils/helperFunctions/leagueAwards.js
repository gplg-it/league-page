import { getLeagueData } from './leagueData';
import { getLeagueRosters } from './leagueRosters';
import { waitForAll } from './multiPromise';
import { get } from 'svelte/store';
import { awards } from '$lib/stores';
import { getCached, setCached } from './cache';
import { yahooHistoricalSeasons, yahooManagersByYear, yahooSeasonStandings } from './yahooHistoricalData';

export const getAwards = async () => {
	if(get(awards).length) {
		return get(awards);
	}
	const cached = getCached('awards_v2');
	if(cached) {
		awards.update(() => cached);
		return cached;
	}
	const leagueData = await getLeagueData().catch((err) => { console.error(err); });

	let previousSeasonID = leagueData.status == "complete" ? leagueData.league_id : leagueData.previous_league_id;

	const podiums = [...await getPodiums(previousSeasonID), ...getYahooPodiums()]
		.sort((a, b) => b.year - a.year);

	awards.update(() => podiums);
	setCached('awards_v2', podiums);

	return podiums;
}

const getPodiums = async (previousSeasonID) => {
	const podiums = [];

	while(previousSeasonID && previousSeasonID != 0) {
		// use the previous season ID to get the previous league, roster, user, and bracket data
		const previousSeasonData = await getPreviousLeagueData(previousSeasonID);

		const {
			losersData,
			winnersData,
			year,
			previousRosters,
			numDivisions,
			playoffRounds,
			toiletRounds,
			leagueMetadata
		} = previousSeasonData;

		previousSeasonID = previousSeasonData.previousSeasonID;

		const divisions = buildDivisionsAndManagers({previousRosters, leagueMetadata, numDivisions});

		// add manager to division obj and convert to array
		const divisionArr = []
		for(const key in divisions) {
			divisionArr.push(divisions[key]);
		}

		const finalsMatch = winnersData.filter(m => m.r == playoffRounds && m.t1_from.w)[0];
		const champion = finalsMatch.w;
		const second = finalsMatch.l;
	
		const runnersUpMatch = winnersData.filter(m => m.r == playoffRounds && m.t1_from.l)[0];
		const third = runnersUpMatch.w;

		const toiletBowlMatch = losersData.filter(m => m.r == toiletRounds && (!m.t1_from || m.t1_from.w))[0];
		const toilet = toiletBowlMatch.w

		if(!champion) {
			continue;
		}

		const podium = {
			year,
			platform: 'sleeper',
			champion,
			second,
			third,
			divisions: divisionArr,
			toilet,
			toiletRecorded: true,
		}
		podiums.push(podium);
	}
	return podiums;
}

// Yahoo seasons (2012-2023) from the Yahoo archive. Champion, runner-up and third come from the
// archive's season records; the regular-season champion is the archive's #1 playoff seed. The
// archive has no toilet bowl results, so none is shown.
const getYahooPodiums = () => {
	const podiums = [];
	for (const season of yahooHistoricalSeasons) {
		const year = String(season.year);
		const members = yahooManagersByYear[year] || [];
		const rosterOf = (managerID) => members.find(m => m.managerID === managerID)?.rosterID ?? null;
		const standings = yahooSeasonStandings[year] || [];
		const teamNames = Object.fromEntries(standings.map(r => [rosterOf(r.managerID), r.teamName]));
		const topSeed = standings.find(r => r.playoffSeed === 1);
		podiums.push({
			year,
			platform: 'yahoo',
			champion: rosterOf(season.champion),
			second: rosterOf(season.runnerUp),
			third: rosterOf(season.third),
			divisions: topSeed ? [{ name: null, wins: topSeed.wins, points: topSeed.fpts, rosterID: rosterOf(topSeed.managerID) }] : [],
			toilet: null,
			toiletRecorded: false,
			teamNames,
		});
	}
	return podiums;
}

// fetch the previous season's data from sleeper
const getPreviousLeagueData = async (previousSeasonID) => {
	const resPromises = [
		fetch(`https://api.sleeper.app/v1/league/${previousSeasonID}`, {compress: true}),
		getLeagueRosters(previousSeasonID),
		fetch(`https://api.sleeper.app/v1/league/${previousSeasonID}/losers_bracket`, {compress: true}),
		fetch(`https://api.sleeper.app/v1/league/${previousSeasonID}/winners_bracket`, {compress: true}),
	]

	const [leagueRes, rostersData, losersRes, winnersRes] = await waitForAll(...resPromises).catch((err) => { console.error(err); });

	if(!leagueRes.ok || !losersRes.ok || !winnersRes.ok) {
		throw new Error(data);
	}

	const jsonPromises = [
		leagueRes.json(),
		losersRes.json(),
		winnersRes.json(),
	]

	const [prevLeagueData, losersData, winnersData] = await waitForAll(...jsonPromises).catch((err) => { console.error(err); });

	const year = prevLeagueData.season;

	const previousRosters = rostersData.rosters;

	const numDivisions = prevLeagueData.settings.divisions || 1;

	previousSeasonID = prevLeagueData.previous_league_id;

	const playoffRounds = winnersData[winnersData.length - 1].r
	const toiletRounds = losersData[losersData.length - 1].r

	return {
		losersData,
		winnersData,
		year,
		previousRosters,
		numDivisions,
		previousSeasonID,
		playoffRounds,
		toiletRounds,
		leagueMetadata: prevLeagueData.metadata
	}
}

// determine division champions and construct previousManagers object
const buildDivisionsAndManagers = ({previousRosters, leagueMetadata, numDivisions}) => {
	const divisions = {};

	for(let i = 1; i <= numDivisions; i++) {
		divisions[i] = {
			name: leagueMetadata ? leagueMetadata[`division_${i}`] : null,
			wins: -1,
			points: -1
		}
	}

	for(const rosterID in previousRosters) {
		const rSettings = previousRosters[rosterID].settings;
        const div = !rSettings.division || rSettings.division > numDivisions ? 1 : rSettings.division;
		const points = rSettings.fpts + (rSettings.fpts_decimal || 0) / 100;
		// best record wins the division; points for breaks a tie in wins
		if(rSettings.wins > divisions[div].wins || (rSettings.wins == divisions[div].wins && points > divisions[div].points)) {
			divisions[div].points = points;
			divisions[div].wins = rSettings.wins;
			divisions[div].rosterID = rosterID;
		}
	}

	return divisions;
}