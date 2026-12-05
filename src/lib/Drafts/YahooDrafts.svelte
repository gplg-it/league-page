<script>
    // Draft boards for the Yahoo years (2012-2023), read from the archive's public JSON
    // (/yahoo-archive/v1/final_draft_picks.json). Picks were captured from Yahoo's draft-results
    // pages and have not yet been confirmed by the Yahoo API run.
    import LinearProgress from '@smui/linear-progress';
    import { yahooArchive, yahooHistoricalSeasons } from '$lib/utils/helperFunctions/yahooHistoricalData';
    import { getTeamFromManagerID } from '$lib/utils/helperFunctions/universalFunctions';

    let { leagueTeamManagersData } = $props();

    const years = yahooHistoricalSeasons.map(s => s.year).sort((a, b) => b - a);
    let year = $state(years[0]);
    let picks = $state(null);
    let error = $state(null);
    let leagueTeamManagers = $state(null);

    $effect(() => {
        Promise.resolve(leagueTeamManagersData).then(d => leagueTeamManagers = d).catch(console.error);
        fetch('/yahoo-archive/v1/final_draft_picks.json')
            .then(r => { if(!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
            .then(d => {
                const c = Object.fromEntries(d.columns.map((name, i) => [name, i]));
                picks = d.rows.map(r => ({
                    year: r[c.season], round: r[c.round], pick: r[c.pick_in_round], overall: r[c.overall_pick],
                    managerID: yahooArchive.managers[r[c.manager_key]]?.siteId ?? null,
                    player: r[c.player_name], cost: r[c.cost],
                }));
            })
            .catch(e => error = e.message);
    });

    let seasonPicks = $derived((picks || []).filter(p => p.year == year));
    // Columns: managers in round-one order; rows: rounds. Works for snake and straight drafts.
    let order = $derived(seasonPicks.filter(p => p.round === 1).sort((a, b) => a.pick - b.pick).map(p => p.managerID));
    let rounds = $derived([...new Set(seasonPicks.map(p => p.round))].sort((a, b) => a - b));
    let cell = $derived.by(() => {
        const m = {};
        for(const p of seasonPicks) m[`${p.round}-${p.managerID}`] = p;
        return m;
    });

    const team = (managerID) => leagueTeamManagers ? getTeamFromManagerID(leagueTeamManagers, managerID) : null;
</script>

<style>
    .history { margin: 2em auto 5em; text-align: center; }
    h4 { margin: 0.5em 0 0.2em; }
    .sub { color: #888; font-size: 0.8em; margin: 0 0 1em; }
    select { font-size: 1em; padding: 6px 10px; border-radius: 6px; border: 1px solid var(--eee); background: var(--fff); color: var(--g333); margin-bottom: 1em; }
    .board { overflow-x: auto; max-width: 100%; }
    table { border-collapse: collapse; margin: 0 auto; font-size: 0.75em; }
    th, td { border: 1px solid var(--eee); padding: 6px; min-width: 92px; max-width: 120px; vertical-align: top; }
    th { font-weight: 600; }
    th .avatar { width: 28px; height: 28px; border-radius: 50%; display: block; margin: 0 auto 4px; border: 0.25px solid #777; }
    td.round { min-width: 30px; font-weight: 600; color: #888; }
    .overall { color: #999; font-size: 0.85em; }
    .loading { display: block; width: 85%; max-width: 500px; margin: 40px auto; }
</style>

<div class="history">
    <hr />
    <h4>Yahoo Years Drafts</h4>
    <p class="sub">Draft results {years[years.length - 1]}–{years[0]}, captured from Yahoo's draft pages (not yet confirmed by the Yahoo API)</p>
    <select bind:value={year} aria-label="Season">
        {#each years as y}<option value={y}>{y} Draft</option>{/each}
    </select>

    {#if error}
        <p class="sub">The Yahoo draft archive could not be loaded: {error}</p>
    {:else if !picks}
        <div class="loading"><LinearProgress indeterminate /></div>
    {:else if seasonPicks.length === 0}
        <p class="sub">No draft picks were captured for {year}.</p>
    {:else}
        <div class="board">
            <table>
                <thead>
                    <tr>
                        <th></th>
                        {#each order as mID}
                            <th>{#if team(mID)}<img class="avatar" alt="" src={team(mID).avatar} />{team(mID).name}{/if}</th>
                        {/each}
                    </tr>
                </thead>
                <tbody>
                    {#each rounds as r}
                        <tr>
                            <td class="round">{r}</td>
                            {#each order as mID}
                                {@const p = cell[`${r}-${mID}`]}
                                <td>
                                    {#if p}
                                        <div>{p.player}</div>
                                        <div class="overall">#{p.overall}{p.cost != null ? ` · $${p.cost}` : ''}</div>
                                    {:else}—{/if}
                                </td>
                            {/each}
                        </tr>
                    {/each}
                </tbody>
            </table>
        </div>
    {/if}
</div>
