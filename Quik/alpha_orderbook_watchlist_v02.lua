-- =====================================================================
-- PROJECT ALPHA — QUIK MULTI-INSTRUMENT LEVEL II PILOT
-- Version: 0.2
-- Instruments: SBER, GAZP, LKOH, OZON, T / TQBR
-- Mode: READ ONLY. No transactions/orders are sent.
--
-- Purpose:
--   Collect synchronized-in-cadence order-book snapshots for a small
--   high-turnover pilot basket after SBER Level II access was verified.
--
-- Safety:
--   * Five instruments only; no dynamic expansion.
--   * Lot sizes are read from QUIK getParamEx(..., "LOTSIZE").
--   * Existing subscriptions are not unsubscribed by this script.
--   * Only subscriptions created by this script are released on exit.
--   * Existing output with a different header is never overwritten.
-- =====================================================================

WATCHLIST = {
    { class_code = "TQBR", sec_code = "SBER" },
    { class_code = "TQBR", sec_code = "GAZP" },
    { class_code = "TQBR", sec_code = "LKOH" },
    { class_code = "TQBR", sec_code = "OZON" },
    { class_code = "TQBR", sec_code = "T" },
}

DATA_PATH = "C:\\New\\TradingRobot\\TradingRobotData\\alpha_orderbook_watchlist_v02.csv"

SAMPLE_INTERVAL_MS = 5000
MAX_SAMPLES = 60
MAX_LEVELS_TO_READ = 100
OUTPUT_LEVELS = 5
SUBSCRIPTION_WARMUP_MS = 5000

is_run = true
csv_file = nil
sample_count = 0
RUN_ID = os.date("%Y%m%d_%H%M%S")

CSV_HEADER = "run_id;sample_no;local_timestamp;server_date;server_time;class_code;secid;lot_size;subscription_state;book_status;bid_count_reported;offer_count_reported;bid_levels_parsed;offer_levels_parsed;best_bid;best_bid_lots;best_ask;best_ask_lots;mid_price;spread_abs;spread_bps;bid_top5_lots;offer_top5_lots;bid_top5_shares;offer_top5_shares;bid_top5_notional_rub;offer_top5_notional_rub;depth_imbalance_notional;read_error;bid1_price;bid1_lots;bid2_price;bid2_lots;bid3_price;bid3_lots;bid4_price;bid4_lots;bid5_price;bid5_lots;offer1_price;offer1_lots;offer2_price;offer2_lots;offer3_price;offer3_lots;offer4_price;offer4_lots;offer5_price;offer5_lots"
CSV_COLUMN_COUNT = 49

local function trim(value)
    if value == nil then return "" end
    return (tostring(value):gsub("^%s+", ""):gsub("%s+$", ""))
end

local function to_number(value)
    if value == nil then return nil end
    local text = trim(value)
    if text == "" then return nil end
    text = text:gsub(",", ".")
    return tonumber(text)
end

local function fmt(value)
    if value == nil or value ~= value then return "" end
    local text = string.format("%.10f", value)
    text = text:gsub("0+$", ""):gsub("%.$", "")
    return text
end

local function csv_text(value)
    -- string.gsub returns (text, replacement_count). Parentheses force one return value.
    return (trim(value):gsub("[;\r\n]", " "))
end

local function safe_info_param(name)
    if type(getInfoParam) ~= "function" then return "" end
    local ok, value = pcall(getInfoParam, name)
    if not ok or value == nil then return "" end
    return trim(value)
end

local function get_lot_size(class_code, sec_code)
    if type(getParamEx) ~= "function" then
        return nil, "getParamEx_UNAVAILABLE"
    end
    local ok, result = pcall(getParamEx, class_code, sec_code, "LOTSIZE")
    if not ok then return nil, "LOTSIZE_QUERY_FAILED: " .. tostring(result) end
    if type(result) ~= "table" then return nil, "LOTSIZE_RESULT_NOT_TABLE" end
    local lot = to_number(result.param_value)
    if lot == nil or lot <= 0 then
        return nil, "INVALID_LOTSIZE: " .. tostring(result.param_value)
    end
    return lot, nil
end

local function get_subscription_state(item)
    if type(IsSubscribed_Level_II_Quotes) ~= "function" then
        return "CHECK_FUNCTION_UNAVAILABLE"
    end
    local ok, result = pcall(IsSubscribed_Level_II_Quotes, item.class_code, item.sec_code)
    if not ok then return "CHECK_ERROR" end
    if result == true or result == 1 then return "SUBSCRIBED" end
    if result == false or result == 0 then return "NOT_SUBSCRIBED" end
    return "UNKNOWN"
end

local function count_levels(raw_count, side_table)
    local count = to_number(raw_count)
    if count ~= nil then
        if count < 0 then return 0 end
        return math.floor(count + 0.000001)
    end
    if type(side_table) == "table" then
        local max_index = 0
        for key, _ in pairs(side_table) do
            if type(key) == "number" and key > max_index then max_index = key end
        end
        return max_index
    end
    return 0
end

local function parse_side(side_table, reported_count, is_bid)
    local levels = {}
    if type(side_table) ~= "table" then return levels end
    local limit = math.min(reported_count, MAX_LEVELS_TO_READ)
    if limit <= 0 then return levels end

    for index = 1, limit do
        local row = side_table[index]
        if type(row) == "table" then
            local price = to_number(row.price)
            local quantity = to_number(row.quantity)
            if price ~= nil and quantity ~= nil and price > 0 and quantity > 0 then
                levels[#levels + 1] = { price = price, quantity = quantity }
            end
        end
    end

    table.sort(levels, function(a, b)
        if is_bid then return a.price > b.price end
        return a.price < b.price
    end)
    return levels
end

local function sum_top_levels(levels, lot_size)
    local lots, shares, notional = 0, 0, 0
    local limit = math.min(#levels, OUTPUT_LEVELS)
    for i = 1, limit do
        local q_lots = levels[i].quantity
        local q_shares = q_lots * lot_size
        lots = lots + q_lots
        shares = shares + q_shares
        notional = notional + levels[i].price * q_shares
    end
    return lots, shares, notional
end

local function ensure_csv_open()
    local header_fields = 1
    for _ in CSV_HEADER:gmatch(";") do header_fields = header_fields + 1 end
    if header_fields ~= CSV_COLUMN_COUNT then
        return false, "Internal CSV header field count mismatch: " .. tostring(header_fields)
    end

    local err
    csv_file, err = io.open(DATA_PATH, "a+")
    if csv_file == nil then return false, "Cannot open output CSV: " .. tostring(err) end

    local size = csv_file:seek("end")
    if size == 0 then
        local ok, write_err = csv_file:write(CSV_HEADER .. "\n")
        if not ok then return false, "Cannot write CSV header: " .. tostring(write_err) end
        local flush_ok, flush_err = csv_file:flush()
        if not flush_ok then return false, "Cannot flush CSV header: " .. tostring(flush_err) end
    else
        csv_file:seek("set", 0)
        local existing_header = csv_file:read("*l")
        if existing_header ~= CSV_HEADER then
            return false, "Existing CSV header mismatch; refusing to append"
        end
        csv_file:seek("end")
    end
    return true, nil
end

local function build_snapshot(item, book, read_ok, read_error, subscription_state, sample_no)
    local bid_count, offer_count = 0, 0
    local bids, offers = {}, {}
    local book_status = "READ_ERROR"

    if not read_ok then
        book_status = "READ_ERROR"
    elseif type(book) ~= "table" then
        book_status = "BOOK_NOT_READY"
    else
        bid_count = count_levels(book.bid_count, book.bid)
        offer_count = count_levels(book.offer_count, book.offer)
        bids = parse_side(book.bid, bid_count, true)
        offers = parse_side(book.offer, offer_count, false)

        if bid_count > 0 and #bids == 0 then
            book_status = "INVALID_LEVELS"
        elseif offer_count > 0 and #offers == 0 then
            book_status = "INVALID_LEVELS"
        elseif #bids == 0 and #offers == 0 then
            book_status = "EMPTY_BOOK"
        elseif #bids == 0 or #offers == 0 then
            book_status = "ONE_SIDED"
        else
            local best_bid = bids[1].price
            local best_ask = offers[1].price
            if best_ask < best_bid then book_status = "CROSSED_BOOK"
            elseif best_ask == best_bid then book_status = "LOCKED_BOOK"
            else book_status = "VALID" end
        end
    end

    local best_bid = (#bids > 0) and bids[1].price or nil
    local best_bid_lots = (#bids > 0) and bids[1].quantity or nil
    local best_ask = (#offers > 0) and offers[1].price or nil
    local best_ask_lots = (#offers > 0) and offers[1].quantity or nil

    local mid, spread, spread_bps = nil, nil, nil
    if best_bid ~= nil and best_ask ~= nil and best_ask >= best_bid then
        mid = (best_bid + best_ask) / 2.0
        spread = best_ask - best_bid
        if mid > 0 then spread_bps = spread / mid * 10000.0 end
    end

    local bid_lots, bid_shares, bid_notional = sum_top_levels(bids, item.lot_size)
    local offer_lots, offer_shares, offer_notional = sum_top_levels(offers, item.lot_size)
    local imbalance = nil
    if (bid_notional + offer_notional) > 0 then
        imbalance = (bid_notional - offer_notional) / (bid_notional + offer_notional)
    end

    local columns = {
        RUN_ID, tostring(sample_no), os.date("%Y-%m-%d %H:%M:%S"),
        csv_text(safe_info_param("TRADEDATE")), csv_text(safe_info_param("SERVERTIME")),
        item.class_code, item.sec_code, fmt(item.lot_size), subscription_state, book_status,
        tostring(bid_count), tostring(offer_count), tostring(#bids), tostring(#offers),
        fmt(best_bid), fmt(best_bid_lots), fmt(best_ask), fmt(best_ask_lots),
        fmt(mid), fmt(spread), fmt(spread_bps), fmt(bid_lots), fmt(offer_lots),
        fmt(bid_shares), fmt(offer_shares), fmt(bid_notional), fmt(offer_notional),
        fmt(imbalance), csv_text(read_error)
    }

    for i = 1, OUTPUT_LEVELS do
        columns[#columns + 1] = bids[i] and fmt(bids[i].price) or ""
        columns[#columns + 1] = bids[i] and fmt(bids[i].quantity) or ""
    end
    for i = 1, OUTPUT_LEVELS do
        columns[#columns + 1] = offers[i] and fmt(offers[i].price) or ""
        columns[#columns + 1] = offers[i] and fmt(offers[i].quantity) or ""
    end
    if #columns ~= CSV_COLUMN_COUNT then
        return nil, "CSV_COLUMN_COUNT_MISMATCH: expected " .. tostring(CSV_COLUMN_COUNT) .. ", got " .. tostring(#columns)
    end
    return table.concat(columns, ";"), nil
end

local function write_snapshot(line)
    if csv_file == nil then return false, "CSV is not open" end
    local ok, err = csv_file:write(line .. "\n")
    if not ok then return false, "CSV write failed: " .. tostring(err) end
    local flush_ok, flush_err = csv_file:flush()
    if not flush_ok then return false, "CSV flush failed: " .. tostring(flush_err) end
    return true, nil
end

local function cleanup()
    for _, item in ipairs(WATCHLIST) do
        if item.owned_subscription then
            if type(Unsubscribe_Level_II_Quotes) == "function" then
                pcall(Unsubscribe_Level_II_Quotes, item.class_code, item.sec_code)
            end
            item.owned_subscription = false
        end
    end
    if csv_file ~= nil then
        pcall(function() csv_file:flush() end)
        pcall(function() csv_file:close() end)
        csv_file = nil
    end
end

local function prepare_watchlist()
    for _, item in ipairs(WATCHLIST) do
        local lot, lot_error = get_lot_size(item.class_code, item.sec_code)
        if lot == nil then
            return false, item.sec_code .. ": " .. tostring(lot_error)
        end
        item.lot_size = lot
        item.owned_subscription = false
    end

    for _, item in ipairs(WATCHLIST) do
        if get_subscription_state(item) ~= "SUBSCRIBED" then
            if type(Subscribe_Level_II_Quotes) ~= "function" then
                return false, "Subscribe_Level_II_Quotes unavailable"
            end
            local ok, result = pcall(Subscribe_Level_II_Quotes, item.class_code, item.sec_code)
            if not ok or result ~= true then
                return false, item.sec_code .. ": subscription failed: " .. tostring(result)
            end
            item.owned_subscription = true
        end
    end
    return true, nil
end

function main()
    message("PROJECT ALPHA: MULTI-INSTRUMENT LEVEL II PILOT STARTING", 1)

    if type(isConnected) ~= "function" or isConnected() ~= 1 then
        message("ERROR: QUIK IS NOT CONNECTED", 3)
        return
    end

    local ready, prepare_error = prepare_watchlist()
    if not ready then
        message("ERROR: WATCHLIST PREPARATION FAILED: " .. tostring(prepare_error), 3)
        cleanup()
        return
    end

    local file_ok, file_error = ensure_csv_open()
    if not file_ok then
        message("ERROR: " .. tostring(file_error), 3)
        cleanup()
        return
    end

    message("Subscribed/verified instruments: 5", 1)
    message("Waiting for initial Level II delivery...", 1)
    sleep(SUBSCRIPTION_WARMUP_MS)

    for sample_no = 1, MAX_SAMPLES do
        if not is_run then break end

        for _, item in ipairs(WATCHLIST) do
            if not is_run then break end
            local read_ok, book_or_error = pcall(getQuoteLevel2, item.class_code, item.sec_code)
            local book, read_error = nil, ""
            if read_ok then book = book_or_error else read_error = tostring(book_or_error) end

            local line, snapshot_error = build_snapshot(
                item, book, read_ok, read_error,
                get_subscription_state(item), sample_no
            )
            if line == nil then
                message("ERROR: " .. tostring(snapshot_error), 3)
                is_run = false
                break
            end
            local saved, save_error = write_snapshot(line)
            if not saved then
                message("ERROR: " .. tostring(save_error), 3)
                is_run = false
                break
            end
        end

        sample_count = sample_no
        if sample_no == 1 or sample_no % 12 == 0 then
            message("ORDERBOOK PILOT: cycle " .. tostring(sample_no) .. "/" .. tostring(MAX_SAMPLES), 1)
        end
        if is_run and sample_no < MAX_SAMPLES then sleep(SAMPLE_INTERVAL_MS) end
    end

    cleanup()
    message("PROJECT ALPHA: MULTI-INSTRUMENT LEVEL II PILOT FINISHED. CYCLES=" .. tostring(sample_count), 1)
    message("OUTPUT: " .. DATA_PATH, 1)
end

function OnStop()
    is_run = false
    cleanup()
    message("PROJECT ALPHA: MULTI-INSTRUMENT LEVEL II PILOT STOPPED", 1)
end
