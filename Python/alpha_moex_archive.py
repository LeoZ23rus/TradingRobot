
import urllib.request
import urllib.parse
import json
import csv
import os
import sys

from datetime import datetime


# ==========================================
# PROJECT ALPHA
# MODULE: MOEX M1 HISTORY ARCHIVE
# VERSION: 0.1
# SYMBOL: SBER
# SOURCE: MOEX ISS
# MODE: READ ONLY
# ==========================================

DATE_FROM = "2026-08-18"
DATE_TILL = "2026-11-17"

PAGE_SIZE = 500

BASE_URL = (
    "https://iss.moex.com/iss/engines/stock/"
    "markets/shares/boards/TQBR/"
    "securities/SBER/candles.json"
)

OUTPUT_DIR = r"C:\New\TradingRobot\TradingRobotData"

OUTPUT_FILE = os.path.join(
    OUTPUT_DIR,
    "moex_sber_m1.csv"
)

TEMP_FILE = OUTPUT_FILE + ".tmp"


def log(text):
    print(text, flush=True)


def download_page(start):

    params = {
        "from": DATE_FROM,
        "till": DATE_TILL,
        "interval": "1",
        "start": str(start)
    }

    url = BASE_URL + "?" + urllib.parse.urlencode(params)

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "PROJECT-ALPHA/0.1"}
    )

    with urllib.request.urlopen(
        request,
        timeout=40
    ) as response:

        payload = json.loads(
            response.read().decode("utf-8")
        )

    table = payload["candles"]

    columns = table["columns"]
    rows = table["data"]

    return columns, rows


def main():

    log("=" * 55)
    log("PROJECT ALPHA — MOEX M1 ARCHIVE")
    log("=" * 55)

    log("Instrument: SBER")
    log("Period: " + DATE_FROM + " - " + DATE_TILL)

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # Do not overwrite an existing archive.
    if os.path.exists(OUTPUT_FILE):
        log("ERROR: Archive already exists.")
        log("Existing file: " + OUTPUT_FILE)
        log("No files were changed.")
        return

    total = 0
    start = 0

    first_date = None
    last_date = None
    columns = None

    try:

        with open(
            TEMP_FILE,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as file:

            writer = None

            while True:

                page_columns, rows = download_page(start)

                if columns is None:
                    columns = page_columns

                    writer = csv.writer(
                        file,
                        delimiter=";"
                    )

                    writer.writerow(columns)

                elif page_columns != columns:
                    raise ValueError(
                        "MOEX response columns changed."
                    )

                count = len(rows)

                log(
                    f"Page {start}: "
                    f"{count} candles"
                )

                if count == 0:
                    break

                for row in rows:

                    if len(row) != len(columns):
                        raise ValueError(
                            "Invalid row structure."
                        )

                    writer.writerow(row)

                    if first_date is None:
                        first_date = row[6]

                    last_date = row[6]

                total += count
                start += PAGE_SIZE

                file.flush()

                if count < PAGE_SIZE:
                    break

        if total == 0:
            raise ValueError(
                "MOEX returned no candles."
            )

        if not os.path.exists(TEMP_FILE):
            raise FileNotFoundError(TEMP_FILE)

        os.replace(TEMP_FILE, OUTPUT_FILE)

        log("")
        log("=" * 55)
        log("ARCHIVE COMPLETED")
        log("=" * 55)

        log("TOTAL M1 CANDLES: " + str(total))
        log("FIRST CANDLE: " + str(first_date))
        log("LAST CANDLE: " + str(last_date))
        log("COLUMNS: " + str(columns))
        log("OUTPUT: " + OUTPUT_FILE)
        log("FILE SIZE: " + str(os.path.getsize(OUTPUT_FILE)))

        log("=" * 55)

    except Exception as error:

        log("")
        log("ERROR: " + str(error))
        log("Archive was not finalized.")

        if os.path.exists(TEMP_FILE):
            os.remove(TEMP_FILE)

        raise


if __name__ == "__main__":
    main()
