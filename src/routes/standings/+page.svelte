<script>
	import { Standings } from '$lib/components'
	import YahooStandings from '$lib/Standings/YahooStandings.svelte';

	export let data;
	const {standingsData, leagueTeamManagersData} = data;
</script>

<style>
	.holder {
		position: relative;
		z-index: 1;
		text-align: center;
	}
</style>

<div class="holder">
	<Standings {standingsData} {leagueTeamManagersData} />
	<YahooStandings {leagueTeamManagersData} />
</div>
