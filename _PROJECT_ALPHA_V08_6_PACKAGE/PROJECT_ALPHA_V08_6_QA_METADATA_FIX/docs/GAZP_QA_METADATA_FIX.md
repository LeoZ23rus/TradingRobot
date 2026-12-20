# GAZP final QA metadata contract fix

The v0.2.1 Session-Aware producer writes `coverage_audit_v01/session_aware_v021/alpha_session_aware_meta_v021.json` with `version: 0.2.1` and `dataset: <date-key>`.

The v0.2.1 independent indicator QA incorrectly expected `alpha_session_aware_meta_v02.json` and `version: 0.2`. The producer and the indicator engine already agree on the v021 filename/version; only the independent QA validator was stale.

The patch changes the validator to require the actual v0.2.1 file/version and adds a synthetic regression test. It does not alter historical data or indicators. It does not rerun Session-Aware or indicator generation.
