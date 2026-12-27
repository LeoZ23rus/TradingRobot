"""Replay the two missing inputs at 12:03 MSK, using the real Lua exporter."""

from __future__ import annotations

import pytest

from Python.alpha_paper import diagnose
from Python.alpha_paper.engine import advance, initial, valid_index
from Python.alpha_paper.model import config
from Python.alpha_paper.reserve import reserve_config
from Tests.test_paper_v138 import simulate, when

NOW = when(12, 3)
WATCH = (
    'io.lines=function() return string.gmatch("'
    + ",".join(config()["symbols"])
    + '","%w+") end\n'
)
NATIVE = """
    function getClassesList() return "REPO,TQBR,TQIF,SNDX,INDX," end
    function getSecurityInfo(c,s)
        if s=="SBMM" and (c=="TQIF" or c=="REPO") then
            return {code=s,class_code=c,lot_size=1}
        end
        if c=="INDX" then return {code="IMOEX2",class_code=c} end
        if s=="IMOEX" and c=="SNDX" then return {code=s,class_code=c} end
    end
    levels={CURRENTVALUE="3012,90", LASTVALUE="3000", LAST="5000",PREVPRICE="4000"}
    function getParamEx(c,s,k)
        if s~="SBMM" and k=="LOTSIZE" then return {result="1",param_value=10} end
        if c=="SNDX" and s=="IMOEX" then return {result="1",param_value=levels[k]} end
        return {result="0",param_value="0"}
    end
"""


def inputs():
    c = reserve_config(config())
    signals = {
        "asof": "2026-12-18",
        "defensive": False,
        "rows": {
            name: {"weight": 0.05, "median_turnover": 1e9, "atr14": 1, "close": 100}
            for name in ("SBER", "VTBR", "SBMM")
        },
    }
    news = {
        "asof": NOW,
        "counts": {"ISS": 50, "CBR": 100, "CBR_PRESS": 17},
        "warnings": {"RBC": "timeout"},
        "events": [
            {
                "received": NOW,
                "published": NOW - 900,
                "expires": NOW + 900,
                "system": False,
                "risk_symbols": ["VTBR"],
                "action": "BLOCK_ENTRY",
            }
        ],
    }
    return c, initial(c["capital"]), signals, news


def test_screenshot_dual_block(tmp_path):
    ticks, _ = simulate(
        tmp_path,
        WATCH
        + """
        local sub=Subscribe_Level_II_Quotes
        function Subscribe_Level_II_Quotes(cls,s)
            if s=="SBMM" then return false end
            return sub(cls,s)
        end
        local param=getParamEx
        function getParamEx(cls,s,k)
            if s=="IMOEX" then return {result="0",param_value="0"} end
            return param(cls,s,k)
        end
    """,
        1,
        NOW,
    )
    t = ticks[0]
    c, state, signals, news = inputs()
    info = diagnose.describe(t, NOW, c)
    assert info["books"] == 39 and info["sber"] and not info["sbmm"]
    assert info["blockers"] == ["NO_SBMM_BOOK", "NO_IMOEX"]
    assert (
        info["book_status"]["SBMM"] == "NO_SUB" and info["index_status"] == "NO_VALUES"
    )
    assert diagnose.describe(t, NOW, config())["blockers"] == ["NO_IMOEX"]
    assert not advance(state, t, signals, news, c, NOW) and not state["orders"]


def test_restore_and_paper_fill_without_buying_vtbr(tmp_path):
    ticks, g = simulate(
        tmp_path,
        WATCH
        + NATIVE
        + """
        local sub=Subscribe_Level_II_Quotes
        function Subscribe_Level_II_Quotes(cls,s)
            if s=="SBMM" then fund=cls;first=(calls==0) end
            return sub(cls,s)
        end
        function change()
            OnQuote("TQIF","SBMM")
            OnQuote("TQBR","SBER")
            OnParam("SNDX","IMOEX")
        end
    """,
        4,
        NOW,
    )
    c, state, signals, news = inputs()
    assert g.first and g.fund == "TQIF"
    info = diagnose.describe(ticks[0], NOW, c)
    assert info["books"] == 40 and info["link_status"] == "FEED_OK"
    assert info["matched_classes"] == {"SBMM": ["TQIF", "REPO"], "IMOEX": ["SNDX"]}
    assert info["index_class"] == "SNDX" and info["index_move"] == pytest.approx(0.0043)
    assert ticks[0]["books"]["SBMM"]["lot"] == 1
    for t in ticks[:-1]:
        assert not advance(state, t, signals, news, c, t["at"])
    assert state["vetoes"]["VTBR"] == "ISSUER_EVENT"
    fills = advance(state, ticks[-1], signals, news, c, ticks[-1]["at"])
    assert {f["symbol"] for f in fills} == {"SBER", "SBMM"}
    assert all(f["cost"] > 0 and f["status"] == "PARTIAL" for f in fills)
    assert state["cash"] < state["capital"]


@pytest.mark.parametrize(
    ("values", "status"),
    [
        ("CURRENTVALUE=3000,PREVPRICE=3050", "NO_CLOSE"),
        ("LASTVALUE=3000,LAST=3010", "NO_CURRENT"),
        ("CURRENTVALUE=0,LASTVALUE=0", "NO_VALUES"),
        ('LASTVALUE=-10,CURRENTVALUE="n/a"', "NO_VALUES"),
    ],
)
def test_no_composite_or_fake_flat_index(tmp_path, values, status):
    ticks, _ = simulate(tmp_path, NATIVE + "levels={" + values + "}", 1, NOW)
    t = ticks[0]
    assert t["index_status"] == status and t["index"] is None
    assert diagnose.describe(t, NOW, config())["link_status"] == "NO_IMOEX"


def test_no_refresh_from_polling_or_other_tickers(tmp_path):
    ticks, _ = simulate(
        tmp_path,
        NATIVE
        + """
        function ParamRequest() end
        function change(i)
            OnQuote("TQIF","SBMM")
            OnQuote("TQBR","SBER")
            OnParam("INDX","IMOEX")
            OnParam("SNDX","IMOEX2")
            if i==2 then levels.CURRENTVALUE="3020" end
        end
    """,
        10,
        NOW,
    )
    assert ticks[0]["index_status"] == "WAIT_PARAM"
    assert ticks[1]["index_status"] == "OK"
    assert ticks[-1]["index_status"] == "STALE"
    assert not valid_index(ticks[-2], ticks[-1]["at"], config())
    c, state, signals, news = inputs()
    assert not advance(state, ticks[-1], signals, news, c, ticks[-1]["at"])
    assert state["reason"] == "NO_IMOEX"


def test_reconnect_needs_new_parameter_event(tmp_path):
    t, _ = simulate(
        tmp_path,
        NATIVE
        + """
        function change(i)
            if i==2 then
                OnDisconnected()
                OnConnected()
                function ParamRequest() end
            elseif i==3 then OnParam("SNDX","IMOEX") end
        end
    """,
        3,
        NOW,
    )
    assert [v["index_status"] for v in t] == ["OK", "WAIT_PARAM", "OK"]


def test_crash_wins_over_legacy_parameters(tmp_path):
    ticks, _ = simulate(tmp_path, NATIVE + 'levels.CURRENTVALUE="2760"', 1, NOW)
    t = ticks[0]
    assert t["index"] == pytest.approx(-0.08)
    c, state, signals, news = inputs()
    assert not advance(state, t, signals, news, c, NOW) and not state["orders"]
    assert (state["mode"], state["reason"]) == ("EMERGENCY", "INDEX_CRASH")


def test_non_cash_board_never_picked(tmp_path):
    ticks, _ = simulate(
        tmp_path,
        NATIVE
        + """
        function getSecurityInfo(c,s)
            if c=="REPO" then return {code=s,class_code=c} end
        end
        function change() OnQuote("REPO","SBMM") end
        send=false
    """,
        2,
        NOW,
    )
    assert ticks[-1]["fund_class"] == "TQTF"
    assert ticks[-1]["matched_classes"]["SBMM"] == ["REPO"]
    assert "SBMM" not in ticks[-1]["books"]


@pytest.mark.parametrize(
    ("pos", "replacement"),
    [
        (5, "0"),
        (5, "nan"),
        (11, "REPO"),
        (16, "inf"),
        (17, "0"),
        (18, "NO_VALUES"),
        (19, "0"),
    ],
)
def test_inconsistent_telemetry(tmp_path, pos, replacement):
    simulate(tmp_path, NATIVE, 1, NOW)
    p = tmp_path / "snapshot.txt"
    first, tail = p.read_text().split("\n", 1)
    row = first.split(";")
    row[pos] = replacement
    p.write_text(";".join(row) + "\n" + tail)
    tick, _ = diagnose.read_tick(tmp_path, NOW)
    assert not tick["connected"] and tick["error"] == "INVALID_SNAPSHOT"


def test_v138_header_still_supported(tmp_path):
    p = tmp_path / "snapshot.txt"
    p.write_text(
        f"ALPHA_V0138;{NOW};1;21.12.2026;12:03:56;;NUMBER_1;OK;NO_SUB;1;2\nSBER;{NOW};10;99;5;100;5\nEND\n"
    )
    tick, problem = diagnose.read_tick(tmp_path, NOW)
    assert problem is None and tick["connected"]
    assert diagnose.describe(tick, NOW, reserve_config(config()))["blockers"] == [
        "NO_SBMM_BOOK",
        "NO_IMOEX",
    ]


def test_failed_fund_subscription_tries_other_confirmed_cash_class(tmp_path):
    ticks, g = simulate(
        tmp_path,
        NATIVE
        + """
        local sec=getSecurityInfo
        function getSecurityInfo(c,s)
            if c=="TQTF" and s=="SBMM" then return {code=s,class_code=c,lot_size=1} end
            return sec(c,s)
        end
        local sub=Subscribe_Level_II_Quotes
        function Subscribe_Level_II_Quotes(c,s)
            if s=="SBMM" and c=="TQTF" then return false end
            return sub(c,s)
        end
        function change() OnQuote("TQIF","SBMM") end
    """,
        32,
        NOW,
    )
    assert ticks[0]["book_status"]["SBMM"] == "NO_SUB"
    assert (
        ticks[15]["fund_class"] == "TQIF" and ticks[-1]["book_status"]["SBMM"] == "OK"
    )
    assert g.calls == 2


def test_local_report_only_includes_feed(tmp_path, monkeypatch, capsys):
    import json

    simulate(tmp_path, NATIVE, 1, NOW)
    # Simulate the V0139 single-file exporter after upgrading Python.
    old_file = tmp_path / "snapshot.txt"
    old_file.write_bytes(old_file.read_bytes().replace(b"ALPHA_V0147;", b"ALPHA_V0139;"))
    monkeypatch.setattr(diagnose.time, "time", lambda: NOW)
    result = diagnose.check(tmp_path, reserve=True, report=True)
    assert result == json.loads(
        (tmp_path / "QUIK_REPORT.json").read_text(encoding="utf-8")
    )
    assert not {"positions", "cash", "account", "orders", "equity"} & result.keys()
    out = capsys.readouterr().out
    assert "Lua V0139" in out and "FEED_OK" in out and "CURRENTVALUE/LASTVALUE" in out
