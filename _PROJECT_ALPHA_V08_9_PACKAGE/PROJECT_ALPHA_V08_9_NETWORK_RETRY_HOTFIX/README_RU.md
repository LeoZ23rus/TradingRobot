# PROJECT ALPHA — Network Retry Hotfix

## Причина
В пакетной загрузке CORE 39 MOEX ISS оборвал HTTP-соединение с сообщением `Remote end closed connection without response`. В старом движке `http.client.RemoteDisconnected` не входил в список перехватываемых временных сетевых ошибок, поэтому загрузка останавливалась сразу, хотя ранее записанные страницы checkpoint были сохранены.

## Что исправлено
- Добавлен перехват `http.client.HTTPException` и `OSError`, включая `RemoteDisconnected` и разрывы TCP.
- Повторные попытки увеличены с 4 до 7 (6 повторов после первой попытки).
- Экспоненциальная пауза: 2, 4, 8, 16, 32, до 60 секунд.
- При HTTP 408/425/429/500/502/503/504 повтор остаётся разрешён; постоянные HTTP-ошибки не маскируются.
- Схема данных, имена CSV, каталог, checkpoint-формат и VERSION=0.1 не менялись. Старые страницы GAZP и уже загруженные страницы LKOH совместимы.
- Рекомендуемый `--request-delay` для дальнейшей пакетной загрузки: 1.0 секунды.

## Установка
Скопировать `Python\alpha_moex_multistock_history_v01.py` в `C:\New\TradingRobot\Python`, предварительно сделав резервную копию текущего файла.

## Проверка
```powershell
python .\tests\alpha_moex_history_retry_v01_quality.py --self-test
```
Тест имитирует два `RemoteDisconnected`, затем успешный ответ; отдельный случай проверяет ограничение количества повторов. Реальный MOEX не вызывается.

## Продолжение загрузки
Использовать прежний watchlist CORE 39 и тот же период. Движок сам валидирует последовательность кэшированных страниц и начинает с первого отсутствующего offset. Не удалять `raw_m1_pages`.

```powershell
$Root = "C:\New\TradingRobot"
$Data = "$Root\TradingRobotData"
$PythonDir = "$Root\Python"
$History = "$Data\alpha_multistock_history_v01\20260825_20261122"
$Watchlist = "$Data\alpha_moex_universe_rank_v03_20261123\alpha_moex_signal_scan_watchlist_v03.csv"
$Rows = Import-Csv -LiteralPath $Watchlist -Delimiter ';'
$Symbols = @($Rows | Where-Object { $_.universe_tier -eq "CORE_LIQUIDITY" } | Select-Object -ExpandProperty secid -Unique)
if ($Symbols.Count -ne 39) { throw "Expected 39 symbols, got $($Symbols.Count)" }
$Engine = "$PythonDir\alpha_moex_multistock_history_v01.py"
$Logs = "$History\logs"
New-Item -ItemType Directory -Path $Logs -Force | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Log = "$Logs\core39_engine_retry_$Stamp.txt"
$Args = @("--run", "--symbols") + $Symbols + @("--board", "TQBR", "--date-from", "2026-08-25", "--date-till", "2026-11-22", "--request-delay", "1.0")
Start-Transcript -Path $Log -Force
try { & python $Engine @Args; $Code = $LASTEXITCODE }
finally { Stop-Transcript | Out-Null }
if ($Code -ne 0) { throw "Engine failed with exit code $Code. Checkpoints retained; inspect $Log" }
Write-Host "CORE39 DOWNLOAD ENGINE COMPLETED" -ForegroundColor Green
```

## Важно
Успешное завершение движка подтверждает получение и сборку истории, но не означает, что все 39 наборов уже прошли независимый QA или Session-Aware слой. Это отдельные следующие этапы. Никаких QUIK-заявок этот модуль не отправляет.
