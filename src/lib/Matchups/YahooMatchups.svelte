<script>
    // Weekly scores for the Yahoo years (2012-2023), from the Yahoo archive.
    // Lineups and player points were not captured, so each game shows the two final scores.
    import { yahooArchive, yahooHistoricalSeasons } from '$lib/utils/helperFunctions/yahooHistoricalData';
    import { getTeamFromManagerID } from '$lib/utils/helperFunctions/universalFunctions';
    import { gotoManager } from '$lib/utils/helper';

    let { leagueTeamManagersData } = $props();

    const col = Object.fromEntries(yahooArchive.gameColumns.map((c, i) => [c, i]));
    const games = yahooArchive.games.map(g => ({
        year: g[col.season], week: g[col.week], type: g[col.type],
        a: g[col.managerA], aPts: g[col.pointsA], b: g[col.managerB], bPts: g[col.pointsB],
    }));

    const years = yahooHistoricalSeasons.map(s => s.year).sort((a, b) => b - a);
    let year = $state(years[0]);
    let week = $state(1);
    let leagueTeamManagers = $state(null);

    $effect(() => {
        Promise.resolve(leagueTeamManagersData).then(d => leagueTeamManagers = d).catch(console.error);
    });

    let season = $derived(yahooHistoricalSeasons.find(s => s.year == year));
    let lastWeek = $derived(Math.max(...games.filter(g => g.year == year).map(g => g.week)));
    let weeks = $derived(Array.from({length: lastWeek}, (_, i) => i + 1));
    let weekGames = $derived(games.filter(g => g.year == year && g.week == week)
        .sort((x, y) => (x.type === 'regular' ? 0 : x.type === 'playoff' ? 1 : 2) - (y.type === 'regular' ? 0 : y.type === 'playoff' ? 1 : 2)));

    $effect(() => { if(week > lastWeek) week = 1; });

    const weekLabel = (w) => season && w >= season.playoffStart ? `Week ${w} (playoffs)` : `Week ${w}`;
    const typeLabel = (t) => t === 'playoff' ? 'Championship bracket' : t === 'placement' ? 'Placement game' : null;
    const team = (managerID) => leagueTeamManagers ? getTeamFromManagerID(leagueTeamManagers, managerID) : null;
    const go = (managerID) => leagueTeamManagers && gotoManager({leagueTeamManagers, managerID});
</script>

<style>
    .history { margin: 3em auto 5em; max-width: 760px; padding: 0 1em; text-align: center; }
    h2 { font-size: 1.6em; margin: 0.5em 0 0.3em; }
    .sub { color: #888; font-size: 0.85em; margin: 0 0 1em; }
    .pickers { display: flex; gap: 10px; justify-content: center; flex-wrap: wrap; margin-bottom: 1.2em; }
    select { font-size: 1em; padding: 6px 10px; border-radius: 6px; border: 1px solid var(--eee); background: var(--fff); color: var(--g333); }
    .game { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 10px; border: 1px solid var(--eee); border-radius: 10px; padding: 10px 14px; margin: 0 0 10px; background: var(--fff); }
    .side { display: flex; align-items: center; gap: 10px; cursor: pointer; min-width: 0; }
    .side.right { flex-direction: row-reverse; text-align: right; }
    .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .avatar { width: 32px; height: 32px; border-radius: 50%; border: 0.25px solid #777; flex-shrink: 0; }
    .score { font-variant-numeric: tabular-nums; font-size: 1.05em; white-space: nowrap; }
    .win { font-weight: 700; }
    .tag { grid-column: 1 / -1; font-size: 0.72em; color: #888; text-transform: uppercase; letter-spacing: 0.5px; }
    .empty { color: #888; font-style: italic; }
</style>

<div class="history">
    <h2>Yahoo Years Matchups</h2>
    <p class="sub">Final scores {years[years.length - 1]}–{years[0]}, from the Yahoo league archive. Lineups were not captured.</p>
    <div class="pickers">
        <select bind:value={year} aria-label="Season">
            {#each years as y}<option value={y}>{y}</option>{/each}
        </select>
        <select bind:value={week} aria-label="Week">
            {#each weeks as w}<option value={w}>{weekLabel(w)}</option>{/each}
        </select>
    </div>

    {#if weekGames.length === 0}
        <p class="empty">Scores for {year} week {week} were not captured from Yahoo.</p>
    {:else}
        {#each weekGames as g}
            <div class="game">
                {#if typeLabel(g.type)}<div class="tag">{typeLabel(g.type)}</div>{/if}
                <div class="side" onclick={() => go(g.a)}>
                    {#if team(g.a)}<img class="avatar" alt="" src={team(g.a).avatar} /><span class="name" class:win={g.aPts > g.bPts}>{team(g.a).name}</span>{/if}
                </div>
                <div class="score"><span class:win={g.aPts > g.bPts}>{g.aPts.toFixed(2)}</span> – <span class:win={g.bPts > g.aPts}>{g.bPts.toFixed(2)}</span></div>
                <div class="side right" onclick={() => go(g.b)}>
                    {#if team(g.b)}<img class="avatar" alt="" src={team(g.b).avatar} /><span class="name" class:win={g.bPts > g.aPts}>{team(g.b).name}</span>{/if}
                </div>
            </div>
        {/each}
    {/if}
</div>
