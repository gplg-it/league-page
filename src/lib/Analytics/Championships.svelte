<script>
    // Championships and playoffs across both eras (Yahoo 2012-2023, Sleeper 2024-).
    // Podiums come from getAwards (Yahoo archive season records + Sleeper brackets);
    // playoff W-L comes from the playoff records built by getLeagueRecords (both eras).
    import LinearProgress from '@smui/linear-progress';
    import { getAwards, getLeagueRecords, waitForAll } from '$lib/utils/helper';
    import { getTeamFromManagerID } from '$lib/utils/helperFunctions/universalFunctions';

    let {leagueTeamManagers, excluded = []} = $props();

    let loading = $state(true);
    let error = $state(null);
    let podiums = $state([]);
    let playoffRecords = $state({});

    $effect(() => {
        waitForAll(getAwards(), getLeagueRecords())
            .then(([awards, records]) => {
                podiums = awards || [];
                playoffRecords = records?.playoffData?.leagueManagerRecords || {};
                loading = false;
            })
            .catch((err) => { console.error(err); error = err?.message || 'Could not load'; loading = false; });
    });

    const managerAt = (year, rosterID) => {
        if(rosterID == null) return null;
        const entry = leagueTeamManagers?.teamManagersMap?.[year]?.[rosterID];
        return entry?.managers?.[0] ?? null;
    };

    const nameOf = (managerID) => getTeamFromManagerID(leagueTeamManagers, managerID)?.name || 'Unknown';
    const avatarOf = (managerID) => getTeamFromManagerID(leagueTeamManagers, managerID)?.avatar;

    // Season-by-season podium, newest first
    let seasons = $derived(
        [...podiums]
            .map(p => ({
                year: p.year,
                platform: p.platform === 'yahoo' ? 'Yahoo' : 'Sleeper',
                champion: managerAt(p.year, p.champion),
                second: managerAt(p.year, p.second),
                third: managerAt(p.year, p.third),
            }))
            .sort((a, b) => b.year - a.year)
    );

    // Career table: titles, finals, podiums, playoff appearances and playoff W-L
    let careers = $derived.by(() => {
        const rows = {};
        const row = (id) => (rows[id] = rows[id] || {
            managerID: id, titles: 0, runnerUps: 0, thirds: 0, titleYears: [],
            appearances: 0, wins: 0, losses: 0, ties: 0, byes: 0,
        });
        for(const s of seasons) {
            if(s.champion) { row(s.champion).titles++; row(s.champion).titleYears.push(s.year); }
            if(s.second) row(s.second).runnerUps++;
            if(s.third) row(s.third).thirds++;
        }
        for(const id in playoffRecords) {
            const r = playoffRecords[id];
            const c = row(id);
            c.appearances = r.playoffAppearances || 0;
            c.wins = r.wins || 0;
            c.losses = r.losses || 0;
            c.ties = r.ties || 0;
            c.byes = r.byes || 0;
        }
        return Object.values(rows)
            .filter(r => excluded.indexOf(r.managerID) === -1)
            .map(r => {
                const games = r.wins + r.losses + r.ties;
                return {
                    ...r,
                    finals: r.titles + r.runnerUps,
                    podiumCount: r.titles + r.runnerUps + r.thirds,
                    winPct: games ? ((r.wins + r.ties / 2) / games) * 100 : null,
                };
            })
            .sort((a, b) => b.titles - a.titles || b.finals - a.finals || b.podiumCount - a.podiumCount || b.appearances - a.appearances || (b.winPct ?? -1) - (a.winPct ?? -1));
    });

    let firstYear = $derived(seasons.length ? seasons[seasons.length - 1].year : null);
    let lastYear = $derived(seasons.length ? seasons[0].year : null);
</script>

<style>
    .statsSection { margin: 2em auto; max-width: 1200px; }
    h2 { font-size: 1.5em; margin: 1.5em 0 0.5em; text-align: center; }
    .description { text-align: center; font-size: 0.85em; color: #888; margin: 0 0 1.5em; font-style: italic; }
    .tableWrap { overflow-x: auto; margin: 0 auto 2em; }
    table { border-collapse: collapse; margin: 0 auto; min-width: 640px; font-size: 0.85em; }
    th, td { padding: 8px 10px; text-align: center; border-bottom: 1px solid var(--eee); }
    th { font-weight: 600; color: var(--g555, #666); white-space: nowrap; }
    td.name { text-align: left; white-space: nowrap; }
    .avatar { width: 26px; height: 26px; border-radius: 50%; vertical-align: middle; margin-right: 8px; border: 0.25px solid #777; }
    .years { font-size: 0.85em; color: #888; }
    .era { font-size: 0.75em; padding: 2px 8px; border-radius: 10px; background: var(--f3f3f3, #f3f3f3); color: #888; }
    .gold { font-weight: 700; }
    .loading { display: block; width: 85%; max-width: 500px; margin: 80px auto; text-align: center; }
</style>

<div class="statsSection">
    {#if loading}
        <div class="loading">
            <p>Loading championship history...</p>
            <LinearProgress indeterminate />
        </div>
    {:else if error}
        <p class="description">Championship history could not be loaded: {error}</p>
    {:else}
        <h2>Championship Ledger</h2>
        <p class="description">Every title, final and playoff game, {firstYear}–{lastYear}, Yahoo and Sleeper eras combined</p>

        <div class="tableWrap">
            <table>
                <thead>
                    <tr>
                        <th>Manager</th>
                        <th>Titles</th>
                        <th>Finals</th>
                        <th>Runner-up</th>
                        <th>3rd</th>
                        <th>Playoff Apps</th>
                        <th>Byes</th>
                        <th>Playoff W-L-T</th>
                        <th>Playoff Win %</th>
                    </tr>
                </thead>
                <tbody>
                    {#each careers as c}
                        <tr>
                            <td class="name">
                                <img class="avatar" alt="" src={avatarOf(c.managerID)} />{nameOf(c.managerID)}
                                {#if c.titleYears.length}<div class="years">🏆 {[...c.titleYears].sort().join(', ')}</div>{/if}
                            </td>
                            <td class="gold">{c.titles}</td>
                            <td>{c.finals}</td>
                            <td>{c.runnerUps}</td>
                            <td>{c.thirds}</td>
                            <td>{c.appearances}</td>
                            <td>{c.byes}</td>
                            <td>{c.wins}-{c.losses}-{c.ties}</td>
                            <td>{c.winPct == null ? '—' : c.winPct.toFixed(1) + '%'}</td>
                        </tr>
                    {/each}
                </tbody>
            </table>
        </div>

        <h2>Season by Season</h2>
        <p class="description">Champion, runner-up and third place for every season on record</p>
        <div class="tableWrap">
            <table>
                <thead>
                    <tr><th>Season</th><th>Platform</th><th>🏆 Champion</th><th>🥈 Runner-up</th><th>🥉 Third</th></tr>
                </thead>
                <tbody>
                    {#each seasons as s}
                        <tr>
                            <td class="gold">{s.year}</td>
                            <td><span class="era">{s.platform}</span></td>
                            <td class="name">{#if s.champion}<img class="avatar" alt="" src={avatarOf(s.champion)} />{nameOf(s.champion)}{:else}not yet verified{/if}</td>
                            <td class="name">{#if s.second}<img class="avatar" alt="" src={avatarOf(s.second)} />{nameOf(s.second)}{:else}not yet verified{/if}</td>
                            <td class="name">{#if s.third}<img class="avatar" alt="" src={avatarOf(s.third)} />{nameOf(s.third)}{:else}not yet verified{/if}</td>
                        </tr>
                    {/each}
                </tbody>
            </table>
        </div>
    {/if}
</div>
