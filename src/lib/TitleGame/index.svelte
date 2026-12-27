<script>
	import { titleGame } from '$lib/utils/helperFunctions/titleGameLive';
	import Stadium from './Stadium.svelte';
	import SideField from './SideField.svelte';
	import LineupDuel from './LineupDuel.svelte';
	import TaleOfTheTape from './TaleOfTheTape.svelte';
	import { KIND_TITLES, teamInfo } from './teams';

	let picked = $state(null);
	let view = $derived($titleGame.view);
	// Open on the title game, or on whichever semifinal is being played. Then stay put.
	$effect(() => {
		if (view && !view.games.some((g) => g.key === picked)) {
			picked = (view.stage === 'final' ? null : view.games.find((g) => g.status === 'live')?.key) ?? view.games[0].key;
		}
	});
	let main = $derived(view?.games.find((g) => g.key === picked) ?? view?.games[0]);
	let others = $derived(view?.games.filter((g) => g !== main) ?? []);

	let heading = $derived(!main ? '' : main.kind === 'title' ? `${view.season} Championship` : KIND_TITLES[main.kind]);
	let lead = $derived(!main ? '' : {
		title: `Week ${view.week}, for the ${view.season} title.`,
		third: `Week ${view.week}, for third place.`,
		semi: `Week ${view.week}. The winner plays for the championship in week ${view.week + 1}; the loser plays for third.`,
		early: `Week ${view.week}. The winner moves on to the semifinals.`,
	}[main.kind]);

	const time = (ms) => new Date(ms).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
	const teamName = (id) => teamInfo($titleGame.teamManagers, id).name;
	let feed = $derived(($titleGame.feed ?? []).filter((e) => e.gameKey === main?.key));

	const show = (key) => {
		picked = key;
		window.scrollTo({ top: 0, behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
	};
</script>

<svelte:head>
	<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Saira+Extra+Condensed:wght@700;800&display=swap" />
</svelte:head>

<div class="page">
	{#if view}
		{#key main.key}
			<Stadium game={main} teamManagers={$titleGame.teamManagers} latest={$titleGame.latest} {heading} {lead} />
		{/key}
		<p class="updated" class:stale={$titleGame.stale}>
			{#if $titleGame.stale}Sleeper is not responding. These scores are from {time($titleGame.updatedAt)}; trying again every 30 seconds.
			{:else}Scores from Sleeper, updated {time($titleGame.updatedAt)}.{/if}
		</p>
		<div class="below">
			<LineupDuel game={main} teamManagers={$titleGame.teamManagers} />
			<aside>
				{#each others as g (g.key)}
					<SideField game={g} teamManagers={$titleGame.teamManagers} title={g.kind === 'semi' ? 'Other semifinal' : KIND_TITLES[g.kind]} onselect={() => show(g.key)} />
				{/each}
				<section class="feed">
					<h3>Scoring plays</h3>
					{#if feed.length}
						<ul>
							{#each feed as e (e.id)}
								<li class:td={e.touchdown}>
									<strong>{e.delta > 0 ? '+' : ''}{e.delta.toFixed(2)}</strong>
									<span>{e.player.first} {e.player.last}{e.detail ? `: ${e.detail}` : ''}<small>{teamName(e.rosterID)}, {time(e.at)}</small></span>
								</li>
							{/each}
						</ul>
					{:else}
						<p>{main.status === 'live' ? 'Points scored while this page is open appear here.' : 'Leave this page open during games to see points come in.'}</p>
					{/if}
				</section>
				<TaleOfTheTape game={main} teamManagers={$titleGame.teamManagers} />
			</aside>
		</div>
	{:else}
		<div class="empty">
			{#if $titleGame.state === 'loading'}<h1>Turning on the lights</h1><p>Loading scores from Sleeper.</p>
			{:else if $titleGame.state === 'waiting'}<h1>The bracket isn't set yet</h1><p>This page lights up when the playoffs start. Until then, see <a href="/standings">who's in position</a>.</p>
			{:else if $titleGame.state === 'unsupported'}<h1>Two-week rounds aren't supported</h1><p>See the scores on the <a href="/matchups">matchups page</a>.</p>
			{:else}<h1>Scores didn't load</h1><p>Sleeper is not responding. This page tries again every 30 seconds.</p>{/if}
		</div>
	{/if}
</div>

<style>
	.page { position: relative; z-index: 1; min-height: 70vh; color: #f3f7ff; background: #0a1534; font-family: 'Roboto', sans-serif; }
	.updated { margin: 0; padding: 10px 16px; text-align: center; font-size: 0.86rem; color: #a9b9de; background: #071026; }
	.updated.stale { color: #0a1430; background: #ffb52e; }
	.below { display: grid; grid-template-columns: minmax(0, 1fr) 350px; gap: 44px; max-width: 1180px; margin: 0 auto; padding: 32px clamp(12px, 3vw, 32px) 56px; }
	aside { display: flex; flex-direction: column; gap: 32px; min-width: 0; }
	h3 { margin: 0 0 8px; font: 700 1.45rem / 1.05 'Saira Extra Condensed', 'Roboto', sans-serif; }
	.feed p { margin: 0; font-size: 0.92rem; line-height: 1.45; color: #bccaeb; }
	.feed ul { list-style: none; margin: 0; padding: 0; max-height: 380px; overflow-y: auto; }
	.feed li { display: grid; grid-template-columns: 62px minmax(0, 1fr); gap: 8px; padding: 9px 0; border-bottom: 1px solid #263a6b; font-size: 0.92rem; line-height: 1.35; }
	.feed strong { font: 700 1.3rem / 1.1 'Saira Extra Condensed', 'Roboto', sans-serif; color: #dbe5fb; }
	.feed .td strong { color: #ffb52e; }
	.feed small { display: block; color: #a9b9de; font-size: 0.82rem; }
	.empty { display: grid; place-content: center; min-height: 60vh; padding: 24px; text-align: center; }
	.empty h1 { margin: 0; font: 800 clamp(2rem, 6vw, 3.6rem) / 1 'Saira Extra Condensed', 'Roboto', sans-serif; }
	.empty a { color: #ffb52e; }
	@media (max-width: 960px) { .below { grid-template-columns: minmax(0, 1fr); } }
</style>
