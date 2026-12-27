<script>
	// Homepage band: the playoff games in progress on small fields, linking to the full stadium.
	import { titleGame } from '$lib/utils/helperFunctions/titleGameLive';
	import SideField from './SideField.svelte';
	import { KIND_TITLES } from './teams';
	let view = $derived($titleGame.view);
	let title = $derived(view?.stage === 'final' ? `${view.season} title weekend` : view?.stage === 'semis' ? 'Playing for a spot in the final' : 'Playoffs, first round');
</script>

<svelte:head>
	<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Saira+Extra+Condensed:wght@700;800&display=swap" />
</svelte:head>

{#if view}
	<section class="band" aria-label={title}>
		<div class="head"><h2>{title}</h2><a href="/championship">Open the stadium</a></div>
		<div class="games" class:final={view.stage === 'final'}>
			{#each view.games as g (g.key)}<SideField game={g} teamManagers={$titleGame.teamManagers} title={KIND_TITLES[g.kind]} />{/each}
		</div>
	</section>
{/if}

<style>
	.band { max-width: 1100px; margin: 0 auto 20px; padding: 18px; box-sizing: border-box; color: #f3f7ff; background: linear-gradient(180deg, #1b3a7a, #12275a); border-radius: 8px; font-family: 'Roboto', sans-serif; }
	.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px 20px; margin-bottom: 14px; }
	h2 { margin: 0; font: 800 clamp(1.7rem, 4vw, 2.4rem) / 1 'Saira Extra Condensed', 'Roboto', sans-serif; }
	a { padding: 12px 18px; font-weight: 600; color: #0a1430; background: #ffb52e; border-radius: 4px; text-decoration: none; }
	a:hover { background: #ffc658; }
	a:focus-visible { outline: 3px solid #fff; outline-offset: 2px; }
	.games { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr)); gap: 14px; }
	@media (min-width: 720px) { .games.final { grid-template-columns: 1.7fr 1fr; } }
</style>
