<script>
	// History between the two managers, 2012 to the present: titles, finals and every meeting.
	import { getAwards, getRivalryMatchups } from '$lib/utils/helper';
	import { teamInfo } from './teams';

	let { game, teamManagers } = $props();

	const managerOf = (rosterID, year = teamManagers.currentSeason) => teamManagers.teamManagersMap?.[year]?.[rosterID]?.managers?.[0] ?? null;

	const load = async (rosterA, rosterB) => {
		const ids = [rosterA, rosterB].map((r) => managerOf(r));
		if (ids.some((id) => !id)) throw new Error('No manager on record for one of the teams');
		const [podiums, rivalry] = await Promise.all([getAwards(), getRivalryMatchups(...ids)]);
		const count = (id, place) => podiums.filter((p) => p[place] != null && managerOf(p[place], p.year) === id);
		return {
			sides: ids.map((id) => ({
				titles: count(id, 'champion').map((p) => p.year).sort(),
				finals: count(id, 'champion').length + count(id, 'second').length,
				thirds: count(id, 'third').length,
			})),
			regular: rivalry, post: rivalry.postseason,
		};
	};
	let history = $derived(load(game.a.rosterID, game.b.rosterID));
	let names = $derived([game.a, game.b].map((s) => teamInfo(teamManagers, s.rosterID).name));
	const record = (t, me, them) => `${t.wins[me]}-${t.wins[them]}${t.ties ? `-${t.ties}` : ''}`;
</script>

<section>
	<h3>Tale of the tape since 2012</h3>
	{#await history}
		<p>Loading league history</p>
	{:then h}
		<table>
			<thead><tr><th scope="col">{names[0]}</th><td></td><th scope="col">{names[1]}</th></tr></thead>
			<tbody>
				<tr><td>{h.sides[0].titles.length}</td><th scope="row">Titles</th><td>{h.sides[1].titles.length}</td></tr>
				<tr><td>{h.sides[0].finals}</td><th scope="row">Finals played</th><td>{h.sides[1].finals}</td></tr>
				<tr><td>{h.sides[0].thirds}</td><th scope="row">Third-place finishes</th><td>{h.sides[1].thirds}</td></tr>
				<tr><td>{record(h.regular, 'one', 'two')}</td><th scope="row">Regular season, head to head</th><td>{record(h.regular, 'two', 'one')}</td></tr>
				<tr><td>{record(h.post, 'one', 'two')}</td><th scope="row">Postseason, head to head</th><td>{record(h.post, 'two', 'one')}</td></tr>
			</tbody>
		</table>
		<p>Completed Yahoo and Sleeper seasons, plus this year's regular season.</p>
	{:catch}
		<p>League history did not load. Refresh the page to try again.</p>
	{/await}
</section>

<style>
	h3 { margin: 0 0 8px; font: 700 1.45rem / 1.05 'Saira Extra Condensed', 'Roboto', sans-serif; }
	table { width: 100%; border-collapse: collapse; table-layout: fixed; }
	td, th { padding: 7px 2px; border-bottom: 1px solid #263a6b; text-align: left; vertical-align: middle; }
	td:last-child, thead th:last-child { text-align: right; }
	thead th { font-size: 0.88rem; overflow-wrap: anywhere; }
	tbody th { text-align: center; font-weight: 400; font-size: 0.84rem; color: #bccaeb; width: 46%; }
	tbody td { font: 700 1.35rem 'Saira Extra Condensed', 'Roboto', sans-serif; font-variant-numeric: tabular-nums; color: #ffb52e; }
	p { font-size: 0.84rem; line-height: 1.4; color: #a9b9de; margin: 8px 0 0; }
</style>
