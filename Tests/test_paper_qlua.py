"""Optional Lua integration check. QUIK public market functions are simulated."""

import tempfile
import unittest
from pathlib import Path

from Python.alpha_paper.feeds import snapshot

try:
    from lupa.lua54 import LuaRuntime
except ImportError:
    LuaRuntime = None


@unittest.skipIf(LuaRuntime is None, "install lupa to test QLua offline")
class LuaTest(unittest.TestCase):
    def test_book_export(self):
        lua = LuaRuntime()
        lua.execute("""
        function getScriptPath() return "Quik" end
        function IsSubscribed_Level_II_Quotes() return false end
        function Subscribe_Level_II_Quotes(cls,s)
          assert((s=="SBMM" and cls=="TQTF") or (s=="SBER" and cls=="TQBR"))
          OnQuote(cls,s)
          return true
        end
        function Unsubscribe_Level_II_Quotes() end
        function ParamRequest(cls,s,k) if s=="IMOEX" then OnParam(cls,s) end end
        function isConnected() return 1 end
        function getInfoParam(name)
          if name=="TRADEDATE" then return "04.12.2026" end
          return "11:00:00"
        end
        function getParamEx(cls, sym, field)
          local values={LOTSIZE="10",LAST="3030",PREVPRICE="3000"}
          return {result="1",param_value=values[field]}
        end
        function getQuoteLevel2()
          return {bid={{price=99,quantity=17},{price=100,quantity=20}},
                  offer={{price=102,quantity=12},{price=101,quantity=14}}}
        end
        function message(msg) error(msg) end
        function sleep() OnStop() end
        os.time=function() return 1796371200 end
        io.lines=function() return string.gmatch("SBER", "%w+") end
        io.open=function(path,mode) if mode=="r" then return nil end return {write=function(self,...) content=table.concat({...}) return true end,
                                   close=function() return true end} end
        os.remove=function() end
        os.rename=function() return true end
        """)
        script = Path(__file__).resolve().parents[1] / "Quik" / "alpha_paper_feed.lua"
        lua.execute(script.read_text(encoding="utf-8"))
        lua.globals().main()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot.txt"
            path.write_text(lua.globals().content, encoding="ascii")
            feed = snapshot(path, 1796371200)
            self.assertEqual(feed["books"]["SBMM"]["lot"], 10)
            self.assertEqual(feed["books"]["SBER"]["lot"], 10)
            self.assertEqual(feed["books"]["SBER"]["bid"], 100)
            self.assertEqual(feed["books"]["SBER"]["ask"], 101)
            self.assertAlmostEqual(feed["index"], 0.01)
