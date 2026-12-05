<script>
    // Final standings for the Yahoo years (2012-2023), from the Yahoo archive.
    import { yahooSeasonStandings, yahooHistoricalSeasons } from '$lib/utils/helperFunctions/yahooHistoricalData';
    import { getTeamFromManagerID } from '$lib/utils/helperFunctions/universalFunctions';
    import { gotoManager } from '$lib/utils/helper';

    let { leagueTeamManagersData } = $props();

    const years = yahooHistoricalSeasons.map(s => s.year).sort((a, b) => b - a);
    let year = $state(years[0]);
    let leagueTeamManagers = $state(null);

    $effect(() => {
        Promise.resolve(leagueTeamManagersData).then(d => leagueTeamManagers = d).catch(console.error);
    });

    let season = $derived(yahooHistoricalSeasons.find(s => s.year == year));
    let rows = $derived([...(yahooSeasonStandings[year] || [])].sort((a, b) => a.finish - b.finish));

    const team = (managerID) => leagueTeamManagers ? getTeamFromManagerID(leagueTeamManagers, managerID) : null;
    const medal = (finish) => finish === 1 ? '🏆' : finish === 2 ? '🥈' : finish === 3 ? '🥉' : '';
</script>

<style>
    .history { margin: 1em auto 5em; max-width: 900px; }
    h2 { font-size: 1.6em; margin: 0.5em 0 0.3em; }
    .sub { color: #888; font-size: 0.85em; margin: 0 0 1em; }
    select { font-size: 1em; padding: 6px 10px; border-radius: 6px; border: 1px solid var(--eee); background: var(--fff); color: var(--g333); margin-bottom: 1em; }
    .tableWrap { overflow-x: auto; }
    table { border-collapse: collapse; margin: 0 auto; min-width: 600px; font-size: 0.9em; }
    th, td { padding: 8px 10px; text-align: center; border-bottom: 1px solid var(--eee); }
    th { font-weight: 600; white-space: nowrap; }
    td.name { text-align: left; white-space: nowrap; cursor: pointer; }
    .avatar { width: 30px; height: 30px; border-radius: 50%; vertical-align: middle; margin-right: 10px; border: 0.25px solid #777; }
    tr.playoff td { background: rgba(0, 150, 0, 0.04); }
</style>

<div class="history">
    <h2>Yahoo Years Standings</h2>
    <p class="sub">Final standings {years[years.length - 1]}–{years[0]}, from the Yahoo league archive</p>
    <select bind:value={year} aria-label="Season">
        {#each years as y}<option value={y}>{y}</option>{/each}
    </select>
    {#if season}
        <p class="sub">{season.numRosters} teams · {season.regularSeasonWeeks}-week regular season · {season.leagueSettings?.playoff_teams ?? '—'}-team playoff from week {season.playoffStart}</p>
    {/if}
    <div class="tableWrap">
        <table>
            <thead>
                <tr><th>Finish</th><th>Manager</th><th>W</th><th>L</th><th>T</th><th>FPTS</th><th>FPTS Against</th><th>Playoff Seed</th></tr>
            </thead>
            <tbody>
                {#each rows as r}
                    <tr class:playoff={r.madePlayoffs}>
                        <td>{medal(r.finish)} {r.finish}</td>
                        <td class="name" onclick={() => leagueTeamManagers && gotoManager({leagueTeamManagers, managerID: r.managerID})}>
                            {#if team(r.managerID)}<img class="avatar" alt="" src={team(r.managerID).avatar} />{team(r.managerID).name}{:else}…{/if}
                        </td>
                        <td>{r.wins}</td>
                        <td>{r.losses}</td>
                        <td>{r.ties}</td>
                        <td>{r.fpts.toFixed(2)}</td>
                        <td>{r.fptsAgainst.toFixed(2)}</td>
                        <td>{r.playoffSeed ?? '—'}</td>
                    </tr>
                {/each}
            </tbody>
        </table>
    </div>
</div>
