
-- ==========================================
-- PROJECT ALPHA
-- MODULE: HISTORICAL DATA EXPORTER
-- VERSION: 0.2
-- SYMBOL: SBER
-- TIMEFRAME: 5 MINUTES
-- HISTORY: 90 CALENDAR DAYS
-- MODE: READ ONLY
-- ==========================================

CLASS_CODE = "TQBR"
SEC_CODE = "SBER"

HISTORY_DAYS = 90
LOAD_TIMEOUT_SECONDS = 120
STABLE_SECONDS = 5

DATA_FILE =
    "C:\\New\\TradingRobot\\TradingRobotData\\candles.csv"

running = true


local function log_message(text)
    message(tostring(text))
end


local function is_valid_number(value)
    return type(value) == "number"
        and value == value
        and value ~= math.huge
        and value ~= -math.huge
end


local function format_datetime(t)
    if type(t) ~= "table" then
        return nil
    end

    if not t.year or not t.month or not t.day
        or not t.hour or not t.min or not t.sec then
        return nil
    end

    return string.format(
        "%04d-%02d-%02d %02d:%02d:%02d",
        t.year, t.month, t.day,
        t.hour, t.min, t.sec
    )
end


local function export_candles(ds)

    local file, error_message =
        io.open(DATA_FILE, "w")

    if not file then
        log_message(
            "ERROR: cannot open CSV: "
            .. tostring(error_message)
        )
        return false
    end

    file:write(
        "datetime;symbol;interval;open;high;low;close;volume\n"
    )

    local cutoff =
        os.time() - HISTORY_DAYS * 24 * 60 * 60

    local exported = 0
    local skipped = 0

    local size = ds:Size()

    for i = 1, size do

        local t = ds:T(i)

        if type(t) == "table" then

            local candle_time = os.time({
                year = t.year,
                month = t.month,
                day = t.day,
                hour = t.hour,
                min = t.min,
                sec = t.sec
            })

            if candle_time and candle_time >= cutoff then

                local o = ds:O(i)
                local h = ds:H(i)
                local l = ds:L(i)
                local c = ds:C(i)
                local v = ds:V(i)

                local datetime = format_datetime(t)

                if datetime
                    and is_valid_number(o)
                    and is_valid_number(h)
                    and is_valid_number(l)
                    and is_valid_number(c)
                    and is_valid_number(v) then

                    file:write(string.format(
                        "%s;%s;5;%.10g;%.10g;%.10g;%.10g;%.10g\n",
                        datetime,
                        SEC_CODE,
                        o, h, l, c, v
                    ))

                    exported = exported + 1

                else
                    skipped = skipped + 1
                end
            end
        else
            skipped = skipped + 1
        end
    end

    file:close()

    log_message("Historical export completed.")
    log_message("Available candles: " .. tostring(size))
    log_message("Exported candles: " .. tostring(exported))
    log_message("Skipped candles: " .. tostring(skipped))
    log_message("Output: " .. DATA_FILE)

    return true
end


function main()

    log_message("PROJECT ALPHA — HISTORICAL DATA")
    log_message("Creating SBER 5-minute data source...")

    local ds, error_description = CreateDataSource(
        CLASS_CODE,
        SEC_CODE,
        INTERVAL_M5
    )

    if ds == nil then
        log_message(
            "ERROR: CreateDataSource failed: "
            .. tostring(error_description)
        )
        return
    end

    ds:SetEmptyCallback()

    log_message("Waiting for historical data...")

    local last_size = -1
    local stable_ticks = 0
    local max_ticks = LOAD_TIMEOUT_SECONDS * 10
    local stable_required = STABLE_SECONDS * 10

    for tick = 1, max_ticks do

        if not running then
            break
        end

        local current_size = ds:Size()

        if current_size > 0 and current_size == last_size then
            stable_ticks = stable_ticks + 1
        else
            stable_ticks = 0
        end

        last_size = current_size

        if stable_ticks >= stable_required then
            break
        end

        sleep(100)
    end

    local final_size = ds:Size()

    if final_size == 0 then
        log_message("ERROR: no historical candles received.")
        ds:Close()
        return
    end

    log_message(
        "Data source contains "
        .. tostring(final_size)
        .. " candles."
    )

    log_message("DIAGNOSTIC: LAST 15 SOURCE CANDLES")

    local first_index = math.max(1, final_size - 14)

    for i = first_index, final_size do

        local t = ds:T(i)

        if type(t) == "table" then

            local datetime = format_datetime(t)

            log_message(
                "INDEX=" .. tostring(i)
                .. " TIME=" .. tostring(datetime)
                .. " CLOSE=" .. tostring(ds:C(i))
                .. " VOLUME=" .. tostring(ds:V(i))
            )

        else
            log_message(
                "INDEX=" .. tostring(i)
                .. " TIME UNAVAILABLE"
            )
        end
    end

    log_message("DIAGNOSTIC COMPLETE")

    log_message("Starting historical CSV export...")

    local export_ok = export_candles(ds)

    ds:Close()

    log_message("Data source closed.")

    if export_ok then
        log_message("EXPORT FINISHED SUCCESSFULLY.")
    else
        log_message("EXPORT FAILED.")
    end

    log_message("No trading operations were performed.")
end


function OnStop()
    running = false
end
