<script>
	import LinearProgress from '@smui/linear-progress';
	import PlayoffOddsDisplay from './PlayoffOddsDisplay.svelte';
	import { livePlayoffOdds } from '$lib/utils/helperFunctions/livePlayoffOddsLoader';
</script>

<style>
	.loading {
		display: block;
		width: 85%;
		max-width: 500px;
		margin: 40px auto;
	}
</style>

{#if !$livePlayoffOdds}
	<div class="loading">
		<p>Simulating the rest of the season...</p>
		<LinearProgress indeterminate />
	</div>
{:else if $livePlayoffOdds.error}
	<p>Playoff odds are unavailable right now: {$livePlayoffOdds.error.message}</p>
{:else if $livePlayoffOdds.leagueData.status != 'pre_draft'}
	{#key $livePlayoffOdds.odds}
		<PlayoffOddsDisplay odds={$livePlayoffOdds.odds} leagueData={$livePlayoffOdds.leagueData} leagueTeamManagers={$livePlayoffOdds.leagueTeamManagers} />
	{/key}
{/if}
