<script>
	import { onMount, onDestroy } from 'svelte';
	import { getTeamFromTeamManagers } from '$lib/utils/helperFunctions/universalFunctions';
	import { computeLivePlayoffOdds } from '$lib/utils/helperFunctions/playoffOddsLive';
	import { playoffCountdown } from '$lib/utils/leagueInfo';

	export let nflState, leagueData, matchupsData, rostersData, leagueTeamManagers, playersInfo;

	const odds = computeLivePlayoffOdds({
		matchupsData, leagueData, nflState,
		rosters: rostersData?.rosters, players: playersInfo?.players,
	});

	const teamOf = (rosterID) => {
		try { return getTeamFromTeamManagers(leagueTeamManagers, rosterID); } catch (e) { return { name: `Team ${rosterID}` }; }
	};

	const pct = (p) => {
		if (p === null || p === undefined) return '—';
		if (p >= 0.9995) return '>99.9%';
		if (p > 0 && p < 0.001) return '<0.1%';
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
		<p class="note">
			Odds from 10,000 simulations of the rest of the season and the playoff bracket, using results through week {odds.currentWeek - 1}.
			{#if odds.projectionWeight > 0}
				Each team's expected score is {Math.round(odds.projectionWeight * 100)}% Sleeper's projection for its best possible lineup (scored with this league's settings) and {100 - Math.round(odds.projectionWeight * 100)}% its season scoring level, so the odds move as projections update.
				On the 2024–2025 seasons this beat a scoring-average model for both game outcomes and playoff odds.
			{:else}
				Each team's scoring level is its average shrunk toward the league average.
			{/if}
			Seeds go by record, then points-for.
			{#if !odds.titleModelled}Title odds are shown only for the six-team, one-week-per-round bracket the league has used.{/if}
		</p>
	{:else}
		<p class="note">{odds.reason}</p>
	{/if}
</div>
