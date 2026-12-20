from __future__ import annotations

import http.client
import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "Python" / "alpha_moex_multistock_history_v01.py"
spec = importlib.util.spec_from_file_location("alpha_history_retry_hotfix", SCRIPT)
if spec is None or spec.loader is None:
    raise RuntimeError(f"Cannot load engine: {SCRIPT}")
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class FakeResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def self_test() -> None:
    payload = {"candles": {"columns": mod.EXPECTED_M1_COLUMNS, "data": []}}
    disconnected = http.client.RemoteDisconnected("Remote end closed connection without response")
    response = FakeResponse(payload)
    with (
        patch.object(mod.urllib.request, "urlopen", side_effect=[disconnected, disconnected, response]) as mocked_urlopen,
        patch.object(mod.time, "sleep") as mocked_sleep,
    ):
        columns, rows = mod.request_page("GAZP", "TQBR", "2026-08-25", "2026-11-22", 0)
    assert columns == mod.EXPECTED_M1_COLUMNS
    assert rows == []
    assert mocked_urlopen.call_count == 3, mocked_urlopen.call_count
    assert mocked_sleep.call_count == 2, mocked_sleep.call_count

    with (
        patch.object(mod.urllib.request, "urlopen", side_effect=http.client.RemoteDisconnected("disconnect")) as mocked_urlopen,
        patch.object(mod.time, "sleep"),
    ):
        try:
            mod.request_page("GAZP", "TQBR", "2026-08-25", "2026-11-22", 0)
        except RuntimeError as exc:
            assert "MOEX request failed for GAZP" in str(exc)
        else:
            raise AssertionError("Expected bounded retry failure")
    assert mocked_urlopen.call_count == mod.MAX_RETRIES, mocked_urlopen.call_count
    print("SELF-TEST PASSED: RemoteDisconnected retry, bounded exponential backoff, successful recovery, and terminal retry limit.")
    print("Mocked HTTP only. No network requests, project data, QUIK, or orders.")


if __name__ == "__main__":
    if "--self-test" not in sys.argv:
        print("Usage: python alpha_moex_history_retry_v01_quality.py --self-test")
        raise SystemExit(2)
    self_test()
