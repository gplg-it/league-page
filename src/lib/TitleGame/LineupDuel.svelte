<script>
	// Starters head to head, slot by slot, with live stat lines and NFL game clocks.
	import { statLine } from '$lib/utils/helperFunctions/titleGame';
	import { teamInfo, kickoffText, DEFAULT_PLAYER } from './teams';

	let { game, teamManagers } = $props();
	let rows = $derived(Array.from({ length: Math.max(game.a.starters.length, game.b.starters.length) },
		(_, i) => ({ slot: game.a.starters[i]?.slot ?? game.b.starters[i]?.slot, a: game.a.starters[i], b: game.b.starters[i] })));

	const photo = (s) => s.pos === 'DEF'
		? `url(https://sleepercdn.com/images/team_logos/nfl/${s.id.toLowerCase()}.png)`
		: `url(https://sleepercdn.com/content/nfl/players/thumb/${s.id}.jpg), url(${DEFAULT_PLAYER})`;

	const clock = (s) => {
		const g = s.game;
		if (s.empty) return '';
		if (!g) return 'No game this week';
		const opponent = g.home === s.team ? `vs ${g.away}` : `at ${g.home}`;
		if (g.phase === 'pre') return `${opponent}, ${kickoffText(g.kickoff) ?? 'time not posted'}`;
		const [us, them] = g.home === s.team ? [g.homeScore, g.awayScore] : [g.awayScore, g.homeScore];
		const score = us == null || them == null ? '' : `, ${us}-${them}`;
		if (g.phase === 'done') return `Final ${opponent}${score}`;
		const q = /^\d$/.test(g.quarter ?? '') ? `Q${g.quarter} ${g.clock ?? ''}`.trim() : g.quarter || 'In progress';
		return `${q} ${opponent}${score}`;
	};
	const slotName = (s) => ({ FLEX: 'FLX', SUPER_FLEX: 'SFX', DEF: 'DEF' }[s] ?? s);
</script>

{#snippet player(s, other, which)}
	{#if s}
		<div class="player {which} {s.phase}">
			<div class="photo" class:logo={s.pos === 'DEF'} style="background-image: {s.empty ? `url(${DEFAULT_PLAYER})` : photo(s)}"></div>
			<div class="who">
				<span class="pname"><span class="first">{s.first ? `${s.first} ` : ''}</span>{s.last}</span>
				<span class="clock">{clock(s)}</span>
				{#if s.phase !== 'pre' && statLine(s.stats, s.pos)}<span class="line">{statLine(s.stats, s.pos)}</span>{/if}
				{#if s.phase === 'pre' && s.projection != null}<span class="line">Projected {s.projection.toFixed(1)}</span>{/if}
				{#if s.inRedZone}<span class="ballflag red">In the red zone</span>{:else if s.hasBall}<span class="ballflag">Offense on the field</span>{/if}
			</div>
			<span class="points" class:ahead={s.points > (other?.points ?? 0)}>{s.phase === 'pre' ? '–' : s.points.toFixed(2)}</span>
		</div>
	{:else}<div></div>{/if}
{/snippet}

<section class="duel">
	<h2>Starters</h2>
	<div class="heads"><span>{teamInfo(teamManagers, game.a.rosterID).name}</span><span>{teamInfo(teamManagers, game.b.rosterID).name}</span></div>
	<ol>
		{#each rows as r}
			<li>
				{@render player(r.a, r.b, 'a')}
				<span class="slot">{slotName(r.slot)}</span>
				{@render player(r.b, r.a, 'b')}
			</li>
		{/each}
	</ol>
</section>

<style>
	h2 { margin: 0 0 10px; font: 700 1.9rem / 1.05 'Saira Extra Condensed', 'Roboto', sans-serif; }
	.heads { display: flex; justify-content: space-between; gap: 16px; font-weight: 600; font-size: 0.95rem; }
	.heads span { min-width: 0; padding-bottom: 6px; border-bottom: 3px solid #d92b3a; flex: 1; }
	.heads span:last-child { border-color: #2d6cdf; text-align: right; }
	ol { list-style: none; margin: 0; padding: 0; }
	li { display: grid; grid-template-columns: minmax(0, 1fr) 40px minmax(0, 1fr); gap: 8px; align-items: center; padding: 12px 0; border-bottom: 1px solid #263a6b; }
	.slot { text-align: center; font: 700 1.05rem 'Saira Extra Condensed', 'Roboto', sans-serif; color: #a9b9de; }
	.player { display: grid; grid-template-columns: 48px minmax(0, 1fr) auto; gap: 10px; align-items: center; }
	.player.b { grid-template-columns: auto minmax(0, 1fr) 48px; text-align: right; }
	.b .photo { order: 3; }
	.b .who { order: 2; align-items: flex-end; }
	.b .points { order: 1; }
	.photo { width: 48px; height: 48px; border-radius: 50%; background-color: #1a2a55; background-size: cover; background-position: top center; }
	.photo.logo { background-size: 78%; background-position: center; background-repeat: no-repeat; }
	.live .photo { box-shadow: 0 0 0 2px #ff5a4d, 0 0 14px rgba(255, 90, 77, 0.6); }
	.who { display: flex; flex-direction: column; min-width: 0; gap: 1px; }
	.pname { font-weight: 600; font-size: 1rem; line-height: 1.2; }
	.first { font-weight: 400; }
	.clock, .line { font-size: 0.82rem; line-height: 1.3; color: #a9b9de; }
	.live .clock { color: #ff9a92; }
	.line { color: #dbe5fb; }
	.ballflag { width: fit-content; margin-top: 3px; padding: 1px 7px; font-size: 0.78rem; font-weight: 600; color: #0a1430; background: #ffb52e; border-radius: 3px; }
	.ballflag.red { color: #fff; background: #c81f2e; }
	.points { font: 700 1.55rem / 1 'Saira Extra Condensed', 'Roboto', sans-serif; font-variant-numeric: tabular-nums; color: #a9b9de; }
	.points.ahead { color: #ffb52e; }
	@media (max-width: 680px) {
		li { grid-template-columns: minmax(0, 1fr) 26px minmax(0, 1fr); gap: 4px; align-items: start; }
		.slot { padding-top: 10px; font-size: 0.95rem; }
		.player, .player.b { grid-template-columns: 38px 1fr; gap: 4px 8px; }
		.player.b { grid-template-columns: 1fr 38px; }
		.photo { width: 38px; height: 38px; }
		.a .points { order: 2; } .a .who { order: 3; }
		.b .points { order: 1; } .b .photo { order: 2; } .b .who { order: 3; }
		.points { align-self: center; }
		.who { grid-column: 1 / -1; }
	}
</style>
