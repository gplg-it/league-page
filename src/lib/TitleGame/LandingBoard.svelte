<script>
	// The landing page's focal point during the playoffs: the full scoreboard for one game.
	import { titleGame } from '$lib/utils/helperFunctions/titleGameLive';
	import Stadium from './Stadium.svelte';
	import GlassScores from './GlassScores.svelte';
	import { featuredGame, headingText, stakesText } from './teams';

	let view = $derived($titleGame.view);
	let picked = $state(null);
	$effect(() => {
		if (view && !view.games.some((g) => g.key === picked)) picked = featuredGame(view, null).key;
	});
	let main = $derived(featuredGame(view, picked));
	let time = $derived(new Date($titleGame.updatedAt).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }));

	let board;
	const show = (key) => {
		picked = key;
		const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
		board.scrollIntoView({ behavior: calm ? 'auto' : 'smooth' });
	};
</script>

<svelte:head>
	<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Saira+Extra+Condensed:wght@700;800&display=swap" />
</svelte:head>

<GlassScores games={view.games} teamManagers={$titleGame.teamManagers} picked={main.key} onselect={show} />
<div class="landing" bind:this={board}>
	{#key main.key}
		<Stadium game={main} teamManagers={$titleGame.teamManagers} latest={$titleGame.latest} heading={headingText(view, main)} lead={stakesText(view, main)} />
	{/key}
	<p class="foot" class:stale={$titleGame.stale}>
		<span>{$titleGame.stale ? `Sleeper is not responding. These scores are from ${time}.` : `Scores from Sleeper, updated ${time}.`}</span>
		<a href="/championship">Lineups and scoring plays</a>
	</p>
</div>

<style>
	.landing { font-family: 'Roboto', sans-serif; background: #050706; }
	.landing > :global(.stadium) { padding-top: 84px; }
	.foot { display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 8px 22px; margin: 0; padding: 6px 16px 26px; font-size: 0.88rem; color: #a3afaa; }
	.foot.stale { padding-top: 10px; padding-bottom: 10px; color: #0a0e0c; background: #ffb52e; }
	a { padding: 11px 18px; font-weight: 600; color: #0a0e0c; background: #fff; border-radius: 4px; text-decoration: none; }
	a:hover { background: #dfe6e2; }
	a:focus-visible { outline: 3px solid #fff; outline-offset: 2px; }
	@media (min-width: 1000px) { .landing > :global(.stadium) { padding-top: 0; } }
</style>
