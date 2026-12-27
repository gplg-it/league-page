<script>
	// The field under the lights. The picture is a rendered plate (static/title-game); the lead is
	// drawn on it in the plate's own perspective: midfield is a tie, one yard per point.
	import { SIDE_COLORS, leadText } from './teams';

	let { game, nameA, nameB, small = false } = $props();

	// Where the plate's camera put the field, in the plate's own pixels (2800 x 650).
	const FAR = { y: 157.8, scale: 16.362 }, NEAR = { y: 510.4, scale: 20.952 };
	const at = (yard, y) => 1400 + (yard - 50) * (FAR.scale + ((y - FAR.y) / (NEAR.y - FAR.y)) * (NEAR.scale - FAR.scale));
	const patch = (y1, y2) => `${at(y1, FAR.y)},${FAR.y} ${at(y2, FAR.y)},${FAR.y} ${at(y2, NEAR.y)},${NEAR.y} ${at(y1, NEAR.y)},${NEAR.y}`;
	// The ball rides between the hash marks and the near numbers, and drops below the team name in an end zone.
	let row = $derived(game.yard > 100 || game.yard < 0 ? 478 : 352);
	const slant = (yard) => (Math.atan2(at(yard, FAR.y) - at(yard, NEAR.y), NEAR.y - FAR.y) * 180) / Math.PI;

	let line = $derived(Math.max(0, Math.min(100, game.yard)));
	let gained = $derived(patch(Math.min(50, line), Math.max(50, line)));
	const short = (name) => ([...name].length > 14 ? [...name].slice(0, 13).join('') + '…' : name);
</script>

<div class="plate" class:small role="img" aria-label="Field. {leadText(game, nameA, nameB)}.">
	<img src={small ? '/title-game/field-small.webp' : '/title-game/field.webp'} alt="" width="2800" height="650" />
	<svg class="tint" viewBox="0 0 2800 650" aria-hidden="true">
		<polygon points={patch(-10, 0)} fill={SIDE_COLORS.a} />
		<polygon points={patch(100, 110)} fill={SIDE_COLORS.b} />
		<polygon points={gained} fill={game.yard >= 50 ? SIDE_COLORS.a : SIDE_COLORS.b} />
	</svg>
	<svg class="paint" viewBox="0 0 2800 650" aria-hidden="true">
		{#if !small}
			{#each [[-5, nameA, -90], [105, nameB, 90]] as [yard, name, turn]}
				<text transform="translate({at(yard, 334)} 334) rotate({slant(yard) + turn})" textLength={[...short(name)].length > 7 ? 300 : null} lengthAdjust="spacingAndGlyphs">{short(name)}</text>
			{/each}
		{/if}
		<line class="mark" x1={at(line, FAR.y)} y1={FAR.y} x2={at(line, NEAR.y)} y2={NEAR.y} />
	</svg>
	<span class="ball" style="left: {at(game.yard, row) / 28}%; top: {row / 6.5}%"><img src="/title-game/ball.webp" alt="" /></span>
</div>

<style>
	.plate { position: relative; aspect-ratio: 2800 / 650; isolation: isolate; }
	.plate > img { display: block; width: 100%; height: 100%; }
	.plate { mask-image: linear-gradient(180deg, #000 80%, transparent); }
	svg { position: absolute; inset: 0; width: 100%; height: 100%; }
	.tint { mix-blend-mode: color; opacity: 0.9; }
	.paint { mix-blend-mode: hard-light; }
	text { fill: rgba(255, 255, 255, 0.86); font: 800 92px 'Saira Extra Condensed', 'Roboto', sans-serif; text-anchor: middle; dominant-baseline: central; }
	.mark { stroke: #ffd84a; stroke-width: 7; filter: drop-shadow(0 0 10px rgba(255, 216, 74, 0.7)); }
	.small .mark { stroke-width: 14; }
	.ball { position: absolute; width: 4.6%; min-width: 34px; transform: translate(-50%, -88%); transition: left 1.4s cubic-bezier(0.3, 0.9, 0.3, 1), top 1.4s; }
	.ball img { position: relative; display: block; width: 100%; }
	.ball::before { content: ''; position: absolute; left: 4%; right: 4%; bottom: -10%; height: 24%; border-radius: 50%; background: rgba(0, 0, 0, 0.75); filter: blur(4px); }
	@media (prefers-reduced-motion: reduce) { .ball { transition: none; } }
</style>
