
-- ==========================================
-- PROJECT ALPHA
-- Первый тестовый скрипт для QUIK
-- Режим: только чтение, без торговли
-- ==========================================

-- Главная функция скрипта
function main()

    -- Проверяем подключение QUIK к серверу
    local connection = isConnected()

    -- Получаем версию терминала
    local version = getInfoParam("VERSION")

    -- Формируем результат проверки
    local result = "PROJECT ALPHA\n"

    result = result .. "QUIK version: "
    result = result .. tostring(version) .. "\n"

    result = result .. "Connection: "

    if connection == 1 then
        result = result .. "CONNECTED"
    else
        result = result .. "DISCONNECTED"
    end

    -- Показываем результат в QUIK
    message(result, 1)

end