-- Project Alpha V0138. Public quotes only. No login, account or order functions.
local root = getScriptPath() .. "\\..\\TradingRobotData\\paper_v0135\\"
local running, changed, owned, subscribed = true, {}, {}, {}
local online, generation, nextCheck = false, 0, 0

local function board(sym)
    return sym=="SBMM" and "TQTF" or "TQBR"
end

local function yes(v)
    return v==1 or v==true or v=="1"
end

local function connection()
    local ok,v=pcall(isConnected)
    if not ok then return false,"ERROR" end
    if v==1 or v==0 then return v==1,v==1 and "NUMBER_1" or "NUMBER_0" end
    if v==true or v==false then return v,v and "TRUE" or "FALSE" end
    if v=="1" or v=="0" then return v=="1",v=="1" and "STRING_1" or "STRING_0" end
    return false,"UNKNOWN"
end

local function reset()
    generation=generation+1
    changed,subscribed={},{}
    online,nextCheck=false,0
end

-- Callbacks signal a transition. Only main() polls the connection and subscribes.
function OnDisconnected() reset() end
function OnConnected() reset() end
function OnQuote(cls,symbol)
    if online and cls==board(symbol) then changed[symbol]=os.time() end
end
function OnStop() running=false return 3000 end

local function number(v)
    local n=tonumber((tostring(v):gsub(",", ".")))
    if n and n==n and math.abs(n)<math.huge then return n end
    return nil
end

local function param(cls,symbol,field)
    local ok,p=pcall(getParamEx,cls,symbol,field)
    if ok and type(p)=="table" and yes(p.result) then return number(p.param_value) end
    return nil
end

local function info(field)
    local ok,v=pcall(getInfoParam,field)
    if ok and type(v)=="string" and v:match("^[0-9.:]+$") then return v end
    return ""
end

local function subscribe(list,epoch)
    for _,s in ipairs(list) do
        if epoch~=generation or not running then return end
        local cls=board(s)
        local ok,had=pcall(IsSubscribed_Level_II_Quotes,cls,s)
        if ok and yes(had) then
            subscribed[s]=true
        elseif ok and (had==false or had==0 or had=="0") then
            changed[s]=nil
            local done,sub=pcall(Subscribe_Level_II_Quotes,cls,s)
            subscribed[s]=done and yes(sub)
            if subscribed[s] then owned[s]=true end
        else
            -- Ownership is unknown. Do not unsubscribe a pre-existing terminal book.
            local done,sub=pcall(Subscribe_Level_II_Quotes,cls,s)
            subscribed[s]=done and yes(sub)
        end
        pcall(ParamRequest,cls,s,"LOTSIZE")
    end
    pcall(ParamRequest,"INDX","IMOEX","LAST")
    pcall(ParamRequest,"INDX","IMOEX","PREVPRICE")
end

local function best(levels,bid)
    if type(levels)~="table" then return nil end
    local price,qty
    for _,row in pairs(levels) do
        if type(row)=="table" then
            local p,q=number(row.price),number(row.quantity)
            if p and q and p>0 and q>0 and (not price or (bid and p>price) or (not bid and p<price)) then
                price,qty=p,q
            end
        end
    end
    return price,qty
end

local function book(sym,stamp)
    if not subscribed[sym] then return nil,"NO_SUB" end
    local at=changed[sym]
    if not at then return nil,"WAIT_QUOTE" end
    if stamp-at>15 or stamp<at then return nil,"STALE" end
    local cls=board(sym)
    local ok,t=pcall(getQuoteLevel2,cls,sym)
    if not ok or type(t)~="table" then return nil,"NO_DEPTH" end
    local b,bq=best(t.bid,true)
    local a,aq=best(t.offer,false)
    if not b or not a or a<b then return nil,"NO_DEPTH" end
    local lot=param(cls,sym,"LOTSIZE")
    if not lot or lot<1 then
        local valid,sec=pcall(getSecurityInfo,cls,sym)
        if valid and type(sec)=="table" then lot=number(sec.lot_size) end
    end
    if not lot or lot<1 or lot%1~=0 then return nil,"NO_LOT" end
    return table.concat({sym,at,lot,b,bq,a,aq},";"),"OK"
end

local function snapshot(list)
    local connected,raw=connection()
    if not connected and online then reset() end
    local epoch=generation
    local rows,states,count={},{},0
    local change,serverdate,servertime="","",""
    if connected then
        local first=not online
        online=true
        if first or os.time()>=nextCheck then
            subscribe(list,epoch)
            nextCheck=os.time()+30
        end
        serverdate,servertime=info("TRADEDATE"),info("SERVERTIME")
        local last=param("INDX","IMOEX","LAST")
        local prev=param("INDX","IMOEX","PREVPRICE")
        if last and last>0 and prev and prev>0 then change=last/prev-1 end
        local stamp=os.time()
        for _,s in ipairs(list) do
            if subscribed[s] then count=count+1 end
            local line,state=book(s,stamp)
            states[s]=state
            if line then rows[#rows+1]=line end
        end
        connected,raw=connection()
        if generation~=epoch then connected,raw=false,"TRANSITION" end
        if not connected then
            reset()
            rows,states,count={},{},0
            serverdate,servertime,change="","",""
        end
    end
    local header=table.concat({"ALPHA_V0138",os.time(),connected and 1 or 0,serverdate,servertime,change,
        raw,states.SBER or "OFF",states.SBMM or "OFF",count,#list},";")
    table.insert(rows,1,header)
    local tmp,dest=root.."snapshot.tmp",root.."snapshot.txt"
    local f=assert(io.open(tmp,"w"))
    assert(f:write(table.concat(rows,"\n"),"\nEND\n"))
    assert(f:close())
    -- Windows rename does not overwrite. Python tolerates a short replace gap.
    os.remove(dest)
    assert(os.rename(tmp,dest))
end

function main()
    local list,seen={},{}
    for line in io.lines(root.."watchlist.txt") do
        local sym=line:match("^([A-Z0-9%-]+)%s*$")
        if sym and sym~="SBMM" and not seen[sym] then
            list[#list+1]=sym
            seen[sym]=true
        end
    end
    assert(#list>0 and #list<=100,"Check watchlist")
    list[#list+1]="SBMM"
    local lastError=0
    while running do
        local ok,err=pcall(snapshot,list)
        if not ok and os.time()-lastError>=30 then
            message("Alpha V0138 feed error: "..tostring(err),3)
            lastError=os.time()
        end
        sleep(2000)
    end
    for s,_ in pairs(owned) do pcall(Unsubscribe_Level_II_Quotes,board(s),s) end
end
