<script>
	import { MatchupsAndBrackets } from '$lib/components';
	import YahooMatchups from '$lib/Matchups/YahooMatchups.svelte';

	export let data;
	const {queryWeek, matchupsData, bracketsData, playersData, leagueTeamManagersData} = data;
</script>

<style>
    #main {
        position: relative;
        z-index: 1;
    }
</style>

<div id="main">
    <MatchupsAndBrackets {queryWeek} {matchupsData} {bracketsData} {playersData} {leagueTeamManagersData} />
    <YahooMatchups {leagueTeamManagersData} />
</div>