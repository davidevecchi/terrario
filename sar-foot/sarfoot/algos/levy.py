"""Biased Levy foraging: animal search when the food is sparse (Viswanathan et al. 1999).

Each team jumps to a hub with probability ~ prize x time^-mu: mostly short hops into rich ground,
sometimes a long relocation (mu = 2 is the optimum for sparse, revisitable targets). No plan and no
optimiser: a rule a field team can follow with a phone."""


def levy(p, rng, evals=None, mu=2.0):
    def choose(k, cur, cand, t):
        w = p.prize[cand] * p.T[cur, cand] ** -mu
        return rng.choice(cand, p=w / w.sum()) if w.sum() > 0 else rng.choice(cand)

    return p.construct(choose)
