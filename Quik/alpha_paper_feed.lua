-- Project Alpha V0147. Public quotes only. No login, account or order functions.
local root = getScriptPath() .. "\\..\\TradingRobotData\\paper_v0135\\"
local running, changed, owned, subscribed = true, {}, {}, {}
local online, generation, nextCheck = false, 0, 0

local fundClass,indexClass="TQTF","INDX"
local fundMatches,indexMatches="",""
local indexAt,previousReading=nil,nil

local function board(sym)
    return sym=="SBMM" and fundClass or "TQBR"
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
    indexAt,previousReading=nil,nil
    fundMatches,indexMatches="",""
end

-- Callbacks signal a transition. Only main() polls the connection and subscribes.
function OnDisconnected() reset() end
function OnConnected() reset() end
function OnQuote(cls,symbol)
    if online and cls==board(symbol) then changed[symbol]=os.time() end
end
function OnParam(cls,symbol)
    if online and symbol=="IMOEX" and cls==indexClass then indexAt=os.time() end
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

-- Only accept exact instrument/class matches. Report other boards (e.g. REPO)
-- for troubleshooting, but never use their depth as a cash-market book.
local function discover()
    local ok,classes=pcall(getClassesList)
    local candidates="TQTF,TQIF,TQBR,INDX,"..(ok and type(classes)=="string" and classes or "")
    local checked,funds,indices={},{},{}
    local fund,idx,alternative
    for cls in candidates:gmatch("[^,]+") do
        if not checked[cls] and #cls<=32 and cls:match("^[A-Za-z0-9_%-]+$") then
            checked[cls]=true
            local function has(symbol)
                local success,t=pcall(getSecurityInfo,cls,symbol)
                return success and type(t)=="table" and t.code==symbol and t.class_code==cls
            end
            if has("SBMM") then
                funds[#funds+1]=cls
                if cls=="TQTF" or cls=="TQIF" or cls=="TQBR" then
                    fund=fund or cls
                    if cls~=fundClass then alternative=alternative or cls end
                    if cls==fundClass and subscribed.SBMM then fund=cls end
                end
            end
            if has("IMOEX") then
                indices[#indices+1]=cls
                if not idx and (cls:find("IND",1,true) or cls:find("NDX",1,true)) then idx=cls end
            end
        end
    end
    fundMatches,indexMatches=table.concat(funds,","),table.concat(indices,",")
    if subscribed.SBMM==false and alternative then fund=alternative end
    fund,idx=fund or "TQTF",idx or "INDX"
    if fund~=fundClass then
        changed.SBMM,subscribed.SBMM=nil,nil
        fundClass=fund
    end
    if idx~=indexClass then
        indexAt,previousReading=nil,nil
        indexClass=idx
    end
end

local function subscribe(list,epoch)
    discover()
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
            if subscribed[s] then owned[cls..":"..s]={cls,s} end
        else
            -- Ownership is unknown. Do not unsubscribe a pre-existing terminal book.
            local done,sub=pcall(Subscribe_Level_II_Quotes,cls,s)
            subscribed[s]=done and yes(sub)
        end
        pcall(ParamRequest,cls,s,"LOTSIZE")
    end
    for _,field in ipairs({"CURRENTVALUE","LASTVALUE","LAST","PREVPRICE"}) do
        pcall(ParamRequest,indexClass,"IMOEX",field)
    end
end

local function indexValues(stamp)
    local function positive(field)
        local n=param(indexClass,"IMOEX",field)
        if n and n>0 then return n end
    end
    -- Never mix the current level from one pair with the close from another.
    local current,close=positive("CURRENTVALUE"),positive("LASTVALUE")
    local source="CURRENTVALUE/LASTVALUE"
    if not current or not close then
        local last,prev=positive("LAST"),positive("PREVPRICE")
        if (last and prev) or (not current and not close and (last or prev)) then
            current,close,source=last,prev,"LAST/PREVPRICE"
        end
    end
    local state,move="OK",""
    if current then
        if previousReading and previousReading.source==source and previousReading.value~=current then
            indexAt=stamp
        end
        previousReading={source=source,value=current}
    end
    if not current and not close then state="NO_VALUES"
    elseif not current then state="NO_CURRENT"
    elseif not close then state="NO_CLOSE"
    elseif not indexAt then state="WAIT_PARAM"
    elseif stamp-indexAt>15 or stamp<indexAt then state="STALE"
    else move=current/close-1 end
    return move,{source,current or "",close or "",state,indexAt or ""}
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
        if valid and type(sec)=="table" and sec.code==sym and sec.class_code==cls then
            lot=number(sec.lot_size)
        end
    end
    if not lot or lot<1 or lot%1~=0 then return nil,"NO_LOT" end
    return table.concat({sym,at,lot,b,bq,a,aq},";"),"OK"
end

-- Windows may refuse to unlink a file open in another process, and
-- os.rename does not replace it. Keep the last publication untouched.
-- Only finalized .txt files are visible to Python, never the .tmp files.
local lastSlot=nil

local function existingSlot()
    local newest,selected=-1,0
    for i=1,3 do
        local f=io.open(root.."snapshot."..i..".txt","r")
        if f then
            local header=f:read("*l")
            f:close()
            local stamp=header and tonumber(header:match("^ALPHA_V0147;(%d+);"))
            if stamp and stamp>newest then newest,selected=stamp,i end
        end
    end
    return selected
end

local function writeSlot(slot,body)
    local name=root.."snapshot."..slot
    local tmp,dest=name..".tmp",name..".txt"
    local f,err=io.open(tmp,"w")
    if not f then return nil,err end
    local written,problem=f:write(body)
    local closed,closeError=f:close()
    if not written or not closed then
        os.remove(tmp)
        return nil,problem or closeError
    end
    local removed,why,code=os.remove(dest)
    -- ENOENT (2) is normal for a new slot.
    if not removed and code and code~=2 then
        os.remove(tmp)
        return nil,why
    end
    local ok,reason=os.rename(tmp,dest)
    if not ok then os.remove(tmp) end
    return ok,reason
end

local function publish(body)
    if lastSlot==nil then lastSlot=existingSlot() end
    local errors={}
    for offset=1,3 do
        local slot=(lastSlot+offset-1)%3+1
        if slot~=lastSlot then
            local ok,err=writeSlot(slot,body)
            if ok then lastSlot=slot return end
            errors[#errors+1]=slot.." "..tostring(err)
        end
    end
    error("no writable snapshot slot: "..table.concat(errors,", "))
end

local function snapshot(list)
    local connected,raw=connection()
    if not connected and online then reset() end
    local epoch=generation
    local rows,states,count={},{},0
    local change,serverdate,servertime="","",""
    local indexData,stamp
    if connected then
        local first=not online
        online=true
        if first or os.time()>=nextCheck then
            subscribe(list,epoch)
            nextCheck=os.time()+30
        end
        serverdate,servertime=info("TRADEDATE"),info("SERVERTIME")
        stamp=os.time()
        change,indexData=indexValues(stamp)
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
    local header=table.concat({"ALPHA_V0147",stamp or os.time(),connected and 1 or 0,serverdate,servertime,change,
        raw,states.SBER or "OFF",states.SBMM or "OFF",count,#list,
        fundClass,indexClass,fundMatches,indexMatches,
        table.concat(connected and indexData or {"","","","OFF",""},";")},";")
    table.insert(rows,1,header)
    publish(table.concat(rows,"\n").."\nEND\n")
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
    table.insert(list,1,"SBMM")
    local lastError=0
    while running do
        local ok,err=pcall(snapshot,list)
        if not ok and os.time()-lastError>=30 then
            message("Alpha V0147 feed error: "..tostring(err),3)
            lastError=os.time()
        end
        sleep(2000)
    end
    for _,pair in pairs(owned) do pcall(Unsubscribe_Level_II_Quotes,pair[1],pair[2]) end
end
