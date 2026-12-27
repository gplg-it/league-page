<script>
	// The practice-field board: one game on a small overhead field. Used for the third-place game,
	// the other semifinal, and the homepage.
	import { SIDE_COLORS, teamInfo, statusText, leadText } from './teams';

	let { game, teamManagers, title, onselect = null } = $props();
	let teamA = $derived(teamInfo(teamManagers, game.a.rosterID));
	let teamB = $derived(teamInfo(teamManagers, game.b.rosterID));
	const at = (yard) => ((yard + 10) / 120) * 100;
	let ball = $derived(at(game.yard));
	// The ground gained stops at the goal line even when the ball is in the end zone.
	let gain = $derived(at(Math.min(100, Math.max(0, game.yard))));
</script>

{#snippet row(info, side, which)}
	<div class="row {which}">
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
	{@render row(teamA, game.a, 'a')}
	<div class="strip" role="img" aria-label="{leadText(game, teamA.name, teamB.name)}">
		<i class="gain" style="left: {Math.min(50, gain)}%; width: {Math.abs(gain - 50)}%; background: {game.yard >= 50 ? SIDE_COLORS.a : SIDE_COLORS.b}"></i>
		<i class="ball" style="left: {ball}%"></i>
	</div>
	{@render row(teamB, game.b, 'b')}
	{#if onselect}<button type="button" onclick={onselect}>Put this game on the big board</button>{/if}
</section>

<style>
	.side { padding: 16px; color: #f3f7ff; background: #0d1d45; border-radius: 6px; }
	.top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 2px 12px; margin-bottom: 10px; }
	h3 { margin: 0; font: 700 1.45rem / 1.05 'Saira Extra Condensed', 'Roboto', sans-serif; }
	.status { font-size: 0.82rem; color: #bccaeb; }
	.status.live { color: #ff8379; }
	.row { display: grid; grid-template-columns: 30px minmax(0, 1fr) auto; gap: 10px; align-items: center; }
	.row img { width: 30px; height: 30px; border-radius: 50%; object-fit: cover; background: #1a2a55; }
	.a img { box-shadow: 0 0 0 2px #d92b3a; }
	.b img { box-shadow: 0 0 0 2px #2d6cdf; }
	.name { font-weight: 600; font-size: 0.95rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.pts { font: 700 1.5rem / 1 'Saira Extra Condensed', 'Roboto', sans-serif; font-variant-numeric: tabular-nums; color: #ffb52e; }
	.strip {
		position: relative; height: 34px; margin: 10px 0;
		border: 2px solid #fff;
		background:
			linear-gradient(90deg, #d92b3a 0 8.333%, transparent 8.333% 91.667%, #2d6cdf 91.667%),
			repeating-linear-gradient(90deg, rgba(255, 255, 255, 0.75) 0 1px, transparent 1px 8.333%),
			#26753a;
	}
	.strip i { position: absolute; }
	.gain { top: 0; bottom: 0; opacity: 0.8; transition: left 1s, width 1s; }
	.ball { top: 50%; width: 22px; height: 14px; margin: -7px 0 0 -11px; border-radius: 50% / 60%; background: linear-gradient(90deg, transparent 5px, #fff 5px 7px, transparent 7px 15px, #fff 15px 17px, transparent 17px), #8a4518; box-shadow: 0 2px 5px rgba(0, 0, 0, 0.5); transition: left 1s; }
	button { width: 100%; min-height: 44px; margin-top: 14px; padding: 8px 12px; font: 600 0.92rem 'Roboto', sans-serif; color: #0a1430; background: #ffb52e; border: 0; border-radius: 4px; cursor: pointer; }
	button:hover { background: #ffc658; }
	button:focus-visible { outline: 3px solid #fff; outline-offset: 2px; }
	@media (prefers-reduced-motion: reduce) { .gain, .ball { transition: none; } }
</style>
