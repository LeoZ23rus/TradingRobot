"""Simulated QLua connection lifecycle, with Python consuming the actual exported bytes."""

from __future__ import annotations

import ssl
from datetime import datetime
from pathlib import Path
from urllib.error import URLError

import pytest

from Python.alpha_paper import diagnose, news
from Python.alpha_paper.engine import advance, initial
from Python.alpha_paper.feeds import snapshot
from Python.alpha_paper.model import config
from Python.alpha_paper.news import MSK


def when(hour=9, minute=17):
    return int(datetime(2026, 12, 21, hour, minute, 56, tzinfo=MSK).timestamp())


def simulate(tmp_path, setup, steps, now=None):
    lua = pytest.importorskip("lupa.lua54").LuaRuntime()
    script = Path(__file__).resolve().parents[1] / "Quik" / "alpha_paper_feed.lua"
    g = lua.globals()
    g.epoch = now or when()
    g.steps = steps
    lua.execute("""
        i=1
        value=1
        calls=0
        requested=0
        events={}
        have={}
        released={}
        accept=true
        send=true
        function getScriptPath() return "Quik" end
        function isConnected() return value end
        function getInfoParam(key)
            if key=="TRADEDATE" then return "21.12.2026" end
            return os.date("!%H:%M:%S",epoch+10800)
        end
        function ParamRequest(cls,s,k) requested=requested+1 if s=="IMOEX" then OnParam(cls,s) end end
        function getParamEx(cls,s,k)
            local values={LOTSIZE="10",LAST="3012",PREVPRICE="3000"}
            return {result="1",param_value=values[k]}
        end
        function IsSubscribed_Level_II_Quotes(cls,s) return have[s] or false end
        function Subscribe_Level_II_Quotes(cls,s)
            calls=calls+1
            if not accept then return false end
            have[s]=true
            if send then OnQuote(cls,s) end
            return 1
        end
        function Unsubscribe_Level_II_Quotes(cls,s) released[s]=true end
        function getQuoteLevel2(cls,s)
            return {bid={{price="99,98",quantity="10"}},offer={{price="100",quantity="13"}}}
        end
        function message(m) error(m) end
        os.time=function() return epoch end
        io.lines=function() return string.gmatch("SBER","%w+") end
        io.open=function(path,mode) if mode=="r" then return nil end return {write=function(self,...) events[i]=table.concat({...}) return true end,
                                   close=function() return true end} end
        os.remove=function() end
        os.rename=function() return true end
        function sleep()
            if i==steps then OnStop() return end
            epoch=epoch+2
            i=i+1
            change(i)
        end
        function change() end
    """)
    lua.execute(script.read_text(encoding="utf-8"))
    lua.execute(setup)
    g.main()
    path = tmp_path / "snapshot.txt"
    ticks = []
    for i in range(1, steps + 1):
        path.write_text(g.events[i], encoding="ascii")
        ticks.append(snapshot(path, g.epoch))
    return ticks, g


def test_screenshot_and_reconnect(tmp_path):
    ticks, g = simulate(
        tmp_path, "value=0; function change() value=1; OnConnected(true) end", 2
    )
    a, b = ticks
    c = config()
    x = diagnose.describe(a, when() + 1, c)
    assert x["link_status"] == "DISCONNECTED" and x["age_seconds"] == 1
    assert x["connection_result"] == "NUMBER_0" and not x["books"]
    assert g.calls == 2 and g.requested == 6
    y = diagnose.describe(b, when() + 2, c)
    assert y["link_status"] == "OUTSIDE_MAIN_SESSION"
    assert y["sber"] and y["sbmm"] and y["imoex"] and y["skew_seconds"] == 0
    s = initial(c["capital"])
    for tick in ticks:
        assert not advance(s, tick, None, None, c, tick["at"])
    assert s["reason"] == "OUTSIDE_MAIN_SESSION" and not s["orders"]


@pytest.mark.parametrize(
    ("value", "status"),
    [
        ("false", "DISCONNECTED"),
        ("0", "DISCONNECTED"),
        ("'0'", "DISCONNECTED"),
        ("true", "FEED_OK"),
        ("1", "FEED_OK"),
        ("'1'", "FEED_OK"),
        ("nil", "CONNECTION_QUERY_FAILED"),
        ("2", "CONNECTION_QUERY_FAILED"),
        ("'yes'", "CONNECTION_QUERY_FAILED"),
        ("'false'", "CONNECTION_QUERY_FAILED"),
    ],
)
def test_explicit_transport(tmp_path, value, status):
    ts = when(10, 5)
    ticks, _ = simulate(tmp_path, "value=" + value, 1, ts)
    assert diagnose.describe(ticks[0], ts, config())["link_status"] == status


def test_lost_quote_generation(tmp_path):
    ticks, g = simulate(
        tmp_path,
        """
        function change(n)
            if n==2 then value=0; have={} end
            if n==3 then value=1; send=false end
            if n==4 then OnQuote("TQBR","SBER") end
            if n==5 then OnQuote("TQTF","SBMM") end
        end
    """,
        5,
        when(10, 10),
    )
    assert g.calls == 4
    assert not ticks[1]["books"] and not ticks[2]["books"]
    assert ticks[2]["book_status"]["SBER"] == "WAIT_QUOTE"
    assert (
        diagnose.describe(ticks[3], ticks[3]["at"], {**config(), "_reserve": True})[
            "link_status"
        ]
        == "NO_SBMM_BOOK"
    )
    assert ticks[4]["books"]["SBER"]["at"] == ticks[3]["at"]
    assert ticks[4]["books"]["SBER"]["bid"] == 99.98


def test_reconnect_between_snapshots(tmp_path):
    ticks, g = simulate(
        tmp_path, "function change() OnDisconnected(); OnConnected(true) end", 2
    )
    assert len(ticks[0]["books"]) == 2
    assert not ticks[1]["books"]
    assert g.requested == 12


def test_transition_mid_snapshot(tmp_path):
    ticks, _ = simulate(
        tmp_path, "function getQuoteLevel2() OnDisconnected(); return {} end", 1
    )
    assert not ticks[0]["books"]
    assert ticks[0]["error"] == "RECONNECTING"


def test_subscription_retry_and_user_ownership(tmp_path):
    a, g = simulate(
        tmp_path,
        """
        have.SBER=true
        accept=false
        function change() accept=true end
    """,
        16,
    )
    assert a[0]["book_status"] == {"SBER": "WAIT_QUOTE", "SBMM": "NO_SUB"}
    assert a[-1]["book_status"]["SBMM"] == "OK"
    assert g.calls == 2 and not g.released.SBER and g.released.SBMM


def test_partial_book_does_not_stop_heartbeat(tmp_path):
    a, _ = simulate(
        tmp_path, "function getQuoteLevel2() return {bid='',offer={}} end", 2
    )
    assert a[0]["book_status"]["SBER"] == "NO_DEPTH"
    assert a[1]["at"] > a[0]["at"] and not a[1]["books"]


def test_no_stale_quotes(tmp_path):
    a, _ = simulate(tmp_path, "", 9)
    assert a[-1]["book_status"]["SBMM"] == "STALE" and not a[-1]["books"]


def test_bad_query(tmp_path):
    a, g = simulate(tmp_path, "function isConnected() error('test') end", 1)
    assert not g.calls and a[0]["connection_result"] == "ERROR"
    assert not a[0]["connected"]


def test_stale_offline_is_distinct(tmp_path):
    path = tmp_path / "snapshot.txt"
    path.write_text(f"ALPHA_V0135;{when()};0;;;\nEND\n", encoding="ascii")
    t = snapshot(path, when())
    assert diagnose.describe(t, when() + 1, config())["link_status"] == "DISCONNECTED"
    assert diagnose.describe(t, when() + 16, config())["link_status"] == "STALE_FEED"


@pytest.mark.parametrize(
    "suffix",
    [
        "NUMBER_0;OFF;OFF;0;2",
        "NUMBER_1;OK;OK;2;2",
        "UNKNOWN;OFF;OFF;0;2",
        "NUMBER_1;NO_SUB;NO_SUB;3;2",
    ],
)
def test_inconsistent_snapshots_fail_closed(tmp_path, suffix):
    (tmp_path / "snapshot.txt").write_text(
        f"ALPHA_V0138;{when()};1;21.12.2026;09:17:56;;{suffix}\nEND\n"
    )
    tick, _ = diagnose.read_tick(tmp_path, when())
    assert tick["error"] == "INVALID_SNAPSHOT" and not tick["connected"]


def test_watch_heartbeat(tmp_path, monkeypatch):
    def write(t):
        (tmp_path / "snapshot.txt").write_text(f"ALPHA_V0135;{t};0;;;\nEND\n")

    write(when())
    monkeypatch.setattr(diagnose.time, "time", lambda: when() + 3)
    monkeypatch.setattr(diagnose.time, "sleep", lambda _: write(when() + 2))
    result = diagnose.check(tmp_path, 2)
    assert result["heartbeat_advanced"] and result["link_status"] == "DISCONNECTED"


@pytest.mark.parametrize("code", [20, 62])
def test_verified_tls_failure_never_trusts_bad_chain(monkeypatch, code):
    calls = []

    def reject(request, timeout, context):
        calls.append(context)
        exc = ssl.SSLCertVerificationError()
        exc.verify_code = code
        raise URLError(exc)

    monkeypatch.setattr(news, "urlopen", reject)
    monkeypatch.setattr(news, "windows_context", ssl.create_default_context)
    with pytest.raises(ValueError, match="TLS_CERTIFICATE"):
        news.download(news.MEDIA["PRIME"])
    assert calls[0] is None
    if code == 20:
        assert (
            len(calls) == 2
            and calls[1].check_hostname
            and calls[1].verify_mode == ssl.CERT_REQUIRED
        )
    else:
        assert len(calls) == 1
