-- ==========================================
-- PROJECT ALPHA
-- MODULE: MARKET DATA
-- VERSION: 0.3
-- MODE: READ ONLY
-- ==========================================

-- INSTRUMENT SETTINGS

CLASS_CODE = "TQBR"
SEC_CODE = "SBER"

-- PROJECT DATA PATH

DATA_PATH = "C:\\New\\TradingRobot\\TradingRobotData\\quotes.csv"

-- SETTINGS

is_run = true
csv_file = nil

COLLECTION_INTERVAL = 5000

-- ==========================================
-- GET MARKET PARAMETER
-- ==========================================

function get_value(param)

    local result = getParamEx(
        CLASS_CODE,
        SEC_CODE,
        param
    )

    if result == nil then
        return nil
    end

    local value = tonumber(result.param_value)

    if value == nil or value <= 0 then
        return nil
    end

    return value

end

-- ==========================================
-- MAIN FUNCTION
-- ==========================================

function main()

    message(
        "PROJECT ALPHA: QUOTES MODULE STARTING",
        1
    )

    -- CHECK CONNECTION

    if isConnected() ~= 1 then

        message(
            "ERROR: QUIK DISCONNECTED",
            3
        )

        return

    end

    -- REQUEST MARKET PARAMETERS

    local params = {
        "LAST",
        "BID",
        "OFFER"
    }

    for i = 1, #params do

        local ok = ParamRequest(
            CLASS_CODE,
            SEC_CODE,
            params[i]
        )

        if ok == false then

            message(
                "WARNING: PARAM REQUEST FAILED: "
                .. params[i],
                2
            )

        end

    end

    -- OPEN CSV FILE

    local file_error

    csv_file, file_error = io.open(
        DATA_PATH,
        "a"
    )

    if csv_file == nil then

        message(
            "FILE ERROR: " .. tostring(file_error),
            3
        )

        return

    end

    -- WRITE CSV HEADER

    if csv_file:seek("end") == 0 then

        csv_file:write(
            "datetime;symbol;last;bid;ask\n"
        )

        csv_file:flush()

    end

    message(
        "PROJECT ALPHA: DATA COLLECTION ACTIVE",
        1
    )

    -- ======================================
    -- DATA COLLECTION LOOP
    -- ======================================

    while is_run do

        if isConnected() == 1 then

            local last = get_value("LAST")
            local bid = get_value("BID")
            local ask = get_value("OFFER")

            if last ~= nil then

                local timestamp = os.date(
                    "%Y-%m-%d %H:%M:%S"
                )

                local bid_text = ""
                local ask_text = ""

                if bid ~= nil then
                    bid_text = tostring(bid)
                end

                if ask ~= nil then
                    ask_text = tostring(ask)
                end

                local line =
                    timestamp .. ";" ..
                    SEC_CODE .. ";" ..
                    tostring(last) .. ";" ..
                    bid_text .. ";" ..
                    ask_text .. "\n"

                csv_file:write(line)
                csv_file:flush()

            end

        end

        sleep(COLLECTION_INTERVAL)

    end

end

-- ==========================================
-- STOP FUNCTION
-- ==========================================

function OnStop()

    is_run = false

    if csv_file ~= nil then

        csv_file:close()
        csv_file = nil

    end

    CancelParamRequest(
        CLASS_CODE,
        SEC_CODE,
        "LAST"
    )

    CancelParamRequest(
        CLASS_CODE,
        SEC_CODE,
        "BID"
    )

    CancelParamRequest(
        CLASS_CODE,
        SEC_CODE,
        "OFFER"
    )

    message(
        "PROJECT ALPHA: QUOTES MODULE STOPPED",
        1
    )

end