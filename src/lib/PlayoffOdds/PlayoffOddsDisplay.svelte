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

	// Next-week scenarios: exact counts from known facts (records + schedule) and simulated odds.
	const pfText = (pf) => (pf ?? 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
	const nextRows = odds.ready ? [...odds.rows].sort((a, b) => b.pTopNext - a.pTopNext || (b.record?.pf ?? 0) - (a.record?.pf ?? 0)) : [];
	const half = odds.scenarioCombos ? odds.scenarioCombos / 2 : 0;
	const outcomeText = (o) => {
		if (!o || !half) return '—';
		if (o.in === half) return 'in';
		if (o.out === half) return 'out';
		const parts = [];
		if (o.in) parts.push(`in ${o.in}`);
		if (o.pf) parts.push(`points ${o.pf}`);
		if (o.out) parts.push(`out ${o.out}`);
		return `${parts.join(' · ')} of ${half}`;
	};
	// Where the exact scenarios settle it, show the certainty instead of a simulated estimate.
	const exactText = (r) => (r.scenario?.status === 'clinched' ? 'In' : r.scenario?.status === 'eliminated' ? 'Out' : null);
	const exactTop = (r) => (r.scenario?.status === 'clinched' ? 1 : r.scenario?.status === 'eliminated' ? 0 : r.pTopNext);
	const outcomeTone = (o) => (!o || !half ? '' : o.in === half ? 'in' : o.out === half ? 'out' : 'mixed');
	const statusText = (s) => {
		if (!s) return '';
		const what = odds.nextIsFinalRegularWeek ? 'playoff spot' : 'top-6 place';
		if (s.status === 'clinched') return `Clinched ${odds.nextIsFinalRegularWeek ? 'a playoff spot' : 'a top-6 place after this week'}`;
		if (s.status === 'eliminated') return odds.nextIsFinalRegularWeek ? 'Eliminated' : 'Cannot be top 6 after this week';
		if (s.status === 'in-with-win') return `A win clinches a ${what}`;
		if (s.win && s.win.out === half && s.loss?.out === half) return 'Out either way';
		if (s.loss && s.loss.out === half) return `Must win${s.win?.pf ? ', then points-for decides' : ''}`;
		return 'Depends on other results';
	};
	const champRows = odds.ready && odds.titleModelled ? [...odds.rows].filter((r) => (odds.inPlayoffs ? r.playoff.status === 'alive' : (r.pFinal ?? 0) > 0)).sort((a, b) => b.pFinal - a.pFinal || b.pTitle - a.pTitle) : [];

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
	h4.first { margin-top: 0.4em; }
	td.num { font-variant-numeric: tabular-nums; }
	table.next td, table.next th { padding: 7px 6px; }
	table.next th.scen, table.next td.scen { text-align: left; white-space: normal; min-width: 200px; }
	table.next td.opp { white-space: normal; max-width: 120px; text-align: right; }
	.tn { font-weight: 600; }
	.tm { font-size: 0.78em; opacity: 0.7; font-variant-numeric: tabular-nums; }
	.status { font-weight: 600; font-size: 0.92em; }
	.status.clinched { color: #15803d; }
	.status.eliminated { opacity: 0.55; }
	.status.in-with-win { color: #920505; }
	.chips { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 3px; }
	.chip { font-size: 0.76em; padding: 2px 7px; border-radius: 10px; border: 1px solid var(--eee); white-space: nowrap; }
	.chip.in { background: rgba(21, 128, 61, 0.12); border-color: rgba(21, 128, 61, 0.35); }
	.chip.out { background: rgba(0, 0, 0, 0.05); opacity: 0.75; }
	.chip.mixed { background: rgba(208, 166, 74, 0.16); border-color: rgba(208, 166, 74, 0.45); }
	.champGrid { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: 16px; align-items: start; }
	.bar span.fill.gold { background: rgba(208, 166, 74, 0.3); }
	.pairs { border: 1px solid var(--eee); border-left: 3px solid #d0a64a; border-radius: 8px; padding: 10px 12px; text-align: left; }
	.pairsTitle { font-size: 0.78em; text-transform: uppercase; letter-spacing: 0.06em; opacity: 0.75; margin-bottom: 6px; }
	.pairs ol { margin: 0; padding: 0; list-style: none; }
	.pairs li { display: flex; justify-content: space-between; gap: 10px; padding: 4px 0; border-bottom: 1px dashed var(--eee); font-size: 0.9em; }
	.pairs li:last-child { border-bottom: none; }
	.pairs em { font-style: normal; opacity: 0.6; font-size: 0.85em; }
	@media (max-width: 720px) { .champGrid { grid-template-columns: minmax(0, 1fr); } }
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
		{#if odds.nextWeek != null}
			<h4 class="first">Week {odds.nextWeek}: {odds.nextIsFinalRegularWeek ? 'final regular-season week, race for the top 6' : 'who is top 6 after this week'}</h4>
			<p class="sub">
				{#if odds.scenarioCombos}
					Exact scenarios: all {odds.scenarioCombos} win/loss combinations of the {odds.scenarioGames} week-{odds.nextWeek} games are worked through from current records, so "Win: in 32 of 32" means in under every result elsewhere.
					"Points" means the place goes to the points-for tiebreak, which this week's scores decide. "In" and "Out" in the odds columns are exact; percentages are simulated.
				{/if}
				Percentages are from the 10,000 simulations; "If win" and "If loss" are the odds given that result.
			</p>
			<div class="tableWrap">
				<table class="next">
					<thead>
						<tr>
							<th class="scen">Team · exact scenarios</th>
							<th>Wk {odds.nextWeek} vs</th>
							<th>Win game</th>
							<th>Top 6</th>
							<th>If win</th>
							<th>If loss</th>
						</tr>
					</thead>
					<tbody>
						{#each nextRows as r}
							{@const s = r.scenario}
							<tr>
								<td class="scen">
									<div class="tn">{teamOf(r.rosterID)?.name ?? `Team ${r.rosterID}`}</div>
									<div class="tm">{recordText(r.record)} · {pfText(r.record?.pf)} pts</div>
									{#if s}
										<div class="status {s.status}">{statusText(s)}</div>
										{#if s.status !== 'clinched' && s.status !== 'eliminated'}
											<div class="chips">
												<span class="chip {outcomeTone(s.win)}">Win: {outcomeText(s.win)}</span>
												<span class="chip {outcomeTone(s.loss)}">Loss: {outcomeText(s.loss)}</span>
											</div>
										{/if}
									{/if}
								</td>
								<td class="opp">{s?.opponent ? (teamOf(s.opponent)?.name ?? `Team ${s.opponent}`) : '—'}</td>
								<td class="num">{pct(r.pNextWin)}</td>
								<td><span class="bar"><span class="fill" style="width:{Math.round(exactTop(r) * 100)}%"></span><span class="val">{exactText(r) ?? pct(r.pTopNext)}</span></span></td>
								<td class="num">{exactText(r) ?? pct(odds.nextIsFinalRegularWeek ? r.pPlayoffsIfWin : r.pTopNextIfWin)}</td>
								<td class="num">{exactText(r) ?? pct(odds.nextIsFinalRegularWeek ? r.pPlayoffsIfLoss : r.pTopNextIfLoss)}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}

		{#if champRows.length}
			<h4>Championship game, week {odds.championshipWeek}</h4>
			<p class="sub">
				{#if odds.inPlayoffs}Chance to {odds.finalSet ? '' : 'reach the final and to '}win {odds.finalSet ? 'the title' : 'it'}, from 10,000 simulations of the playoff games still to be decided. Teams already knocked out are not listed.
				{:else}Chance to reach the final and to win it, from the same 10,000 simulations (season plus bracket). Only teams that reached the final in at least one simulation are listed.{/if}
			</p>
			<div class="champGrid">
				<div class="tableWrap">
					<table class="champ">
						<thead><tr><th>Team</th>{#if !odds.inPlayoffs}<th>Bye</th>{/if}<th>Reach final</th><th>Win title</th></tr></thead>
						<tbody>
							{#each champRows as r}
								<tr>
									<td>{teamOf(r.rosterID)?.name ?? `Team ${r.rosterID}`}</td>
									{#if !odds.inPlayoffs}<td class="num">{pct(r.pBye)}</td>{/if}
									<td><span class="bar"><span class="fill" style="width:{Math.round(r.pFinal * 100)}%"></span><span class="val">{odds.finalSet ? 'In' : pct(r.pFinal)}</span></span></td>
									<td><span class="bar"><span class="fill gold" style="width:{Math.round(r.pTitle * 100)}%"></span><span class="val">{pct(r.pTitle)}</span></span></td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
				{#if odds.finalPairs?.length && !odds.finalSet}
					<div class="pairs">
						<div class="pairsTitle">Most likely title games</div>
						<ol>
							{#each odds.finalPairs.slice(0, 6) as fp, i}
								<li>
									<span class="vs">{i + 1}. {teamOf(fp.teams[0])?.name ?? fp.teams[0]} <em>vs</em> {teamOf(fp.teams[1])?.name ?? fp.teams[1]}</span>
									<span class="num">{pct(fp.p)}</span>
								</li>
							{/each}
						</ol>
					</div>
				{/if}
			</div>
		{/if}

		{#if !odds.inPlayoffs}
		<h4>Full-season odds</h4>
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

		{/if}

		<p class="note">
			Odds from 10,000 simulations of {odds.inPlayoffs ? 'the playoff games still to be decided' : 'the rest of the season and the playoff bracket'}, using results through week {(odds.liveWeek ?? odds.currentWeek) - 1}{odds.liveWeek ? ` and the week ${odds.liveWeek} scores so far` : ''}.
			{#if odds.projectionWeight > 0}
				Each team's expected score is {Math.round(odds.projectionWeight * 100)}% Sleeper's projection for its best possible lineup (scored with this league's settings) and {100 - Math.round(odds.projectionWeight * 100)}% its season scoring level, so the odds move as projections update.
				On the 2024–2025 seasons this beat a scoring-average model for both game outcomes and playoff odds.
			{:else}
				Each team's scoring level is its average shrunk toward the league average.
			{/if}
			{#if odds.liveWeek}
				In week {odds.liveWeek}, points already scored count in full and only what each lineup has left to play is simulated. Replayed on the 2024–2025 seasons, this called games better than pre-game odds at every stage of the week.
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
