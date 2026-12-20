#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic QA for PROJECT ALPHA Robustness Validation v0.2.1."""
import math
import random
from alpha_moex_robustness_validation_v02_1 import Accumulator, bh_adjust, split_list, fnum

def check(condition, message):
    if not condition:
        raise AssertionError(message)

def main():
    # Source-format regression: CSV list fields use '|' internally, not ';'.
    dates = split_list("2025-11-27 10:10:00|2025-11-26 10:00:00")
    returns = split_list("-0.14179928|-0.18847181")
    check(len(dates) == 2 and len(returns) == 2, "pipe-delimited control pair parsing")
    check(fnum(returns[0]) == -0.14179928, "first control return parsing")
    check(fnum(returns[1]) == -0.18847181, "second control return parsing")
    check(split_list("2025-11-26 08:20:00") == ["2025-11-26 08:20:00"], "single-control parsing")
    q = bh_adjust([0.01, 0.04, 0.03, 0.20])
    check(len(q) == 4, "BH length")
    check(all(0 <= x <= 1 for x in q), "BH range")
    check(q[0] <= q[1] and q[0] <= q[2], "BH monotonic ordering")

    a = Accumulator()
    # Two dates and three control observations, with one control reused across dates.
    a.add("2026-01-01", "2026-01", 0.20,
          [("C1", 0.00), ("C2", 0.10)], 0.5, -0.3)
    a.add("2026-01-01", "2026-01", 0.10,
          [("C2", 0.00)], 0.4, -0.2)
    a.add("2026-01-02", "2026-01", -0.10,
          [("C1", 0.00), ("C3", -0.10)], 0.2, -0.4)
    s = a.stats()
    check(s["matched_observations"] == 3, "event count")
    check(s["date_clusters"] == 2, "date clusters")
    check(s["control_clusters"] == 3, "reused control clusters")
    check(s["date_control_intersections"] == 4, "date-control intersections")
    check(abs(s["mean_event_excess_pct"] - ((0.15 + 0.10 - 0.05) / 3)) < 1e-10, "event-weighted mean")
    check(s["ci95_low_pct"] is not None and s["ci95_high_pct"] is not None, "CI present")
    check(s["ci95_low_pct"] <= s["mean_event_excess_pct"] <= s["ci95_high_pct"], "CI bounds")

    empty = Accumulator().stats()
    check(empty["matched_observations"] == 0, "empty group")
    check(empty["two_way_cluster_p_value"] is None, "empty p-value")
    print("SELF-TEST PASSED: pipe-delimited source parsing, BH adjustment, event-weighted paired contributions, date/control/intersection clusters, confidence interval and empty-group handling")
    print("Synthetic data only. No project data was read or modified.")

if __name__ == "__main__":
    main()
