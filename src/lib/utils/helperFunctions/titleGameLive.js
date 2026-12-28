/*
 * Fetches and polls the Title Game data. One shared store, so the homepage board and the
 * championship page never poll twice. Polling runs only while something is subscribed and the
 * tab is visible.
 */
import { readable } from 'svelte/store';
import { browser } from '$app/environment';
import { leagueID } from '$lib/utils/leagueInfo';
import { fetchJSON } from './computePlayers';
import { loadPlayers } from './players';
import { getLeagueTeamManagers } from './leagueTeamManagers';
import { currentRound, buildTitleGame, scoringEvents } from './titleGame';

const API = 'https://api.sleeper.app';
const LIVE_MS = 30 * 1000;
const IDLE_MS = 5 * 60 * 1000;
const FEED_LENGTH = 30;

let playersPromise = null;
const getPlayers = () => {
	playersPromise ??= loadPlayers(null)
		.then((r) => (r.stale ? loadPlayers(null, true) : r))
		.then((r) => r.players)
		.catch((e) => { playersPromise = null; throw e; });
	return playersPromise;
};

const load = async () => {
	const [league, bracket, teamManagers] = await Promise.all([
		fetchJSON(`${API}/v1/league/${leagueID}`),
		fetchJSON(`${API}/v1/league/${leagueID}/winners_bracket`),
		getLeagueTeamManagers(),
	]);
	// Two-week rounds would need two weeks of scores per game; this league plays one week per round.
	if (Number(league.settings?.playoff_round_type || 0) !== 0) return { state: 'unsupported' };
	const round = currentRound(bracket, league.settings?.playoff_week_start);
	if (!round) return { state: 'waiting' };
	const [matchups, stats, scores, players] = await Promise.all([
		fetchJSON(`${API}/v1/league/${leagueID}/matchups/${round.week}`),
		fetchJSON(`${API}/v1/stats/nfl/regular/${league.season}/${round.week}`),
		fetchJSON(`${API}/scores/nfl/regular/${league.season}/${round.week}`),
		getPlayers(),
	]);
	return { state: 'ready', teamManagers, bracket, view: buildTitleGame({ round, league, matchups, stats, scores, players }) };
};

/** { state: 'loading' | 'ready' | 'waiting' | 'unsupported' | 'error', view, bracket, teamManagers, feed, latest, updatedAt, stale } */
export const titleGame = readable({ state: 'loading' }, (set) => {
	if (!browser) return;
	let timer = null;
	let stopped = false;
	let busy = false;
	let last = null;
	let feed = [];
	let memory = new Map();
	let memoryWeek = null;
	let eventID = 0;

	const delay = () => {
		const games = last?.view?.games ?? [];
		const soon = games.some((g) => g.kickoff && g.kickoff - Date.now() < 10 * 60 * 1000);
		return soon || last?.stale || games.some((g) => g.status === 'live') ? LIVE_MS : IDLE_MS;
	};

	const tick = async () => {
		clearTimeout(timer);
		if (busy || stopped) return;
		busy = true;
		try {
			const next = await load();
			let latest = null;
			if (next.view) {
				if (memoryWeek !== next.view.week) { memory = new Map(); feed = []; memoryWeek = next.view.week; }
				const at = Date.now();
				const events = next.view.games.flatMap((g) => scoringEvents([g.a, g.b], memory).map((e) => ({ ...e, gameKey: g.key })));
				// Stats that arrived after their points complete the play already in the feed.
				const amended = new Map(events.filter((e) => e.amends).map((e) => [e.amends, e]));
				feed = feed.map((e) => (amended.has(e.play) ? { ...amended.get(e.play), at: e.at, id: e.id } : e));
				const fresh = events.filter((e) => !e.amends).map((e) => ({ ...e, at, id: ++eventID }));
				if (fresh.length) { feed = [...fresh, ...feed].slice(0, FEED_LENGTH); latest = fresh; }
			}
			last = { ...next, feed, latest, updatedAt: Date.now(), stale: false };
		} catch (e) {
			console.error(e);
			// Keep showing the last good scores, marked as stale.
			last = last?.view ? { ...last, latest: null, stale: true } : { state: 'error', stale: true };
		}
		busy = false;
		if (stopped) return;
		set(last);
		if (!document.hidden) timer = setTimeout(tick, delay());
	};

	const onVisibility = () => { if (document.hidden) clearTimeout(timer); else tick(); };
	document.addEventListener('visibilitychange', onVisibility);
	tick();
	return () => {
		stopped = true;
		clearTimeout(timer);
		document.removeEventListener('visibilitychange', onVisibility);
	};
});
