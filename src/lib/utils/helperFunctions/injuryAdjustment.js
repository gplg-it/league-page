/*
 * Injury-report adjustment to Sleeper projections (input B of /mnt/project-files/playoff-odds/
 * 05-nfl-inputs-backtest.md). The commissioner chose to add it on 2026-12-04.
 *
 * Model: for each position, the gap between a player's actual points and Sleeper's projection was
 * regressed on the official injury-report flags (2024 and 2025 seasons together, rostered player-weeks
 * with a positive projection). Only the flags' part, (flag - mean) x beta, is added to the projection,
 * floored at 0. A flag seen fewer than 10 times for a position is left out and the position refitted.
 * Refit with scripts/nfl-inputs/fit_live_injury.py.
 */
export const INJURY_COEFFICIENTS = {
	QB: { q: { mean: 0.020661, beta: -0.6169 } },
	RB: { q: { mean: 0.046234, beta: 0.0564 } },
	WR: { q: { mean: 0.05853, beta: -1.5836 }, dnp: { mean: 0.017844, beta: -1.4341 } },
	TE: { q: { mean: 0.036717, beta: -0.3909 }, dnp: { mean: 0.021598, beta: -0.3031 } },
};

/** flags: { q, d, out, dnp } (booleans) or undefined when the player is not on the report. */
export const injuryAdjustment = (pos, flags) => {
	const coef = INJURY_COEFFICIENTS[pos];
	if (!coef) return 0;
	let a = 0;
	for (const [f, { mean, beta }] of Object.entries(coef)) a += ((flags?.[f] ? 1 : 0) - mean) * beta;
	return a;
};

/**
 * Returns a copy of a player's weekly projections with the adjustment applied for every week that has
 * an injury report. Weeks without a report (the report is not out yet) are left unchanged.
 * report: response of /api/injury_report; gsis: the player's NFL gsis_id.
 */
export const adjustWeeklyProjections = (wi, pos, gsis, report) => {
	if (!wi || !report?.weeks || !INJURY_COEFFICIENTS[pos]) return wi;
	const out = { ...wi };
	for (const w of Object.keys(report.weeks)) {
		const base = wi[w];
		const p = Number(base?.p);
		if (!base || !(p > 0)) continue;
		const flags = gsis ? report.weeks[w][gsis] : undefined;
		out[w] = { ...base, p: Math.max(0, p + injuryAdjustment(pos, flags)) };
	}
	return out;
};
