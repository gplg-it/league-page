<script>
	import { onMount, onDestroy } from 'svelte';
	import { getTeamFromTeamManagers } from '$lib/utils/helperFunctions/universalFunctions';
	import { playoffCountdown } from '$lib/utils/leagueInfo';

	export let odds, leagueData, leagueTeamManagers;

	// Seed table: teams ordered by expected finishing position (missing the playoffs counts as
	// one place below the last seed), so the table reads top to bottom like a projected standings.
	const seedCols = odds.ready ? odds.rows[0]?.pSeed?.length || 0 : 0;
	const expectedFinish = (r) => r.pSeed.reduce((s, p, k) => s + p * (k + 1), 0) + r.pMiss * (seedCols + 1);
	const seedRows = odds.ready ? [...odds.rows].sort((a, b) => expectedFinish(a) - expectedFinish(b)) : [];
	const heat = (p) => `background: rgba(146, 5, 5, ${p <= 0 ? 0 : (0.08 + 0.92 * p).toFixed(3)}); color: ${p >= 0.5 ? '#fff' : 'inherit'}`;
	const cell = (p) => (p <= 0 ? '·' : p >= 0.9995 ? '>99%' : p < 0.005 ? '<1%' : `${Math.round(p * 100)}%`);
	const recordText = (rec) => rec ? `${rec.w}-${rec.l}${rec.t ? `-${rec.t}` : ''}` : '';

	const teamOf = (rosterID) => {
		try { return getTeamFromTeamManagers(leagueTeamManagers, rosterID); } catch (e) { return { name: `Team ${rosterID}` }; }
	};

	const pct = (p) => {
		if (p === null || p === undefined) return '—';
		if (p >= 0.9995) return '>99.9%';
		if (p < 0.001) return '<0.1%'; // 0 of 10,000 runs is not elimination
		return `${(p * 100).toFixed(1)}%`;
	};

	// Countdowns: exact moments come only from leagueInfo.playoffCountdown (commissioner-confirmed).
	const targets = [
		{ key: 'playoffsStart', label: 'Playoffs begin', week: odds.ready ? odds.playoffStart : Number(leagueData.settings?.playoff_week_start) || null },
		{ key: 'championship', label: 'Championship', week: odds.ready ? odds.championshipWeek : null },
	].map((t) => ({ ...t, at: playoffCountdown?.[t.key] ? new Date(playoffCountdown[t.key]) : null }));

	let now = Date.now();
	let timer;
	onMount(() => { timer = setInterval(() => (now = Date.now()), 1000); });
	onDestroy(() => clearInterval(timer));

	const parts = (ms) => {
		const s = Math.max(0, Math.floor(ms / 1000));
		return { d: Math.floor(s / 86400), h: Math.floor((s % 86400) / 3600), m: Math.floor((s % 3600) / 60), s: s % 60 };
	};
	const fmtPT = (d) => d.toLocaleString('en-US', { timeZone: 'America/Los_Angeles', weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' });
	const pad = (n) => String(n).padStart(2, '0');
</script>

<style>
	.wrap { color: var(--g333); }
	.countdowns { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-bottom: 1.25em; }
	.cd { border: 1px solid var(--eee); border-left: 3px solid #920505; border-radius: 8px; padding: 12px 14px; background: var(--fff); }
	.cdLabel { font-size: 0.8em; text-transform: uppercase; letter-spacing: 0.06em; opacity: 0.75; }
	.cdClock { font-size: 1.6em; font-weight: 700; font-variant-numeric: tabular-nums; margin: 4px 0; }
	.cdClock small { font-size: 0.5em; font-weight: 600; opacity: 0.7; margin: 0 6px 0 1px; }
	.cdMeta { font-size: 0.8em; opacity: 0.75; }
	.tableWrap { overflow-x: auto; }
	table { width: 100%; border-collapse: collapse; font-size: 0.92em; }
	th, td { padding: 8px 6px; text-align: right; border-bottom: 1px solid var(--eee); white-space: nowrap; }
	th:first-child, td:first-child { text-align: left; white-space: normal; }
	th { font-size: 0.78em; text-transform: uppercase; letter-spacing: 0.05em; opacity: 0.75; }
	.bar { position: relative; display: inline-block; min-width: 64px; }
	.bar span.fill { position: absolute; left: 0; top: 0; bottom: 0; background: rgba(146, 5, 5, 0.15); border-radius: 3px; }
	.bar span.val { position: relative; padding: 0 4px; font-variant-numeric: tabular-nums; }
	h4 { margin: 1.6em 0 0.3em; font-size: 0.95em; text-transform: uppercase; letter-spacing: 0.06em; text-align: left; }
	.sub { margin: 0 0 0.7em; font-size: 0.8em; opacity: 0.75; text-align: left; }
	table.seeds th, table.seeds td { text-align: center; padding: 6px 4px; }
	table.seeds th:first-child, table.seeds td:first-child { text-align: left; }
	table.seeds td.p { font-variant-numeric: tabular-nums; font-size: 0.92em; border-left: 1px solid var(--fff); min-width: 44px; }
	table.seeds td.rec { opacity: 0.7; font-variant-numeric: tabular-nums; }
	table.seeds th.byeCol { color: #920505; }
	table.seeds td.miss { background-image: repeating-linear-gradient(135deg, transparent 0 4px, rgba(0,0,0,0.04) 4px 8px); }
	.note { font-size: 0.78em; opacity: 0.75; margin-top: 0.8em; line-height: 1.45; text-align: left; }
</style>

<div class="wrap">
	<div class="countdowns">
		{#each targets as t}
			<div class="cd">
				<div class="cdLabel">{t.label}{t.week ? ` · Week ${t.week}` : ''}</div>
				{#if t.at && !isNaN(t.at)}
					{#if t.at.getTime() > now}
						{@const p = parts(t.at.getTime() - now)}
						<div class="cdClock">{p.d}<small>d</small>{pad(p.h)}<small>h</small>{pad(p.m)}<small>m</small>{pad(p.s)}<small>s</small></div>
					{:else}
						<div class="cdClock">Underway</div>
					{/if}
					<div class="cdMeta">{fmtPT(t.at)}</div>
				{:else}
					<div class="cdClock">—</div>
					<div class="cdMeta">Date and time to be confirmed</div>
				{/if}
			</div>
		{/each}
	</div>

	{#if odds.ready}
		<div class="tableWrap">
			<table>
				<thead>
					<tr>
						<th>Team</th>
						<th>Make playoffs</th>
						{#if odds.titleModelled}<th>First-round bye</th><th>Win title</th>{/if}
					</tr>
				</thead>
				<tbody>
					{#each odds.rows as r}
						<tr>
							<td>{teamOf(r.rosterID)?.name ?? `Team ${r.rosterID}`}</td>
							<td><span class="bar"><span class="fill" style="width:{Math.round(r.pPlayoffs * 100)}%"></span><span class="val">{pct(r.pPlayoffs)}</span></span></td>
							{#if odds.titleModelled}
								<td>{pct(r.pBye)}</td>
								<td><span class="bar"><span class="fill" style="width:{Math.round(r.pTitle * 100)}%"></span><span class="val">{pct(r.pTitle)}</span></span></td>
							{/if}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>

		{#if seedCols}
			<h4>Seed odds</h4>
			<p class="sub">Chance of finishing in each playoff seed{odds.titleModelled ? ' (seeds 1 and 2 get the first-round bye)' : ''}. Each row adds up to 100%; a dot means the finish came up in none of the 10,000 simulations.</p>
			<div class="tableWrap">
				<table class="seeds">
					<thead>
						<tr>
							<th>Team</th>
							<th>Record</th>
							{#each Array(seedCols) as _, k}
								<th class:byeCol={odds.titleModelled && k < 2}>{k + 1}</th>
							{/each}
							<th>Out</th>
						</tr>
					</thead>
					<tbody>
						{#each seedRows as r}
							<tr>
								<td>{teamOf(r.rosterID)?.name ?? `Team ${r.rosterID}`}</td>
								<td class="rec">{recordText(r.record)}</td>
								{#each r.pSeed as p}
									<td class="p" style={heat(p)}>{cell(p)}</td>
								{/each}
								<td class="p miss" style={heat(r.pMiss)}>{cell(r.pMiss)}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}

		<p class="note">
			Odds from 10,000 simulations of the rest of the season and the playoff bracket, using results through week {odds.currentWeek - 1}.
			{#if odds.projectionWeight > 0}
				Each team's expected score is {Math.round(odds.projectionWeight * 100)}% Sleeper's projection for its best possible lineup (scored with this league's settings) and {100 - Math.round(odds.projectionWeight * 100)}% its season scoring level, so the odds move as projections update.
				On the 2024–2025 seasons this beat a scoring-average model for both game outcomes and playoff odds.
			{:else}
				Each team's scoring level is its average shrunk toward the league average.
			{/if}
			{#if odds.injuryAdjusted}
				Projections are adjusted for the official NFL injury report (Questionable and did-not-practice flags), fitted on the 2024–2025 seasons.
			{:else if odds.projectionWeight > 0}
				The NFL injury report could not be loaded, so projections are not adjusted for it.
			{/if}
			Seeds go by record, then points-for.
			{#if !odds.titleModelled}Title odds are shown only for the six-team, one-week-per-round bracket the league has used.{/if}
		</p>
	{:else}
		<p class="note">{odds.reason}</p>
	{/if}
</div>
