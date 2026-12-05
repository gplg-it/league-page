<script>
	import LinearProgress from '@smui/linear-progress';
	import PlayoffOddsDisplay from './PlayoffOddsDisplay.svelte';
	import { loadLivePlayoffOdds } from '$lib/utils/helperFunctions/livePlayoffOddsLoader';

	const live = loadLivePlayoffOdds();
</script>

<style>
	.loading {
		display: block;
		width: 85%;
		max-width: 500px;
		margin: 40px auto;
	}
</style>

{#await live}
	<div class="loading">
		<p>Simulating the rest of the season...</p>
		<LinearProgress indeterminate />
	</div>
{:then { odds, leagueData, leagueTeamManagers }}
	{#if leagueData.status != 'pre_draft'}
		<PlayoffOddsDisplay {odds} {leagueData} {leagueTeamManagers} />
	{/if}
{:catch error}
	<p>Playoff odds are unavailable right now: {error.message}</p>
{/await}
