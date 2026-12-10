"""Local data for the Liquid Plasma cards. No network requests."""

import configparser
import datetime as dt
import getpass
import os
import socket
import time
from pathlib import Path


def desktop_sample(snapshot):
    cpu = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    memory = {line.split(":")[0]: int(line.split()[1])
              for line in Path("/proc/meminfo").read_text().splitlines()}
    network = [line.partition(":") for line in Path("/proc/net/dev").read_text().splitlines()[2:]]
    counters = [list(map(int, fields.split())) for name, _, fields in network if name.strip() != "lo"]
    gpu = None
    for path in Path("/sys/class/drm").glob("card*/device/gpu_busy_percent"):
        try:
            gpu = int(path.read_text())
            break
        except (OSError, ValueError):
            continue
    config = configparser.ConfigParser(interpolation=None)
    home = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    try:
        config.read(home / "liquid-plasma-weather.ini")
    except configparser.Error:
        config.clear()
    weather = config["Liquid%20Plasma%20Weather"] if config.has_section("Liquid%20Plasma%20Weather") else {}
    now = dt.datetime.now()
    upcoming = []
    for lesson in snapshot.get("universityLessons") or ():
        if lesson.get("status") != "scheduled":
            continue
        try:
            start = dt.datetime.fromisoformat(f'{lesson["date"]}T{lesson["start"]}')
            end = dt.datetime.fromisoformat(f'{lesson["date"]}T{lesson["end"]}')
            if end > now:
                label = f"{start:%H:%M} – {end:%H:%M}"
                if start.date() != now.date():
                    label = f"{start:%d.%m}  {label}"
                upcoming.append((start, {"title": lesson["subject"], "time": label}))
        except (KeyError, ValueError):
            continue
    upcoming.sort(key=lambda row: row[0])
    return {
        "stamp": time.monotonic(), "cpuTotal": sum(cpu), "cpuIdle": cpu[3] + cpu[4],
        "ram": 100 * (1 - memory["MemAvailable"] / memory["MemTotal"]), "gpu": gpu,
        "rx": sum(row[0] for row in counters), "tx": sum(row[8] for row in counters),
        "place": weather.get("place"), "condition": weather.get("condition"),
        "temperature": weather.get("temperature"), "weatherIcon": weather.get("symbol"),
        "prompt": f"{getpass.getuser()}@{socket.gethostname()}:~",
        "upcoming": [row for _, row in upcoming[:2]],
    }
