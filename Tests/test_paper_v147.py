"""QLua 5.4, real files, injected Windows sharing errors, and the PAPER ledger."""

import json
from contextlib import closing

import pytest

from Python.alpha_paper import diagnose, engine, iss_review, news_monitor
from Python.alpha_paper.model import ROOT
from Tests.test_paper_v139 import NOW, WATCH, inputs
from Tests.test_paper_v146 import notices


def replay(folder, steps, setup="", start=NOW):
    lua = pytest.importorskip("lupa.lua54").LuaRuntime()
    g = lua.globals()
    g.root = str(folder) + "/"
    g.epoch, g.steps = start, steps
    results = []

    def read(stamp):
        results.append(diagnose.read_tick(folder, stamp))

    g.read_back = read
    lua.execute(WATCH)
    lua.execute(r"""
        function getScriptPath() return "." end
        function getInfoParam(k)
            if k=="TRADEDATE" then return "21.12.2026" end
            return os.date("!%H:%M:%S",epoch+10800)
        end
        function isConnected() return online end
        function Subscribe_Level_II_Quotes(c,s) OnQuote(c,s) return true end
        function ParamRequest(c,s,k) if s=="IMOEX" then OnParam(c,s) end end
        function getParamEx(c,s,k)
            return {result="1",param_value=({CURRENTVALUE=3001,LASTVALUE=3000,LOTSIZE=1})[k]}
        end
        function getQuoteLevel2()
            return {bid={{price=99.99,quantity=10000}},offer={{price=100,quantity=100}}}
        end
        step,online,errors=1,1,{}
        function message(m) errors[#errors+1]=m end
        local fopen,remove,rename=io.open,os.remove,os.rename
        local function path(s) return root..s:match("[^\\]+$") end
        function io.open(s,m) return fopen(path(s),m) end
        os.time=function() return epoch end
        function fault(op,s) end
        function os.remove(s)
            if fault("remove",path(s)) then return nil,"Permission denied",13 end
            return remove(path(s))
        end
        function os.rename(a,b)
            local dest=path(b)
            if fault("rename",dest) then return nil,"File exists",17 end
            local f=fopen(dest,"r")
            if f then f:close() return nil,"File exists",17 end
            return rename(path(a),dest)
        end
        function change() end
        function sleep(ms)
            assert(ms==2000)
            read_back(epoch)
            if step==steps then OnStop() return end
            epoch=epoch+2
            step=step+1
            OnQuote("TQTF","SBMM")
            OnQuote("TQBR","SBER")
            OnParam("INDX","IMOEX")
            change()
        end
    """)
    lua.execute((ROOT / "Quik/alpha_paper_feed.lua").read_text(encoding="ascii"))
    lua.execute(setup)
    g.main()
    return results, list(g.errors.values())


@pytest.mark.parametrize("op", ["remove", "rename"])
def test_busy_slot_keeps_publishing_and_never_duplicates_fill(tmp_path, op):
    old = tmp_path / "snapshot.txt"
    raw = f"ALPHA_V0135;{NOW};0;;;\nEND\n"
    old.write_text(raw)
    result, errors = replay(
        tmp_path,
        25,
        f"""
        function fault(op,s)
            return step>=4 and op=="{op}" and s:find("snapshot.1.txt",1,true)
        end
        """,
    )
    assert not errors and not list(tmp_path.glob("*.tmp"))
    assert old.read_text() == raw
    assert [t["snapshot_file"] for t, _ in result[:5]] == [
        f"snapshot.{i}.txt" for i in (1, 2, 3, 2, 3)
    ]
    c, _, signals, news = inputs()
    account = engine.Account(tmp_path / "test.sqlite", c)
    with closing(account.db):
        for i, (t, problem) in enumerate(result):
            now = NOW + 2 * i
            assert problem is None and t["at"] == now
            assert t["bridge"] == "ALPHA_V0147"
            assert diagnose.describe(t, now, c)["link_status"] == "FEED_OK"
            s, fills = account.process(t, signals, news, now)
            if i == 3:
                assert {f["symbol"] for f in fills} == {"SBER", "SBMM"}
                assert all(f["status"] == "PARTIAL" for f in fills)
            assert account.process(t, signals, news, now) == (s, [])
        assert account.audit(s) > 0 and set(s["positions"]) == {"SBMM", "SBER"}
        assert not engine.valid_index(t, now + 16, c)


def test_all_slots_locked_stale_unknown_and_reconnect(tmp_path):
    result, errors = replay(
        tmp_path,
        14,
        """
        function fault(op,s) return step>=4 and step<=12 and op=="rename" end
        """,
    )
    assert len(errors) == 1 and "File exists" in errors[0]
    c, state, signals, news = inputs()
    for i, (t, problem) in enumerate(result):
        assert not problem
        assert not engine.advance(state, t, signals, news, c, NOW + 2 * i)
        if 3 <= i <= 11:
            assert t["at"] == NOW + 4
        if i == 11:
            assert state["reason"] == "STALE_FEED" and state["halt"]
    assert t["at"] == NOW + 26 and state["reason"] == "RECONCILE_REQUIRED"
    assert {o["status"] for o in state["orders"].values()} == {"UNKNOWN"}


def test_restart_preserves_last_slot_and_disconnect_wins(tmp_path):
    replay(tmp_path, 4)
    prev = tmp_path / "snapshot.1.txt"
    data = prev.read_bytes()
    records, errors = replay(tmp_path, 1, "online=0", NOW + 8)
    assert prev.read_bytes() == data and not errors
    t, problem = records[0]
    assert not problem and not t["connected"] and not t["books"]
    assert t["at"] == NOW + 8 and t["snapshot_file"] == "snapshot.2.txt"
    assert diagnose.describe(t, NOW + 8, inputs()[0])["link_status"] == "DISCONNECTED"


def test_no_rollback_from_invalid_or_ambiguous_newest(tmp_path):
    replay(tmp_path, 2)
    (tmp_path / "snapshot.3.tmp").write_text("unfinished")
    tick, _ = diagnose.read_tick(tmp_path, NOW + 2)
    assert tick["at"] == NOW + 2
    two = tmp_path / "snapshot.2.txt"
    (tmp_path / "snapshot.3.txt").write_bytes(two.read_bytes())
    assert diagnose.read_tick(tmp_path, NOW + 2)[0]["error"] == "INVALID_SNAPSHOT"
    (tmp_path / "snapshot.3.txt").write_text(f"ALPHA_V0147;{NOW + 4};1;")
    assert diagnose.read_tick(tmp_path, NOW + 4)[0]["error"] == "INVALID_SNAPSHOT"


def test_iss_each_decision_survives_restart(tmp_path, monkeypatch, capsys):
    notices(tmp_path, monkeypatch)
    assert len(iss_review.read_rows(tmp_path / "news_study.sqlite")) == 3
    replies = iter(["107384", "107401", "107449"])
    report = iss_review.run(tmp_path, confirm=lambda _: next(replies))
    assert [r["id"] for r in report] == ["107384", "107401", "107449"]
    assert not news_monitor.review(tmp_path)
    assert len(list(tmp_path.glob("news_backup*"))) == 3
    assert not iss_review.run(tmp_path)
    assert "Осталось заголовков ISS для сверки 0" in capsys.readouterr().out


def test_preflight_round_trip_and_waiting(tmp_path, monkeypatch):
    from Python.alpha_paper import preflight

    result = preflight.round_trip()
    assert result["receipts"] == 2 and result["loss"] > result["cost"] > 0
    rows, _ = replay(tmp_path, 4)
    stamps = iter([t["at"] for t, _ in rows])
    answers = iter(rows)
    monkeypatch.setattr(diagnose, "read_tick", lambda *_: next(answers))
    monkeypatch.setattr(preflight.time, "sleep", lambda _: None)
    monkeypatch.setattr(preflight.time, "time", lambda: next(stamps))
    assert preflight.bridge_check(tmp_path)
    monkeypatch.setattr(diagnose, "read_tick", lambda *_: rows[-1])
    monkeypatch.setattr(preflight.time, "time", lambda: NOW + 6)
    assert not preflight.bridge_check(tmp_path)


def test_status_retry_on_windows_reader_lock(tmp_path, monkeypatch):
    from Python.alpha_paper import __main__ as app

    path = tmp_path / "status.json"
    path.write_text("old")
    orig = type(path).replace
    retries = []

    def rename(source, dest):
        if len(retries) < 2:
            assert path.read_text() == "old"
            retries.append(source)
            raise PermissionError()
        return orig(source, dest)

    monkeypatch.setattr(type(path), "replace", rename)
    app.save(path, {"ok": True})
    assert len(retries) == 2 and json.loads(path.read_text()) == {"ok": True}


def flat_fund(n=130):
    import pandas as pd

    return pd.DataFrame(
        {
            "symbol": "SBMM",
            "market_date": pd.bdate_range("2024-01-01", periods=n),
            "open": 100.0,
            "close": 100.0,
            "value": 1e9,
        }
    )


def test_single_ticket_horizon_uses_each_side_once():
    from Python.alpha_paper import carry_check as lab

    c = inputs()[0]
    bars = flat_fund()
    rows = lab.observations(bars, c)
    base = rows[rows.scenario == "base"]
    info = lab.summary(base)
    buy = 100 * 1.0003 * 1.0035
    sell = 100 * 0.9997 * 0.9965
    assert base.iloc[0].spent <= c["max_order_rub"]
    assert base.iloc[0].net_21_pct == pytest.approx(100 * (sell / buy - 1))
    assert info["never_positive_by_63"] == len(base)
    assert info["first_positive_median_if_reached"] is None
    assert info["windows"]["21"]["positive"] == 0
    assert info["momentum21"]["accepted"] == 0
    assert info["nonoverlap_21"]["n"] == 3
    assert rows[rows.scenario == "double"].net_21_pct.max() < base.net_21_pct.min()


def test_decision_precedes_execution_no_use_of_future_liquidity():
    from Python.alpha_paper import carry_check as lab

    c = inputs()[0]
    bars = flat_fund()
    bars.loc[22, "open"] = 90
    bars.loc[22:, "value"] = 0
    bars.loc[42:, "close"] = 110
    rows = lab.observations(bars, c)
    a = rows[rows.scenario == "base"].iloc[0]
    b = rows[rows.scenario == "delay"].iloc[0]
    assert a.signal == b.signal == str(bars.market_date.iloc[21].date())
    assert a.entry < b.entry and not a.momentum21_covers_costs
    assert a.net_21_pct > a.net_10_pct > 0 and b.net_10_pct < 0
    assert a.first_positive_by_63 == 1 and b.first_positive_by_63 == 20
    assert a.exit_21 == str(bars.market_date.iloc[42].date())
    assert a.end == str(bars.market_date.iloc[84].date())
    with pytest.raises(ValueError):
        lab.observations(bars.assign(symbol="SBER"), c)
    with pytest.raises(ValueError):
        lab.observations(bars.assign(value=0), c)
