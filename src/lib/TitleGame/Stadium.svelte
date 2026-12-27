<script>
	// The big board: floodlights, crowd, bulb scoreboard and the field. The ball's position is the
	// lead: midfield is a tie, one yard per point.
	import { onMount } from 'svelte';
	import LampText from './LampText.svelte';
	import { SIDE_COLORS, teamInfo, statusText, leadText } from './teams';

	let { game, teamManagers, latest = null, heading, lead } = $props();

	let teamA = $derived(teamInfo(teamManagers, game.a.rosterID));
	let teamB = $derived(teamInfo(teamManagers, game.b.rosterID));
	let champion = $derived(game.kind === 'title' && game.winner != null
		? (String(game.winner) === String(game.a.rosterID) ? teamA : teamB) : null);

	/* ── field geometry: a trapezoid, redrawn for the width we are given ── */
	let W = $state(1100);
	let H = $derived(Math.round(Math.min(290, Math.max(170, W * 0.25))));
	const TOP = 16;
	const px = (yard, depth) => W / 2 + ((yard - 50) / 60) * (W / 2) * (0.7 + 0.29 * depth);
	const py = (depth) => TOP + depth * (H - TOP - 6);
	const quad = (y1, y2, d1 = 0, d2 = 1) =>
		`${px(y1, d1)},${py(d1)} ${px(y2, d1)},${py(d1)} ${px(y2, d2)},${py(d2)} ${px(y1, d2)},${py(d2)}`;
	const TENS = [10, 20, 30, 40, 50, 60, 70, 80, 90];
	// Keep the ball off the team name when it sits in an end zone.
	let ballDepth = $derived(game.yard > 100 || game.yard < 0 ? 0.86 : 0.5);
	const paint = (name) => ([...name].length > 16 ? [...name].slice(0, 15).join('') + '…' : name);
	// Slant of the end-zone lettering, so it lies along the goal line.
	const slant = (yard) => (Math.atan2(px(yard, 0) - px(yard, 1), py(1) - py(0)) * 180) / Math.PI;

	let ballColor = $derived(game.yard >= 50 ? SIDE_COLORS.a : SIDE_COLORS.b);

	/* ── scoreboard message: a touchdown takes the board over for a few seconds ── */
	let flash = $state(null);
	let shout = $derived(flash ? (flash.touchdown ? 'TOUCHDOWN' : `+${flash.delta.toFixed(1)}`)
		: { pre: 'KICKOFF SOON', live: 'LIVE', break: 'BREAK', whistle: 'UNOFFICIAL', final: 'FINAL' }[game.status]);
	let seen = 0;
	$effect(() => {
		const hit = latest?.find((e) => e.gameKey === game.key && e.delta >= 3);
		if (!hit || hit.id <= seen) return;
		seen = hit.id;
		flash = hit;
		burst(hit.touchdown ? 90 : 30);
		const t = setTimeout(() => (flash = null), 7000);
		return () => clearTimeout(t);
	});

	/* ── crowd canvas: seats drawn once; camera flashes and confetti only while something happens ── */
	let canvas = $state();
	let seats = null;
	let flashes = [];
	let confetti = [];
	let raf = 0;
	let still = false;

	const drawSeats = () => {
		if (!canvas) return;
		const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(2, window.devicePixelRatio || 1);
		if (!w || !h) return;
		canvas.width = w * dpr; canvas.height = h * dpr;
		const c = document.createElement('canvas');
		c.width = canvas.width; c.height = canvas.height;
		const g = c.getContext('2d');
		g.scale(dpr, dpr);
		let seed = 7;
		const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
		const rows = Math.floor(h / 7);
		for (let r = 0; r < rows; r++) {
			const y = r * 7 + 4;
			const near = r / rows;
			if (r % 11 === 10) { g.fillStyle = 'rgba(190,210,255,0.10)'; g.fillRect(0, y - 1, w, 1.5); continue; } // walkway
			for (let x = (r % 2) * 3; x < w; x += 6) {
				const k = rnd();
				if (k < 0.12) continue; // empty seat
				const home = x < w / 2;
				g.globalAlpha = 0.16 + near * 0.34 + rnd() * 0.12;
				g.fillStyle = k > 0.72 ? '#dfe7f5' : k > 0.6 ? '#0d1833' : home ? SIDE_COLORS.a : SIDE_COLORS.b;
				g.beginPath(); g.arc(x + rnd() * 2, y + rnd() * 1.5, 1.9, 0, 7); g.fill();
			}
		}
		seats = c;
		paintFrame();
	};

	const paintFrame = () => {
		const g = canvas?.getContext('2d');
		if (!g || !seats) return;
		const dpr = canvas.width / canvas.clientWidth;
		g.setTransform(1, 0, 0, 1, 0, 0);
		g.clearRect(0, 0, canvas.width, canvas.height);
		g.drawImage(seats, 0, 0);
		g.setTransform(dpr, 0, 0, dpr, 0, 0);
		for (const f of flashes) {
			if (f.age < 0) continue;
			g.globalAlpha = Math.max(0, 1 - f.age / 14);
			g.fillStyle = '#fff';
			g.beginPath(); g.arc(f.x, f.y, 3 + (14 - f.age) * 0.35, 0, 7); g.fill();
		}
		for (const p of confetti) {
			g.globalAlpha = Math.min(1, p.life / 40);
			g.fillStyle = p.color;
			g.fillRect(p.x, p.y, 5, 3 + 4 * Math.abs(Math.sin(p.spin)));
		}
		g.globalAlpha = 1;
	};

	const step = () => {
		const h = canvas?.clientHeight ?? 0;
		flashes = flashes.map((f) => ({ ...f, age: f.age + 1 })).filter((f) => f.age < 14);
		confetti = confetti.map((p) => ({ ...p, x: p.x + p.vx + Math.sin(p.spin), y: p.y + p.vy, spin: p.spin + 0.12, life: p.y > h ? 0 : p.life - 1 })).filter((p) => p.life > 0);
		paintFrame();
		raf = flashes.length || confetti.length ? requestAnimationFrame(step) : 0;
	};
	const run = () => { if (!raf) raf = requestAnimationFrame(step); };

	const burst = (n) => {
		if (still || !canvas) return;
		for (let i = 0; i < n; i++) flashes.push({ x: Math.random() * canvas.clientWidth, y: Math.random() * canvas.clientHeight, age: -Math.random() * 110 });
		run();
	};
	const celebrate = (color) => {
		if (still || !canvas) return;
		const colors = [color, '#ffd257', '#ffffff'];
		for (let i = 0; i < 260; i++) {
			confetti.push({ x: Math.random() * canvas.clientWidth, y: -Math.random() * canvas.clientHeight * 1.6, vx: Math.random() - 0.5, vy: 1.2 + Math.random() * 1.8, spin: Math.random() * 6, life: 600, color: colors[i % 3] });
		}
		burst(120);
	};

	let celebrated = false;
	$effect(() => {
		if (!champion || celebrated || !canvas) return;
		celebrated = true;
		celebrate(champion === teamA ? SIDE_COLORS.a : SIDE_COLORS.b);
	});

	onMount(() => {
		still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
		drawSeats();
		const ro = new ResizeObserver(drawSeats);
		ro.observe(canvas);
		// The house lights come up once, with a few cameras going off.
		burst(40);
		return () => { ro.disconnect(); cancelAnimationFrame(raf); };
	});

	const sideNote = (s) => {
		if (!s.live && !s.toPlay) return 'All starters done';
		const parts = [];
		if (s.live) parts.push(`${s.live} playing`);
		if (s.toPlay) parts.push(`${s.toPlay} to play${s.toComeProjected != null ? `, projected ${s.toComeProjected.toFixed(1)}` : ''}`);
		return parts.join(', ');
	};
</script>

{#snippet tower(side)}
	<div class="tower {side}" class:surge={flash?.touchdown} aria-hidden="true">
		<div class="beam"></div>
		<div class="bank">{#each Array(12) as _, i}<i style="animation-delay: {(side === 'left' ? 150 : 420) + (i % 4) * 90 + Math.floor(i / 4) * 140}ms"></i>{/each}</div>
		<div class="mast"></div>
	</div>
{/snippet}

{#snippet team(info, side, which)}
	<div class="team {which}" class:won={game.winner != null && String(game.winner) === String(side.rosterID)}>
		<img class="crest" src={info.avatar} alt="" />
		<div class="names">
			<h2>{info.name}</h2>
			{#if info.manager && info.manager !== info.name}<p>{info.manager}</p>{/if}
		</div>
		<div class="score"><LampText text={side.points.toFixed(2)} label="{info.name} {side.points.toFixed(2)} points" /></div>
		<div class="pips" aria-hidden="true">{#each side.starters as s}<i class={s.phase}></i>{/each}</div>
		<p class="note">{sideNote(side)}</p>
	</div>
{/snippet}

<section class="stadium" class:surge={flash?.touchdown} aria-label={heading}>
	<canvas bind:this={canvas} aria-hidden="true"></canvas>
	{@render tower('left')}
	{@render tower('right')}

	<header>
		<h1>{heading}</h1>
		<p>{lead}</p>
	</header>

	<div class="scoreboard">
		{@render team(teamA, game.a, 'a')}
		<div class="middle" aria-live="polite">
			<div class="shout" class:hot={game.status === 'live' || flash}>
				<LampText text={shout} label={shout} color={flash ? '#ffffff' : game.status === 'live' ? '#ff5a4d' : '#ffb52e'} />
			</div>
			<p class="when">
				{#if flash}{flash.player.first} {flash.player.last}, {flash.delta > 0 ? '+' : ''}{flash.delta.toFixed(2)}{:else if game.status !== 'final' && game.status !== 'live'}{statusText(game)}{/if}
			</p>
		</div>
		{@render team(teamB, game.b, 'b')}
	</div>

	{#if champion}
		<div class="crown">
			<img src="/trophy.png" alt="" />
			<p>{champion.name} won the League championship.</p>
		</div>
	{/if}

	<div class="field" bind:clientWidth={W}>
		<svg width={W} height={H} viewBox="0 0 {W} {H}" role="img" aria-label="Field. {leadText(game, teamA.name, teamB.name)}.">
			{#each Array(10) as _, i}
				<polygon points={quad(i * 10, i * 10 + 10)} fill={i % 2 ? '#2a7d3f' : '#236f37'} />
			{/each}
			<polygon points={quad(-10, 0)} fill={SIDE_COLORS.a} />
			<polygon points={quad(100, 110)} fill={SIDE_COLORS.b} />
			{#if Math.abs(game.yard - 50) > 0.05}
				<polygon points={quad(Math.max(0, Math.min(50, game.yard)), Math.min(100, Math.max(50, game.yard)))} fill={ballColor} opacity="0.8" />
			{/if}
			<polygon points={quad(-10, 110)} fill="none" stroke="#fff" stroke-width="3" />
			{#each [0, 100] as y}<line x1={px(y, 0)} y1={py(0)} x2={px(y, 1)} y2={py(1)} stroke="#fff" stroke-width="3" />{/each}
			{#each TENS as y}<line x1={px(y, 0)} y1={py(0)} x2={px(y, 1)} y2={py(1)} stroke="#fff" stroke-width={y === 50 ? 2.5 : 1.5} opacity="0.8" />{/each}
			{#each Array(19) as _, i}
				{#each [0.02, 0.34, 0.63, 0.96] as d}
					<line x1={px(i * 5 + 5, d)} y1={py(d)} x2={px(i * 5 + 5, d + 0.03)} y2={py(d + 0.03)} stroke="#fff" stroke-width="1.5" opacity="0.7" />
				{/each}
			{/each}
			{#each TENS as y}
				<text class="yards" x={px(y, 0.83)} y={py(0.88)} font-size={Math.max(11, W * 0.02)}>{y > 50 ? 100 - y : y}</text>
			{/each}
			<text class="zone" transform="translate({px(-5, 0.5)} {py(0.5)}) rotate({slant(-5) - 90})" font-size={Math.min(W * 0.038, H * 0.15)}
				textLength={[...paint(teamA.name)].length > 8 ? H * 0.8 : null} lengthAdjust="spacingAndGlyphs" dominant-baseline="central">{paint(teamA.name)}</text>
			<text class="zone" transform="translate({px(105, 0.5)} {py(0.5)}) rotate({slant(105) + 90})" font-size={Math.min(W * 0.038, H * 0.15)}
				textLength={[...paint(teamB.name)].length > 8 ? H * 0.8 : null} lengthAdjust="spacingAndGlyphs" dominant-baseline="central">{paint(teamB.name)}</text>

			<g class="ball" style="transform: translate({px(game.yard, ballDepth)}px, {py(ballDepth)}px)">
				<ellipse cx="0" cy="13" rx="20" ry="5" fill="#000" opacity="0.35" />
				<g transform="rotate(-14) scale({W < 600 ? 0.8 : 1.15})">
					<path d="M-22 0Q-11-13 0-13T22 0Q11 13 0 13T-22 0Z" fill="#8a4518" stroke="#4d230a" stroke-width="1.5" />
					<path d="M-14-8.5Q-11 0-14 8.5M14-8.5Q11 0 14 8.5" fill="none" stroke="#fff" stroke-width="2.5" />
					<path d="M-7-3H7M-5-6V0M0-6V0M5-6V0" stroke="#fff" stroke-width="1.8" stroke-linecap="round" />
				</g>
			</g>
		</svg>
	</div>
	<p class="legend"><strong>{leadText(game, teamA.name, teamB.name)}.</strong> Each point of lead moves the ball one yard toward the other team's end zone.</p>
</section>

<style>
	.stadium {
		position: relative; overflow: hidden; isolation: isolate;
		padding: 28px clamp(10px, 3vw, 40px) 18px;
		color: #f3f7ff;
		background: linear-gradient(180deg, #071026 0%, #12275a 58%, #1b3a7a 100%);
	}
	canvas { position: absolute; inset: 0 0 auto; width: 100%; height: calc(100% - clamp(150px, 22vw, 270px)); z-index: -2; mask-image: linear-gradient(180deg, transparent 0, #000 45%); }
	header { position: relative; text-align: center; margin: 0 auto 18px; max-width: 60ch; }
	h1 { margin: 0; font: 800 clamp(2.1rem, 6vw, 4.2rem) / 0.95 'Saira Extra Condensed', 'Roboto', sans-serif; text-shadow: 0 2px 18px rgba(4, 10, 28, 0.8); }
	header p { margin: 8px 0 0; font-size: 1rem; line-height: 1.45; color: #d5e0f7; text-shadow: 0 1px 8px #071026; }

	/* floodlights */
	.tower { position: absolute; top: 14px; width: clamp(64px, 9vw, 128px); z-index: -1; }
	.tower.left { left: clamp(4px, 2vw, 40px); }
	.tower.right { right: clamp(4px, 2vw, 40px); }
	.bank { display: grid; grid-template-columns: repeat(4, 1fr); gap: 5px; padding: 6px; background: #0a1430; border: 1px solid #3b5490; border-radius: 4px; }
	.bank i { aspect-ratio: 1; border-radius: 50%; background: #fdfeff; box-shadow: 0 0 10px 3px rgba(214, 230, 255, 0.85); animation: strike 0.7s steps(5, jump-none) both; }
	.mast { width: 6px; height: 340px; margin: 0 auto; background: linear-gradient(#3b5490, transparent); }
	.beam {
		position: absolute; top: 20px; left: 50%; width: 900px; height: 620px; z-index: -1; pointer-events: none;
		background: radial-gradient(ellipse at 0 0, rgba(208, 226, 255, 0.5), rgba(160, 195, 255, 0.12) 45%, transparent 68%);
		clip-path: polygon(0 0, 100% 45%, 55% 100%); mix-blend-mode: screen; animation: warm 1.4s 0.5s ease-out both;
	}
	.right .beam { left: auto; right: 50%; transform: scaleX(-1); }
	.surge .bank i { animation: surge 0.35s steps(2) 8; }
	@keyframes strike { 0% { opacity: 0.08; box-shadow: none; } 40% { opacity: 0.8; } 60% { opacity: 0.2; } 100% { opacity: 1; } }
	@keyframes warm { from { opacity: 0; } }
	@keyframes surge { 50% { opacity: 0.25; box-shadow: none; } }

	/* bulb scoreboard */
	.scoreboard {
		display: grid; grid-template-columns: minmax(0, 1fr) minmax(150px, 0.62fr) minmax(0, 1fr); gap: 12px clamp(12px, 2.5vw, 34px); align-items: center;
		max-width: 1020px; margin: 0 auto; padding: 18px clamp(14px, 2.4vw, 30px);
		background: #050a18; border: 3px solid #44598f; border-radius: 6px; box-shadow: 0 18px 50px rgba(2, 6, 18, 0.65), inset 0 0 40px rgba(70, 110, 200, 0.15);
	}
	.team { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 8px 12px; align-items: center; min-width: 0; }
	.crest { width: 52px; height: 52px; border-radius: 50%; object-fit: cover; background: #1a2a55; border: 3px solid var(--side); }
	.a { --side: #d92b3a; }
	.b { --side: #2d6cdf; }
	.names { min-width: 0; }
	h2 { margin: 0; font: 700 clamp(1.25rem, 2.4vw, 1.75rem) / 1.05 'Saira Extra Condensed', 'Roboto', sans-serif; overflow-wrap: anywhere; }
	.names p { margin: 2px 0 0; font-size: 0.82rem; color: #a9b9de; overflow: hidden; text-overflow: ellipsis; }
	.score { grid-column: 1 / -1; height: clamp(38px, 5.6vw, 66px); }
	.pips { grid-column: 1 / -1; display: flex; gap: 6px; }
	.pips i { flex: 1; max-width: 22px; height: 7px; border-radius: 4px; background: #45557f; }
	.pips i.pre { background: none; box-shadow: inset 0 0 0 1.5px #6d80b3; }
	.pips i.live { background: #ff5a4d; box-shadow: 0 0 9px #ff5a4d; animation: breathe 1.8s ease-in-out infinite; }
	.note { grid-column: 1 / -1; margin: 0; font-size: 0.85rem; color: #c5d2ef; }
	.team.b { grid-template-columns: minmax(0, 1fr) auto; text-align: right; }
	.team.b .crest { order: 2; }
	.team.b .score { order: 3; display: flex; justify-content: flex-end; }
	.team.b .pips { order: 4; justify-content: flex-end; }
	.team.b .note { order: 5; }
	.won .crest { box-shadow: 0 0 0 3px #ffd257, 0 0 24px #ffd257; }
	.middle { text-align: center; min-width: 0; }
	.shout { display: flex; justify-content: center; height: clamp(18px, 2.2vw, 26px); }
	.when { margin: 10px 0 0; font-size: 0.9rem; line-height: 1.35; color: #d5e0f7; }
	@keyframes breathe { 50% { opacity: 0.45; } }

	.crown { display: flex; justify-content: center; align-items: center; gap: 16px; margin: 18px auto 0; }
	.crown img { width: 120px; }
	.crown p { margin: 0; font: 700 clamp(1.4rem, 3vw, 2.2rem) / 1.05 'Saira Extra Condensed', 'Roboto', sans-serif; color: #ffd257; }

	.field { margin-top: 18px; }
	.field svg { display: block; filter: drop-shadow(0 -10px 30px rgba(190, 215, 255, 0.28)); }
	.yards, .zone { text-anchor: middle; fill: #fff; font-family: 'Saira Extra Condensed', 'Roboto', sans-serif; font-weight: 700; }
	.yards { opacity: 0.85; }
	.zone { font-weight: 800; }
	.ball { transition: transform 1.4s cubic-bezier(0.3, 0.9, 0.3, 1); }
	.legend { max-width: 78ch; margin: 12px auto 0; text-align: center; font-size: 0.92rem; line-height: 1.45; color: #d5e0f7; }

	@media (max-width: 680px) {
		.scoreboard { grid-template-columns: 1fr; padding: 14px; }
		.middle { order: -1; }
		.when { margin-top: 6px; }
		.team, .team.b { grid-template-columns: auto minmax(0, 1fr) auto; text-align: left; }
		.team .crest, .team.b .crest { order: 0; width: 40px; height: 40px; }
		.team .names { order: 1; }
		.team .score, .team.b .score { order: 2; grid-column: auto; height: 32px; justify-content: flex-end; }
		.team .pips, .team.b .pips { order: 3; justify-content: flex-start; }
		.team .note { order: 4; }
		.tower { opacity: 0.8; width: 46px; }
		.bank { gap: 3px; padding: 4px; }
		header { padding: 0 48px; }
		header p { font-size: 0.92rem; }
	}
	@media (prefers-reduced-motion: reduce) {
		.bank i, .beam, .pips i.live, .surge .bank i { animation: none; }
		.ball { transition: none; }
	}
</style>
