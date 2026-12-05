import { json, error } from '@sveltejs/kit';

// Official NFL injury reports, from nflverse (https://github.com/nflverse/nflverse-data/releases/tag/injuries),
// the same file the 2024-2025 backtest used. GitHub release downloads cannot be read from the browser
// (no CORS header), so the worker reads them and returns only what the odds need: for each regular-season
// week, the players flagged Questionable, Doubtful, Out or "did not participate in practice", keyed by gsis_id.
// Sleeper does not carry gsis_id for every player, so the dynastyprocess ID table (also used by the
// backtest) supplies sleeper_id -> gsis_id for the flagged players only.
const CACHE_SECONDS = 3600;
const NFLVERSE = (season) => `https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_${season}.csv`;
const ID_TABLE = 'https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv';

// Minimal CSV line splitter (handles quoted fields with commas).
const splitLine = (line) => {
	if (!line.includes('"')) return line.split(',');
	const out = []; let cur = ''; let q = false;
	for (let i = 0; i < line.length; i++) {
		const c = line[i];
		if (c === '"') { if (q && line[i + 1] === '"') { cur += '"'; i++; } else q = !q; }
		else if (c === ',' && !q) { out.push(cur); cur = ''; }
		else cur += c;
	}
	out.push(cur);
	return out;
};

export async function GET({ url, fetch }) {
	const season = url.searchParams.get('season');
	if (!/^\d{4}$/.test(season || '')) throw error(400, 'season must be a four-digit year');

	let text;
	try {
		const res = await fetch(NFLVERSE(season));
		if (!res.ok) throw new Error(`nflverse ${res.status}`);
		text = await res.text();
	} catch (e) {
		console.error(e);
		throw error(502, 'Injury report unavailable');
	}

	const lines = text.split('\n');
	const head = splitLine(lines[0].trim());
	const cols = ['game_type', 'week', 'gsis_id', 'report_status', 'practice_status'].map((k) => head.indexOf(k));
	if (cols.some((i) => i < 0)) throw error(502, 'Injury report format changed');
	const [iType, iWeek, iGsis, iReport, iPractice] = cols;

	const weeks = {};
	for (let n = 1; n < lines.length; n++) {
		const line = lines[n].trim();
		if (!line) continue;
		const r = splitLine(line);
		if (r[iType] !== 'REG' || !r[iGsis]) continue;
		// Same rule as the backtest: the last row for a player-week wins.
		(weeks[r[iWeek]] ||= {})[r[iGsis]] = {
			q: r[iReport] === 'Questionable',
			d: r[iReport] === 'Doubtful',
			out: r[iReport] === 'Out',
			dnp: r[iPractice] === 'Did Not Participate In Practice',
		};
	}
	// Keep only flagged players; a listed player with no flag is treated the same as an unlisted one.
	const flagged = new Set();
	for (const w of Object.keys(weeks)) {
		for (const [g, f] of Object.entries(weeks[w])) {
			if (f.q || f.d || f.out || f.dnp) flagged.add(g);
			else delete weeks[w][g];
		}
	}

	// sleeper_id -> gsis_id for flagged players only. If the table is unreachable, players whose Sleeper
	// record lacks gsis_id get no adjustment, and the response says so (idTable: false).
	const sleeperToGsis = {};
	let idTable = true;
	try {
		const res = await fetch(ID_TABLE);
		if (!res.ok) throw new Error(`id table ${res.status}`);
		const L = (await res.text()).split('\n');
		const h = splitLine(L[0].trim());
		const ig = h.indexOf('gsis_id'), is = h.indexOf('sleeper_id');
		for (let n = 1; n < L.length; n++) {
			const r = splitLine(L[n].trim());
			const g = r[ig], s = r[is];
			if (g && s && s !== 'NA' && flagged.has(g)) sleeperToGsis[s] = g;
		}
	} catch (e) {
		console.error(e);
		idTable = false;
	}

	return json({ season: Number(season), weeks, sleeperToGsis, idTable }, {
		headers: { 'Cache-Control': `public, max-age=${CACHE_SECONDS}` },
	});
}
