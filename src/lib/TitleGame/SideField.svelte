<script>
	// The second broadcast: one game on a small field. Used for the third-place game, the other
	// semifinal, and the homepage.
	import Field from './Field.svelte';
	import { teamInfo, statusText } from './teams';

	let { game, teamManagers, title, onselect = null } = $props();
	let teamA = $derived(teamInfo(teamManagers, game.a.rosterID));
	let teamB = $derived(teamInfo(teamManagers, game.b.rosterID));
</script>

{#snippet row(info, side, other, which)}
	<div class="row {which}" class:behind={side.points < other.points}>
		<img src={info.avatar} alt="" />
		<span class="name">{info.name}</span>
		<span class="pts">{side.points.toFixed(2)}</span>
	</div>
{/snippet}

<section class="side" aria-label={title}>
	<div class="top">
		<h3>{title}</h3>
		<span class="status" class:live={game.status === 'live'}>{statusText(game)}</span>
	</div>
	{@render row(teamA, game.a, game.b, 'a')}
	<div class="ground"><Field {game} nameA={teamA.name} nameB={teamB.name} small /></div>
	{@render row(teamB, game.b, game.a, 'b')}
	{#if onselect}<button type="button" onclick={onselect}>Watch this game</button>{/if}
</section>

<style>
	.side { isolation: isolate; padding: 18px 18px 20px; color: #f4f6f5; background: linear-gradient(180deg, rgba(5, 7, 6, 0.55), #0a0e0c 62%), url(/title-game/snap.jpg) 50% 20% / cover; border-radius: 6px; }
	.top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 2px 12px; margin-bottom: 34px; }
	h3 { margin: 0; font: 700 1.6rem / 1.05 'Saira Extra Condensed', 'Roboto', sans-serif; }
	.status { font-size: 0.84rem; color: #cfd8d4; }
	.status.live { color: #ff8a80; }
	.row { display: grid; grid-template-columns: 34px minmax(0, 1fr) auto; gap: 11px; align-items: center; }
	.row img { width: 34px; height: 34px; border-radius: 4px; object-fit: cover; background: #161c1a; }
	.a img { box-shadow: 0 0 0 2px #c9293b; }
	.b img { box-shadow: 0 0 0 2px #3f7fd8; }
	.ground { margin: 4px -10px 2px; mix-blend-mode: lighten; }
	.name { font-weight: 600; font-size: 0.98rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.pts { font: 800 2.1rem / 1 'Saira Extra Condensed', 'Roboto', sans-serif; font-variant-numeric: tabular-nums; }
	.behind .pts { color: #97a39e; }
	button { width: 100%; min-height: 44px; margin-top: 16px; padding: 8px 12px; font: 600 0.92rem 'Roboto', sans-serif; color: #fff; background: rgba(255, 255, 255, 0.1); border: 1px solid rgba(255, 255, 255, 0.35); border-radius: 4px; cursor: pointer; }
	button:hover { background: rgba(255, 255, 255, 0.2); }
	button:focus-visible { outline: 3px solid #fff; outline-offset: 2px; }
</style>
