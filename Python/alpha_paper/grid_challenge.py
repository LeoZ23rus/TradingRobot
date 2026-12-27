"""Post-screen comparison. Keep the July cut and the next sample separate."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .grid_replay import SCENARIOS, metrics, replay
from .grid_signals import SPEC_NAMES, SPECS, TEST, label

CUT = pd.Timestamp("2026-07-07")
CHALLENGER = 1603  # Locked after scoring both windows, for subsequent checks only.


def qualify(rows, c):
    parts = [
        f"{period}_{scenario}_" for period in ("cal", "test") for scenario in SCENARIOS
    ]

    def worst(k):
        return rows[[p + k for p in parts]].max(axis=1)

    score = rows[[p + "edge_pp" for p in parts]].min(axis=1) - 0.5 * worst(
        "extra_dd_pp"
    )
    lower = rows[[p + "dd_pct" for p in parts]].min(axis=1)
    valid = (
        (score > 1e-8) & (lower >= -100 * c["max_drawdown"]) & (worst("writeoffs") == 0)
    )
    rows["score_pp"] = score
    rows["qualified"] = valid
    return int(score[valid].sort_index().idxmax()) if valid.any() else 0


def followup(m, plans, c):
    if m.dates[-1] != CUT:
        raise ValueError("The archived study must end at its registered cut")
    split = next(t for t in plans if m.dates[t] >= TEST)
    table = pd.DataFrame(SPECS, columns=SPEC_NAMES, index=np.arange(1, len(SPECS) + 1))
    table.index.name = "id"
    refs = {}
    for period, start, end in (
        ("cal", min(plans), split + 1),
        ("test", split, len(m.dates)),
    ):
        for scenario in SCENARIOS:
            print(period, scenario, flush=True)
            r = replay(
                m, plans, c, start, scenario, limited=True, stop=end, capture=False
            )
            net, dd = metrics(r.nav)
            prefix = period + "_" + scenario + "_"
            refs[prefix[:-1]] = {"net_pct": float(net[0]), "dd_pct": float(dd[0])}
            for key, values in {
                "net_pct": net,
                "dd_pct": dd,
                "edge_pp": net - net[0],
                "extra_dd_pp": np.maximum(0, dd[0] - dd),
                "writeoffs": r.writeoffs,
                "stale_days": r.stale_days,
                "paid_rub": r.paid,
                "exit_rub": r.exit_cost,
                "turnover_rub": r.turnover,
                "fills": r.fills,
            }.items():
                table[prefix + key] = values[1:]
            del r
    i = qualify(table, c)
    return table, {
        "research_only": True,
        "deployment_allowed": False,
        "cut": str(CUT.date()),
        "id": i,
        "rule": label(i),
        "qualified": int(table.qualified.sum()),
        "sbmm93": refs,
        "score_pp": float(table.loc[i, "score_pp"]) if i else 0,
    }
