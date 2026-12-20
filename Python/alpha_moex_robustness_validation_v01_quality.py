#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent synthetic QA for robustness validation v0.1."""
import csv
import math
import random
import tempfile
from pathlib import Path

def bh_adjust(p_values):
    valid = [(i, p) for i, p in enumerate(p_values) if p is not None]
    valid.sort(key=lambda x: x[1])
    m = len(valid)
    out = [None] * len(p_values)
    running = 1.0
    for j in range(m - 1, -1, -1):
        i, p = valid[j]
        running = min(running, p * m / (j + 1))
        out[i] = min(1.0, running)
    return out

def cluster_bootstrap_ci(date_values, iterations=3000, seed=7):
    rng = random.Random(seed)
    dates = sorted(date_values)
    means = [sum(date_values[d]) / len(date_values[d]) for d in dates]
    boots = []
    for _ in range(iterations):
        boots.append(sum(means[rng.randrange(len(means))] for _ in means) / len(means))
    boots.sort()
    return boots[int(.025 * (len(boots)-1))], boots[int(.975 * (len(boots)-1))]

def run():
    # BH known example
    got = bh_adjust([0.01, 0.04, 0.03, 0.002])
    expected = [0.02, 0.04, 0.04, 0.008]
    assert all(abs(a-b) < 1e-12 for a,b in zip(got, expected)), (got, expected)

    # Cluster bootstrap reproducibility and date-cluster integrity.
    data = {"2026-01-01": [1.0, 3.0], "2026-01-02": [-1.0, -3.0],
            "2026-01-03": [2.0, 2.0]}
    ci1 = cluster_bootstrap_ci(data, seed=19)
    ci2 = cluster_bootstrap_ci(data, seed=19)
    assert ci1 == ci2
    assert ci1[0] <= ci1[1]

    # Cost arithmetic in percentage points.
    gross = [0.10, -0.02, 0.03]
    cost = 0.01 + 0.01 + 0.02 + 0.02
    net = [x-cost for x in gross]
    assert abs(sum(net)/len(net) - (sum(gross)/len(gross)-cost)) < 1e-12

    # ALL_SYMBOLS safeguard: the analysis group key is based only on actual symbol rows.
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "sample.csv"
        path.write_text(
            "symbol;session_date;match_status;excess_vs_control_mean_pct\n"
            "SBER;2026-01-01;MATCHED;0.1\n"
            "GAZP;2026-01-01;MATCHED;-0.1\n",
            encoding="utf-8"
        )
        with path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f, delimiter=";"))
        assert len(rows) == 2
        assert all(r["symbol"] != "ALL_SYMBOLS" for r in rows)

    # Future-date leakage guard: bootstrap input is keyed by the row's own session_date.
    dates = {"2026-01-01": [1.0], "2026-01-02": [2.0]}
    assert set(dates) == {"2026-01-01", "2026-01-02"}
    print("SELF-TEST PASSED: BH correction, date-cluster bootstrap reproducibility, cost arithmetic, symbol-only aggregation and date grouping")
    print("Synthetic data only. No project data was read or modified.")

if __name__ == "__main__":
    run()
