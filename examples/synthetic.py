"""Regenerate the deliberately fictional quote tapes in examples/demo."""
import csv
import hashlib
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DEMO = Path(__file__).parent / "demo"
DAY = "2030-01-03"
SYMBOL = "SPXW  300103C04000000"
OPEN = int(datetime.fromisoformat(DAY + "T09:30").replace(
    tzinfo=ZoneInfo("America/New_York")).timestamp())


def write(name, header, rows):
    path = DEMO / name
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(header.split())
        writer.writerows(rows)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(second, bid, ask, size, rtype):
    return ((OPEN + second) * 10**9, SYMBOL, rtype, f"{bid:.2f}", f"{ask:.2f}", 4, size)


def generate():
    DEMO.mkdir(exist_ok=True)
    write("sessions.csv", "date", [[DAY], ["2030-01-04"]])
    write("signals.csv", "date minute accel side strike", [[DAY, 63, 65, 1, 4000]])
    write("pm.csv", "date spx", [[DAY, "4020.00"]])
    header = "ts_recv symbol rtype bid_px_00 ask_px_00 bid_sz_00 ask_sz_00"
    minutes = []
    for minute in range(1, 391):
        if minute <= 65:
            bid = 9.30
        elif minute <= 72:
            bid = [8.70, 9.10, 9.80, 10.00, 10.10, 12.00, 16.00][minute - 66]
        else:
            bid = 20.00
        minutes.append(snapshot(minute * 60, bid, bid + .10, 1 if minute == 65 else 5, 193))
    seconds = [snapshot(3900, 9.30, 9.40, 1, 192), snapshot(3901, 9.90, 10.00, 5, 192),
               snapshot(3960, 8.70, 8.80, 5, 192), snapshot(3961, 8.70, 8.80, 5, 192)]
    a = write("minutes.csv", header, minutes)
    b = write("seconds.csv", header, seconds)
    write("inventory.csv", "symbol schema file sha256",
          [[SYMBOL, "cbbo-1m", "minutes.csv", a], [SYMBOL, "cbbo-1s", "seconds.csv", b]])


if __name__ == "__main__":
    generate()
