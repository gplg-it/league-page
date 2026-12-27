"""Team ratings, game probabilities, and a Monte Carlo season simulation with NFL tiebreakers.

Inputs are only rows of the `games` and `teams` tables (nflverse schedule/results/lines).
Rules implemented (NFL tiebreaking procedures, operations.nfl.com/the-rules/nfl-tiebreaking-procedures):
  division ties: head-to-head, division pct, common games, conference pct, strength of victory,
                 strength of schedule, then coin toss (points-based steps 7-11 are NOT simulated:
                 the model simulates winners, not scores; such ties go to a random draw).
  wild-card ties: best club per division first; head-to-head (2 clubs) or sweep (3+); conference pct;
                 common games (minimum four); strength of victory; strength of schedule; coin toss.
  playoffs: 7 per conference, division winners seeds 1-4, wild cards 5-7, seed 1 bye, reseeding after
            the wild-card round, higher seed hosts, Super Bowl at a neutral site. Playoff games already
            played keep their real result, and scheduled ones use their posted line and site.
"""
import math
import numpy as np

# Estimated from nflverse games, REG season 2017-2025 with a closing spread (see backtest report).
DEFAULT_PARAMS = {
    "sigma": 12.81,        # sd of (home margin - closing spread)
    "p_tie": 0.0034,       # share of REG games that ended tied
    "market_weight": 0.5,  # blend of market-line ratings vs results ratings (chosen by backtest)
    "half_life_weeks": None,  # recency weighting of past games (None = equal weights)
    "ridge": 2.0,          # shrinkage toward 0 for team ratings (points)
    "tau": 1.5,            # sd of per-simulation team-strength uncertainty (points)
    "use_current_lines": True,  # use the posted spread itself for games that have one
}


def norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def fit_ratings(rows, teams, target, ridge, half_life=None, max_week=None):
    """Ridge fit: target = r_home - r_away + hfa*(not neutral). rows: list of dicts."""
    idx = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    X, y, w = [], [], []
    for g in rows:
        v = g[target]
        if v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        x = np.zeros(n + 1)
        x[idx[g["home_team"]]] = 1.0
        x[idx[g["away_team"]]] = -1.0
        x[n] = 0.0 if g["location"] == "Neutral" else 1.0
        X.append(x)
        y.append(float(v))
        if half_life and max_week:
            w.append(0.5 ** ((max_week - g["week"]) / half_life))
        else:
            w.append(1.0)
    if not X:
        return {t: 0.0 for t in teams}, 0.0
    X, y, w = np.array(X), np.array(y), np.array(w)
    P = np.eye(n + 1) * ridge
    P[n, n] = 1e-6  # home-field term is not shrunk
    A = X.T @ (X * w[:, None]) + P
    b = X.T @ (w * y)
    beta = np.linalg.solve(A, b)
    return {t: beta[idx[t]] for t in teams}, float(beta[n])


def build_ratings(played, lined, teams, p):
    """played: completed games (results); lined: completed + unplayed games with a posted spread."""
    max_week = max([g["week"] for g in played] or [1])
    res, hfa_r = fit_ratings(played, teams, "result", p["ridge"], p["half_life_weeks"], max_week)
    mkt, hfa_m = fit_ratings(lined, teams, "spread_line", p["ridge"], p["half_life_weeks"], max_week)
    wm = p["market_weight"]
    blended = {t: wm * mkt[t] + (1 - wm) * res[t] for t in teams}
    hfa = wm * hfa_m + (1 - wm) * hfa_r
    return {"market": mkt, "results": res, "blended": blended, "hfa": hfa,
            "hfa_market": hfa_m, "hfa_results": hfa_r}


def game_mu(g, R, p):
    """Predicted home margin and whether the posted line was used directly.

    R["adj"], when present, holds points per (team, week) for player availability. It is added only to
    rating-based games: a posted line already reflects who is expected to play."""
    if p["use_current_lines"] and g.get("use_line") and g["spread_line"] is not None \
            and not (isinstance(g["spread_line"], float) and math.isnan(g["spread_line"])):
        return float(g["spread_line"]), True
    h = 0.0 if g["location"] == "Neutral" else R["hfa"]
    adj = R.get("adj", {})
    d = adj.get((g["home_team"], g.get("week")), 0.0) - adj.get((g["away_team"], g.get("week")), 0.0)
    return R["blended"][g["home_team"]] - R["blended"][g["away_team"]] + h + d, False


def home_win_prob(mu, p, from_line):
    s = p["sigma"] if from_line else math.sqrt(p["sigma"] ** 2 + 2 * p["tau"] ** 2)
    return (1 - p["p_tie"]) * norm_cdf(mu / s)


# ----------------------------------------------------------------------------- standings

class Season:
    def __init__(self, teams_df_rows, games):
        """teams_df_rows: list of (team, conference, division) for clubs in this season."""
        self.teams = [t for t, _, _ in teams_df_rows]
        self.idx = {t: i for i, t in enumerate(self.teams)}
        self.conf = {t: c for t, c, _ in teams_df_rows}
        self.div = {t: d for t, _, d in teams_df_rows}
        self.games = games
        self.n = len(self.teams)

    def matrices(self, outcomes):
        """outcomes: list aligned with self.games, home result 1 win / 0 loss / 0.5 tie."""
        n = self.n
        Wn = np.zeros((n, n))
        T = np.zeros((n, n))
        G = np.zeros((n, n))
        for g, o in zip(self.games, outcomes):
            h, a = self.idx[g["home_team"]], self.idx[g["away_team"]]
            G[h, a] += 1
            G[a, h] += 1
            if o == 1:
                Wn[h, a] += 1
            elif o == 0:
                Wn[a, h] += 1
            else:
                T[h, a] += 1
                T[a, h] += 1
        return Wn, T, G


class Standings:
    def __init__(self, season, Wn, T, G, rng):
        self.s, self.Wn, self.T, self.G, self.rng = season, Wn, T, G, rng
        self.W = Wn + 0.5 * T
        gp = G.sum(1)
        self.pct = np.divide(self.W.sum(1), gp, out=np.full(season.n, 0.5), where=gp > 0)
        self.div_order = {}

    def pct_vs(self, i, opp):
        if not opp:
            return None
        g = self.G[i, opp].sum()
        return None if g == 0 else self.W[i, opp].sum() / g

    def sov(self, i):
        w = self.Wn[i]
        return float((w * self.pct).sum() / w.sum()) if w.sum() > 0 else 0.0

    def sos(self, i):
        g = self.G[i]
        return float((g * self.pct).sum() / g.sum()) if g.sum() > 0 else 0.0

    def common_opps(self, group):
        sets = [set(np.nonzero(self.G[i])[0]) for i in group]
        return sorted(set.intersection(*sets) - set(group))

    # -- one tiebreak step returns the subset of `group` that is best on it (or None if n/a)
    def _best(self, group, vals):
        if any(v is None for v in vals):
            return None
        m = max(vals)
        return [i for i, v in zip(group, vals) if abs(v - m) < 1e-12]

    def break_tie(self, group, kind):
        """Return the single club that wins the tie. kind: 'division' or 'wildcard'."""
        group = list(group)
        while len(group) > 1:
            if kind == "wildcard":
                divs = {}
                for i in group:
                    divs.setdefault(self.s.div[self.s.teams[i]], []).append(i)
                if any(len(v) > 1 for v in divs.values()):
                    # step 1: keep only the highest-ranked club of each division
                    group = [min(v, key=lambda i: self.div_order[self.s.div[self.s.teams[i]]].index(i))
                             for v in divs.values()]
                    if len(group) == 1:
                        return group[0]
            new = self._step_through(group, kind)
            if len(new) == len(group):
                return group[self.rng.integers(len(group))]  # coin toss
            group = new  # restart at step 1 with the reduced group
        return group[0]

    def _step_through(self, group, kind):
        """Apply steps in order until one separates the group; return the surviving subset."""
        s = self.s
        steps = []
        if kind == "division" or len(group) == 2:
            steps.append(lambda g: [self.pct_vs(i, [j for j in g if j != i]) for i in g])
        else:
            steps.append("sweep")
        if kind == "division":
            steps.append(lambda g: [self.pct_vs(i, [s.idx[t] for t in s.teams
                                                    if s.div[t] == s.div[s.teams[i]] and s.idx[t] != i]) for i in g])
        conf_step = lambda g: [self.pct_vs(i, [s.idx[t] for t in s.teams
                                               if s.conf[t] == s.conf[s.teams[i]] and s.idx[t] != i]) for i in g]

        def common_step(g, minimum):
            c = self.common_opps(g)
            if minimum and any(self.G[i, c].sum() < minimum for i in g):
                return [None] * len(g)
            return [self.pct_vs(i, c) for i in g]

        if kind == "division":
            steps += [lambda g: common_step(g, 0), conf_step]
        else:
            steps += [conf_step, lambda g: common_step(g, 4)]
        steps += [lambda g: [self.sov(i) for i in g], lambda g: [self.sos(i) for i in g]]

        for st in steps:
            if st == "sweep":
                others = lambda i: [j for j in group if j != i]
                played_all = lambda i: all(self.G[i, j] > 0 for j in others(i))
                for i in group:
                    if played_all(i) and all(self.W[i, j] == self.G[i, j] for j in others(i)):
                        return [i]
                for i in group:
                    if played_all(i) and all(self.W[i, j] == 0 for j in others(i)):
                        return [j for j in group if j != i]
                continue
            best = self._best(group, st(group))
            if best is not None and len(best) < len(group):
                return best
        return group

    def order(self, clubs, kind):
        """Full ordering of clubs by pct, ties broken by repeatedly picking the tie winner."""
        remaining = list(clubs)
        out = []
        while remaining:
            top = max(self.pct[i] for i in remaining)
            tied = [i for i in remaining if abs(self.pct[i] - top) < 1e-12]
            w = tied[0] if len(tied) == 1 else self.break_tie(tied, kind)
            out.append(w)
            remaining.remove(w)
        return out

    def seeds(self, conference, n_seeds=7):
        s = self.s
        divs = sorted({s.div[t] for t in s.teams if s.conf[t] == conference})
        for d in divs:
            self.div_order[d] = self.order([s.idx[t] for t in s.teams if s.div[t] == d], "division")
        champs = [self.div_order[d][0] for d in divs]
        seeds = self.order(champs, "wildcard")
        rest = [s.idx[t] for t in s.teams if s.conf[t] == conference and s.idx[t] not in champs]
        seeds += self.order(rest, "wildcard")[:n_seeds - 4]
        return seeds  # list of team indices, seed 1..7


# ----------------------------------------------------------------------------- simulation

def seeds_matching_schedule(st, conference, n_seeds, wild_card, idx):
    """Seeds that agree with the scheduled wild-card games. The model tosses a coin for ties that reach the
    points-based steps, so the toss is repeated until it gives the pairings the league announced."""
    games = {(idx[g["home_team"]], idx[g["away_team"]]) for g in wild_card
             if st.s.conf[g["home_team"]] == conference}
    if not games:
        return st.seeds(conference, n_seeds)
    for _ in range(200):
        sd = st.seeds(conference, n_seeds)
        if games <= {(sd[1], sd[6]), (sd[2], sd[5]), (sd[3], sd[4])}:
            return sd
    raise ValueError(f"{conference} seeds do not reproduce the scheduled wild-card games")


def simulate(season, played_outcomes, future, R, p, n_sims=10000, seed=7, n_seeds=7, post=()):
    """season.games = played games + future games (same order as played_outcomes + future).
    future: list of dicts with home_team, away_team, location, spread_line, use_line.
    post: this season's playoff games so far, played or scheduled, with the same keys plus result and game_type."""
    if n_seeds == 7:
        bracket = {frozenset((season.idx[g["home_team"]], season.idx[g["away_team"]])): g for g in post}
    else:
        bracket = {}
    n_post_played = sum(g["result"] is not None for g in bracket.values())
    if n_post_played and future:
        raise ValueError("playoff results are present but regular-season games are still unplayed")
    wild_card = [g for g in bracket.values() if g["game_type"] == "WC"] if not future else []
    rng = np.random.default_rng(seed)
    teams = season.teams
    n = len(teams)
    out = {k: np.zeros(n) for k in ["playoffs", "division", "top_seed", "div_round",
                                    "conf_game", "super_bowl", "champion", "wins"]}
    mus = [game_mu(g, R, p) for g in future]
    rating = np.array([R["blended"][t] for t in teams])
    hfa = R["hfa"]
    adj = R.get("adj", {})
    last_week = max(g["week"] for g in season.games)
    # strength in each playoff round: wild card, divisional, conference championship, Super Bowl
    by_round = [rating + np.array([adj.get((t, last_week + k), 0.0) for t in teams]) for k in (1, 2, 3, 4)]
    for _ in range(n_sims):
        shock = rng.normal(0, p["tau"], n) if p["tau"] > 0 else np.zeros(n)
        outs = list(played_outcomes)
        for g, (mu, from_line) in zip(future, mus):
            if not from_line:
                mu = mu + shock[season.idx[g["home_team"]]] - shock[season.idx[g["away_team"]]]
            if rng.random() < p["p_tie"]:
                outs.append(0.5)
            else:
                outs.append(1 if rng.normal(mu, p["sigma"]) > 0 else 0)
        Wn, T, G = season.matrices(outs)
        st = Standings(season, Wn, T, G, rng)
        out["wins"] += st.W.sum(1)
        conf_champs, real = [], 0

        def play(hi, lo, rnd):
            nonlocal real
            g = bracket.get(frozenset((hi, lo)))
            if g is not None:
                h, v = season.idx[g["home_team"]], season.idx[g["away_team"]]
                if g["result"] is not None:
                    real += 1
                    return h if g["result"] > 0 else v
                mu, from_line = game_mu(g, R, p)
                if not from_line:
                    mu += shock[h] - shock[v]
                return h if rng.normal(mu, p["sigma"]) > 0 else v
            strength = by_round[rnd] + shock
            mu = strength[hi] - strength[lo] + (hfa if rnd < 3 else 0.0)
            return hi if rng.normal(mu, p["sigma"]) > 0 else lo

        for conf in ("AFC", "NFC"):
            sd = seeds_matching_schedule(st, conf, n_seeds, wild_card, season.idx)
            for k, i in enumerate(sd):
                out["playoffs"][i] += 1
                if k < 4:
                    out["division"][i] += 1
            out["top_seed"][sd[0]] += 1
            if n_seeds != 7:
                continue  # qualification only (historical 6-team format used by the backtest)

            seed_of = {i: k for k, i in enumerate(sd)}
            alive = [sd[0]] + [play(sd[1], sd[6], 0), play(sd[2], sd[5], 0), play(sd[3], sd[4], 0)]
            for i in alive:
                out["div_round"][i] += 1
            alive.sort(key=lambda i: seed_of[i])
            semi = [play(alive[0], alive[3], 1), play(alive[1], alive[2], 1)]
            for i in semi:
                out["conf_game"][i] += 1
            semi.sort(key=lambda i: seed_of[i])
            champ = play(semi[0], semi[1], 2)
            out["super_bowl"][champ] += 1
            conf_champs.append(champ)
        if n_seeds != 7:
            continue
        out["champion"][play(*conf_champs, 3)] += 1
        if real != n_post_played:
            raise ValueError(f"only {real} of {n_post_played} played playoff games fit the simulated bracket")
    return {k: v / n_sims for k, v in out.items()}
