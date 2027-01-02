import numpy as np

from sarfoot import ALGOS, Problem, from_sarenv
from sarfoot.algos.nsga2 import nsga2
from sarfoot.terrain import DATASETS

AREE = ("21", "17", "25")
SHARES = (0, 0.2, 0.4)
SEEDS = range(5)
EVALS = 5000


def volume(p, front):
    """Ipervolume: più è alto, migliore è il fronte."""
    worst_h = p.teams * p.budget / 3600
    v, best = 0, 0
    pts = sorted((h, f) for _, f, h, _ in front)
    for (h, f), (h_next, _) in zip(pts, pts[1:] + [(worst_h, 0)]):
        best = max(best, f)
        v += best * (h_next - h)
    return v


# carica tutte le aree subito: se la mappa non si scarica, lo sai prima dei calcoli
problemi = {a: Problem(from_sarenv(DATASETS / a, "medium", victim="hiker"), 4, 4.0) for a in AREE}

riassunto = []
for area, p in problemi.items():
    print(f"\n=== area {area} ===")
    ris = {s: [] for s in SHARES}
    cc_solo = []
    for seed in SEEDS:
        for share in SHARES:
            front = nsga2(p, np.random.default_rng(seed), evals=EVALS, cc_share=share, risk=0.0)
            v, prob = volume(p, front), max(f for _, f, _, _ in front)
            ris[share].append((v, prob))
            print(f"seed {seed}  cc_share {share}:  volume {v:.4f}  prob max {prob:.4f}")
        plan = ALGOS["cc"](p, np.random.default_rng(seed), evals=EVALS)
        cc_solo.append(p.fitness(plan))
        print(f"seed {seed}  CC da solo: {cc_solo[-1]:.4f}")
    for share in SHARES:
        v, prob = np.mean(ris[share], axis=0)
        riassunto.append(f"{area:>4}  cc_share {share:<4}  volume {v:.4f}  prob max {prob:.4f}")
    riassunto.append(f"{area:>4}  CC da solo       prob max {np.mean(cc_solo):.4f}")

print("\n=== MEDIE ===")
print("\n".join(riassunto))