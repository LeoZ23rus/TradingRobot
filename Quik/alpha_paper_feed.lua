-- Project Alpha V0136. Only public data. Start Python before loading this script.
local root = getScriptPath() .. "\\..\\TradingRobotData\\paper_v0135\\"
local running, changed, owned = true, {}, {}
local function param(cls, symbol, field)
    local ok,p = pcall(getParamEx, cls, symbol, field)
    if ok and p and tostring(p.result)=="1" then
        return tonumber((tostring(p.param_value):gsub(",", ".")))
    end
end

local function board(sym)
    return sym=="SBMM" and "TQTF" or "TQBR"
end

function OnQuote(cls,symbol)
    if cls==board(symbol) then changed[symbol]=os.time() end
end
function OnDisconnected() changed={} end
function OnStop() running=false return 3000 end

local function best(levels,bid)
    local price,qty
    for _,row in pairs(levels or {}) do
        local p,q=tonumber(row.price),tonumber(row.quantity)
        if p and q and p>0 and q>0 and (not price or (bid and p>price) or (not bid and p<price)) then
            price,qty=p,q
        end
    end
    return price,qty
end

local function book(sym)
    if not changed[sym] then return nil end
    local ok,t=pcall(getQuoteLevel2,board(sym),sym)
    if not ok or type(t)~="table" then return nil end
    local b,bq=best(t.bid,true)
    local a,aq=best(t.offer,false)
    local lot=param(board(sym),sym,"LOTSIZE")
    if not b or not a or not lot or lot<1 then return nil end
    return table.concat({sym,changed[sym],lot,b,bq,a,aq},";")
end

local function snapshot(list)
    local connected=isConnected()==1
    local change=""
    local serverdate,servertime="",""
    if connected then
        serverdate=getInfoParam("TRADEDATE") or ""
        servertime=getInfoParam("SERVERTIME") or ""
        local last=param("INDX","IMOEX","LAST")
        local prev=param("INDX","IMOEX","PREVPRICE")
        if last and last>0 and prev and prev>0 then change=last/prev-1 end
    end
    local lines={table.concat({"ALPHA_V0135",os.time(),connected and 1 or 0,serverdate,servertime,change},";")}
    if connected then
        for _,s in ipairs(list) do
            local line=book(s)
            if line then lines[#lines+1]=line end
        end
    end
    local tmp=root.."snapshot.tmp"
    local dest=root.."snapshot.txt"
    local f=assert(io.open(tmp,"w"))
    assert(f:write(table.concat(lines,"\n"),"\nEND\n"))
    assert(f:close())
    -- Windows rename does not overwrite. Missing snapshot is a stop condition.
    os.remove(dest)
    assert(os.rename(tmp,dest))
end

function main()
    local list={}
    for line in io.lines(root.."watchlist.txt") do
        local sym=line:match("^([A-Z0-9%-]+)%s*$")
        if sym and sym~="SBMM" then list[#list+1]=sym end
    end
    assert(#list>0 and #list<=100,"Check watchlist")
    -- SBMM is read separately for the optional paper comparison.
    list[#list+1]="SBMM"
    for _,s in ipairs(list) do
        local cls=board(s)
        local ok,had=pcall(IsSubscribed_Level_II_Quotes,cls,s)
        if ok and had~=true and had~=1 then
            local done,sub=pcall(Subscribe_Level_II_Quotes,cls,s)
            if done and (sub==true or sub==1) then owned[s]=true end
        end
        pcall(ParamRequest,cls,s,"LOTSIZE")
    end
    ParamRequest("INDX","IMOEX","LAST")
    ParamRequest("INDX","IMOEX","PREVPRICE")
    while running do
        local ok,err=pcall(snapshot,list)
        if not ok then message("Alpha feed error: "..tostring(err),3) end
        sleep(2000)
    end
    for s,_ in pairs(owned) do pcall(Unsubscribe_Level_II_Quotes,board(s),s) end
end
