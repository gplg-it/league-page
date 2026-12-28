<script>
	// Small score cards in one pane of clear glass, pinned to the top of the window while the page scrolls.
	import { teamInfo, statusText, KIND_TITLES } from './teams';

	let { games, teamManagers, picked, onselect } = $props();
	let open = $state(true);
</script>

<div class="pin">
	{#if open}
		<div class="glass" role="group" aria-label="Playoff scores">
			{#each games as g (g.key)}
				<button type="button" class="game" class:picked={g.key === picked} aria-pressed={g.key === picked} title={statusText(g)} onclick={() => onselect(g.key)}>
					<span class="kind">{KIND_TITLES[g.kind]}{#if g.status === 'live'}<i>Live</i>{:else if g.status === 'final'}<b>Final</b>{/if}</span>
					{#each [['a', g.a, g.b], ['b', g.b, g.a]] as [which, side, other]}
						<span class="row {which}" class:behind={side.points < other.points}>
							<span class="name">{teamInfo(teamManagers, side.rosterID).name}</span>
							<span class="pts">{side.points.toFixed(2)}</span>
						</span>
					{/each}
				</button>
			{/each}
			<button type="button" class="toggle" aria-label="Hide scores" onclick={() => (open = false)}>
				<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 10.5 8 5.5l5 5" /></svg>
			</button>
		</div>
	{:else}
		<button type="button" class="glass tab" onclick={() => (open = true)}>Show scores</button>
	{/if}
</div>

<style>
	/* No height of its own, so the page behind it does not move. */
	.pin { position: sticky; top: 10px; z-index: 6; height: 0; display: flex; justify-content: center; align-items: flex-start; pointer-events: none; font-family: 'Roboto', sans-serif; }
	.glass {
		pointer-events: auto; display: flex; gap: 2px; max-width: calc(100vw - 20px); margin-top: 14px; padding: 5px; box-sizing: border-box;
		color: #fff; border-radius: 20px; border: 1px solid rgba(255, 255, 255, 0.22);
		background: linear-gradient(160deg, rgba(255, 255, 255, 0.16), rgba(255, 255, 255, 0.03) 42%, rgba(255, 255, 255, 0.09)), rgba(12, 16, 15, 0.64);
		-webkit-backdrop-filter: blur(18px) saturate(1.7); backdrop-filter: blur(18px) saturate(1.7);
		box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.45), inset 0 -1px 1px rgba(255, 255, 255, 0.12), 0 10px 30px rgba(0, 0, 0, 0.35);
	}
	@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) { .glass { background: rgba(12, 16, 15, 0.86); } }
	button { font: inherit; color: inherit; background: none; border: 0; cursor: pointer; }
	button:focus-visible { outline: 2px solid #fff; outline-offset: -2px; }
	.game { flex: 1 1 210px; width: 210px; min-width: 0; padding: 5px 12px 6px; text-align: left; border-radius: 15px; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.65); }
	.game:hover { background: rgba(255, 255, 255, 0.08); }
	.game.picked { background: rgba(255, 255, 255, 0.14); }
	.kind { display: flex; justify-content: space-between; font-size: 0.72rem; line-height: 1.4; color: #e3e9e6; }
	.kind i, .kind b { font-style: normal; font-weight: 600; }
	.kind i::before { content: ''; display: inline-block; width: 6px; height: 6px; margin-right: 5px; border-radius: 50%; background: #ff4b40; box-shadow: 0 0 8px #ff4b40; vertical-align: 1px; }
	.row { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; line-height: 1.25; }
	.name { min-width: 0; font-size: 0.84rem; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.name::before { content: ''; display: inline-block; width: 3px; height: 0.8em; margin-right: 6px; border-radius: 2px; background: var(--side); vertical-align: -1px; }
	.a { --side: #ff5767; }
	.b { --side: #6ba6ff; }
	.pts { font: 800 1.2rem / 1.1 'Saira Extra Condensed', 'Roboto', sans-serif; font-variant-numeric: tabular-nums; }
	.behind { opacity: 0.9; }
	.toggle { flex: none; width: 34px; padding: 0; border-radius: 15px; }
	.toggle:hover { background: rgba(255, 255, 255, 0.12); }
	.toggle svg { display: block; width: 16px; margin: auto; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
	.tab { min-height: 40px; padding: 8px 18px; font-size: 0.86rem; font-weight: 600; text-shadow: 0 1px 3px rgba(0, 0, 0, 0.65); }
	@media (max-width: 680px) {
		.pin { top: 0; }
		.glass { margin-top: 8px; border-radius: 16px; }
		.game { padding: 4px 8px 5px; border-radius: 12px; }
		.name { font-size: 0.78rem; }
		.pts { font-size: 1.08rem; }
		.toggle { width: 30px; }
	}
</style>
