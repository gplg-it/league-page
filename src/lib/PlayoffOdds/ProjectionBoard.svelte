<script>
	// Scoreboard-style summary of the live playoff projections for the landing page.
	// Reads the same simulation run as the Playoff Race panel (livePlayoffOdds is shared).
	import { livePlayoffOdds } from '$lib/utils/helperFunctions/livePlayoffOddsLoader';
	import { getTeamFromTeamManagers, getAvatarFromTeamManagers } from '$lib/utils/helperFunctions/universalFunctions';

	let board = null; // null while loading; { show: false } when there is nothing to project
	let lit = false;  // switches the bars on after first paint so they sweep up

	const pct0 = (p) => (p == null ? '—' : p >= 0.995 ? '>99%' : p < 0.005 ? '<1%' : `${Math.round(p * 100)}%`);
	const pct1 = (p) => (p >= 0.9995 ? '>99.9' : p < 0.001 ? '<0.1' : (p * 100).toFixed(1));

	// Playoff order: still in it, then beaten (latest first), then missed the playoffs.
	const place = (t) => (t.playoff.status === 'alive' ? 0 : t.playoff.status === 'lost' ? 100 - t.playoff.week : 200);

	const build = ({ error, odds, leagueData, leagueTeamManagers }) => {
		if (error) { board = { show: false }; return; }
		try {
			if (!odds.ready || leagueData.status === 'complete') { board = { show: false }; return; }
			const name = (id) => { try { return getTeamFromTeamManagers(leagueTeamManagers, id)?.name; } catch (e) { return null; } };
			const avatar = (id) => { try { return getAvatarFromTeamManagers(leagueTeamManagers, id); } catch (e) { return null; } };
			const teams = odds.rows.map((r) => {
				const seeds = r.pSeed || [];
				let best = -1, bestP = r.pMiss ?? 0; // most likely outcome, "out" included
				seeds.forEach((p, k) => { if (p > bestP) { best = k; bestP = p; } });
				const sc = r.scenario;
				const finalWeek = odds.nextIsFinalRegularWeek;
				const statusLabel = !sc ? null
					: sc.status === 'clinched' ? (finalWeek ? 'clinched' : 'top 6 locked this week')
					: sc.status === 'eliminated' ? (finalWeek ? 'eliminated' : 'not top 6 this week')
					: sc.status === 'in-with-win' ? 'a win clinches'
					: sc.loss && sc.loss.out === odds.scenarioCombos / 2 ? 'must win' : null;
				return {
					id: r.rosterID,
					statusLabel,
					status: sc?.status ?? null,
					pFinal: r.pFinal,
					pIfWin: finalWeek ? r.pPlayoffsIfWin : r.pTopNextIfWin,
					pIfLoss: finalWeek ? r.pPlayoffsIfLoss : r.pTopNextIfLoss,
					opp: sc?.opponent ? name(sc.opponent) : null,
					name: name(r.rosterID) ?? `Team ${r.rosterID}`,
					avatar: avatar(r.rosterID),
					rec: r.record ? `${r.record.w}-${r.record.l}${r.record.t ? `-${r.record.t}` : ''}` : '',
					pPlayoffs: r.pPlayoffs,
					pTitle: r.pTitle,
					playoff: r.playoff,
					seed: r.avgSeed,
					wins: r.record.w + r.record.t / 2,
					pf: r.record.pf,
					pTop: seeds[0] ?? 0,
					likely: best >= 0 ? `Seed ${best + 1}` : 'Out',
					likelyP: bestP,
				};
			}).sort((a, b) => odds.inPlayoffs
				? place(a) - place(b) || b.pTitle - a.pTitle || (a.seed ?? 99) - (b.seed ?? 99) || (b.wins - a.wins) || (b.pf - a.pf)
				: b.pPlayoffs - a.pPlayoffs || (b.pTitle ?? 0) - (a.pTitle ?? 0));

			const by = (key) => [...teams].sort((a, b) => (b[key] ?? 0) - (a[key] ?? 0))[0];
			const bubble = [...teams].sort((a, b) => Math.abs(a.pPlayoffs - 0.5) - Math.abs(b.pPlayoffs - 0.5))[0];
			const pair = odds.finalPairs?.[0];
			board = {
				show: true,
				nextWeek: odds.nextWeek,
				finalWeek: odds.nextIsFinalRegularWeek,
				titleGame: pair ? { a: name(pair.teams[0]) ?? pair.teams[0], b: name(pair.teams[1]) ?? pair.teams[1], p: pair.p } : null,
				teams,
				playoffs: odds.inPlayoffs,
				finalSet: odds.finalSet,
				cut: odds.inPlayoffs ? teams.filter((t) => t.playoff.status === 'alive').length : odds.playoffTeams,
				week: odds.currentWeek,
				through: odds.currentWeek - 1,
				liveWeek: odds.liveWeek,
				titleModelled: odds.titleModelled,
				favorite: odds.titleModelled ? by('pTitle') : null,
				topSeed: by('pTop'),
				bubble,
			};
			requestAnimationFrame(() => requestAnimationFrame(() => (lit = true)));
		} catch (e) {
			board = { show: false };
		}
	};
	$: if ($livePlayoffOdds) build($livePlayoffOdds);
	$: scoresAt = $livePlayoffOdds?.scoresAt ? new Date($livePlayoffOdds.scoresAt).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }) : null;

	const tone = (p) => (p >= 0.9 ? 'hi' : p >= 0.5 ? 'mid' : p >= 0.1 ? 'low' : 'dim');
	const SEGMENTS = 10;
</script>

{#if board?.show}
	<section class="board" aria-label="Live playoff projections">
		<div class="scan" aria-hidden="true"></div>
		<header>
			<span class="live"><span class="led"></span>LIVE PROJECTIONS</span>
			<span class="meta">WEEK {board.liveWeek ?? board.week} · 10,000 SIMS · {board.liveWeek ? `SCORES AS OF ${scoresAt}` : `RESULTS THROUGH WK ${board.through}`}</span>
		</header>

		<div class="headlines">
			{#if board.favorite}
				<div class="readout gold">
					<div class="rLabel">Title favorite</div>
					<div class="rName">{board.favorite.name}</div>
					<div class="rNum">{pct1(board.favorite.pTitle)}<small>%</small></div>
				</div>
			{/if}
			{#if !board.playoffs}
				<div class="readout">
					<div class="rLabel">No. 1 seed favorite</div>
					<div class="rName">{board.topSeed.name}</div>
					<div class="rNum">{pct1(board.topSeed.pTop)}<small>%</small></div>
				</div>
				<div class="readout amber">
					<div class="rLabel">On the bubble</div>
					<div class="rName">{board.bubble.name}</div>
					<div class="rNum">{pct1(board.bubble.pPlayoffs)}<small>% to make it</small></div>
				</div>
			{/if}
			{#if board.titleGame}
				<div class="readout red">
					<div class="rLabel">{board.finalSet ? 'Title game' : 'Most likely title game'}</div>
					<div class="rName">{board.titleGame.a} vs {board.titleGame.b}</div>
					{#if !board.finalSet}<div class="rNum">{pct1(board.titleGame.p)}<small>%</small></div>{/if}
				</div>
			{/if}
		</div>

		{#if board.playoffs}
			<div class="legend">Big number = chance to win the title{board.finalSet ? '' : ' · FINAL = chance to reach the title game'}</div>
		{:else if board.nextWeek != null}
			<div class="legend">Week {board.nextWeek}{board.finalWeek ? ' decides the playoff field' : ''} · big number = playoff odds · <b>W</b> / <b>L</b> = {board.finalWeek ? 'playoff' : 'top-6-after-this-week'} odds if the team wins / loses this week{board.titleGame ? ' · FINAL = chance to reach the title game' : ''}</div>
		{/if}

		<ol class="grid">
			{#each board.teams as t, i}
				{#if i === board.cut}
					<li class="cutline" aria-hidden="true"><span>{board.playoffs ? 'Eliminated' : 'Playoff line'}</span></li>
				{/if}
				<li class="team {board.playoffs ? (t.playoff.status === 'alive' ? 'hi' : 'dim') : tone(t.pPlayoffs)}">
					<span class="rank">{String(i + 1).padStart(2, '0')}</span>
					{#if t.avatar}<img src={t.avatar} alt="" loading="lazy" />{/if}
					<span class="who">
						<span class="tName">{t.name}</span>
						{#if board.playoffs}
							<span class="tSub">{t.rec}{t.playoff.status === 'missed' ? ' · missed the playoffs' : ` · seed ${t.seed}`}{t.playoff.status === 'lost' ? ` · lost in week ${t.playoff.week}` : ''}</span>
						{:else}
							<span class="tSub">{t.rec}{t.opp ? ` · vs ${t.opp}` : ''}{t.statusLabel ? '' : ` · ${t.likely === 'Out' ? 'likely out' : `likely ${t.likely.toLowerCase()}`}`}</span>
						{/if}
						{#if t.statusLabel}<span class="tag {t.status}">{t.statusLabel}</span>{/if}
					</span>
					{#if board.playoffs}
						<span class="digits">{#if t.playoff.status === 'alive'}{pct1(t.pTitle)}<small>%</small>{:else}OUT{/if}</span>
					{:else if board.finalWeek && t.status === 'clinched'}
						<span class="digits">IN</span>
					{:else if board.finalWeek && t.status === 'eliminated'}
						<span class="digits">OUT</span>
					{:else}
						<span class="digits">{pct1(t.pPlayoffs)}<small>%</small></span>
					{/if}
					<span class="cond">
						{#if t.status !== 'clinched' && t.status !== 'eliminated' && t.pIfWin != null}
							<span>W {pct0(t.pIfWin)}</span><span>L {pct0(t.pIfLoss)}</span>
						{/if}
						{#if t.pFinal != null && t.pFinal > 0 && !board.finalSet}<span class="fin">FINAL {pct0(t.pFinal)}</span>{/if}
					</span>
					<span class="segs" role="img" aria-label={board.playoffs ? (t.playoff.status === 'alive' ? `${pct1(t.pTitle)}% chance to win the title` : 'Eliminated') : `${pct1(t.pPlayoffs)}% chance to make the playoffs`}>
						{#each Array(SEGMENTS) as _, s}
							<span class="seg" class:on={lit && (board.playoffs ? t.pTitle > s / SEGMENTS : board.finalWeek && t.status === 'clinched' ? true : board.finalWeek && t.status === 'eliminated' ? false : t.pPlayoffs > s / SEGMENTS)} style="transition-delay:{i * 40 + s * 25}ms"></span>
						{/each}
					</span>
				</li>
			{/each}
		</ol>

		<p class="fine">{#if board.playoffs}Who is out comes from Sleeper's playoff bracket. Percentages come from 10,000 simulations of the games still to be decided{board.liveWeek ? ', starting from the points already scored this week' : ''}.{:else}Clinched, eliminated, must-win and IN/OUT come from every win/loss combination of this week's games (exact). Percentages come from 10,000 simulations: &gt;99.9% and &lt;0.1% mean nearly every or almost no simulation, not a mathematical lock.{/if}</p>
		<a class="more" href="#playoff-race">{board.playoffs ? 'Title chances ↓' : 'Seed-by-seed odds and title chances ↓'}</a>
	</section>
{:else if board === null}
	<section class="board loading" aria-hidden="true">
		<header><span class="live"><span class="led"></span>SIMULATING THE SEASON…</span></header>
	</section>
{/if}

<style>
	.board {
		--panel: #0b0d0f;
		--line: rgba(255, 255, 255, 0.08);
		--text: #e9ecef;
		--muted: rgba(233, 236, 239, 0.55);
		--red: #e0322f;
		--gold: #f0c75a;
		--green: #4ade80;
		--amber: #f59e0b;
		position: relative;
		overflow: hidden;
		max-width: 1100px;
		margin: 0 auto;
		padding: 18px 20px 16px;
		background: radial-gradient(120% 140% at 0% 0%, #1a0f10 0%, var(--panel) 55%);
		border: 1px solid var(--line);
		border-top: 2px solid #920505;
		border-radius: 14px;
		color: var(--text);
		font-family: 'Roboto Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
		box-shadow: 0 20px 60px rgba(0, 0, 0, 0.45), inset 0 0 0 1px rgba(146, 5, 5, 0.12);
	}
	.board.loading { padding: 14px 20px; }
	.scan {
		position: absolute; inset: 0; pointer-events: none;
		background: repeating-linear-gradient(0deg, rgba(255, 255, 255, 0.025) 0 1px, transparent 1px 3px);
		mix-blend-mode: overlay;
	}
	header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px 16px; align-items: center; font-size: 0.72em; letter-spacing: 0.14em; }
	.live { display: inline-flex; align-items: center; gap: 8px; color: var(--red); font-weight: 700; }
	.led { width: 8px; height: 8px; border-radius: 50%; background: var(--red); box-shadow: 0 0 8px var(--red); animation: blink 1.6s ease-in-out infinite; }
	.meta { color: var(--muted); }

	.headlines { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; margin: 14px 0 16px; }
	.readout { border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; background: rgba(255, 255, 255, 0.025); min-width: 0; }
	.rLabel { font-size: 0.66em; letter-spacing: 0.14em; text-transform: uppercase; color: var(--muted); }
	.rName { font-family: Roboto, system-ui, sans-serif; font-weight: 700; font-size: 0.98em; margin: 4px 0 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
	.rNum { font-size: 1.9em; font-weight: 700; color: var(--green); text-shadow: 0 0 14px rgba(74, 222, 128, 0.45); font-variant-numeric: tabular-nums; line-height: 1.1; }
	.rNum small { font-size: 0.42em; font-weight: 500; color: var(--muted); text-shadow: none; margin-left: 4px; letter-spacing: 0.04em; }
	.readout.gold .rNum { color: var(--gold); text-shadow: 0 0 14px rgba(240, 199, 90, 0.45); }
	.readout.amber .rNum { color: var(--amber); text-shadow: 0 0 14px rgba(245, 158, 11, 0.4); }

	.grid { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 18px; }
	.team {
		display: grid; grid-template-columns: 2.2em 26px minmax(0, 1fr) auto; grid-template-rows: auto auto auto;
		column-gap: 10px; align-items: center; padding: 8px 2px; border-bottom: 1px solid var(--line);
	}
	.rank { grid-row: 1 / 4; color: var(--muted); font-size: 0.8em; }
	.team img { grid-row: 1 / 4; width: 26px; height: 26px; border-radius: 50%; object-fit: cover; border: 1px solid var(--line); }
	.who { min-width: 0; display: flex; flex-direction: column; }
	.tName { font-family: Roboto, system-ui, sans-serif; font-weight: 600; font-size: 0.9em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
	.tSub { font-size: 0.68em; color: var(--muted); letter-spacing: 0.04em; }
	.digits { font-size: 1.15em; font-weight: 700; font-variant-numeric: tabular-nums; text-align: right; }
	.digits small { font-size: 0.6em; opacity: 0.7; }
	.segs { grid-column: 3 / 5; display: grid; grid-template-columns: repeat(10, 1fr); gap: 3px; margin-top: 5px; }
	.seg { height: 5px; border-radius: 1px; background: rgba(255, 255, 255, 0.07); transition: background 0.25s ease, box-shadow 0.25s ease; }
	.team.hi .digits { color: var(--green); text-shadow: 0 0 10px rgba(74, 222, 128, 0.4); }
	.team.hi .seg.on { background: var(--green); box-shadow: 0 0 6px rgba(74, 222, 128, 0.6); }
	.team.mid .digits { color: var(--gold); }
	.team.mid .seg.on { background: var(--gold); box-shadow: 0 0 6px rgba(240, 199, 90, 0.5); }
	.team.low .digits { color: var(--amber); }
	.team.low .seg.on { background: var(--amber); box-shadow: 0 0 6px rgba(245, 158, 11, 0.5); }
	.team.dim .digits { color: var(--red); opacity: 0.85; }
	.team.dim .seg.on { background: var(--red); }

	.readout.red .rNum { color: var(--red); text-shadow: 0 0 14px rgba(224, 50, 47, 0.4); }
	.legend { font-size: 0.64em; letter-spacing: 0.06em; color: var(--muted); margin: -4px 0 8px; }
	.legend b { color: var(--text); }
	.tag { align-self: flex-start; margin-top: 3px; font-size: 0.6em; letter-spacing: 0.12em; text-transform: uppercase; padding: 1px 6px; border-radius: 3px; border: 1px solid currentColor; color: var(--gold); }
	.tag.clinched { color: var(--green); }
	.tag.eliminated { color: var(--muted); }
	.tag.in-with-win { color: var(--gold); }
	.tag.alive { color: var(--amber); }
	.cond { grid-column: 3 / 5; display: flex; gap: 10px; font-size: 0.66em; color: var(--muted); letter-spacing: 0.04em; margin-top: 3px; }
	.cond .fin { margin-left: auto; color: var(--gold); }
	.cutline { grid-column: 1 / -1; display: flex; align-items: center; gap: 10px; margin: 6px 0; color: var(--red); font-size: 0.62em; letter-spacing: 0.2em; text-transform: uppercase; }
	.cutline::before, .cutline::after { content: ''; flex: 1; border-top: 1px dashed rgba(224, 50, 47, 0.6); }

	.fine { margin: 10px 0 0; font-size: 0.64em; color: var(--muted); letter-spacing: 0.03em; }
	.more { display: inline-block; margin-top: 12px; font-size: 0.74em; letter-spacing: 0.06em; color: var(--gold); text-decoration: none; }
	.more:hover { text-decoration: underline; }

	@keyframes blink { 0%, 100% { opacity: 1; } 50% { opacity: 0.25; } }
	@media (max-width: 720px) {
		.grid { grid-template-columns: minmax(0, 1fr); }
		.board { padding: 14px 14px 12px; border-radius: 10px; }
		.rNum { font-size: 1.6em; }
	}
	@media (prefers-reduced-motion: reduce) {
		.led { animation: none; }
		.seg { transition: none; }
	}
</style>
