<script>
	import { getNflState, getLeagueRosters, getLeagueTeamManagers, waitForAll, loadPlayers, getLeagueData, getLeagueMatchups } from '$lib/utils/helper';
	import LinearProgress from '@smui/linear-progress';
	import PlayoffOddsDisplay from './PlayoffOddsDisplay.svelte';

	const helperPromises = waitForAll(
		getNflState(),
		getLeagueData(),
		getLeagueMatchups(),
		getLeagueRosters(),
		getLeagueTeamManagers(),
		loadPlayers(null),
	);
</script>

<style>
	.loading {
		display: block;
		width: 85%;
		max-width: 500px;
		margin: 40px auto;
	}
</style>

{#await helperPromises}
	<div class="loading">
		<p>Simulating the rest of the season...</p>
		<LinearProgress indeterminate />
	</div>
{:then [nflState, leagueData, matchupsData, rostersData, leagueTeamManagers, playersInfo]}
	{#if leagueData.status != 'pre_draft'}
		<PlayoffOddsDisplay {nflState} {leagueData} {matchupsData} {rostersData} {leagueTeamManagers} {playersInfo} />
	{/if}
{:catch error}
	<p>Playoff odds are unavailable right now: {error.message}</p>
{/await}
