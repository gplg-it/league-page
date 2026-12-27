<script>
	// The broadcast shot: night-game footage, both scores in frame, and the field below.
	import { onDestroy, onMount } from 'svelte';
	import Field from './Field.svelte';
	import { teamInfo, statusText, leadText } from './teams';

	let { game, teamManagers, latest = null, heading, lead } = $props();

	let teamA = $derived(teamInfo(teamManagers, game.a.rosterID));
	let teamB = $derived(teamInfo(teamManagers, game.b.rosterID));
	let champion = $derived(game.kind === 'title' && game.winner != null
		? (String(game.winner) === String(game.a.rosterID) ? teamA : teamB) : null);

	const LABELS = { pre: 'Kickoff soon', live: 'Live', break: 'Between games', whistle: 'Unofficial', final: 'Final' };

	/* A big play cuts to game footage for a few seconds. */
	let play = $state(null);
	let seen = 0;
	let cutBack;
	$effect(() => {
		const hit = latest?.find((e) => e.gameKey === game.key && e.delta >= 3);
		if (!hit || hit.id <= seen) return;
		seen = hit.id;
		play = hit;
		clearTimeout(cutBack);
		cutBack = setTimeout(() => (play = null), 7000);
	});
	onDestroy(() => clearTimeout(cutBack));

	// The footage stays a still picture for visitors who ask for reduced motion.
	let moving = $state(false);
	onMount(() => { moving = !window.matchMedia('(prefers-reduced-motion: reduce)').matches; });

	const sideNote = (s) => {
		if (!s.live && !s.toPlay) return 'All starters done';
		const parts = [];
		if (s.live) parts.push(`${s.live} playing`);
		if (s.toPlay) parts.push(`${s.toPlay} to play${s.toComeProjected != null ? `, projected ${s.toComeProjected.toFixed(1)}` : ''}`);
		return parts.join(', ');
	};
</script>

{#snippet footage(name)}
	{#if moving}
		<video src="/title-game/{name}.mp4" poster="/title-game/{name}.jpg" autoplay muted loop playsinline aria-hidden="true"></video>
	{:else}
		<img src="/title-game/{name}.jpg" alt="" />
	{/if}
{/snippet}

{#snippet team(info, side, other, which)}
	<div class="team {which}" class:behind={side.points < other.points}>
		<div class="id">
			<img src={info.avatar} alt="" />
			<div>
				<h2>{info.name}</h2>
				{#if info.manager && info.manager !== info.name}<p>{info.manager}</p>{/if}
			</div>
		</div>
		<div class="score" aria-label="{info.name} {side.points.toFixed(2)} points">{side.points.toFixed(2).split('.')[0]}<small>.{side.points.toFixed(2).split('.')[1]}</small></div>
		<div class="slots" aria-hidden="true">{#each side.starters as s}<i class={s.phase}></i>{/each}</div>
		<p class="note">{sideNote(side)}</p>
	</div>
{/snippet}

<section class="stadium" aria-label={heading}>
	<div class="shot" class:won={champion}>{@render footage('warmup')}</div>
	{#if play}<div class="shot replay">{@render footage('snap')}</div>{/if}

	<header>
		<div>
			<h1>{heading}</h1>
			<p>{lead}</p>
		</div>
		<div class="status" class:live={game.status === 'live'}>
			<strong>{LABELS[game.status]}</strong>
			{#if game.status !== 'final' && game.status !== 'live'}<span>{statusText(game)}</span>{/if}
		</div>
	</header>

	<div class="scores">
		{@render team(teamA, game.a, game.b, 'a')}
		<div class="centre" aria-live="polite">
			{#if play}
				<p class="play"><strong>{play.touchdown ? 'Touchdown' : `+${play.delta.toFixed(2)}`}</strong>{play.player.first} {play.player.last}{play.touchdown ? `, +${play.delta.toFixed(2)}` : ''}</p>
			{:else if champion}
				<img src="/title-game/cup.webp" alt="" />
				<p class="crown">{champion.name} won the League championship.</p>
			{/if}
		</div>
		{@render team(teamB, game.b, game.a, 'b')}
	</div>

	<div class="ground"><Field {game} nameA={teamA.name} nameB={teamB.name} /></div>
	<p class="legend"><strong>{leadText(game, teamA.name, teamB.name)}.</strong> Each point of lead moves the ball one yard toward the other team's end zone.</p>
</section>

<style>
	.stadium { position: relative; overflow: hidden; isolation: isolate; color: #f4f6f5; background: #050706; --a: #c9293b; --b: #3f7fd8; }

	.shot { position: absolute; inset: 0 0 auto; height: clamp(520px, 56vw, 800px); z-index: -1; }
	.shot :is(video, img) { display: block; width: 100%; height: 100%; object-fit: cover; object-position: 50% 30%; }
	.shot::after {
		content: ''; position: absolute; inset: 0;
		background:
			linear-gradient(180deg, rgba(5, 7, 6, 0.72) 0, transparent 26%, transparent 48%, #050706 97%),
			linear-gradient(90deg, rgba(5, 7, 6, 0.86) 0, rgba(5, 7, 6, 0.3) 36%, transparent 50%, rgba(5, 7, 6, 0.3) 64%, rgba(5, 7, 6, 0.86) 100%);
	}
	.shot.won :is(video, img) { filter: blur(7px) brightness(0.7); transform: scale(1.04); }
	.replay { animation: cut 0.35s ease-out; }
	@keyframes cut { from { opacity: 0; filter: brightness(4); } }

	header { display: flex; justify-content: space-between; align-items: flex-start; gap: 24px; padding: 26px clamp(16px, 4vw, 56px) 0; text-shadow: 0 1px 12px rgba(0, 0, 0, 0.8); }
	h1 { margin: 0; font: 800 clamp(1.9rem, 4vw, 3.2rem) / 0.95 'Saira Extra Condensed', 'Roboto', sans-serif; }
	header p { margin: 8px 0 0; max-width: 34ch; font-size: 0.95rem; line-height: 1.45; color: #cfd8d4; }
	.status { flex: none; max-width: 24ch; text-align: right; font-size: 0.9rem; line-height: 1.4; color: #cfd8d4; }
	.status strong { display: block; font: 700 1.6rem / 1.05 'Saira Extra Condensed', 'Roboto', sans-serif; color: #fff; }
	.status.live strong::before { content: ''; display: inline-block; width: 0.5em; height: 0.5em; margin-right: 0.35em; border-radius: 50%; background: #ff3b30; box-shadow: 0 0 14px #ff3b30; vertical-align: 0.06em; animation: breathe 1.8s ease-in-out infinite; }
	@keyframes breathe { 50% { opacity: 0.4; } }

	.scores { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 0.8fr) minmax(0, 1fr); align-items: end; min-height: clamp(280px, 31vw, 470px); padding: 0 clamp(16px, 4vw, 56px); }
	.team { min-width: 0; text-shadow: 0 2px 18px rgba(0, 0, 0, 0.75); }
	.team.a { --side: var(--a); }
	.team.b { --side: var(--b); text-align: right; }
	.id { display: flex; align-items: center; gap: 14px; }
	.b .id { flex-direction: row-reverse; }
	.id img { flex: none; width: 58px; height: 58px; border-radius: 6px; object-fit: cover; background: #161c1a; box-shadow: 0 0 0 2px var(--side), 0 8px 24px rgba(0, 0, 0, 0.6); }
	.id div { min-width: 0; }
	h2 { margin: 0; font: 700 clamp(1.4rem, 2.7vw, 2.2rem) / 1 'Saira Extra Condensed', 'Roboto', sans-serif; overflow-wrap: anywhere; }
	.id p { margin: 3px 0 0; font-size: 0.88rem; color: #b8c3be; overflow: hidden; text-overflow: ellipsis; }
	.score { font: 800 clamp(5rem, 13.5vw, 12rem) / 0.86 'Saira Extra Condensed', 'Roboto', sans-serif; font-variant-numeric: tabular-nums; margin: 12px 0 14px; }
	.score small { font-size: 0.42em; font-weight: 700; }
	.behind .score { color: #a3afaa; }
	.slots { display: flex; gap: 4px; max-width: 330px; }
	.b .slots { margin-left: auto; }
	.slots i { flex: 1; height: 5px; background: var(--side); }
	.slots i.pre { background: rgba(255, 255, 255, 0.24); }
	.slots i.live { background: #fff; box-shadow: 0 0 12px #fff; animation: breathe 1.8s ease-in-out infinite; }
	.note { margin: 9px 0 0; font-size: 0.92rem; color: #cfd8d4; }

	.centre { align-self: end; min-width: 0; text-align: center; text-shadow: 0 2px 20px #000; }
	.centre img { height: clamp(200px, 25vw, 380px); filter: drop-shadow(0 20px 40px #000); }
	.centre p { position: relative; z-index: 1; margin: 0; }
	.crown { font: 700 clamp(1.2rem, 2vw, 1.7rem) / 1.1 'Saira Extra Condensed', 'Roboto', sans-serif; padding-top: 12px; }
	.play { font-size: 1.1rem; font-weight: 600; }
	.play strong { display: block; font: 800 clamp(2.6rem, 6vw, 5.4rem) / 0.9 'Saira Extra Condensed', 'Roboto', sans-serif; margin-bottom: 8px; }

	.ground { max-width: 1500px; margin: -6px auto 0; mix-blend-mode: lighten; }
	.legend { max-width: 78ch; margin: 0 auto; padding: 0 16px 18px; text-align: center; text-wrap: balance; font-size: 0.92rem; line-height: 1.45; color: #b8c3be; }
	.legend strong { color: #fff; }

	@media (max-width: 680px) {
		.shot { height: 560px; }
		.shot :is(video, img) { object-position: 52% 30%; }
		.shot::after { background: linear-gradient(180deg, rgba(5, 7, 6, 0.75) 0, transparent 30%, rgba(5, 7, 6, 0.25) 52%, #050706 92%); }
		header { padding-top: 18px; gap: 14px; }
		header p { font-size: 0.86rem; }
		.status { font-size: 0.8rem; max-width: 15ch; }
		.scores { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 14px 18px; padding-top: 190px; min-height: 0; align-items: end; }
		.centre { grid-column: 1 / -1; order: -1; margin-top: -170px; min-height: 156px; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; }
		.centre img { height: 190px; }
		.id { flex-direction: column; align-items: flex-start; gap: 8px; }
		.b .id { flex-direction: column; align-items: flex-end; }
		.id img { width: 44px; height: 44px; }
		.score { font-size: 4.6rem; margin: 8px 0 10px; }
		.note { font-size: 0.82rem; }
		.ground { margin: 14px -5% 0; }
	}
	@media (prefers-reduced-motion: reduce) { .status.live strong::before, .slots i.live, .replay { animation: none; } }
</style>
